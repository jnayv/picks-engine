# Research prop pick step (every NFL game day, cloud, RESEARCH ONLY)

Run right after the game-day line capture (`bash run.sh advisory-auto ...` writes `lines/latest.csv`). Uses free nflverse
data and the lines already captured, so it costs **0 Odds API credits**. Never places bets.

## 1. Rank props from data
```
S=/mnt/project-files/cloud_nfl_2026; T=$(date -u +%Y%m%dT%H%MZ); mkdir -p /home/user/work/rp
cp $S/news.db /home/user/work/rp/news_ro.db 2>/dev/null
python3 /mnt/project-files/sportsengine-v2/research_pick.py run --db /home/user/work/se/engine.db --lines $S/lines/latest.csv \
  --stats-dir /home/user/work/rp/stats --news /home/user/work/rp/news_ro.db --hours 30 \
  --out $S/runs/research_rank_$T.csv > $S/runs/research_rank_$T.json
```
v2 (2026-12-03): validated factors only (recent-form baseline + opponent defense vs position + teammates Out/Doubtful),
scored separately at PrizePicks and Underdog lines, with breakeven flags (flex 54.2%, 2-pick power 57.7%). Returning
players and their teammates are flagged CAUTION and kept out of auto picks. p_side has NOT beaten real DFS lines yet
(2026: 204/419) -- treat it as a model lean, not a hit probability. See experiments/ranker_factors/results.md.

## 2. Review with current news (the session does this; the script cannot)
For each game kicking off in the next 30 h, take the top ~6 ranked props and web search current injury/return/role news
(starters returning, limited workloads, OL injuries, weather, RB committee changes). Drop any prop the news undercuts
(e.g. a starter with a limited snap plan, a back losing work to a hot backup). Pick ONE best prop + ONE runner-up per game.

## 2b. UNDERS PAUSED (james chose "Stop all under leans", 2026-12-08)
Do NOT log or post any under pick or runner-up. Take the best OVER instead (or no pick for that game). Unders went
11-24 even with Pinnacle agreeing in week 13. The old sharp check below stays for reference until unders are restored.

### (paused) Sharp check on UNDER picks (2026-12-03 23:51Z)
An under pick or runner-up stands only if the sharp price also favors the under. Run AFTER the PropLine capture:
```
python3 -c "import sqlite3,sys; sys.path.insert(0,'/mnt/project-files/sportsengine-v2'); import sharp_check as s; \
c=sqlite3.connect('file:/mnt/project-files/cloud_nfl_2026/sharp_lines.db?mode=ro',uri=True); \
print(s.sharp_p_over(c,'<game_id>','<player>','<stat>',<line>))"
```
Pinnacle no-vig (fallback FD/DK/MGM median) P(over) >= 0.50, or no sharp price -> drop the under and take the next prop.
Overs are unchanged. Reason: model unders went 37-61 vs real lines in 2026.

## 2c. Two-team rule (james, 2026-12-04 03:22Z; PrizePicks/Underdog venue rule)
Every PrizePicks/Underdog slip needs players from at least 2 different teams. The pick and runner-up for a game must be
from DIFFERENT teams (so they can be played together): if the best two are teammates, keep the better one and take the
best qualifying prop from the opponent as runner-up. Any suggested combo of legs (research picks or Pinnacle-flagged
props, across games) must span >= 2 teams; never present a same-team-only slip.

## 3. Log for grading (notes.db, append-only)
```
cp $S/notes.db /home/user/work/rp/notes.db
python3 /mnt/project-files/sportsengine-v2/notes.py add --notes /home/user/work/rp/notes.db --sport nfl --source research_pick \
  --game <game_id> --team <TEAM> --player "<name>" --stat <stat> --lean over|under --text "Research pick #1 (research only): ... key numbers ..."
cat /home/user/work/rp/notes.db > $S/notes.db   # write back in place
```
`run.sh grade` already runs `notes` -> `runs/notes_<UTC>.json` (lean vs line at log time, result, closing-line move).
Log only BEFORE kickoff. Line at log time must already be in engine.db (captured by the lines step).

## 4. Post
In the daily post: per game, pick + runner-up in plain English with the key numbers and an honest confidence
(hand-built reads have no track record yet; model props trail the market).

First live use: 2026-12-03 KC@LA (notes 1-2: Emmett Johnson U21.5 rush, Mahomes U245.5 pass), done by hand.
