#!/bin/bash
# Rebuild Picks Engine data and sync the private site (see /mnt/project-files/visual/README.md). No artifact publish needed.
# 2026-12-08: once the GitHub Actions scheduler takes over, this marker stops the old Claude-run tasks (never both)
[ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions (.scheduler_github); Claude run skipped"; exit 0; }
python3 /mnt/project-files/visual/build_picks.py || { echo "visual build FAILED; site not synced"; exit 0; }
bash /mnt/project-files/site/sync.sh || echo "site sync FAILED"
