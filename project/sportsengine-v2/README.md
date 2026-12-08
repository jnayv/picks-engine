# Sports prediction research platform (paper predictions only)

No sportsbook connection, no wagering, no deposits. Python standard library only.

## Status (2026-11-25)
- Real data is loaded in `engine.db`: NFL games, results and closing lines 1999-2026 (nflverse), NBA
  schedules and results 2003-2026 (sportsdataverse), NFL injury reports 2009-2026 and NBA box scores
  2016-2026. Tennis is NOT loaded (the Sackmann files are gone; see RESULTS.md).
- Measured results are in RESULTS.md. The NFL v2 and NBA v1 models beat their Elo baselines but do
  not beat the closing market. None of the injury candidates has improved on the control models.
  Their historical NFL results use inferred report times, so they are sensitivity checks only.
- The test suite has 258 tests. Run it in one process with `python3 tests/run_all.py`. Four of them
  (real-data control verification) need the frozen data pack and skip without it. See
  docs/WINDOWS_RUNBOOK.md, section 2.
- NBA injury snapshots: none collected yet. Collection runs only once the Task Scheduler tasks are
  installed on your PC (docs/WINDOWS_RUNBOOK.md, section 3). Until then the NBA candidate reports
  "no report" for every team.

## Update 2026-11-25: real NFL data, model v2, closing-line fix
- Real NFL data loaded and backtested. **Results: RESULTS.md.** Short version: new model v2 beats the
  original Elo credibly (passes the gates) but does **not** beat NFL closing lines; no measured edge.
- `nfl_model.py`: model v2 (margin rating, team EPA, starting-QB value, rest; walk-forward logistic).
- `edge_report.py`: v2 vs Elo vs closing market, market+model blend test, paper ROI vs closing prices.
- `tune_nfl.py`: hyperparameter search on development seasons only.
- Closing-line fix: odds are now stored as append-only timestamped snapshots (`market_odds`);
  evaluation uses only a snapshot observed at/after kickoff. `ctx.mkt_home_p` may be an early line
  and is no longer read by evaluation. `ingest_cli.py nfl --observed` records when a file was downloaded.
- Scores, starting QBs, rest days are stored per result in `result_details`.
- `ingest_cli.py nfl-stats` downloads nflverse weekly player stats (needed by v2 and for props).
- Player props: PROPS_PLAN.md. Tennis: Sackmann files are 404 at their GitHub URLs (see RESULTS.md).
- Tests at that point: 48. Current count: see Status above.

## Making picks and learning from results (picks.py)
    python3 ingest_cli.py nfl-stats --out-dir data_cache/nfl_stats    # once (about 200 MB)
    python3 picks.py bankroll --set 1000                              # optional; otherwise stakes are % of bankroll
    python3 picks.py make --refresh --days 7                          # this week's picks, ranked, logged permanently
    python3 picks.py results --refresh                                # after games: pull scores + closing lines
    python3 picks.py results --file my_results.csv                    # ...or type them yourself
    python3 picks.py report                                           # record, P&L, closing line value, live gate
    python3 picks.py update [--retune]                                # what the new results changed
    python3 staking.py engine.db data_cache/nfl_stats                 # staking backtest 2014-2026
Each run relearns ratings and weights from every result entered. `feedback.py` studies graded picks
and only trusts a pattern with >= 150 picks that beats chance; trusted patterns nudge the ranking.
Stakes: quarter Kelly, max 2% per bet, max 10% per week, only when the market-blended probability
shows >= 2% expected value. Picks are immutable once logged (you can't quietly edit a losing pick).
See RESULTS.md for what the staking backtest and pattern study found.

## NBA (nba.py) and player props (props.py), added 2026-11-25
    python3 nba.py import                       # ESPN schedules/results 2003-now (sportsdataverse); --refresh for new results
    python3 nba.py eval                         # backtest: tuned 2006-2015, tested 2016-2026
    python3 nba.py picks --days 1               # tonight's picks, logged in the picks table
    python3 props.py games 2026_12_KC_BUF --games-csv data_cache/raw.githubusercontent.com_nflverse_nfldata_master_data_games.csv
    python3 props.py backtest --seasons 2025-2025
NBA data has no betting lines, so NBA picks can't be compared with the market or staked yet.
Prop projections have not been tested against prop lines (none loaded); see PROPS_PLAN.md.

## Injury research (stages 1-11 of the v3 design), added 2026-11-25
Experimental and opt-in. The control models (NFL v2, NBA v1) and every default command are unchanged;
a golden test (`tests/test_control_unchanged.py`) checks file hashes, function hashes, saved
predictions and byte-identical CLI output.

    python3 injury_cli.py collect nba --db engine.db --slot 5pm   # ESPN injury JSON snapshot (Windows: windows/install_nba_collection.ps1)
    python3 injury_cli.py coverage nba --db engine.db             # ok / unchanged / partial / failed / missed slots, stale lists
    python3 injury_cli.py collect nfl --db engine.db              # nflverse weekly injury report (prospective)
    python3 injury_cli.py eligibility nfl --db engine.db          # which games have usable injury information
    python3 picks.py make --with-injury-candidate                 # control picks as usual, PLUS the candidate under its own model id
    python3 nba.py picks --with-injury-candidate
    python3 injury_eval.py nfl-history --db engine.db             # game-outcome evaluation (strict / inferred labels)
    python3 prop_eval.py nfl-history --db engine.db               # player-forecast evaluation (separate pipeline)

Rules the code enforces: historical injury rows use their source publication time; snapshot rows use the
retrieval time and only for predictions after it; a missing report means "injuries unknown" (no
adjustment, flagged), never "no injuries"; a missed collection is reported as missed, never as an
unchanged snapshot. Inferred-time and oracle results are labelled and can never call a promotion gate.
New modules: injury_store, injury_ingest, injury_cli, player_value, injury_features, injury_candidates,
injury_eval, prop_eval, injury_live. legacy_injury.py holds the retired NBA injury code (deprecated).
Still no dependencies beyond the standard library.

## Quick start (clean install)
    python3 --version                                   # 3.9+; on Windows/slim containers: pip install tzdata
    python3 tests/run_all.py                            # whole suite, one process (258 tests, about 160 s)
    python3 ingest_cli.py nfl --db engine.db            # downloads nflverse games.csv into data_cache/
    python3 ingest_cli.py tennis --db engine.db --tour atp --years 2000-2025 --noncommercial
    python3 ingest_cli.py coverage --db engine.db       # what is actually loaded
    python3 backtest.py engine.db nfl 2015 --out nfl_report.json
    python3 backtest.py engine.db tennis 2015 --out tennis_report.json
Offline alternative: download the files yourself and use `--from-file games.csv` (NFL) or
`--from-dir DIR` containing `atp_matches_YYYY.csv` (tennis). Exit codes: 0 ok, 1 download/schema failure,
2 integrity errors. Re-running any command is safe (idempotent).

## Modules
| File | Purpose |
|---|---|
| db.py | SQLite schema. Triggers make predictions/results/audit rows immutable, block predictions after start or with future data. NEW: `import_batches`, `rejected_rows` audit tables; optional `commit=False` for one-transaction imports. |
| models.py | Elo baselines (NBA, NFL, tennis surface blend). NEW: neutral-site flag; `walk_forward` applies a result only after its availability time. |
| metrics.py | Brier, log loss, accuracy, calibration, `promotion_decision` (unchanged). NEW: `paired_brier_ci`, `season_gate`. |
| engine.py | Rebuild models from history, predict upcoming, NO PREDICTION under 10 games (unchanged apart from neutral flag). |
| ingest.py | NEW rewrite: validated, idempotent, transactional loaders; cached download with retries. |
| integrity.py | NEW: post-import checks (duplicates, impossible values, bad identifiers, timing). |
| evaluation.py | NEW: walk-forward evaluation, baselines, per-season results, calibration, gates, coverage report. |
| backtest.py | CLI for evaluation.py (read-only). |
| ingest_cli.py | NEW: ingest / check / coverage commands, licence confirmation gate. |
| dashboard.py | Static HTML dashboard (unchanged). |
| nfl_model.py, edge_report.py, picks.py, staking.py, feedback.py | NFL v2 control model, market comparison, picks, staking, pattern study. |
| nba.py, props.py | NBA v1 control model and picks; NFL/NBA player projections. |
| injury_store.py, injury_ingest.py, injury_cli.py | Injury data store (append-only, timestamp tiers), parsers, collection and coverage/health reports. |
| player_value.py, injury_features.py, injury_candidates.py, injury_live.py | Player values, as-of injury features, frozen candidates, opt-in live use. |
| injury_eval.py, prop_eval.py | Separate game-outcome and player-forecast evaluations of the candidates. |
| tests/run_all.py | Whole suite in one process with a stall watchdog and timings. |
| tools/make_release.py | Builds the release ZIP: never includes engine.db, backups or local data. Install a release with docs/WINDOWS_RUNBOOK.md, section 0. |
| forecast_clock.py | C1: forecast times are generated at insert (db.forecast_time); backup, then triggers that check every new prediction and pick time against the database clock. See docs/C1_FORECAST_CLOCK.md. |

Dependencies: none beyond the standard library (see requirements.txt). Licences: DATA_LICENSES.md.

## Ingestion guarantees
- Identical file (sha256) is skipped; overlapping files add only new rows; nothing is overwritten.
- A re-import that disagrees with stored data (different winner, changed kickoff) is logged as a
  conflict in `rejected_rows`; the stored value stays.
- Exception: a game that has no result yet and only changed kickoff (e.g. NFL flex scheduling) takes the
  newer kickoff and context, is logged as `event_rescheduled`, and its result is then recorded. Predictions are
  never changed; one that now falls after the new kickoff is flagged by the integrity check.
- Rejected rows are logged with reason: unknown team, bad score, partial score, bad date, season/date
  mismatch, unknown round, same player, missing score, duplicate in file, etc. Nothing is guessed.
- NFL identifiers are canonicalised so relocated franchises keep one rating (OAK->LV, SD->LAC, STL->LA).
  Tennis uses Sackmann player IDs (names are display-only, so same-name players cannot merge).
- Ties and unplayed games are stored without a result. Walkovers/defaults are skipped; retirements kept and flagged.
- Missing kickoff time is defaulted to 13:00 ET and flagged `time_assumed`.
- One file = one transaction; a schema error or crash leaves nothing behind. Missing required columns fail loudly.

## Leakage controls
1. Walk-forward: every game is predicted before it updates the model.
2. Availability: results are usable only after kickoff + 4 h (NFL) or start + 23 h (tennis). Games that start at the
   same time cannot see each other's results (tested). These delays are assumptions: the files have no finish times.
3. Tennis home/away is assigned by a hash of the match id, not by who won (Sackmann lists the winner first). Tested.
4. Market moneylines and rankings are stored for baselines only; the model never reads them (tested).
5. Baselines are fitted on training seasons only; no model parameter is tuned on test data.
6. Cold start: games where either side has < 10 prior games are excluded from scoring, for every baseline alike.
7. Evaluation never writes to the database and never promotes a model (tested). Promotion still requires
   `promotion_decision` on out-of-sample shadow predictions via `db.promote_model`. `season_gate` is only a
   screening step: it needs >= 3 seasons with >= 100 games, a win in >= 75% of them and a pooled 95% interval below zero.

## Known limitations
- The ESPN NBA injury parser and the Windows Task Scheduler scripts have not yet run on a real response or on Windows.
- NFL historical injury report times are inferred (0 verified rows), so no strict historical injury result exists.
- Tennis dates inside a tournament are approximated by round (file has only the tournament start date).
- The Elo baselines use scores only as win/loss. NFL v2 adds margin, EPA, QB and rest, and NBA v1 adds back-to-backs. Injuries are only in the experimental, opt-in candidates.
- Bootstrap intervals resample games independently and ignore time dependence: indicative, not exact.
- NFL closing lines exist only for some seasons; the market comparison covers only games that have them.
- Elo parameters are conventional defaults. NFL v2 trails the closing line (RESULTS.md).
- nflverse licence unverified; Sackmann data is non-commercial.
- MLB, NHL, college and soccer ingestion and a web dashboard are not built. NBA has no betting lines.

## Maintenance rules
- Never edit rows by hand; triggers refuse. Fix data by importing corrected files (conflicts are reported, not applied).
- Change a model: register it as 'experimental', let it run in shadow, promote only via `promote_model`.
- Do not change parameters after a handful of results; the gates exist for that.
