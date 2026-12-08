#!/bin/bash
# Run engine tasks on the restored state in /mnt/project-files (GitHub Actions). Advisory only: nothing places bets.
# usage: bash ci/tasks.sh <task> [task ...]   tasks: daily nba prelim catchup nba_close sharp nfl_close site research_log
# Every run ends with catchup: grades anything still ungraded and refreshes the website.
set -u
P=/mnt/project-files; export AUTO_RESEARCH=1          # research picks logged by rule (auto_research.py), no Claude
rc=0
# a failed step is retried once after 2 minutes (what the Claude tasks did by hand); GitHub emails you if a run still fails
run() { echo "::group::$*"; "$@"; local r=$?; if [ $r != 0 ]; then echo "retrying in 2 min"; sleep 120; "$@"; r=$?; fi
        echo "::endgroup::"; [ $r = 0 ] || { echo "::error::$* failed twice (exit $r)"; rc=1; }; }
for t in "$@" catchup; do case "$t" in
  daily)     run bash $P/daily_grading/daily_run.sh ;;
  nba)       run bash $P/cloud_nba_2026/run_nba.sh daily ;;
  prelim)    run bash $P/cloud_nba_2026/run_nba.sh prelim ;;
  nba_close) run bash $P/cloud_nba_2026/run_nba.sh close ;;
  sharp)     run bash $P/cloud_nfl_2026/sharp_pull.sh ;;
  nfl_close) run bash $P/cloud_nfl_2026/run.sh close ;;
  site)      run bash $P/daily_grading/refresh_visual.sh ;;
  research_log) run bash "$(dirname "$0")/research_log.sh" ;;
  keys)      bash "$(dirname "$0")/check_keys.sh" ;;
  catchup)   run bash "$(dirname "$0")/catchup.sh" ;;
  *) echo "unknown task $t"; rc=1 ;;
esac; done
exit $rc
