#!/bin/bash
# Share a few small files with the optional Claude check-ins, by committing them to handoff/ in this repo:
#   research_candidates.json  today's rule-passing research props per game (the news check reads this)
#   status.md                 latest grading report, running tests, win/loss patterns (the weekly review reads this)
P=/mnt/project-files; R=$(cd "$(dirname "$0")/.." && pwd); H=$R/handoff; mkdir -p $H
[ -f $P/cloud_nfl_2026/runs/research_candidates_latest.json ] && cp $P/cloud_nfl_2026/runs/research_candidates_latest.json $H/research_candidates.json
{ echo "# Engine status (written by GitHub Actions)"; echo
  f=$(ls -t $P/daily_grading/reports/grade_*.md 2>/dev/null | head -1); [ -n "$f" ] && sed 's/^# /## /' "$f"
  echo; echo "## Running tests and CLV"; python3 -c "
import json;d=json.load(open('$P/visual/picks.json')).get('report',{})
print('\n'.join('- '+t for t in d.get('tests',[])))" 2>/dev/null
  f=$(ls -t $P/cloud_nfl_2026/runs/sharp_plus_*.json 2>/dev/null | head -1); [ -n "$f" ] && python3 -c "
import json;d=json.load(open('$f'))
print('- Sharp + our signals (A): %s graded legs, %s graded with fitted weights (decision at 300); latest weights %s' % (d.get('graded'), d.get('graded_with_weights'), list(d.get('weights_by_week',{}).items())[-1:]))" 2>/dev/null
  for s in nfl nba; do echo; echo "## ${s^^} win/loss patterns"; sed 's/^# /### /' $P/cloud_${s}_2026/why_latest.md 2>/dev/null | head -60; done
  echo; python3 $R/ci/shadow_unders.py $P/cloud_nfl_2026 2>/dev/null
  echo; python3 $R/ci/sharp_plus_forward.py $P/cloud_nfl_2026 2>/dev/null
  echo; echo "## Shadow recalibration"; for s in nfl nba; do f=$(ls -t $P/cloud_${s}_2026/runs/recalib_*.json 2>/dev/null | head -1); [ -n "$f" ] && python3 -c "
import json;d=json.load(open('$f'));print('- $s:', json.dumps(d.get('report',d))[:600])"; done
} > $H/status.md
cd $R; git config user.name "engine-bot"; git config user.email "engine-bot@users.noreply.github.com"
git add handoff; if git diff --cached --quiet; then echo "handoff unchanged"; exit 0; fi
git commit -qm "handoff: status + research candidates" && { git pull -q --rebase && git push -q && echo "handoff pushed"; } || echo "handoff push failed (next run retries)"
