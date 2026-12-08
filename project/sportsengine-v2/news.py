"""news.py: timed game-day NFL injury and depth news from Sleeper's free public API (candidate L2). SHADOW only.

Sleeper (api.sleeper.app, no key) serves the CURRENT injury status and depth-chart slot of every player. It keeps no
history, so this module builds one: each `snapshot` stores, for QB/RB/WR/TE on a team, only the rows whose status or
depth slot changed since the previous snapshot, stamped with the clock at fetch time (append-only, never edited).
run.sh takes a snapshot at every closing-line run (~1h45 before each kickoff window) and at every lines capture.

`report` scores the news against logged props prospectively, using only snapshots taken BEFORE kickoff:
  player_flag   the player was Questionable/Doubtful/Out at the last pre-kickoff snapshot -> lean under (Out: void)
  teammate_out  a same-position teammate who was not Out when the prop line was captured became Out before kickoff
                -> lean over (his targets/carries move to this player); this is the 'news after the line' case
For each signal: count, how often the lean beat the line, and how often the closing line moved the same way
(lines_close.db), i.e. whether the market had already reacted. Never feeds picks.

  python3 news.py snapshot --news news.db
  python3 news.py report --news news.db --db engine.db [--close-db lines_close.db]
"""
import argparse
import json
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone

URL = "https://api.sleeper.app/v1/players/nfl"
POS = ("QB", "RB", "WR", "TE")
LEAN_UNDER = ("Questionable", "Doubtful", "Out")
OUT = ("Out", "IR", "PUP", "Sus", "NA", "Doubtful")

SCHEMA = """
CREATE TABLE IF NOT EXISTS news_snapshots(
  snap_id INTEGER PRIMARY KEY AUTOINCREMENT, observed_utc TEXT NOT NULL, n_players INTEGER NOT NULL, n_changes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS player_news(
  snap_id INTEGER NOT NULL REFERENCES news_snapshots(snap_id), observed_utc TEXT NOT NULL, sleeper_id TEXT NOT NULL,
  player_key TEXT NOT NULL, name TEXT, team TEXT, pos TEXT, injury_status TEXT, body_part TEXT,
  depth_pos TEXT, depth_order INTEGER, news_updated_utc TEXT);
CREATE INDEX IF NOT EXISTS pn_key ON player_news(player_key, observed_utc);
CREATE INDEX IF NOT EXISTS pn_team ON player_news(team, pos, observed_utc);
CREATE TRIGGER IF NOT EXISTS pn_no_update BEFORE UPDATE ON player_news BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS pn_no_delete BEFORE DELETE ON player_news BEGIN SELECT RAISE(ABORT, 'append-only'); END;
CREATE TRIGGER IF NOT EXISTS ns_no_update BEFORE UPDATE ON news_snapshots BEGIN SELECT RAISE(ABORT, 'append-only'); END;
"""


def _key(name):
    return " ".join((name or "").lower().replace(".", "").split())


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    return c


def fetch(opener=urllib.request.urlopen):
    with opener(urllib.request.Request(URL, headers={"User-Agent": "sportsengine-research"}), timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def _state(v):
    return (v.get("team"), v.get("injury_status"), v.get("depth_chart_position"), v.get("depth_chart_order"))


def snapshot(conn, players, now=None):
    """Store changed rows only. Returns (players seen, rows changed)."""
    now = _iso(now or datetime.now(timezone.utc))
    last = {}
    for sid, team, st, dp, do in conn.execute(
            "SELECT sleeper_id, team, injury_status, depth_pos, depth_order FROM player_news p WHERE observed_utc = "
            "(SELECT MAX(observed_utc) FROM player_news q WHERE q.sleeper_id = p.sleeper_id)"):
        last[sid] = (team, st, dp, do)
    rows = []
    for sid, v in players.items():
        if v.get("position") not in POS or not (v.get("team") or sid in last):
            continue
        s = _state(v)
        if last.get(sid) == s:
            continue
        nu = v.get("news_updated")
        rows.append((sid, _key(v.get("full_name")), v.get("full_name"), v.get("team"), v.get("position"), s[1],
                     v.get("injury_body_part"), s[2], s[3],
                     _iso(datetime.fromtimestamp(nu / 1000, timezone.utc)) if isinstance(nu, (int, float)) else None))
    seen = sum(1 for v in players.values() if v.get("position") in POS and v.get("team"))
    cur = conn.execute("INSERT INTO news_snapshots(observed_utc, n_players, n_changes) VALUES (?,?,?)", (now, seen, len(rows)))
    conn.executemany("INSERT INTO player_news VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [(cur.lastrowid, now) + r for r in rows])
    conn.commit()
    return seen, len(rows)


def status_asof(nconn, player_key, t):
    r = nconn.execute("SELECT team, pos, injury_status FROM player_news WHERE player_key=? AND observed_utc<=? "
                      "ORDER BY observed_utc DESC LIMIT 1", (player_key, t)).fetchone()
    return r


def team_out_asof(nconn, team, pos, t):
    """player_keys at team/pos whose latest status at or before t is an out-type status."""
    out = set()
    for pk, st in nconn.execute(
            "SELECT player_key, injury_status FROM player_news p WHERE team=? AND pos=? AND observed_utc<=? AND observed_utc="
            "(SELECT MAX(observed_utc) FROM player_news q WHERE q.sleeper_id=p.sleeper_id AND q.observed_utc<=?)",
            (team, pos, t, t)):
        if st in OUT:
            out.add(pk)
    return out


def signals(nconn, econn):
    """One dict per logged prop with a line and a pre-kickoff news signal."""
    q = ("SELECT f.event_id, f.player, f.stat, f.line, f.created_utc, e.commence_utc FROM prop_forecasts f "
         "JOIN events e USING(event_id) WHERE f.sport='nfl' AND f.line IS NOT NULL")
    first = nconn.execute("SELECT MIN(observed_utc) FROM news_snapshots").fetchone()[0]
    out = []
    for ev, player, stat, line, created, commence in econn.execute(q):
        ko = commence.replace("+00:00", "Z")
        created = created.replace("+00:00", "Z")
        if not first or first > created:
            continue                                          # no snapshot before the line: can't tell what was news
        pk = _key(player)
        st = status_asof(nconn, pk, ko)
        if not st or st[0] is None:
            continue
        team, pos, status = st
        sig = None
        if status in LEAN_UNDER:
            sig = ("player_flag", 0)
        else:
            new_out = team_out_asof(nconn, team, pos, ko) - team_out_asof(nconn, team, pos, created) - {pk}
            if new_out:
                sig = ("teammate_out", 1)
        if sig:
            out.append(dict(event_id=ev, player=player, stat=stat, line=float(line), created=created, kickoff=ko,
                            signal=sig[0], lean_over=sig[1], status=status))
    return out


def report(nconn, econn, cconn=None):
    rows = signals(nconn, econn)
    res = {}
    for r in rows:
        a = econn.execute("SELECT played, actual FROM prop_results WHERE event_id=? AND player=? AND stat=?",
                          (r["event_id"], r["player"], r["stat"])).fetchone()
        if a and a[0] and a[1] is not None and float(a[1]) != r["line"]:
            r["won"] = int((float(a[1]) > r["line"]) == bool(r["lean_over"]))
        if cconn is not None:
            c = cconn.execute("SELECT line FROM prop_lines WHERE alternate=0 AND event_id=? AND player_key=? AND stat=? "
                              "AND observed_utc<commence_utc ORDER BY observed_utc DESC LIMIT 1",
                              (r["event_id"], _key(r["player"]), r["stat"])).fetchone()
            if c and float(c[0]) != r["line"]:
                r["close_moved_with_lean"] = int((float(c[0]) > r["line"]) == bool(r["lean_over"]))
        s = res.setdefault(r["signal"], dict(n=0, graded=0, won=0, close_moved=0, close_known=0))
        s["n"] += 1
        if "won" in r:
            s["graded"] += 1
            s["won"] += r["won"]
        if "close_moved_with_lean" in r:
            s["close_known"] += 1
            s["close_moved"] += r["close_moved_with_lean"]
    snaps = nconn.execute("SELECT COUNT(*), MIN(observed_utc), MAX(observed_utc) FROM news_snapshots").fetchone()
    return dict(snapshots=dict(n=snaps[0], first=snaps[1], last=snaps[2]), signals=res, rows=rows[-30:],
                note="Prospective only (Sleeper keeps no history). Needs ~100 graded signals per type before it means "
                     "anything. Shadow: never feeds picks.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["snapshot", "report"])
    ap.add_argument("--news", required=True)
    ap.add_argument("--db")
    ap.add_argument("--close-db")
    a = ap.parse_args(argv)
    n = connect(a.news)
    if a.cmd == "snapshot":
        seen, changed = snapshot(n, fetch())
        print(json.dumps(dict(players=seen, changes=changed)))
    else:
        e = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        c = sqlite3.connect(f"file:{a.close_db}?mode=ro", uri=True) if a.close_db else None
        print(json.dumps(report(n, e, c), indent=1))


if __name__ == "__main__":
    sys.exit(main())
