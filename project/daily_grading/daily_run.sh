#!/bin/bash
# Daily cloud run (~11 AM ET, after the NBA thread's 10:37 AM ET run). ADVISORY ONLY, never places bets.
#  1. NFL: setup, grade everything with results, and on an NFL game day (kickoff in the next 30 h)
#     log game picks + props before kickoff (make 1, advisory-auto 1: one line capture per game day,
#     lines_capture keeps its own credit reserve; the paid calls are skipped when no game is in the window). Save.
#  2. daily_grade.py: every newly graded pick (NBA games from the NBA thread's DB, NFL games + props), pending
#     games, season records -> reports/grade_<UTC>.md/.csv
#  3. Status lines: latest CLV, shadow recalibration and win/loss pattern files for both sports.
# NBA picks/closing lines are NOT run here (the NBA thread's scheduled tasks own them).
# 2026-12-08: once the GitHub Actions scheduler takes over, this marker stops the old Claude-run tasks (never both)
[ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions (.scheduler_github); Claude run skipped"; exit 0; }
S=/mnt/project-files/cloud_nfl_2026; D=/mnt/project-files/daily_grading; W=/home/user/work/se
OK=0; echo "== NFL setup + grade"; if bash $S/run.sh setup && bash $S/run.sh grade > $D/last_nfl_grade.log 2>&1; then OK=1; else echo "NFL setup/grade FAILED (see last_nfl_grade.log); NFL DB not saved"; fi
GD=$(python3 -c "
import sqlite3,datetime as t
n=t.datetime.now(t.timezone.utc); f=lambda x:x.strftime('%Y-%m-%dT%H:%M:%S+00:00')
c=sqlite3.connect('$W/engine.db')
print(c.execute(\"select count(*) from events where sport='nfl' and commence_utc>? and commence_utc<=? and event_id not in (select event_id from results)\",(f(n),f(n+t.timedelta(hours=24)))).fetchone()[0])" 2>/dev/null || echo 0)
echo "== NFL games kicking off in next 24h: $GD"
if [ $OK = 1 ] && [ "${GD:-0}" -gt 0 ]; then
  bash $S/run.sh make 1 > $D/last_nfl_picks.log 2>&1 || echo "NFL make FAILED"
  bash $S/run.sh advisory-auto 1 >> $D/last_nfl_picks.log 2>&1 || echo "NFL advisory FAILED"
  echo "NFL picks log: $D/last_nfl_picks.log"
  # research prop ranker (0 credits; see cloud_nfl_2026/research_pick_step.md). The session then reviews news and logs picks.
  T=$(date -u +%Y%m%dT%H%MZ); mkdir -p /home/user/work/rp; cp $S/news.db /home/user/work/rp/news_ro.db 2>/dev/null
  if [ -n "${SKIP_RESEARCH:-}" ]; then echo "research ranker skipped (needs Claude's news review)"
  elif python3 /mnt/project-files/sportsengine-v2/research_pick.py run --db $W/engine.db --lines $S/lines/latest.csv --stats-dir /home/user/work/rp/stats \
       --news /home/user/work/rp/news_ro.db --hours 24 --out $S/runs/research_rank_$T.csv > $S/runs/research_rank_$T.json 2>> $D/last_nfl_picks.log; then
    echo "RESEARCH RANK: $S/runs/research_rank_$T.csv (review news for top ~6 per game, then log pick + runner-up per research_pick_step.md)"
  else echo "research ranker FAILED; picks unaffected"; fi
  # PropLine sharp (Pinnacle) lines vs DFS apps: free, 0 Odds API credits; needs PROPLINE_API_KEY (prints "not set" otherwise)
  SL=/home/user/work/sharp_lines.db; if [ -f $S/sharp_lines.db ]; then cp $S/sharp_lines.db $SL; else rm -f $SL; fi
  if python3 /mnt/project-files/sportsengine-v2/propline.py capture --db $SL --raw-dir $S/lines_raw_propline --hours 24 >> $D/last_nfl_picks.log 2>&1; then
    [ -f $SL ] && cp $SL $S/sharp_lines.db
    python3 /mnt/project-files/sportsengine-v2/propline.py compare --db $SL --hours 24 --out $S/runs/sharp_compare_$T.csv > $S/runs/sharp_compare_$T.json 2>> $D/last_nfl_picks.log \
      && echo "SHARP COMPARE: $S/runs/sharp_compare_$T.csv" || echo "sharp compare FAILED or no data; picks unaffected"
    # james 2026-12-03: an UNDER lean stands only if Pinnacle's no-vig price also favours the under (sharp_check.py)
    AD=$(ls -td $S/runs/20*_*/ 2>/dev/null | head -1); if [ -n "$AD" ] && [ -f $AD/props_gated.csv ]; then
      python3 /mnt/project-files/sportsengine-v2/sharp_check.py annotate --sharp-db $SL --in $AD/props_gated.csv --out $AD/props_checked.csv --recalib-dir $S/runs --news $S/news.db \
        && echo "UNDER CHECK: $AD/props_checked.csv (use final_lean)" || echo "under check FAILED"; fi
  else echo "PropLine capture FAILED; picks unaffected"; fi
  # 2026-12-08 (james: no reliance on Claude): AUTO_RESEARCH=1 logs the research pick + runner-up per game by rule
  # (auto_research.py: ranker minus CAUTION rows, sharp-agrees rule for unders, 2-team rule), instead of a Claude news review.
  RR=$(ls -t $S/runs/research_rank_$T.csv 2>/dev/null | head -1)
  if [ -n "${AUTO_RESEARCH:-}" ] && [ -n "$RR" ]; then
    mkdir -p /home/user/work/rp; cp $S/notes.db /home/user/work/rp/notes_auto.db
    # games kicking off within 4 h are logged now; the rest at 10:15 AM ET (research_log), after the optional news check
    if python3 /mnt/project-files/sportsengine-v2/auto_research.py --ranked $RR --notes /home/user/work/rp/notes_auto.db --sharp-db $S/sharp_lines.db \
         --within-hours 4 --candidates-out $S/runs/research_candidates_latest.json > $S/runs/auto_research_$T.json; then
      cat /home/user/work/rp/notes_auto.db > $S/notes.db; echo "AUTO RESEARCH PICKS: $S/runs/auto_research_$T.json"
    else echo "auto research picks FAILED; nothing logged"; fi
  fi
fi
[ $OK = 1 ] && { python3 $D/fill_note_results.py --db $W/engine.db && bash $S/run.sh notes > /dev/null || echo "note results fill FAILED"; }
[ $OK = 1 ] && bash $S/run.sh save
echo "== NBA results backfill (free PropLine scores)"; python3 /mnt/project-files/daily_grading/nba_free_scores.py || echo "NBA free scores FAILED"
echo "== grading summary"; python3 -I $D/daily_grade.py
echo "== sharp vs DFS grading (test S2, research only)"; if [ -f $S/sharp_lines.db ]; then cp $S/sharp_lines.db /home/user/work/sharp_ro.db
  T2=$(date -u +%Y%m%dT%H%MZ); python3 /mnt/project-files/sportsengine-v2/sharp_grade.py run --sharp-db /home/user/work/sharp_ro.db --stats-dir $W/data_cache/nfl_stats \
    --out-csv $S/runs/sharp_grade_$T2.csv | tee $S/runs/sharp_grade_$T2.json || echo "sharp grading failed; nothing else affected"
  cp $S/news.db /home/user/work/news_sp.db 2>/dev/null; echo "== test A: sharp price + our signals (research only)"
  python3 /mnt/project-files/sportsengine-v2/sharp_plus.py run --sharp-db /home/user/work/sharp_ro.db --db $W/engine.db --news /home/user/work/news_sp.db \
    --stats-dir $W/data_cache/nfl_stats --out-csv $S/runs/sharp_plus_$T2.csv | tee $S/runs/sharp_plus_$T2.json || echo "test A failed; nothing else affected"; fi
echo "== status files"
for f in $(ls -t $S/runs/clv_*.json 2>/dev/null | head -1) $(ls -t /mnt/project-files/cloud_nba_2026/runs/clv_*.json | head -1) \
         $(ls -t $S/runs/recalib_*.json | head -1) $(ls -t /mnt/project-files/cloud_nba_2026/runs/recalib_*.json | head -1); do echo "--- $f"; cat $f; echo; done
echo "--- NFL patterns: $S/why_latest.md ; NBA patterns: /mnt/project-files/cloud_nba_2026/why_latest.md"
echo "--- latest NFL advisory: $(ls -td $S/runs/20*/ | head -1)"
