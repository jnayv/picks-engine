#!/bin/bash
# Pre-kickoff PropLine pull (free; 0 Odds API credits). Captures sharp + DFS prop lines for NFL games starting within
# the next 2 h into sharp_lines.db (append-only; copied local, written, copied back with a .bak). Approved by james
# 2026-12-03 (gap 1 timing). Graded by sportsengine-v2/sharp_grade.py in daily_grading/daily_run.sh. Never bets.
# 2026-12-08: once the GitHub Actions scheduler takes over, this marker stops the old Claude-run tasks (never both)
[ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions (.scheduler_github); Claude run skipped"; exit 0; }
S=/mnt/project-files/cloud_nfl_2026; SL=/tmp/sharp_lines_pull.db; T=$(date -u +%Y%m%dT%H%MZ)
[ -n "$PROPLINE_API_KEY" ] || { echo "PROPLINE_API_KEY not set"; exit 0; }
if [ -f $S/sharp_lines.db ]; then cp $S/sharp_lines.db $SL; else rm -f $SL; fi
OUT=$(python3 /mnt/project-files/sportsengine-v2/propline.py capture --db $SL --raw-dir $S/lines_raw_propline --hours 2) || { echo "capture failed: $OUT"; exit 1; }
echo "$OUT"
if echo "$OUT" | grep -q '"captured": 0'; then echo "no games in window; DB unchanged"; exit 0; fi
[ -f $S/sharp_lines.db ] && cp $S/sharp_lines.db $S/sharp_lines.db.bak; cp $SL $S/sharp_lines.db
python3 /mnt/project-files/sportsengine-v2/propline.py compare --db $SL --hours 2 --out $S/runs/sharp_compare_$T.csv > $S/runs/sharp_compare_$T.json && echo "compare: $S/runs/sharp_compare_$T.csv"
# james 2026-12-03: refresh the under check on the latest advisory sheet with these fresher prices
AD=$(ls -td $S/runs/20*_*/ 2>/dev/null | head -1); if [ -n "$AD" ] && [ -f $AD/props_gated.csv ]; then
  python3 /mnt/project-files/sportsengine-v2/sharp_check.py annotate --sharp-db $SL --in $AD/props_gated.csv --out $AD/props_checked.csv --recalib-dir $S/runs --news $S/news.db && echo "under check: $AD/props_checked.csv"; fi
