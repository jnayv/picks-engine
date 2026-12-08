# Player props: scope (2026-11-25)

Nothing here is built yet. This is what a props model needs and where to get it.

## 1. Player outcomes: available now, free
nflverse weekly player stats (`stats_player_week_YYYY.csv`, 1999-2026) download fine through
`ingest_cli.py nfl-stats`. Per player per game: passing yards/TDs/INTs/attempts/completions,
rushing yards/carries/TDs, receptions, targets, receiving yards/TDs, target share, air-yards share,
fantasy points, kicking. That covers the common props: passing/rushing/receiving yards, receptions,
attempts, anytime TD. Checked: files load and join to games by `game_id`.

Also useful (nflverse, not yet checked here): snap counts, depth charts, injury reports,
play-by-play. Usage share (snaps, routes, targets) predicts props better than past yards alone.

## 2. Historical prop lines: the missing piece, paid
Without past lines there is no way to measure an edge, only accuracy. Options found:

| Source | Props history | Cost | Notes |
|---|---|---|---|
| The Odds API | Player props from 2023-05-03, 5-minute snapshots | Paid plans only; 10 credits per region per market per event | Covers ~3 NFL seasons (2023-2025 plus 2026). Prices not on the page I read. |
| SportsDataIO | "Props and futures from 2020"; NFL props not named explicitly | Contact sales | Ask whether NFL player props are included before paying. |
| Collect forward | From today | Free tier of an odds API, or manual | Slow: one season gives ~4,000-8,000 prop lines per market type. |

GUESS: 2-3 seasons of lines for one market (e.g. receiving yards) is enough to tell a real edge from
noise at roughly a 2-3% ROI level; less than that cannot.

## 3. Proposed first version
1. Store prop lines append-only like `market_odds` (player, market, line, over/under prices, observed time).
2. Model one market first: receiving yards (most lines, most variance in usage). Predict a
   distribution (not a point) from target share, team pass volume, opponent pass defence, QB value
   (already built in nfl_model.py), game total and spread.
3. Evaluate exactly like sides: walk-forward, tune on early seasons, test once; compare the
   over probability to the de-vigged closing over/under; paper ROI with confidence intervals.

## Decision needed from james
Whether to pay for historical prop lines (The Odds API is the cheapest known route), or start
collecting lines going forward for free and accept a long wait before any edge can be measured.
