"""Free NBA results backfill from PropLine /scores (0 Odds API credits; PROPLINE_API_KEY, ~1 request).
Fills results for logged-pick NBA games that tipped 3+ h ago and still have no result (free sportsdataverse
source has been stale/late). Written exactly like nba_daily.fetch_scores (record_result at tip + delay, immutable;
a later import that disagrees is logged as a conflict). Works on a local copy, then copies back (keeps .bak).
    python3 nba_free_scores.py [--db /mnt/project-files/cloud_nba_2026/engine.db]
"""
import argparse, gzip, json, os, shutil, sqlite3, sys, urllib.request
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/mnt/project-files/sportsengine-v2")
import nba, nba_daily as N
from db import record_result

ap = argparse.ArgumentParser(); ap.add_argument("--db", default="/mnt/project-files/cloud_nba_2026/engine.db")
ap.add_argument("--raw-dir", default="/mnt/project-files/cloud_nba_2026/lines_raw_nba"); a = ap.parse_args()
K = os.environ.get("PROPLINE_API_KEY")
if not K:
    print(json.dumps({"skipped": "PROPLINE_API_KEY not set"})); sys.exit(0)
now = datetime.now(timezone.utc)
loc = "/home/user/work/nba_scores_tmp.db"; os.makedirs("/home/user/work", exist_ok=True); shutil.copy(a.db, loc)
c = sqlite3.connect(loc); c.row_factory = sqlite3.Row
miss = [r["event_id"] for r in c.execute(
    "SELECT e.event_id FROM picks p JOIN events e USING(event_id) LEFT JOIN results r USING(event_id) "
    "WHERE e.sport='nba' AND r.event_id IS NULL AND e.commence_utc < ? AND e.commence_utc > ?",
    (N.utc(now - timedelta(hours=3)), N.utc(now - timedelta(days=5))))]
if not miss:
    print(json.dumps({"missing": 0})); sys.exit(0)
req = urllib.request.Request("https://api.prop-line.com/v1/sports/basketball_nba/scores",
                             headers={"X-API-Key": K, "User-Agent": "research-client"})
body = urllib.request.urlopen(req, timeout=30).read()
os.makedirs(a.raw_dir, exist_ok=True)
with gzip.open(os.path.join(a.raw_dir, f"{now:%Y%m%dT%H%M%S}_propline_nba_scores.json.gz"), "wb") as f:
    f.write(body)
ev = {r["event_id"]: r for r in c.execute(f"SELECT * FROM events WHERE event_id IN ({','.join('?'*len(miss))})", miss)}
games = [dict(id=k, date=v["commence_utc"], home_abbr=json.loads(v["context"])["home_abbr"],
              away_abbr=json.loads(v["context"])["away_abbr"]) for k, v in ev.items()]
added = []
for g in json.loads(body):
    if g.get("status") != "final" or g.get("home_score") is None or g.get("away_score") is None:
        continue
    eid = N.match(games, g["home_team"], g["away_team"], g["commence_time"])
    if eid is None or eid in added:
        continue
    hs, as_ = float(g["home_score"]), float(g["away_score"])
    if hs == as_:
        continue
    record_result(c, eid, int(hs > as_), N.L._utc(ev[eid]["commence_utc"]) + nba.NBA_RESULT_DELAY, commit=False)
    c.execute("INSERT OR IGNORE INTO result_details VALUES (?,?,?,?)",
              (eid, hs, as_, json.dumps(dict(home_score=hs, away_score=as_, source="propline scores"))))
    added.append(eid)
c.commit(); c.close()
if added:
    shutil.copy(a.db, a.db + ".bak"); shutil.copy(loc, a.db)
print(json.dumps({"missing": len(miss), "added": len(added), "still_missing": len(miss) - len(added)}))
