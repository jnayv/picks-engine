# Picks engine scheduler (GitHub Actions, $0)

Runs the NFL + NBA picks engine and keeps the private Picks Engine website up to date without Claude.
Advisory only: nothing here places a bet or touches a betting account.

## What runs when (US Eastern standard time; GitHub may start a run 5-15 min late)
| Time (ET) | Task | What it does |
|---|---|---|
| 7:04 AM daily | `daily` | Grades everything, logs NFL game picks + props on game days (one Odds API line capture), PropLine sharp lines + under check, shadow reports |
| 8:37 AM daily | `nba prelim` | NBA results, grades, morning preliminary picks (0 credits) |
| 8:52 AM daily | `catchup` | Late NBA results (free PropLine scores) |
| 5:37 PM daily | `nba` | Final NBA picks (1 credit, NBA budget 2/day, 60/month) |
| 6:47 PM daily | `nba_close` | NBA closing moneylines |
| Fri-Sun 11:40 AM, 2:40, 6:40 PM; Mon/Thu 6:40 PM | `sharp` | Free PropLine pre-kickoff pulls |
| Fri-Sun 12:25 + 12:45 PM, 3:25 + 3:45 PM | `nfl_close` | Closing prop lines for 1 PM and 4 PM kickoffs (second run is a free retry) |
| Thu/Fri/Sat/Sun/Mon 7:30 + 7:50 PM | `nfl_close` | Closing prop lines for night games |

Every run ends with `catchup`: it grades any logged pick that is still ungraded (all of them, not just yesterday's),
rebuilds picks.json and pushes it to the website. Research picks are skipped (they need Claude's news review).
Live scores and live prop stats come from ESPN's free API inside the website itself, so no run is needed for them.

Credit rules are enforced in code, unchanged: NFL keeps a 150-credit floor; NBA spends at most 2 credits/day and 60/month.
All jobs share one lock (`concurrency: engine-state`), so two runs never touch the data at once.
After the clocks change on March 14, 2027 every time above runs one hour later in ET.

## Website design changes
Any change to `project/visual/index.html` or `project/site/` that lands on `main` publishes itself within a couple of minutes
(`.github/workflows/publish-site.yml`). It only replaces the page; picks, scores and saved data are never touched by it.
Team logos and the font are separate files in `project/site/static/` so the page opens fast. Browsers keep them for 30 days,
so give a changed logo or font a new file name. The page draws only the tab that is open (see `PAINT` in `index.html`).

## Where things live
- `project/` the engine code (copy of the Claude project's code). `ci/` the scheduler scripts.
- Data (databases, logs, picks feed): assets of the release named `state` (restored at the start of each run,
  saved at the end). A dated backup is kept in the `backups` release for the last 7 days. Don't delete these releases.
- Keys: repository secrets `ODDS_API_KEY`, `PROPLINE_API_KEY`, `CLOUDFLARE_API_TOKEN`. Never in files.

## Switches
- The file `ci/ENGINE_ON` turns the schedule on. Delete it (on github.com: open the file, trash icon, commit) to pause everything.
- Actions tab -> engine -> Run workflow runs any task by hand (e.g. `daily`, or `catchup`).

## Cost
Private repo on GitHub Free: 2,000 Actions minutes/month included; this uses roughly 500-600. Release storage is free.
Cloudflare Workers free plan. Odds API free plan. PropLine free tier. ESPN public scoreboard.
