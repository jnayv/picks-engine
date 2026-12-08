#!/bin/bash
# 10:15 AM ET on NFL game days: log the research pick + runner-up for games not logged yet. Uses the optional news-check
# file handoff/research_override.json (written by the small Claude job) when it is from today; otherwise the rule-based choice.
P=/mnt/project-files; S=$P/cloud_nfl_2026; H=${HANDOFF_DIR:-$(cd "$(dirname "$0")/.." && pwd)/handoff}
RR=$(ls -t $S/runs/research_rank_$(date -u +%Y%m%d)T*.csv 2>/dev/null | head -1)
[ -n "$RR" ] || { echo "no ranked props today (not an NFL game day)"; exit 0; }
mkdir -p /home/user/work/rp; cp $S/notes.db /home/user/work/rp/notes_auto.db; T=$(date -u +%Y%m%dT%H%MZ)
python3 $P/sportsengine-v2/auto_research.py --ranked $RR --notes /home/user/work/rp/notes_auto.db --sharp-db $S/sharp_lines.db \
  --override "$H/research_override.json" > $S/runs/auto_research_$T.json && cat /home/user/work/rp/notes_auto.db > $S/notes.db && cat $S/runs/auto_research_$T.json | head -40
