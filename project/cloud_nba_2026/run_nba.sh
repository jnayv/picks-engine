#!/bin/bash
# Cloud runner for advisory NBA game picks (free Odds API plan). Own DB copy: never touches cloud_nfl_2026/engine.db.
# usage: bash run_nba.sh prelim     (morning: model-only preliminary picks, not logged, 0 credits)
#        bash run_nba.sh daily      (run at ~13:17 and ~22:37 UTC; picks the window by the hour)
#        bash run_nba.sh close      (run at ~23:47 UTC: closing moneyline snapshot for logged picks tipping in 150 min; same NFL-first reserve)
#        bash run_nba.sh report
# N2 (2026-12-03, james approved): daily also logs the availability shadow (nba_avail.py -> avail.db, runs/avail_<UTC>.json); never changes picks.
# daily: refresh NBA schedule/results (free), grade, log picks for games tipping in the window with one
#        1-credit moneyline snapshot from NBA's own budget (2 credits/day, 60/cycle), beyond that only from NFL surplus; never under 150. Save the DB.
# 2026-12-08: once the GitHub Actions scheduler takes over, this marker stops the old Claude-run tasks (never both)
[ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions (.scheduler_github); Claude run skipped"; exit 0; }
set -e
S=/mnt/project-files/cloud_nba_2026; W=/home/user/work/nba_run; T=$(date -u +%Y%m%dT%H%MZ)
setup() { rm -rf $W; mkdir -p $W; cp /mnt/project-files/sportsengine-v2/*.py /mnt/project-files/sportsengine-v2/*.json $W/ 2>/dev/null || true
          cp -r /mnt/project-files/sportsengine-v2/params $W/ 2>/dev/null || true; cp $S/engine.db $W/engine.db; cd $W
          python3 nba.py import --db engine.db --years 2027-2027 --refresh | tail -1; }
recalib() { L=/home/user/work/recalib_nba.db; [ -f $S/recalib.db ] && cp $S/recalib.db $L || rm -f $L
          python3 /mnt/project-files/sportsengine-v2/recalib.py run --db $W/engine.db --shadow $L --sport nba > $S/runs/recalib_$T.json
          python3 /mnt/project-files/sportsengine-v2/patterns.py run --db $W/engine.db --shadow $L --sport nba > $S/runs/patterns_$T.json || echo "patterns failed"
          python3 /mnt/project-files/sportsengine-v2/patterns.py summary --db $W/engine.db --shadow $L --sport nba --out $S/why_latest.md > /dev/null || echo "summary failed"
          [ -f $S/recalib.db ] && cp $S/recalib.db $S/recalib.db.bak; cp $L $S/recalib.db; }
avail() { B=/home/user/work/nba_box; mkdir -p $B; Y=$(date -u +%Y); M=$(date -u +%m); [ "$M" -ge 8 ] && Y=$((Y+1))
          for y in $((Y-1)) $Y; do f=$B/player_box_$y.csv; if [ ! -s $f ] || [ $y = $Y ]; then curl -sfL --retry 3 -o $f.tmp https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_nba_player_boxscores/player_box_$y.csv && mv $f.tmp $f || echo "box $y not refreshed"; fi; done
          A=/home/user/work/avail.db; [ -f $S/avail.db ] && cp $S/avail.db $A || rm -f $A
          python3 /mnt/project-files/sportsengine-v2/nba_avail.py shadow --db $W/engine.db --avail $A --box-dir $B > $S/runs/avail_$T.json
          python3 /mnt/project-files/sportsengine-v2/nba_avail.py report --db $W/engine.db --avail $A >> $S/runs/avail_$T.json
          [ -f $S/avail.db ] && cp $S/avail.db $S/avail.db.bak; cp $A $S/avail.db; }
save() { cp $S/engine.db $S/engine.db.bak; cp $W/engine.db $S/engine.db; sha256sum $S/engine.db; }
case "$1" in
 daily) setup; H=$(date -u +%H); if [ "$H" -lt 20 ]; then HRS=9.5; else HRS=14; fi
        python3 /mnt/project-files/daily_grading/nba_free_scores.py --db engine.db --raw-dir $S/lines_raw_nba 2>&1 | tail -1 || true   # free PropLine scores first
        python3 nba_daily.py scores --db engine.db --raw-dir $S/lines_raw_nba || true   # paid backup only if free results are >30h stale
        python3 nba_daily.py report --db engine.db > $S/runs/report_$T.json
        python3 nba_daily.py clv --db engine.db --csv $S/runs/clv_$T.csv > $S/runs/clv_$T.json
        python3 nba_daily.py run --db engine.db --hours $HRS --raw-dir $S/lines_raw_nba --csv $S/picks/picks_$T.csv
        save; recalib || echo "recalib (shadow) failed; picks unaffected"; avail || echo "availability shadow (N2) failed; picks unaffected"
        { python3 /mnt/project-files/visual/build_picks.py >/dev/null && bash /mnt/project-files/site/sync.sh >/dev/null; } 2>/dev/null || echo "visual refresh skipped" ;;
 prelim) setup; D=$(TZ=America/New_York date +%Y-%m-%d)   # model-only preview, 0 credits, NOT logged; final picks log at 22:37 UTC
        python3 nba_daily.py run --db engine.db --hours 18 --dry-run --no-odds --csv $S/picks/prelim_$D.csv > /dev/null && cp $S/picks/prelim_$D.csv $S/picks/prelim_latest.csv && echo "prelim -> picks/prelim_$D.csv"
        { python3 /mnt/project-files/visual/build_picks.py >/dev/null && bash /mnt/project-files/site/sync.sh >/dev/null; } 2>/dev/null || true ;;
 close) setup; python3 nba_daily.py close --db engine.db --minutes 150 --raw-dir $S/lines_raw_nba; save ;;
 report) setup; python3 nba_daily.py report --db engine.db ;;
esac
