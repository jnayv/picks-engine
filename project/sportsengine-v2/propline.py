"""Sharp sportsbook prop lines from PropLine (free tier) and the DFS-app vs sharp-line comparison (RESEARCH ONLY).

  capture  : for NFL games starting within --hours, one request per game (4 prop markets) -> raw JSON (gz) + sharp_lines.db
  compare  : for each PrizePicks / Underdog main line, the no-vig probability implied by Pinnacle (fallback: median of
             FanDuel / DraftKings / BetMGM / Caesars no-vig), shifted to the app's line with a normal approximation
             (sd = ratio x line by stat, ratios from 2018-25 game logs). Output: best side, fair p, edge over breakevens.

  python3 propline.py capture --db sharp_lines.db --raw-dir DIR [--hours 30]      (needs PROPLINE_API_KEY)
  python3 propline.py compare --db sharp_lines.db [--hours 30] [--out compare.csv]
Free plan: 1,000 requests/day. A full NFL Sunday is ~14 requests. Never places bets; the key is never printed or stored.
Terms: own models/analysis allowed; no bulk redistribution of PropLine data (keep raw files inside the project).
"""
import argparse, csv, gzip, json, math, os, sqlite3, statistics, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.prop-line.com/v1"
MARKETS = {"player_pass_yds": "passing_yards", "player_rush_yds": "rushing_yards",
           "player_reception_yds": "receiving_yards", "player_receptions": "receptions"}
SD_RATIO = {"passing_yards": 0.38, "rushing_yards": 0.72, "receiving_yards": 0.86, "receptions": 0.68}
SHARP = ["pinnacle"]
FALLBACK = ["fanduel", "draftkings", "betmgm", "williamhill_us", "caesars", "fanatics"]
APPS = ["prizepicks", "underdog"]
BREAKEVEN = {"flex_5_6": 0.542, "power_3": 0.550, "power_2": 0.577}
TEAM = {"cardinals": "ARI", "falcons": "ATL", "ravens": "BAL", "bills": "BUF", "panthers": "CAR", "bears": "CHI",
        "bengals": "CIN", "browns": "CLE", "cowboys": "DAL", "broncos": "DEN", "lions": "DET", "packers": "GB",
        "texans": "HOU", "colts": "IND", "jaguars": "JAX", "chiefs": "KC", "raiders": "LV", "chargers": "LAC",
        "rams": "LA", "dolphins": "MIA", "vikings": "MIN", "patriots": "NE", "saints": "NO", "giants": "NYG",
        "jets": "NYJ", "eagles": "PHI", "steelers": "PIT", "49ers": "SF", "seahawks": "SEA", "buccaneers": "TB",
        "titans": "TEN", "commanders": "WAS"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS captures(cap_id INTEGER PRIMARY KEY AUTOINCREMENT, observed_utc TEXT NOT NULL,
  event_id TEXT, pl_event_id TEXT NOT NULL, commence_utc TEXT, requests INTEGER, daily_remaining INTEGER, raw_path TEXT);
CREATE TABLE IF NOT EXISTS sharp_lines(cap_id INTEGER NOT NULL REFERENCES captures(cap_id), observed_utc TEXT NOT NULL,
  event_id TEXT, commence_utc TEXT, book TEXT NOT NULL, player TEXT NOT NULL, player_key TEXT NOT NULL, stat TEXT NOT NULL,
  line REAL NOT NULL, over_price REAL, under_price REAL, book_update_utc TEXT, over_mult REAL, under_mult REAL);
CREATE INDEX IF NOT EXISTS ix_sl ON sharp_lines(event_id, stat, player_key, book);
CREATE TRIGGER IF NOT EXISTS sl_no_update BEFORE UPDATE ON sharp_lines BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER IF NOT EXISTS sl_no_delete BEFORE DELETE ON sharp_lines BEGIN SELECT RAISE(ABORT,'append-only'); END;
"""


def key(name):
    s = "".join(ch for ch in (name or "").lower() if ch.isalnum() or ch == " ")
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def get(path, k):
    req = urllib.request.Request(API + path, headers={"X-API-Key": k, "User-Agent": "research-client"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read()), r.headers.get("x-daily-remaining")


SEASON_TUESDAY = {2026: (2026, 9, 8)}  # Tuesday before week 1 (weeks run Tue-Mon, Eastern)


def game_id(ko, away, home):
    season = ko.year if ko.month > 2 else ko.year - 1
    et = (ko - timedelta(hours=5)).date()
    t = SEASON_TUESDAY.get(season)
    wk = (et - datetime(*t).date()).days // 7 + 1 if t else 0
    return f"{season}_{wk:02d}_{TEAM.get(away, '?')}_{TEAM.get(home, '?')}"


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def capture(db, raw_dir, hours):
    k = os.environ.get("PROPLINE_API_KEY")
    if not k:
        print(json.dumps({"captured": 0, "note": "PROPLINE_API_KEY not set"})); return
    conn = sqlite3.connect(db); conn.executescript(SCHEMA)
    now = datetime.now(timezone.utc); evs, rem = get("/sports/football_nfl/events", k); n_req = 1; out = []
    for e in evs:
        ko = datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00"))
        if not (now < ko <= now + timedelta(hours=hours)):
            continue
        body, rem = get(f"/sports/football_nfl/events/{e['id']}/odds?markets={','.join(MARKETS)}", k); n_req += 1
        gid = game_id(ko, e.get("away_team_key"), e.get("home_team_key"))
        os.makedirs(os.path.join(raw_dir, now.strftime("%Y-%m-%d")), exist_ok=True)
        path = os.path.join(raw_dir, now.strftime("%Y-%m-%d"), f"{now.strftime('%H%M%S')}_propline_{e['id']}.json.gz")
        with gzip.open(path, "wt") as f:
            json.dump(body, f)
        cur = conn.execute("INSERT INTO captures(observed_utc,event_id,pl_event_id,commence_utc,requests,daily_remaining,raw_path) "
                           "VALUES(?,?,?,?,?,?,?)", (iso(now), gid, e["id"], e["commence_time"], 1, int(rem or -1), path))
        cid = cur.lastrowid; rows = 0
        for b in body.get("bookmakers", []):
            for m in b.get("markets", []):
                if m.get("line_type") != "main" or m.get("key") not in MARKETS:
                    continue
                pairs = {}  # one market can hold many players (DFS apps); pair Over/Under by player + line
                for o in m.get("outcomes", []):
                    if o.get("point") is None or o.get("name") not in ("Over", "Under"):
                        continue
                    if o.get("dfs_odds_type") not in (None, "standard"):
                        continue
                    pl = o.get("description") or (m.get("description") or "").split(" - ")[0]
                    pairs.setdefault((pl, float(o["point"])), {})[o["name"]] = o
                for (player, line), oc in pairs.items():
                    ov, un = oc.get("Over", {}), oc.get("Under", {})
                    conn.execute("INSERT INTO sharp_lines VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                 (cid, iso(now), gid, e["commence_time"], b["key"], player, key(player), MARKETS[m["key"]],
                                  line, ov.get("price"), un.get("price"), m.get("last_update"),
                                  ov.get("payout_multiplier"), un.get("payout_multiplier")))
                    rows += 1
        out.append(dict(game=f"{e.get('away_team')} @ {e.get('home_team')}", rows=rows))
    conn.commit()
    print(json.dumps(dict(captured=len(out), requests=n_req, daily_remaining=rem, games=out)))


def implied(price):
    if price is None:
        return None
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def novig_over(o, u):
    po, pu = implied(o), implied(u)
    if po is None or pu is None or po + pu <= 0:
        return None
    return po / (po + pu)


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def shift(p_over, line_from, line_to, stat):
    """P(over line_to) given fair P(over line_from), normal approximation with sd = ratio x line."""
    sd = max(SD_RATIO[stat] * max(line_from, 1.0), 0.5)
    p = min(max(p_over, 1e-4), 1 - 1e-4)
    # invert: mu = line + sd * z, where P(X > line) = p -> z = Phi^-1(p)
    lo, hi = -6.0, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if ncdf(mid) < p:
            lo = mid
        else:
            hi = mid
    mu = line_from + sd * lo
    return 1 - ncdf((line_to - mu) / sd)


def compare(db, hours, out_path):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True); now = datetime.now(timezone.utc)
    rows = conn.execute("SELECT event_id, commence_utc, book, player, player_key, stat, line, over_price, under_price, observed_utc, over_mult, under_mult "
                        "FROM sharp_lines WHERE commence_utc > ? AND commence_utc <= ? ORDER BY observed_utc",
                        (iso(now), iso(now + timedelta(hours=hours)))).fetchall()
    latest = {}
    for r in rows:
        latest[(r[0], r[2], r[4], r[5])] = r
    res = []
    for (ev, bk, pk, st), r in latest.items():
        if bk not in APPS:
            continue
        sharp = [latest[(ev, s, pk, st)] for s in SHARP if (ev, s, pk, st) in latest]
        src = "pinnacle"
        if not sharp:
            sharp = [latest[(ev, s, pk, st)] for s in FALLBACK if (ev, s, pk, st) in latest]; src = "fd/dk/mgm median"
        ps = []
        for s in sharp:
            nv = novig_over(s[7], s[8])
            if nv is not None:
                ps.append(shift(nv, s[6], r[6], st))
        if not ps:
            continue
        p = statistics.median(ps); side, pside = ("over", p) if p >= 0.5 else ("under", 1 - p)
        mult = (r[10] if side == "over" else r[11]) or 1.0  # Underdog pays less/more than standard on some legs
        std = abs(mult - 1.0) < 1e-9  # shaded payouts already price the edge in: never counted as clearing
        whole = float(r[6]).is_integer()  # whole-number app line: a push is possible and the normal shift overstates the edge
        std = std and not whole
        res.append(dict(event_id=ev, commence_utc=r[1], app=bk, player=r[3], stat=st, app_line=r[6],
                        sharp_line=sharp[0][6], sharp_source=src, n_sharp=len(ps), side=side, fair_p=round(pside, 3),
                        edge_vs_flex=round(pside - BREAKEVEN["flex_5_6"], 3),
                        clears_flex=std and pside >= BREAKEVEN["flex_5_6"], clears_power2=std and pside >= BREAKEVEN["power_2"],
                        payout_mult=mult,
                        note=("whole-number line: push possible, estimate unreliable" if whole else
                              "" if abs(mult - 1.0) < 1e-9 else "non-standard payout on this side: breakeven differs"),
                        observed_utc=r[9]))
    res.sort(key=lambda x: -x["fair_p"])
    if out_path:
        with open(out_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(res[0].keys()) if res else ["event_id"]); w.writeheader(); w.writerows(res)
    print(json.dumps(dict(compared=len(res), clears_flex=sum(x["clears_flex"] for x in res), top=res[:10]), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("capture"); c.add_argument("--db", required=True); c.add_argument("--raw-dir", required=True)
    c.add_argument("--hours", type=float, default=30)
    m = sp.add_parser("compare"); m.add_argument("--db", required=True); m.add_argument("--hours", type=float, default=30)
    m.add_argument("--out")
    a = ap.parse_args(argv)
    capture(a.db, a.raw_dir, a.hours) if a.cmd == "capture" else compare(a.db, a.hours, a.out)


if __name__ == "__main__":
    main()
