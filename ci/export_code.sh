#!/bin/bash
# Copy the engine's CODE (no data, no keys) from the project folder into this repo's project/ folder.
# usage: bash ci/export_code.sh [/mnt/project-files]
set -e
SRC=${1:-/mnt/project-files}; R=$(cd "$(dirname "$0")/.." && pwd); D=$R/project
rm -rf "$D"; mkdir -p "$D"/{daily_grading,cloud_nfl_2026,cloud_nba_2026,visual,site}
cp -r "$SRC/sportsengine-v2" "$D/sportsengine-v2"
find "$D/sportsengine-v2" \( -name 'engine.db*' -o -name '*.db' -o -name '__pycache__' -o -name 'picks_out' -o -name 'stall_traceback.txt' \) -prune -exec rm -rf {} +
cp "$SRC"/daily_grading/*.py "$SRC"/daily_grading/*.sh "$D/daily_grading/"
cp "$SRC"/cloud_nfl_2026/run.sh "$SRC"/cloud_nfl_2026/sharp_pull.sh "$SRC"/cloud_nfl_2026/research_pick_step.md "$D/cloud_nfl_2026/"
cp "$SRC"/cloud_nba_2026/run_nba.sh "$D/cloud_nba_2026/"
cp "$SRC"/visual/build_picks.py "$SRC"/visual/live.py "$SRC"/visual/live_loop.sh "$SRC"/visual/index.html "$SRC"/visual/README.md "$D/visual/"
cp "$SRC"/site/worker.js "$SRC"/site/espn.js "$SRC"/site/deploy.sh "$SRC"/site/push.sh "$SRC"/site/sync.sh "$SRC"/site/wrangler.toml "$D/site/"
cp -r "$SRC"/site/static "$D/site/"
find "$D" -name '*.bak*' -delete
du -sh "$D"; find "$D" -type f | wc -l
