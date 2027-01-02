"""NBA daily advisory picks on the free Odds API plan: one moneyline snapshot, model + market, logged before tip.

    python3 nba_daily.py run    --db engine.db --hours 14 [--reserve 200] [--raw-dir lines_raw_nba] [--csv out.csv]
    python3 nba_daily.py report --db engine.db

ADVISORY ONLY: nothing here places, sizes or sends a bet. Picks go into the immutable `picks` table (the
picks_before_start trigger refuses any pick at/after tip-off), market lines into the append-only `game_lines`
table from lines_capture (its trigger refuses lines observed at/after tip-off).

Credits: one call to /sports/basketball_nba/odds with markets=h2h, regions=us costs 1 credit and covers every
game. The free /events call is made first; the paid call is skipped when no game tips off inside the window or
when it would dip into NFL's share: the 150-credit floor plus NFL's projected need (124/week) until the monthly
reset (nfl_reserve). NFL always comes first; without odds the run still logs model-only picks.
NBA props are never bought here: any surplus goes to NFL props first (NFL runner), by james's rule.

Tiers (how likely the pick is to WIN, not whether it is worth betting):
  TOP    model and market favour the same team and the market (no-vig) gives it >= 70%
  AGREE  same team, market under 70%
  SPLIT  model and market disagree -> treat as a coin flip, no pick
  MODEL  no market price available; TOP_MODEL when the model says >= 80% (2016-25 out-of-sample hit 82.8%)
Ranking uses the market's no-vig probability: on 2016-25 the model was ~3 points overconfident above 60%.
"""
import argparse
import gzip
import hashlib
import json
import os
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import lines_capture as L
import nba
import nfl_model as M
from db import connect, utc, forecast_time

ADVISORY_ONLY = True
BASE = "https://api.the-odds-api.com/v4/sports/basketball_nba"
NFL_FLOOR = 150          # NFL closing-prop floor (clv.py); NBA may never spend into it
NFL_WEEKLY = 124         # upper-bound NFL credits/week (pick-time lines ~68 + closing props <=56)
CYCLE_DAY = 1            # Odds API monthly credits reset on the 1st (balance 496 at 2026-12-01 00:46Z)
NBA_DAILY = 2            # james 2026-11-30: small own NBA budget, 2 credits/day (pick-time + close), ~60/month
TOP_MARKET = 0.70
TOP_MODEL = 0.80
# N1 (2026-12-03): recalibration of nba_v1 home probability, p = sigmoid(A*logit(p_raw)+B), fitted on walk-forward
# out-of-sample predictions of seasons 2006-2026 (labels = ESPN end year). Pre-registered test on 2016-2025 (each season
# fit only on earlier ones): Brier -0.00046 [-0.00063,-0.00030], log loss -0.0013 [-0.0017,-0.0008], 9/10 seasons.
# Files: cloud_nba_2026/experiments/calib/. Refit once per off-season, never mid-season from the same games.
CAL_A, CAL_B = 0.94, -0.04


def calibrate(p):
    import math
    p = min(max(p, 1e-6), 1 - 1e-6)
    return 1 / (1 + math.exp(-(CAL_A * math.log(p / (1 - p)) + CAL_B)))
TEAM = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET", "Golden State Warriors": "GS", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "Los Angeles Clippers": "LAC", "LA Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM",
    "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NO",
    "New York Knicks": "NY", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI",
    "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SA",
    "Toronto Raptors": "TOR", "Utah Jazz": "UTAH", "Washington Wizards": "WSH"}


class Api(L.Api):
    def get(self, path, **params):
        params["apiKey"] = self.key
        url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
        try:
            with self.opener(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=30) as r:
                body, hdr = r.read(), r.headers
        except urllib.error.HTTPError as e:                 # never echo the URL: it carries the key
            raise RuntimeError(f"Odds API {path}: HTTP {e.code} {e.read()[:200]!r}") from None
        rem, last = hdr.get("x-requests-remaining"), hdr.get("x-requests-last")
        self.remaining = int(float(rem)) if rem not in (None, "") else self.remaining
        self.used_last = int(float(last)) if last not in (None, "") else None
        return body


def nfl_reserve(now=None, floor=NFL_FLOOR, weekly=NFL_WEEKLY, cycle_day=CYCLE_DAY):
    """Credits NBA must leave untouched: the NFL floor plus NFL's projected need until the monthly reset.
    NFL always comes first: NBA spends only what is left above this."""
    import math
    now = now or datetime.now(timezone.utc)
    y, m = now.year, now.month
    reset = datetime(y, m, min(cycle_day, 28), tzinfo=timezone.utc)
    if reset <= now:
        reset = datetime(y + (m == 12), m % 12 + 1, min(cycle_day, 28), tzinfo=timezone.utc)
    return floor + math.ceil((reset - now).total_seconds() / (7 * 86400) * weekly)


def cycle_start(now=None, cycle_day=CYCLE_DAY):
    now = now or datetime.now(timezone.utc)
    s = datetime(now.year, now.month, min(cycle_day, 28), tzinfo=timezone.utc)
    if s > now:
        s = datetime(now.year - (now.month == 1), (now.month - 2) % 12 + 1, min(cycle_day, 28), tzinfo=timezone.utc)
    return s


def nba_spent(conn, since, until=None, endpoints=("nba_odds",)):
    """Credits NBA calls used since `since` (and before `until`), from the append-only batch log."""
    q = (f"SELECT COALESCE(SUM(COALESCE(credits_used,1)),0) FROM line_batches WHERE endpoint IN ({','.join('?' * len(endpoints))}) "
         "AND observed_utc >= ?")
    a = list(endpoints) + [L._iso(since)]
    if until:
        q += " AND observed_utc < ?"
        a.append(L._iso(until))
    try:
        return conn.execute(q, a).fetchone()[0]
    except Exception:
        return 0


def budget_ok(conn, remaining, now=None, reserve=None, daily=NBA_DAILY, floor=NFL_FLOOR):
    """May NBA spend 1 credit? Never under the NFL floor. Inside its own budget (`daily` credits per US Eastern day,
    `daily` x 30 per cycle) it may; beyond it only from NFL's projected surplus (nfl_reserve)."""
    now = now or datetime.now(timezone.utc)
    if remaining is None:
        return True, "balance unknown"
    if remaining - 1 < floor:
        return False, f"NFL floor ({remaining} left, floor {floor})"
    # 2027-01-02 (james: "Evening odds"): the day is a US Eastern day. Counted in UTC, last night's closing snapshot
    # (~7:15 PM ET) plus a morning run for early games used up the day, and the evening picks got no odds. Now morning
    # and evening picks come first, and the closing snapshot is what gets skipped on early-game days.
    day0 = now.astimezone(ZoneInfo("America/New_York")).replace(hour=0, minute=0, second=0, microsecond=0)
    if nba_spent(conn, day0) < daily and nba_spent(conn, cycle_start(now), endpoints=("nba_odds", "nba_scores")) < daily * 30:
        return True, "NBA budget"
    r = nfl_reserve(now) if reserve is None else reserve
    if remaining - 1 >= r:
        return True, "NFL surplus"
    return False, f"NBA budget used and credit reserve kept for NFL ({remaining} left, NFL needs {r} until reset)"


def _upcoming(conn, start, hours):
    end = utc(start + timedelta(hours=hours))
    # load_nba includes unplayed games tipping AFTER the given time
    return [g for g in nba.load_nba(conn, include_upcoming_after=utc(start))
            if g["home_won"] is None and utc(start) < g["date"] <= end]


def match(games, home_name, away_name, commence):
    h, a = TEAM.get(home_name), TEAM.get(away_name)
    k = L._utc(commence)
    for g in games:
        if g["home_abbr"] == h and g["away_abbr"] == a and abs((L._utc(g["date"]) - k).total_seconds()) <= 6 * 3600:
            return g["id"]
    return None


def capture(conn, api, games, now=None, reserve=None, raw_dir="lines_raw_nba", min_gap_hours=3):
    """One h2h snapshot for the window's games (1 credit), unless none are due, all were captured within
    `min_gap_hours`, or the balance is at/under `reserve`. Returns a summary dict."""
    L.ensure(conn)
    now = now or datetime.now(timezone.utc)
    s = dict(games=len(games), rows=0, unmatched=[], skipped=None, credits_remaining=None)
    if not games:
        s["skipped"] = "no games in window"
        return s
    ids = [g["id"] for g in games]
    q = ",".join("?" * len(ids))
    recent = {r[0] for r in conn.execute(f"SELECT DISTINCT event_id FROM game_lines WHERE event_id IN ({q}) AND "
                                         "julianday(observed_utc) > julianday(?)",
                                         ids + [L._iso(now - timedelta(hours=min_gap_hours))])}
    if set(ids) <= recent:
        s["skipped"] = f"all captured in last {min_gap_hours}h"
        return s
    api.get("/events")                                     # free: refreshes the credit balance
    s["credits_remaining"] = api.remaining
    ok, why = budget_ok(conn, api.remaining, now, reserve)
    s["budget"] = why
    if not ok:
        s["skipped"] = why
        return s
    body = api.get("/odds", regions="us", markets="h2h", oddsFormat="american", dateFormat="iso")
    t = datetime.now(timezone.utc)
    path, sha = L._archive(raw_dir, t, "nba_odds_h2h", body)
    rows = []
    for ev in json.loads(body):
        if L._utc(ev["commence_time"]) <= t:
            continue
        eid = match(games, ev["home_team"], ev["away_team"], ev["commence_time"])
        if eid is None:
            if L._utc(ev["commence_time"]) <= t + timedelta(hours=36):
                s["unmatched"].append(f"{ev['away_team']} at {ev['home_team']}")
            continue
        for r in L.parse_game_lines(ev):
            if r.get("home_ml") is None or r.get("away_ml") is None:
                continue
            rows.append((L._iso(t), L._iso(L._utc(ev["commence_time"])), ev["id"], eid, r["book"], r["book_update_utc"],
                         ev["home_team"], ev["away_team"], r["home_ml"], r["away_ml"]))
    b = L._batch(conn, t, "nba_odds", None, "us", "h2h", api, len(rows), path, sha)
    conn.executemany("INSERT INTO game_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,book_update_utc,"
                     "home_team,away_team,home_ml,away_ml) VALUES (?,?,?,?,?,?,?,?,?,?,?)", [(b,) + r for r in rows])
    conn.commit()
    s["rows"], s["credits_remaining"] = len(rows), api.remaining
    return s


def _implied(american):
    a = float(american)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def market_home_p(conn, event_id, at):
    """Median no-vig home win probability across books, latest snapshot observed at/before `at`."""
    try:
        r = conn.execute("SELECT MAX(observed_utc) FROM game_lines WHERE event_id=? AND observed_utc<=?",
                         (event_id, L._iso(L._utc(at)))).fetchone()
    except Exception:                                      # table not created yet
        return None, 0
    if not r or r[0] is None:
        return None, 0
    ps = []
    for h, a in conn.execute("SELECT home_ml, away_ml FROM game_lines WHERE event_id=? AND observed_utc=?", (event_id, r[0])):
        ih, ia = _implied(h), _implied(a)
        ps.append(ih / (ih + ia))
    return (statistics.median(ps), len(ps)) if ps else (None, 0)


def tier(p_home_model, p_home_mkt):
    lean_home = p_home_model >= 0.5
    if p_home_mkt is None:
        pm = p_home_model if lean_home else 1 - p_home_model
        return ("TOP_MODEL" if pm >= TOP_MODEL else "MODEL"), lean_home
    fav_home = p_home_mkt >= 0.5
    if fav_home != lean_home:
        return "SPLIT", lean_home
    pf = p_home_mkt if fav_home else 1 - p_home_mkt
    return ("TOP" if pf >= TOP_MARKET else "AGREE"), lean_home


def make(conn, games, now=None, dry_run=False):
    """Log one pick per game in `games` (unplayed, tipping later). Model fitted on results available now."""
    from picks import PICKS_SCHEMA
    conn.executescript(PICKS_SCHEMA)
    now = now or datetime.now(timezone.utc)
    want = {g["id"] for g in games}
    if not want:
        return []
    allg = [g for g in nba.load_nba(conn, include_upcoming_after=utc(now)) if g["home_won"] is not None or g["id"] in want]
    rows = nba.build_features([dict(g) for g in allg])
    w = M.fit_current(rows, train_from=2004, features=nba.FEATURES)
    out = []
    for g, f, n in rows:
        if g["id"] not in want or g["date"] <= utc(now):
            continue
        p_raw = M.predict_with(w, f, nba.FEATURES)
        p = calibrate(p_raw)
        created = forecast_time()
        pm, nbooks = market_home_p(conn, g["id"], created)
        t, lean_home = tier(p, pm)
        side = g["home_abbr"] if lean_home else g["away_abbr"]
        row = dict(game_id=g["id"].split(":", 1)[1], tipoff_utc=g["date"], matchup=f"{g['away_abbr']} @ {g['home_abbr']}",
                   tier=t, pick=side if t != "SPLIT" else "", model_side=side,
                   p_model_side=round(p if lean_home else 1 - p, 3),
                   p_market_side=None if pm is None else round(pm if lean_home else 1 - pm, 3),
                   market_fav=None if pm is None else (g["home_abbr"] if pm >= 0.5 else g["away_abbr"]),
                   books=nbooks, p_home_model=round(p, 3), p_home_market=None if pm is None else round(pm, 3),
                   back_to_back=("home " if f["b2b_home"] else "") + ("away" if f["b2b_away"] else "") or "none",
                   low_history=n < 10, sport="nba", model_id="nba_v1_cal", p_home_raw=round(p_raw, 3), advisory_only=True, logged_utc=None)
        if not dry_run and not conn.execute("SELECT 1 FROM picks WHERE event_id=?", (g["id"],)).fetchone():
            conn.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_blend,p_market,bet_side,price,ev,stake,bankroll,details) "
                         "VALUES (?,?,?,?,NULL,?,NULL,NULL,NULL,0,NULL,?)",
                         (g["id"], created, "home" if lean_home else "away", p, pm, json.dumps(row)))
            row["logged_utc"] = created
        out.append(row)
    conn.commit()
    order = {"TOP": 0, "TOP_MODEL": 1, "AGREE": 2, "MODEL": 3, "SPLIT": 4}
    return sorted(out, key=lambda r: (order[r["tier"]], -(r["p_market_side"] or r["p_model_side"])))


def graded(conn):
    out = []
    for r in conn.execute("SELECT p.*, r.home_won FROM picks p JOIN results r USING(event_id) JOIN events e USING(event_id) "
                          "WHERE e.sport='nba' ORDER BY e.commence_utc"):
        d = json.loads(r["details"] or "{}")
        lean_home = r["lean"] == "home"
        pm = r["p_market"]
        t = d.get("tier") or tier(r["p_model"], pm)[0]
        out.append(dict(event_id=r["event_id"], tier=t, hit=int(lean_home == bool(r["home_won"])), home_won=r["home_won"],
                        p_model=r["p_model"], p_market=pm,
                        p_side=(pm if pm is not None else r["p_model"]) if lean_home else 1 - (pm if pm is not None else r["p_model"]),
                        p_model_side=r["p_model"] if lean_home else 1 - r["p_model"]))
    return out


def report(conn):
    from metrics import brier
    g = graded(conn)
    out = dict(graded=len(g), advisory_only=True)
    if not g:
        return out
    for name, sel in (("all", g), ("top", [x for x in g if x["tier"] in ("TOP", "TOP_MODEL")]),
                      ("agree", [x for x in g if x["tier"] == "AGREE"]), ("split", [x for x in g if x["tier"] == "SPLIT"])):
        if sel:
            out[name] = dict(n=len(sel), hits=sum(x["hit"] for x in sel),
                             expected=round(sum(x["p_side"] for x in sel), 1),
                             model_expected=round(sum(x["p_model_side"] for x in sel), 1))
    ys = [x["home_won"] for x in g]
    out["brier_model"] = round(brier([x["p_model"] for x in g], ys), 4)
    mk = [x for x in g if x["p_market"] is not None]
    if mk:
        out["brier_model_same_games"] = round(brier([x["p_model"] for x in mk], [x["home_won"] for x in mk]), 4)
        out["brier_market"] = round(brier([x["p_market"] for x in mk], [x["home_won"] for x in mk]), 4)
        out["n_with_market"] = len(mk)
    return out


# ------------------------------------------------------------------ results fallback (when the free source is stale)
SCORES_COST = 2          # /scores?daysFrom=3 costs 2 credits


def missing_results(conn, now=None, stale_hours=30, days=3):
    """NBA games that tipped between `days` ago and `stale_hours` ago and still have no result."""
    now = now or datetime.now(timezone.utc)
    return [r["event_id"] for r in conn.execute(
        "SELECT e.event_id FROM events e LEFT JOIN results r USING(event_id) WHERE e.sport='nba' AND r.event_id IS NULL "
        "AND e.commence_utc > ? AND e.commence_utc < ?", (utc(now - timedelta(days=days)), utc(now - timedelta(hours=stale_hours))))]


def fetch_scores(conn, api, now=None, raw_dir="lines_raw_nba", stale_hours=30, floor=NFL_FLOOR, daily=NBA_DAILY):
    """Backup results from The Odds API /scores (2 credits) ONLY when the free source has left games ungraded for
    `stale_hours`, and only inside NBA's monthly budget (60) and above the NFL floor. Results are written like the
    free importer (recorded at tip-off + 3 h, immutable; a later free import that disagrees is logged as a conflict)."""
    import ingest
    now = now or datetime.now(timezone.utc)
    L.ensure(conn)
    miss = missing_results(conn, now, stale_hours)
    s = dict(missing=len(miss), added=0, skipped=None)
    if not miss:
        s["skipped"] = "no stale games"
        return s
    api.get("/events")
    s["credits_remaining"] = api.remaining
    if api.remaining is not None and api.remaining - SCORES_COST < floor:
        s["skipped"] = f"NFL floor ({api.remaining} left)"
        return s
    if nba_spent(conn, cycle_start(now), endpoints=("nba_odds", "nba_scores")) + SCORES_COST > daily * 30:
        s["skipped"] = "NBA monthly budget used"
        return s
    body = api.get("/scores", daysFrom=3, dateFormat="iso")
    t = datetime.now(timezone.utc)
    path, sha = L._archive(raw_dir, t, "nba_scores", body)
    ev = {r["event_id"]: r for r in conn.execute(
        f"SELECT * FROM events WHERE event_id IN ({','.join('?' * len(miss))})", miss)}
    games = [dict(id=k, date=v["commence_utc"], home_abbr=json.loads(v["context"])["home_abbr"],
                  away_abbr=json.loads(v["context"])["away_abbr"]) for k, v in ev.items()]
    n = 0
    for g in json.loads(body):
        if not g.get("completed") or not g.get("scores"):
            continue
        eid = match(games, g["home_team"], g["away_team"], g["commence_time"])
        if eid is None:
            continue
        sc = {x["name"]: x.get("score") for x in g["scores"]}
        try:
            hs, as_ = float(sc[g["home_team"]]), float(sc[g["away_team"]])
        except (KeyError, TypeError, ValueError):
            continue
        if hs == as_:
            continue
        avail = L._utc(ev[eid]["commence_utc"]) + nba.NBA_RESULT_DELAY
        from db import record_result
        record_result(conn, eid, int(hs > as_), avail, commit=False)
        conn.execute("INSERT OR IGNORE INTO result_details VALUES (?,?,?,?)",
                     (eid, hs, as_, json.dumps(dict(home_score=hs, away_score=as_, source="the-odds-api scores"))))
        n += 1
    L._batch(conn, t, "nba_scores", None, "us", "scores", api, n, path, sha)
    conn.commit()
    s.update(added=n, credits_remaining=api.remaining)
    return s


# ------------------------------------------------------------------ closing line value (measurement only)
def close_targets(conn, now=None, minutes=150):
    """Logged NBA picks whose game tips off within `minutes` (not yet started)."""
    now = now or datetime.now(timezone.utc)
    return [dict(id=r["event_id"], date=r["commence_utc"], home_abbr=json.loads(r["context"])["home_abbr"],
                 away_abbr=json.loads(r["context"])["away_abbr"])
            for r in conn.execute("SELECT e.* FROM picks p JOIN events e USING(event_id) WHERE e.sport='nba' "
                                  "AND e.commence_utc > ? AND e.commence_utc <= ?",
                                  (utc(now), utc(now + timedelta(minutes=minutes))))]


def _snapshot_p(conn, event_id, before, inclusive=False):
    """(median no-vig home p, observed_utc) of the latest snapshot observed before `before` (at/before if inclusive)."""
    op = "<=" if inclusive else "<"
    q, a = f"SELECT MAX(observed_utc) FROM game_lines WHERE event_id=? AND julianday(observed_utc) {op} julianday(?)", [event_id, before]
    try:
        t = conn.execute(q, a).fetchone()[0]
    except Exception:
        return None, None
    if t is None:
        return None, None
    ps = [_implied(h) / (_implied(h) + _implied(w)) for h, w in
          conn.execute("SELECT home_ml, away_ml FROM game_lines WHERE event_id=? AND observed_utc=?", (event_id, t))]
    return (statistics.median(ps), t) if ps else (None, None)


def clv(conn):
    """Per pick: market at pick time vs the last pregame snapshot (close). clv_prob > 0 = the market moved toward
    our side after we logged it. Also model vs close (Brier on graded games). Measurement only: never feeds a
    model, tier or gate."""
    from metrics import brier
    rows = []
    for r in conn.execute("SELECT p.*, e.commence_utc, r.home_won FROM picks p JOIN events e USING(event_id) "
                          "LEFT JOIN results r USING(event_id) WHERE e.sport='nba' ORDER BY e.commence_utc"):
        pc, tc = _snapshot_p(conn, r["event_id"], r["commence_utc"])
        if pc is None:
            continue
        pp, tp = _snapshot_p(conn, r["event_id"], r["created_utc"], inclusive=True)
        home = r["lean"] == "home"
        side = (lambda v: v if home else 1 - v)
        d = json.loads(r["details"] or "{}")
        x = dict(event_id=r["event_id"], matchup=d.get("matchup"), side=d.get("model_side") or r["lean"],
                 p_model=round(side(r["p_model"]), 4), p_pick=None if pp is None else round(side(pp), 4),
                 p_close=round(side(pc), 4),
                 close_min_before_tip=round((L._utc(r["commence_utc"]) - L._utc(tc)).total_seconds() / 60),
                 won=None if r["home_won"] is None else int(bool(r["home_won"]) == home))
        x["clv_prob"] = None if pp is None or tp == tc else round(x["p_close"] - x["p_pick"], 4)
        x["model_minus_close"] = round(x["p_model"] - x["p_close"], 4)
        rows.append(x)
    m = [x["clv_prob"] for x in rows if x["clv_prob"] is not None]
    g = [x for x in rows if x["won"] is not None]
    out = dict(measured_close=len(rows), with_pick_price=len(m), advisory_only=True)
    if m:
        out.update(mean_clv_prob=round(sum(m) / len(m), 4), better=sum(v > 0 for v in m), worse=sum(v < 0 for v in m))
    if g:
        y = [x["won"] for x in g]
        out.update(graded_with_close=len(g), brier_model=round(brier([x["p_model"] for x in g], y), 4),
                   brier_close=round(brier([x["p_close"] for x in g], y), 4))
    return out, rows


def capture_close(conn, api, now=None, minutes=150, reserve=None, raw_dir="lines_raw_nba"):
    """One h2h snapshot (1 credit) for logged picks tipping within `minutes`; same NFL-first reserve as picks."""
    t = close_targets(conn, now, minutes)
    return capture(conn, api, t, now=now, reserve=reserve, raw_dir=raw_dir, min_gap_hours=0.5)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "report", "close", "clv", "scores"])
    ap.add_argument("--minutes", type=int, default=150, help="close: games tipping within this many minutes")
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--hours", type=float, default=14)
    ap.add_argument("--reserve", type=int, default=None,
                    help="credits to leave for NFL (default: 150 floor + projected NFL need until the monthly reset)")
    ap.add_argument("--raw-dir", default="lines_raw_nba")
    ap.add_argument("--csv")
    ap.add_argument("--no-odds", action="store_true", help="skip the paid odds call (model-only tiers)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    conn = connect(a.db)
    if a.cmd == "report":
        print(json.dumps(report(conn), indent=1))
        return 0
    if a.cmd == "clv":
        out, rows = clv(conn)
        print(json.dumps(out, indent=1))
        if a.csv and rows:
            import csv
            with open(a.csv, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
        return 0
    if a.cmd == "scores":
        key = os.environ.get("ODDS_API_KEY")
        if not key:
            print(json.dumps(dict(skipped="ODDS_API_KEY not set")))
            return 0
        try:
            print(json.dumps(fetch_scores(conn, Api(key), raw_dir=a.raw_dir)))
        except Exception as e:
            print(json.dumps(dict(skipped=f"scores fallback failed: {str(e)[:120]}")))
        return 0
    if a.cmd == "close":
        key = os.environ.get("ODDS_API_KEY")
        if not key:
            print(json.dumps(dict(skipped="ODDS_API_KEY not set")))
            return 0
        try:
            print(json.dumps(capture_close(conn, Api(key), minutes=a.minutes, reserve=a.reserve, raw_dir=a.raw_dir)))
        except Exception as e:
            print(json.dumps(dict(skipped=f"close capture failed: {str(e)[:120]}")))
        return 0
    if not a.dry_run:
        import forecast_clock
        from picks import PICKS_SCHEMA
        conn.executescript(PICKS_SCHEMA)
        forecast_clock.ensure_for_cli(conn, False, log=lambda m: print(m, file=sys.stderr))
    now = datetime.now(timezone.utc)
    games = _upcoming(conn, now, a.hours)
    logged = {r[0] for r in conn.execute("SELECT event_id FROM picks")}
    todo = [g for g in games if g["id"] not in logged]
    cap = dict(skipped="--no-odds or dry run")
    if todo and not a.no_odds and not a.dry_run:
        key = os.environ.get("ODDS_API_KEY")
        if key:
            try:
                cap = capture(conn, Api(key), todo, reserve=a.reserve, raw_dir=a.raw_dir)
            except Exception as e:                           # odds are optional: fall back to model-only tiers
                cap = dict(skipped=f"odds capture failed: {str(e)[:120]}")
        else:
            cap = dict(skipped="ODDS_API_KEY not set")
    print(json.dumps(dict(window_games=len(games), new=len(todo), odds=cap)), file=sys.stderr)
    rows = make(conn, todo, now=now, dry_run=a.dry_run)
    for r in rows:
        print(json.dumps(r))
    if a.csv and rows:
        import csv
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
