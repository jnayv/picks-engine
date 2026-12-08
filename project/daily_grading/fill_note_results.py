"""Fill prop_results for research-pick/notes players the model never forecast (so notes.py can grade them).
Reads cloud_nfl_2026/notes.db + the free nflverse weekly stats CSV already downloaded by run.sh setup; inserts
missing (event_id, player, stat) rows into the WORKING engine.db (INSERT OR IGNORE; existing rows untouched).
    python3 fill_note_results.py --db /home/user/work/se/engine.db
"""
import argparse, csv, os, shutil, sqlite3, sys
from datetime import datetime, timezone
ap = argparse.ArgumentParser(); ap.add_argument("--db", default="/home/user/work/se/engine.db")
ap.add_argument("--notes", default="/mnt/project-files/cloud_nfl_2026/notes.db")
ap.add_argument("--stats", default="/home/user/work/se/data_cache/nfl_stats/stats_player_week_2026.csv"); a = ap.parse_args()
COL = {"passing_yards": "passing_yards", "rushing_yards": "rushing_yards", "receiving_yards": "receiving_yards",
       "receptions": "receptions", "rush_attempts": "carries", "pass_completions": "completions", "pass_attempts": "attempts",
       "passing_tds": "passing_tds"}
key = lambda s: "".join(ch for ch in (s or "").lower() if ch.isalnum())
if not (os.path.exists(a.notes) and os.path.exists(a.stats)):
    print('{"filled": 0, "note": "no notes or stats"}'); sys.exit(0)
tmp = "/home/user/work/notes_fill_ro.db"; shutil.copy(a.notes, tmp)
notes = sqlite3.connect(tmp).execute("SELECT DISTINCT game, player, stat FROM notes WHERE sport='nfl' AND game IS NOT NULL "
                                     "AND player IS NOT NULL AND stat IS NOT NULL").fetchall()
rows = list(csv.DictReader(open(a.stats)))
import re
nkey = lambda s: re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", (s or "").lower()))
_SN = {}
def snaps(season):   # {game_id: {name_key: offense_snaps}} from run.sh setup's snap-count download
    if season not in _SN:
        f = os.path.join(os.path.dirname(os.path.dirname(a.stats)), "nfl_snaps", f"snap_counts_{season}.csv"); d = {}
        if os.path.exists(f):
            for r in csv.DictReader(open(f)):
                d.setdefault(r["game_id"], {})[nkey(r["player"])] = float(r.get("offense_snaps") or 0)
        _SN[season] = d
    return _SN[season]
e = sqlite3.connect(a.db); n = 0; missing = []
now = datetime.now(timezone.utc).isoformat(timespec="seconds")
for game, player, stat in notes:
    gid = game.split(":", 1)[-1]; ev = "nfl:" + gid
    if stat not in COL or e.execute("SELECT 1 FROM prop_results WHERE event_id=? AND player=? AND stat=?", (ev, player, stat)).fetchone():
        continue
    season, week, away, home = gid.split("_")[:4]
    if not e.execute("SELECT 1 FROM results WHERE event_id=?", (ev,)).fetchone():
        continue                                   # game not final yet
    hit = [r for r in rows if r.get("season") == season and r.get("week") == str(int(week))
           and key(r.get("player_display_name")) == key(player) and (r.get("team") or r.get("recent_team")) in (away, home)]
    if hit:
        v = hit[0].get(COL[stat]); played = 1; v = float(v) if v not in (None, "", "NA") else 0.0
    else:   # 2026-12-08: no stat line -> nflverse snap counts decide (on the field with no stat = 0; no snaps = DNP)
        sn = snaps(season)
        if gid not in sn:
            missing.append(f"{player} {stat}"); continue   # snap counts not out yet: leave ungraded for now
        played = int(sn[gid].get(nkey(player), 0) > 0); v = 0.0 if played else None
    e.execute("INSERT OR IGNORE INTO prop_results(event_id, player, stat, played, actual, recorded_utc) VALUES (?,?,?,?,?,?)",
              (ev, player, stat, played, v, now)); n += 1
e.commit(); print({"filled": n, "no_stat_line": missing})
