"""notes.py: james's own reads (beat-reporter notes, practice reports, gut calls) logged with a timestamp. SHADOW only.

When james pastes news in chat, Claude logs it here. The log time is taken from the clock at the moment of logging,
never typed in, and rows can't be edited or deleted, so a note can only ever be credited for what it said BEFORE the
game. A note may name a player, a stat and a lean (over / under / out / up / down). Notes never change picks.

Scoring (`report`): for each note with a lean on a player and stat, the market line at note time (latest captured line
before the note, any book) and the result. It reports how often the lean beat the line, and whether the line then moved
the same way (closing line from lines_close.db when captured): a note that wins AND comes before the move is
information the market didn't have yet. 'out' / 'down' count as under; 'up' as over.

  python3 notes.py add --notes notes.db --sport nfl --text "Pickens limited Thursday, expected to play" \
         [--player "George Pickens" --team DAL --stat receiving_yards --lean under --game 2026_13_DAL_KC --source "beat"]
  python3 notes.py list --notes notes.db [--last 20]
  python3 notes.py report --notes notes.db --db engine.db [--close-db lines_close.db]
"""
import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone

LEANS = {"over": 1, "up": 1, "under": 0, "down": 0, "out": 0}
STATS = ("receiving_yards", "rushing_yards", "passing_yards", "receptions", "points", "rebounds", "assists", "game")

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(
  note_id INTEGER PRIMARY KEY AUTOINCREMENT,
  logged_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  sport TEXT NOT NULL CHECK(sport IN ('nfl','nba')), text TEXT NOT NULL, source TEXT,
  game TEXT, team TEXT, player TEXT, stat TEXT, lean TEXT CHECK(lean IS NULL OR lean IN ('over','under','out','up','down')));
CREATE TRIGGER IF NOT EXISTS notes_no_update BEFORE UPDATE ON notes
  BEGIN SELECT RAISE(ABORT, 'notes are append-only'); END;
CREATE TRIGGER IF NOT EXISTS notes_no_delete BEFORE DELETE ON notes
  BEGIN SELECT RAISE(ABORT, 'notes are append-only'); END;
"""


def _key(name):
    return " ".join((name or "").lower().replace(".", "").split())


def connect(path):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    return c


def add(conn, sport, text, source=None, game=None, team=None, player=None, stat=None, lean=None):
    if stat and stat not in STATS:
        raise ValueError(f"stat must be one of {STATS}")
    if lean and lean not in LEANS:
        raise ValueError(f"lean must be one of {sorted(LEANS)}")
    cur = conn.execute("INSERT INTO notes(sport,text,source,game,team,player,stat,lean) VALUES (?,?,?,?,?,?,?,?)",
                       (sport, text.strip(), source, game, team, player, stat, lean))
    conn.commit()
    return conn.execute("SELECT * FROM notes WHERE note_id=?", (cur.lastrowid,)).fetchone()


def _event_id(sport, game):
    if not game:
        return None
    return game if ":" in game else f"{sport}:{game}"


def report(nconn, econn, cconn=None):
    rows, out = nconn.execute("SELECT note_id, logged_utc, sport, game, player, stat, lean FROM notes "
                              "WHERE player IS NOT NULL AND stat IS NOT NULL AND lean IS NOT NULL").fetchall(), []
    for nid, t, sport, game, player, stat, lean in rows:
        ev = _event_id(sport, game)
        q = ("SELECT line, commence_utc FROM prop_lines WHERE alternate=0 AND player_key=? AND stat=? AND observed_utc<=?"
             + (" AND event_id=?" if ev else "") + " ORDER BY observed_utc DESC LIMIT 1")
        try:
            r = econn.execute(q, (_key(player), stat, t) + ((ev,) if ev else ())).fetchone()
        except sqlite3.OperationalError:
            r = None
        rec = dict(note_id=nid, logged_utc=t, player=player, stat=stat, lean=lean, line_at_note=r and r[0])
        if r:
            rec["before_kickoff"] = t < r[1]
            try:
                a = econn.execute("SELECT played, actual FROM prop_results WHERE player=? AND stat=?"
                                  + (" AND event_id=?" if ev else ""), (player, stat) + ((ev,) if ev else ())).fetchone()
            except sqlite3.OperationalError:
                a = None
            if a and a[0] and a[1] is not None and float(a[1]) != r[0]:
                rec["won"] = int((float(a[1]) > r[0]) == bool(LEANS[lean]))
            elif a and not a[0]:
                rec["won"] = int(lean == "out")             # did not play: an 'out' call was right
            if cconn is not None:
                try:
                    c = cconn.execute("SELECT line FROM prop_lines WHERE alternate=0 AND player_key=? AND stat=? "
                                      "AND observed_utc < commence_utc" + (" AND event_id=?" if ev else "")
                                      + " ORDER BY observed_utc DESC LIMIT 1",
                                      (_key(player), stat) + ((ev,) if ev else ())).fetchone()
                except sqlite3.OperationalError:
                    c = None
                if c:
                    mv = float(c[0]) - float(r[0])
                    rec["line_move"] = mv
                    rec["moved_with_note"] = int(mv != 0 and (mv > 0) == bool(LEANS[lean]))
        out.append(rec)
    g = [r for r in out if "won" in r and r.get("before_kickoff")]
    m = [r for r in out if "moved_with_note" in r and r.get("before_kickoff")]
    return dict(notes_with_lean=len(out), graded=len(g), won=sum(r["won"] for r in g),
                line_moved_with_note=f"{sum(r['moved_with_note'] for r in m)}/{len(m)}", rows=out[-30:],
                note="Needs dozens of graded notes before it means anything. Shadow only, never feeds picks.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_ = sub.add_parser("add")
    a_.add_argument("--notes", required=True)
    a_.add_argument("--sport", required=True, choices=["nfl", "nba"])
    a_.add_argument("--text", required=True)
    for k in ("source", "game", "team", "player", "stat", "lean"):
        a_.add_argument("--" + k)
    l_ = sub.add_parser("list")
    l_.add_argument("--notes", required=True)
    l_.add_argument("--last", type=int, default=20)
    r_ = sub.add_parser("report")
    r_.add_argument("--notes", required=True)
    r_.add_argument("--db", required=True)
    r_.add_argument("--close-db")
    a = ap.parse_args(argv)
    n = connect(a.notes)
    if a.cmd == "add":
        row = add(n, a.sport, a.text, a.source, a.game, a.team, a.player, a.stat, a.lean)
        print(json.dumps(dict(logged=row[1], note_id=row[0])))
    elif a.cmd == "list":
        for r in n.execute("SELECT * FROM notes ORDER BY note_id DESC LIMIT ?", (a.last,)):
            print(r)
    else:
        e = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        c = sqlite3.connect(f"file:{a.close_db}?mode=ro", uri=True) if a.close_db else None
        print(json.dumps(report(n, e, c), indent=1))


if __name__ == "__main__":
    sys.exit(main())
