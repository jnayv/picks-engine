#!/bin/bash
# Grade every logged pick that is still ungraded (cheap check first), then rebuild picks.json and push it to the site.
# NFL: runs setup + grade + save only when a logged NFL pick/prop kicked off 10+ h ago and has no result.
# NBA: free PropLine scores (0 Odds API credits) for picks that tipped 3+ h ago without a result.
P=/mnt/project-files; S=$P/cloud_nfl_2026
NEED=$(python3 - <<'PY'
import json, sqlite3, datetime as dt
try: ties = set(json.load(open("/mnt/project-files/visual/ties.json")))   # NFL ties never get a winner: don't re-grade them every run
except Exception: ties = set()
t = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
c = sqlite3.connect("file:/mnt/project-files/cloud_nfl_2026/engine.db?mode=ro", uri=True)
g = sum(r[0].split(":", 1)[1] not in ties for r in c.execute("SELECT e.event_id FROM picks p JOIN events e USING(event_id) LEFT JOIN results r USING(event_id) WHERE e.sport='nfl' AND r.event_id IS NULL AND e.commence_utc<?", (t,)))
pr = c.execute("SELECT count(*) FROM prop_forecasts f JOIN events e USING(event_id) LEFT JOIN prop_results x USING(event_id,player,stat) WHERE f.sport='nfl' AND f.line IS NOT NULL AND x.event_id IS NULL AND e.commence_utc<?", (t,)).fetchone()[0]
print(g + pr)
PY
)
echo "ungraded NFL picks/props past kickoff+10h: ${NEED:-?}"
if [ "${NEED:-0}" != 0 ] && [ -z "${CATCHUP_NO_NFL:-}" ]; then
  W=/home/user/work/se; rm -rf $W
  if bash $S/run.sh setup >/dev/null && python3 $P/daily_grading/fill_note_results.py --db $W/engine.db && bash $S/run.sh grade > $P/daily_grading/last_nfl_grade.log 2>&1; then
    bash $S/run.sh save >/dev/null && echo "NFL graded and saved"
  else echo "NFL catch-up grade FAILED (DB not saved)"; fi
fi
python3 $P/daily_grading/nba_free_scores.py || echo "NBA free scores failed"
python3 -I $P/daily_grading/daily_grade.py | sed -n '1,60p'
bash $P/daily_grading/refresh_visual.sh
