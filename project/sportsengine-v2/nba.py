"""NBA: ingestion of ESPN schedules/results (sportsdataverse releases) and model v1.

Data: https://github.com/sportsdataverse/sportsdataverse-data/releases (tag espn_nba_schedules),
files nba_schedule_YYYY.csv where YYYY is the year the season ENDS (2027 = 2026-27). Licence of the
underlying ESPN data is not verified: personal research use only. The files contain NO betting lines,
so NBA can only be compared with baselines, not with the market, until odds are collected.

Model v1 (same design as NFL v2, fewer inputs): a point-margin rating per team, back-to-back flags,
home court, combined by a logistic regression refitted walk-forward. Teams are keyed by ESPN team id,
so relocated franchises (SEA->OKC, NJ->BKN) keep one rating.
"""
import csv
import heapq
import io
import json
import math
from datetime import datetime, timedelta, timezone

import ingest
from db import utc, forecast_time
import nfl_model as M

NBA_URL = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_schedules/nba_schedule_{year}.csv"
NBA_LICENSE = "ESPN data via sportsdataverse: licence NOT verified; personal research use only"
NBA_RESULT_DELAY = timedelta(hours=3)
REQUIRED = ["game_id", "start_date", "season", "season_type", "home_id", "away_id", "home_abbreviation",
            "away_abbreviation", "home_score", "away_score", "status_type_completed", "neutral_site"]

# Tuned on dev seasons 2006-2015 only (log loss 0.5978 -> 0.5976: tuning barely matters).
DEFAULTS = dict(k_margin=0.03, hfa=2.5, regress=0.35)
FEATURES = ["margin", "b2b_home", "b2b_away", "rest_diff", "home"]


# ---------------------------------------------------------------- ingestion
def import_nba(conn, text, source="sportsdataverse espn_nba_schedules", observed=None):
    b, sha = ingest._begin(conn, "nba", text, source, NBA_LICENSE, observed)
    if b is None:
        return dict(status="already_imported", sha256=sha)
    try:
        rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
        ingest._require(list(rows[0].keys()) if rows else [], REQUIRED, "nba_schedule")
        counts = {}
        for r in rows:
            if r.get("season_type") in ("2", "3"):
                for k in ("home_id", "away_id"):
                    counts[r[k]] = counts.get(r[k], 0) + 1
        seen = set()
        for r in rows:
            b.c["rows_read"] += 1
            if r.get("season_type") not in ("2", "3"):
                b.reject("not_regular_or_playoff", r.get("game_id"))
                continue
            h, a = r["home_id"], r["away_id"]
            if counts.get(h, 0) < 20 or counts.get(a, 0) < 20:
                b.reject("exhibition_team", f"{r.get('game_id')} {r.get('home_abbreviation')}")   # All-Star etc.
                continue
            gid = (r.get("game_id") or "").strip()
            if not gid or gid in seen:
                b.reject("duplicate_or_missing_id", gid)
                continue
            seen.add(gid)
            try:
                start = datetime.fromisoformat(r["start_date"].replace("Z", "+00:00"))
            except ValueError:
                b.reject("bad_date", gid)
                continue
            done = (r.get("status_type_completed") or "").lower() == "true"
            hs, as_ = (ingest._num(r.get("home_score")), ingest._num(r.get("away_score"))) if done else (None, None)
            if done and (hs is None or as_ is None or hs == as_):
                b.reject("bad_score", gid)
                continue
            ctx = {"season": int(r["season"]), "neutral": (r.get("neutral_site") or "").lower() == "true",
                   "game_type": "POST" if r["season_type"] == "3" else "REG",
                   "home_abbr": r["home_abbreviation"], "away_abbr": r["away_abbreviation"], "source_game_id": gid}
            details = dict(home_score=hs, away_score=as_) if done else None
            if not done:
                b.c["skipped_unplayed"] += 1
            ingest._store(conn, b, "nba:" + gid, "nba", "nba:" + h, "nba:" + a, start, ctx,
                          (int(hs > as_) if done else None), start + NBA_RESULT_DELAY, details)
        out = b.finish()
        out["sha256"] = sha
        return out
    except Exception:
        conn.rollback()
        raise


def load_nba(conn, include_upcoming_after=None):
    """Played games (and, optionally, unplayed games after a time) as model dicts."""
    q = ("SELECT e.*, r.home_won, r.recorded_utc, d.home_score, d.away_score FROM events e "
         "LEFT JOIN results r USING(event_id) LEFT JOIN result_details d USING(event_id) "
         "WHERE e.sport='nba' ORDER BY e.commence_utc")
    out = []
    for r in conn.execute(q):
        if r["home_won"] is None and (include_upcoming_after is None or r["commence_utc"] <= include_upcoming_after):
            continue
        c = json.loads(r["context"])
        out.append(dict(id=r["event_id"], date=r["commence_utc"],
                        avail=r["recorded_utc"] or r["commence_utc"], home=r["home"], away=r["away"],
                        home_won=r["home_won"], home_score=r["home_score"], away_score=r["away_score"],
                        season=c["season"], neutral=c.get("neutral", False), game_type=c.get("game_type"),
                        home_abbr=c.get("home_abbr"), away_abbr=c.get("away_abbr")))
    return out


# ---------------------------------------------------------------- model
def build_features(games, **params):
    """Chronological pass; features use only results available before each tip-off. Rest is known
    from the schedule (not results), so it uses every scheduled game that started earlier."""
    p = {**DEFAULTS, **params}
    m, n, last_play = {}, {}, {}
    out, pending, seq, season = [], [], 0, None
    for g in sorted(games, key=lambda x: (x["date"], x["id"])):
        t0 = utc(g["date"])
        while pending and pending[0][0] <= t0:
            x = heapq.heappop(pending)[2]
            pred = m.get(x["home"], 0.0) - m.get(x["away"], 0.0) + (0.0 if x["neutral"] else p["hfa"])
            err = max(-30.0, min(30.0, (x["home_score"] - x["away_score"]) - pred))
            m[x["home"]] = m.get(x["home"], 0.0) + p["k_margin"] * err
            m[x["away"]] = m.get(x["away"], 0.0) - p["k_margin"] * err
            for t in (x["home"], x["away"]):
                n[t] = n.get(t, 0) + 1
        if season is not None and g["season"] != season:
            m = {t: v * (1 - p["regress"]) for t, v in m.items()}
            last_play = {}
        season = g["season"]
        d0 = datetime.fromisoformat(t0)
        rest = {}
        for t in (g["home"], g["away"]):
            lp = last_play.get(t)
            rest[t] = min(4.0, (d0 - lp).total_seconds() / 86400) if lp else 4.0
            last_play[t] = d0
        f = dict(margin=m.get(g["home"], 0.0) - m.get(g["away"], 0.0),
                 b2b_home=1.0 if rest[g["home"]] < 1.5 else 0.0, b2b_away=1.0 if rest[g["away"]] < 1.5 else 0.0,
                 rest_diff=rest[g["home"]] - rest[g["away"]], home=0.0 if g["neutral"] else 1.0)
        out.append((g, f, min(n.get(g["home"], 0), n.get(g["away"], 0))))
        if g.get("home_score") is not None:
            heapq.heappush(pending, (utc(g["avail"]), seq, g))
            seq += 1
    return out


def walk_forward_predict(rows, first_season, train_from=2004):
    return M.walk_forward_predict(rows, first_season, train_from=train_from, features=FEATURES)


def evaluate(conn, test_from=2016, dev=(2006, 2015), params=None):
    from metrics import brier, log_loss, accuracy, paired_brier_ci, season_gate, calibration
    from models import EloModel, walk_forward
    games = load_nba(conn)
    rows = build_features([dict(g) for g in games], **(params or {}))
    v1 = {g["id"]: p for g, p, _ in walk_forward_predict(rows, dev[0])}
    elo = {gid: p for _, p, _, prior, gid in walk_forward(games, EloModel("nba")) if prior >= 10}
    by = {g["id"]: g for g in games}
    out = {}
    for name, lo, hi in (("dev", dev[0], dev[1]), ("test", test_from, 9999)):
        ids = [i for i in v1 if lo <= by[i]["season"] <= hi and i in elo]
        Y = [by[i]["home_won"] for i in ids]
        P, E = [v1[i] for i in ids], [elo[i] for i in ids]
        train = [g for g in games if g["season"] < lo]
        hr = sum(g["home_won"] for g in train) / len(train)
        d, ci = paired_brier_ci(P, E, Y)
        out[name] = dict(seasons=[lo, max(by[i]["season"] for i in ids)], n=len(ids),
                         model_v1=dict(brier=round(brier(P, Y), 4), log_loss=round(log_loss(P, Y), 4), acc=round(accuracy(P, Y), 4)),
                         stock_elo=dict(brier=round(brier(E, Y), 4), log_loss=round(log_loss(E, Y), 4), acc=round(accuracy(E, Y), 4)),
                         home_rate=dict(brier=round(brier([hr] * len(Y), Y), 4)),
                         v1_minus_elo=dict(brier=round(d, 5), ci95=[round(c, 5) for c in ci]),
                         gate_vs_elo=season_gate(P, E, Y, [by[i]["season"] for i in ids])["reason"],
                         calibration=[(round(c["predicted"], 3), round(c["actual"], 3), c["n"]) for c in calibration(P, Y)])
    return out


# ---------------------------------------------------------------- picks and CLI
def make_picks(conn, days=1, now=None, dry_run=False, patterns=None):
    """Picks for unplayed games tipping off within `days`, logged in the shared picks table."""
    import feedback as F
    from picks import PICKS_SCHEMA
    conn.executescript(PICKS_SCHEMA)
    now = now or datetime.now(timezone.utc)
    end = utc(now + timedelta(days=days))
    games = load_nba(conn, include_upcoming_after=utc(now))
    games = [g for g in games if g["home_won"] is not None or g["date"] <= end]
    rows = build_features([dict(g) for g in games])
    w = M.fit_current(rows, train_from=2004, features=FEATURES)
    out = []
    for g, f, n in rows:
        if g["home_won"] is not None or g["date"] <= utc(now):
            continue
        p = M.predict_with(w, f, FEATURES)
        home = p >= 0.5
        pl = p if home else 1 - p
        row = dict(game_id=g["id"].split(":", 1)[1], tipoff_utc=g["date"], matchup=f"{g['away_abbr']} @ {g['home_abbr']}",
                   lean=g["home_abbr"] if home else g["away_abbr"], p_lean=round(pl, 3), p_home=round(p, 3),
                   back_to_back=("home " if f["b2b_home"] else "") + ("away" if f["b2b_away"] else "") or "none",
                   low_history=n < 10, stake="no market prices in data: enter odds to size a bet")
        out.append(row)
        if not dry_run and not conn.execute("SELECT 1 FROM picks WHERE event_id=?", (g["id"],)).fetchone():
            conn.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_blend,p_market,bet_side,price,ev,stake,bankroll,details) "
                         "VALUES (?,?,?,?,NULL,NULL,NULL,NULL,NULL,0,NULL,?)",
                         (g["id"], forecast_time(), "home" if home else "away", p, json.dumps(dict(row, sport="nba"))))
    conn.commit()
    return sorted(out, key=lambda r: -r["p_lean"])


if __name__ == "__main__":
    import argparse
    import sys
    from datetime import datetime as _dt
    from db import connect
    ap = argparse.ArgumentParser(description="NBA: import | eval | picks")
    ap.add_argument("cmd", choices=["import", "eval", "picks", "injuries"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--years", default=f"2003-{_dt.now().year + 1}")
    ap.add_argument("--cache-dir", default="data_cache")
    ap.add_argument("--refresh", action="store_true", help="re-download the current season (new results)")
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--with-injury-candidate", action="store_true",
                    help="picks: also show and log the experimental injury candidate under its own model id")
    ap.add_argument("--box-dir", default="data_cache/nfl_stats/nba")
    a = ap.parse_args()
    conn = connect(a.db)
    if a.cmd == "import":
        y0, y1 = (int(x) for x in a.years.split("-"))
        for y in range(y0, y1 + 1):
            try:
                text = ingest.fetch(NBA_URL.format(year=y), a.cache_dir, refresh=a.refresh and y == y1)
                r = import_nba(conn, text, source=f"nba_schedule_{y}.csv")
                print(y, {k: r.get(k) for k in ("status", "results_added", "skipped_unplayed", "conflicts")})
            except RuntimeError as e:
                print(y, "FAILED:", e)
    elif a.cmd == "injuries":
        print("moved: NBA injuries are now collected into the injury store with\n"
              "  python3 injury_cli.py collect nba --db engine.db --slot 5pm\n"
              "and checked with: python3 injury_cli.py coverage nba")
    elif a.cmd == "eval":
        print(json.dumps(evaluate(conn), indent=1))
    else:
        if not a.dry_run:                           # C1: backup, then forecast-clock triggers (once per database)
            import forecast_clock
            from picks import PICKS_SCHEMA
            conn.executescript(PICKS_SCHEMA)
            forecast_clock.ensure_for_cli(conn, a.dry_run, log=lambda m: print(m, file=sys.stderr))
        for r in make_picks(conn, a.days, dry_run=a.dry_run):
            print(r)
        if a.cmd == "picks" and a.with_injury_candidate:
            import injury_live
            injury_live.nba(conn, a.days, dry_run=a.dry_run, box_dir=a.box_dir)
    sys.exit(0)


def predict_margins(conn, ids, now=None):
    """Predicted home margin (points) for upcoming games: OLS of margin on the same features, fitted on
    every game with a result so far. Spread convention: home -X means home favoured by X."""
    now = now or datetime.now(timezone.utc)
    games = load_nba(conn, include_upcoming_after=utc(now))
    rows = build_features([dict(g) for g in games])
    tr = [(f, g["home_score"] - g["away_score"]) for g, f, n in rows if g["home_won"] is not None and g["season"] >= 2004 and n >= 10]
    k = len(FEATURES) + 1
    A, b = [[0.0] * k for _ in range(k)], [0.0] * k
    for f, y in tr:
        x = [1.0] + [f[j] for j in FEATURES]
        for i in range(k):
            b[i] += x[i] * y
            for j in range(k):
                A[i][j] += x[i] * x[j]
    w = M._solve(A, b)
    return {g["id"]: w[0] + sum(wi * f[j] for wi, j in zip(w[1:], FEATURES)) for g, f, n in rows if g["id"] in ids}
