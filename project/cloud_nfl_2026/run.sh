#!/bin/bash
# Cloud runner for advisory NFL picks/grading on a COPY of the database (never james's PC files).
# usage: bash run.sh <step> [args]
#   setup                      copy code + db to /home/user/work/se, fetch data (always run first)
#   make DAYS                  picks.py make --days DAYS (logs picks before kickoff) on the copy
#   advisory DAYS [lines.csv]  gated props + leans, logged before kickoff, + grading
#   grade                      refresh results, fill prop results from stats, grade, report
#   save                       copy db back to the shared folder (timestamped backup kept)
#   lines [HOURS]              capture pregame prop + game lines (The Odds API, needs ODDS_API_KEY), stored in engine.db + lines_raw/
#   close                      closing prop lines (Odds API) for games starting in the next 100 min that have logged prop
#                              lines; writes ONLY lines_close.db (never engine.db); keeps a 150-credit reserve
#   recalib                    shadow self-correcting recalibration (recalib.py): refit on graded props/games + win/loss patterns (patterns.py) + why_latest.md; writes ONLY recalib.db
#   clv                        closing-line value report for logged game picks + props -> runs/clv_<UTC>.json/.csv
#   news                       Sleeper injury/depth snapshot (free, changes only) -> news.db; also runs inside close and lines
#   newsreport                 score news signals against logged props -> runs/news_<UTC>.json
#   notes                      score james's pasted reads (notes.db) against lines and results -> runs/notes_<UTC>.json
#   (recalib also runs the new-information shadows: usage.py -> stream nfl_prop_usage, linesshop.py -> nfl_prop_shop)
#   advisory-auto DAYS         capture lines, export the freshest pregame lines, then advisory with them; use this for scheduled runs
set -e
S=/mnt/project-files/cloud_nfl_2026; W=/home/user/work/se
case "$1" in
 setup) mkdir -p /home/user/work; if [ ! -d $W ]; then cp -r /mnt/project-files/sportsengine-v2 $W; rm -f $W/*.bak; fi
        cp $S/engine.db $W/engine.db; cp /mnt/project-files/sportsengine-v2/lines_capture.py /mnt/project-files/sportsengine-v2/clv.py /mnt/project-files/sportsengine-v2/blend_main.py /mnt/project-files/sportsengine-v2/calibration_log.py /mnt/project-files/sportsengine-v2/hardened_cli.py /mnt/project-files/sportsengine-v2/projection_ranges.py /mnt/project-files/sportsengine-v2/usage.py /mnt/project-files/sportsengine-v2/depth.py /mnt/project-files/sportsengine-v2/linesshop.py /mnt/project-files/sportsengine-v2/notes.py $W/; cd $W
        mkdir -p data_cache/nfl_snaps; for y in 2023 2024 2025 2026; do f=data_cache/nfl_snaps/snap_counts_$y.csv; if [ ! -s $f ] || [ $y = 2026 ]; then curl -sfL --retry 3 -o $f.tmp https://github.com/nflverse/nflverse-data/releases/download/snap_counts/snap_counts_$y.csv && mv $f.tmp $f || echo "snap counts $y not refreshed"; fi; done
        python3 ingest_cli.py nfl-stats --years 1999-2026 --refresh >/dev/null 2>&1 || python3 ingest_cli.py nfl-stats --years 1999-2026 >/dev/null
        python3 injury_cli.py collect nfl --db engine.db | tail -1
        python3 picks.py results --refresh --db engine.db | tail -1 ;;
 make) cd $W; python3 picks.py make --db engine.db --days "$2" ;;
 advisory) cd $W; python3 hardened_cli.py advisory --db engine.db --days "$2" ${3:+--lines $3}; d=$(ls -td advisory_out/*/ | head -1); python3 linesshop.py props --db engine.db --hours 72 --csv $d/line_shop.csv > /dev/null || echo "line shop failed; picks unaffected"; cp -r $d $S/runs/; bash "$0" recalib || echo "recalib (shadow) failed; picks unaffected" ;;
 grade) cd $W; python3 hardened_cli.py advisory --db engine.db --days 0 --no-log >/dev/null; python3 hardened_cli.py grade --db engine.db; python3 hardened_cli.py report --db engine.db --include-unverified > $S/runs/report_$(date -u +%Y%m%dT%H%MZ).json; python3 picks.py report --db engine.db; bash "$0" clv; bash "$0" notes || echo "notes report failed"; bash "$0" newsreport || echo "news report failed"; bash "$0" recalib || echo "recalib (shadow) failed; grading unaffected" ;;
 recalib) cd $W; T=$(date -u +%Y%m%dT%H%MZ); L=/home/user/work/recalib_nfl.db; [ -f $S/recalib.db ] && cp $S/recalib.db $L || rm -f $L
        python3 /mnt/project-files/sportsengine-v2/recalib.py run --db engine.db --shadow $L --sport nfl > $S/runs/recalib_$T.json
        python3 /mnt/project-files/sportsengine-v2/patterns.py run --db engine.db --shadow $L --sport nfl > $S/runs/patterns_$T.json || echo "patterns failed"
        python3 /mnt/project-files/sportsengine-v2/patterns.py summary --db engine.db --shadow $L --sport nfl --out $S/why_latest.md > /dev/null || echo "summary failed"
        python3 usage.py shadow --db engine.db --shadow $L > $S/runs/usage_$T.json || echo "usage shadow failed"
        python3 linesshop.py shadow --db engine.db --shadow $L > $S/runs/shop_$T.json || echo "line shop shadow failed"
        [ -f $S/recalib.db ] && cp $S/recalib.db $S/recalib.db.bak; cp $L $S/recalib.db ;;
 news) N=$S/news.db; L=/home/user/work/news.db; if [ -f $N ]; then cp $N $L; else rm -f $L; fi
        python3 /mnt/project-files/sportsengine-v2/news.py snapshot --news $L && { [ -f $N ] && cp $N $N.bak; cp $L $N; } ;;
 newsreport) cd $W; [ -f $S/news.db ] || { echo "no news yet"; exit 0; }; cp $S/news.db /home/user/work/news_ro.db
        python3 /mnt/project-files/sportsengine-v2/news.py report --news /home/user/work/news_ro.db --db engine.db --close-db $S/lines_close.db > $S/runs/news_$(date -u +%Y%m%dT%H%MZ).json ;;
 notes) cd $W; [ -f $S/notes.db ] || { echo "no notes yet"; exit 0; }; cp $S/notes.db /home/user/work/notes_ro.db
        python3 notes.py report --notes /home/user/work/notes_ro.db --db engine.db --close-db $S/lines_close.db > $S/runs/notes_$(date -u +%Y%m%dT%H%MZ).json ;;
 clv) cd $W; cp /mnt/project-files/sportsengine-v2/clv.py .; T=$(date -u +%Y%m%dT%H%MZ); C=$S/lines_close.db; [ -f $C ] && cp $C /home/user/work/lines_close_ro.db || rm -f /home/user/work/lines_close_ro.db
        python3 clv.py report --db engine.db --close-db /home/user/work/lines_close_ro.db --csv $S/runs/clv_$T.csv | tee $S/runs/clv_$T.json ;;
 close) [ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions; Claude close skipped"; exit 0; }
        bash "$0" news || echo "news snapshot failed"
        [ -d $W ] || { mkdir -p /home/user/work; cp -r /mnt/project-files/sportsengine-v2 $W; rm -f $W/*.bak; }
        cp /mnt/project-files/sportsengine-v2/clv.py /mnt/project-files/sportsengine-v2/lines_capture.py $W/
        if [ -z "$ODDS_API_KEY" ]; then echo "close: ODDS_API_KEY not set, nothing captured"; exit 0; fi
        cd $W; cp $S/engine.db /home/user/work/engine_ro.db; C=$S/lines_close.db; L=/home/user/work/lines_close.db
        if [ -f $C ]; then cp $C $L; else rm -f $L; fi
        python3 clv.py close --db /home/user/work/engine_ro.db --close-db $L --minutes "${2:-100}" --raw-dir $S/lines_raw_close
        [ -f $C ] && cp $C $C.bak; cp $L $C; sha256sum $C ;;
 lines) bash "$0" news || echo "news snapshot failed"; cd $W; mkdir -p $S/lines
        if [ -z "$ODDS_API_KEY" ]; then echo "lines: ODDS_API_KEY not set, no lines captured"; exit 0; fi
        python3 lines_capture.py capture --db engine.db --hours "${2:-30}" --raw-dir $S/lines_raw ;;
 advisory-auto) bash "$0" lines 30 || echo "lines capture failed; using lines already stored"
        cd $W; mkdir -p $S/lines; L=$S/lines/lines_$(date -u +%Y%m%dT%H%MZ).csv
        python3 lines_capture.py export --db engine.db --hours 72 --out $L
        if [ $(wc -l < $L) -gt 1 ]; then cp $L $S/lines/latest.csv; bash "$0" advisory "$2" $L; else bash "$0" advisory "$2"; fi ;;
 save) cp $S/engine.db $S/engine.db.bak_$(date -u +%Y%m%dT%H%MZ); cp $W/engine.db $S/engine.db; sha256sum $S/engine.db ;;
esac
