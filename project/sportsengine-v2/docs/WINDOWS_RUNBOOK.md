# Windows runbook (paper-only research)

Everything here runs on your own PC. Nothing places a bet or talks to a sportsbook. Commands assume
PowerShell, opened in the engine folder (the folder that contains `injury_cli.py`), and the Python
launcher `py` (installed by python.org's installer). If you only have `python`, use that instead
of `py -3`.

## 0. Installing a new release while keeping your database (do this first)

The release ZIP contains **no database**. Your `engine.db` holds your own logged picks, predictions,
results and injury pulls; it stays yours. You copy it into the new folder and migrate it there, with a
verified backup made on your PC. Your old folder is never modified, so it remains a complete fallback.

Before you start: close anything that has `engine.db` open (DB Browser, a running `picks.py`), and do not
do this at 11 AM or 5 PM Eastern if the NBA collection tasks are installed.

Open PowerShell and set the two folders (change the paths to yours; `$New` must not exist yet):

    $Old = "C:\Users\you\sportsengine-v2"          # the folder you use now (contains engine.db)
    $New = "C:\Users\you\sportsengine-v2_C1"       # where the new release goes
    $Zip = "C:\Users\you\Downloads\sportsengine-v2_C1_release_2026-11-26.zip"

**Step 1. Safety copy of your database, outside both folders.**

    New-Item -ItemType Directory -Force "$HOME\sportsengine_backups" | Out-Null
    $Safe = "$HOME\sportsengine_backups\engine_pre_C1_$(Get-Date -Format yyyyMMdd_HHmmss).db"
    Copy-Item "$Old\engine.db" $Safe
    (Get-FileHash "$Old\engine.db").Hash -eq (Get-FileHash $Safe).Hash      # must print True

If `$Old` also has `engine.db-wal` or `engine.db-shm`, something still has the database open: close it
and start again.

**Step 2. Unpack the release and check it.**

    Expand-Archive $Zip -DestinationPath $New
    $New = "$New\sportsengine-v2"
    Test-Path "$New\engine.db"                                              # must print False

**Step 3. Copy your database and your local data into the new folder.**

    Copy-Item "$Old\engine.db" "$New\engine.db"
    (Get-FileHash "$Old\engine.db").Hash -eq (Get-FileHash "$New\engine.db").Hash   # must print True
    foreach ($d in "data_cache", "data", "picks_out") {
        if (Test-Path "$Old\$d") { Copy-Item "$Old\$d" "$New\$d" -Recurse }
    }

`data_cache` holds the downloaded stats (and the frozen control data, section 2), `data` your collected
injury snapshots, `picks_out` your pick sheets.

**Step 4. Migrate, with a backup made on this PC, and verify.**

    cd $New
    py -3 forecast_clock.py status  --db engine.db      # expect: installed: False
    py -3 forecast_clock.py install --db engine.db      # makes the backup first, then migrates
    py -3 forecast_clock.py verify  --db engine.db

`install` writes the backup next to the database, for example
`C:\Users\you\sportsengine-v2_C1\sportsengine-v2\engine.db.pre_C1_forecast_clock_v2_20261126T170000Z.bak`,
checks it (integrity and the same row count in every table) and only then migrates, in one
transaction. `verify` must end with:

    VERIFIED: migration installed, local backup present, every existing row preserved.

It checks that the backup path recorded in the database exists on this PC, that the backup passes
SQLite's integrity check, and that every row that was in the backup is still in `engine.db`, unchanged.

**Step 5. Run the whole test suite** (section 1). It must say `failed=0 errors=0 skipped=0`.

**Step 6. Use the new folder from now on.** If the NBA collection tasks are installed, point them at
the new folder, or they will keep writing to the old database:

    powershell -ExecutionPolicy Bypass -File windows\install_nba_collection.ps1 -EngineDir "$PWD"

**If anything fails:** stop, do not use the new folder, and send the output. Your old folder is
unchanged and the Step 1 copy is in `$HOME\sportsengine_backups`. To retry from scratch, delete the new
folder and start again from Step 2. Keep the `.bak` and the Step 1 copy until C1 is approved.

## 1. Run the whole test suite in one process

    py -3 tests\run_all.py

This is the same suite as `py -3 -m unittest discover -s tests -v`, plus two things: per-test
timings, and a stall watchdog. If any single test runs longer than 300 seconds, the stacks of all
threads are written to `tests\stall_traceback.txt` (the run is not killed). If the suite ever hangs
again, send that file: it shows the exact line. Change the limit with
`$env:SPORTSENGINE_STALL_S = 120`.

The last lines look like:

    SUMMARY ran=258 passed=258 failed=0 errors=0 skipped=0 time=160.0s

`skipped` must be 0 for the real-data control verification to count (section 2).

## 2. Real-data control verification (the 4 tests that skip without data)

These four tests in `tests\test_control_unchanged.py`, class `ControlBehaviourRealData`, skip
unless the real data is present:

| Test | What it proves |
|---|---|
| `test_inputs_are_the_frozen_ones` | the 27 NFL stats files are byte-identical to the ones the golden results were made from |
| `test_nfl_v2_probabilities_identical` | NFL v2 walk-forward and blend probabilities for every game before 2026-11-25 are identical (tolerance 1e-12), and the 2014-2026 test Brier matches |
| `test_nba_v1_probabilities_identical` | NBA v1 walk-forward probabilities are identical |
| `test_default_cli_output_byte_identical` | `picks.py make --dry-run`, `picks.py report`, `nba.py picks --dry-run`, `nba.py eval` and `props.py games` print byte-identical output (clock frozen at 2026-11-25 17:00 UTC), and `picks.py make` writes an identical CSV |

They need:

- the frozen fixture, already in the zip: `tests\golden\fixture\engine.db.gz`, `games.csv.gz`,
  `stats_player_week_2026.csv.gz`
- the 27 files `stats_player_week_1999.csv` to `stats_player_week_2025.csv`, about 200 MB unzipped.
  They are not in the code zip. Use `sportsengine-v2-control-data.zip` from the project files: it
  holds exactly the frozen copies. Do not re-download them from nflverse for this purpose: nflverse
  may have revised them, and then `test_inputs_are_the_frozen_ones` correctly fails.

Steps:

    Expand-Archive sportsengine-v2-control-data.zip -DestinationPath data_cache\nfl_stats -Force
    powershell -ExecutionPolicy Bypass -File windows\verify_control_data.ps1
    py -3 -m unittest tests.test_control_unchanged -v

The verify script must say "All 27 frozen input files present and identical". In the unittest
output, the four tests must say `ok`, not `skipped`. If the data lives elsewhere, point to it with
`$env:SPORTSENGINE_DATA = "D:\path\to\nfl_stats"`. The tests copy the files into a temporary folder
when Windows does not allow symbolic links, so you do not need Developer Mode or admin rights. They
take about one minute.

`ExistingRecords` (two more tests) compares the database rows that existed at stage 1 with
`engine.db` in the engine folder; set `$env:SPORTSENGINE_DB` to check another copy.

## 3. NBA injury collection (Task Scheduler, 11 AM and 5 PM Eastern)

### Install

    py -3 injury_cli.py collect nba --db engine.db --slot 5pm      # 1) one manual run first
    powershell -ExecutionPolicy Bypass -File windows\install_nba_collection.ps1 -EngineDir "$PWD"
    powershell -ExecutionPolicy Bypass -File windows\check_nba_collection.ps1

1. The manual run proves Python, the network and the ESPN parser work on your PC. Expected:
   `collect: {'outcome': 'ok', 'added': ..., ...}` and exit code 0. If it prints `failed`, read
   the newest `data\nba_snapshots\espn_nba_*.err.txt` or `.json` file. The ESPN parser has only
   been tested on a description of the page, not on a real response, so this is its first real test.
2. The installer registers "SportsEngine NBA injuries 11AM" and "...5PM". By default they run
   whether or not you are signed in (S4U, no password stored). If Windows refuses ("Access is
   denied"), run PowerShell as administrator, or add `-OnlyWhenSignedIn`.
3. The check script lists both tasks (state, last run, last result, next run, exact command) and
   then runs `injury_cli.py health nba`.

### Verify they are collecting (do this the next day, after both slots have run)

    powershell -ExecutionPolicy Bypass -File windows\check_nba_collection.ps1
    py -3 injury_cli.py coverage nba --db engine.db --days 3

"VERIFIED: both tasks registered and collecting" needs all of these to be true:

- both tasks exist and are not disabled
- neither task's last run returned an error
- every slot due in the last 2 days has a successful snapshot

Right after installing, the script will correctly say NOT VERIFIED, because no slot has run yet.

What each slot status means in `coverage nba`:

| status | meaning |
|---|---|
| ok | list fetched and stored, with changes |
| unchanged | list fetched successfully and identical to the previous one; this still proves the list was checked at that time |
| partial | fetched, but some team sections could not be read (those teams count as missing, not "no injuries") |
| failed | every attempt failed (network, HTTP error, blocked page, unreadable JSON); the error is saved |
| missed | no attempt at all (computer off, task not installed or disabled). Never shown as unchanged. |
| pending | slot time not reached yet |

If the PC was off or asleep, Task Scheduler starts the missed task when it wakes. That run is
credited to the slot it missed, with its real time and a "late (h)" figure. A run that starts
before today's slot time counts as the late run of yesterday's slot, so it can never hide a missed
day. Two collections never overlap: the task is set to ignore a second start, and there is also a
lock file. Re-importing the same raw file is detected as a duplicate.

Task Scheduler's own restart setting only applies when the task cannot start at all. A collector
that starts but fails exits with code 1, which shows as last result 0x1. The collector already
retries 3 times, 2 minutes apart, and records every attempt.

Remove the tasks:

    powershell -ExecutionPolicy Bypass -File windows\install_nba_collection.ps1 -Uninstall

## 4. NFL injury reports (manual collection)

    py -3 injury_cli.py collect nfl --db engine.db
    py -3 injury_cli.py coverage nfl --db engine.db

`collect nfl` downloads this season's nflverse injury file
(`nflverse-data/releases/download/injuries/injuries_YYYY.csv`) and stores only rows for games that
have not kicked off. Those rows get your actual download time and are used only for predictions
made after that time. Each pull is stored as one of three outcomes:

- `ok`: new rows
- `unchanged`: the file was fetched, but nothing changed for upcoming games
- `failed`: a network or HTTP error, or the response was not the injuries CSV; the error is saved in `data\nfl_snapshots`

When to pull. The final report, which gives each player's game status, is released around 4 PM
Eastern on the team's final practice day:

| Game day | Final report | Pull at least |
|---|---|---|
| Sunday | Friday | Friday after 6 PM ET, and again Sunday morning |
| Monday | Saturday | Saturday after 6 PM ET, and again Monday afternoon |
| Thursday (incl. Thanksgiving) | Wednesday | Wednesday after 6 PM ET, and again Thursday morning |
| Saturday | Thursday | Thursday after 6 PM ET |
| Friday (Black Friday) | Wednesday | Wednesday after 6 PM ET, and again Friday morning |

nflverse refreshes its file on its own schedule, so it can lag the NFL release by hours. That is
why there is a second pull: a pull is only as good as what nflverse had at that moment. Pulls must
finish before T, which is kickoff minus 2 hours, the prediction time the models use. A pull after
T is stored but cannot affect that game's prediction. Game-day inactives (about 90 minutes before
kickoff) are not in the nflverse file.

`coverage nfl` shows, for each game in the next 7 days:

| status | meaning |
|---|---|
| ok | a successful (ok or unchanged) pull happened after the assumed final-report time and before T |
| before_final_report | successful pulls exist, but only from before the final report: game statuses may be missing |
| failed | there were attempts, but all failed |
| missed | no pull at all in the 7 days before the game |
| pending | the final report is not due yet |

The final-report times are assumptions used only for this check, not timestamps for any row.
(The separate historical rule in `injury_ingest.nfl_rule_publication`, used only for 2009-2025
inferred rows, puts Monday games' report on Sunday. That is later than the real Saturday report,
so it errs toward hiding information, never toward leaking it. It is left unchanged because
the frozen candidate was fitted with it.)

Two scheduled cloud sessions also pull into the project's `engine.db`: Wednesday to Saturday at
5:41 PM ET, and Sunday at 8:47 AM ET. They do not touch your PC's database. If you run picks
locally, pull locally too.

## 5. Forecast clock (C1): what the migration does

Do the migration as described in section 0. If you skip it, the first `py -3 picks.py make` or
`py -3 nba.py picks` without `--dry-run` migrates automatically, also with a verified local backup first,
and prints one line like:

    database migrated (C1_forecast_clock_v2); backup: ...\engine.db.pre_C1_forecast_clock_v2_<time>.bak

Check at any time with `py -3 forecast_clock.py verify --db engine.db`. `status` must say
`installed: True` and window `(60, 5)`. The program always stamps predictions and picks with the
computer's clock at the moment it saves them; you cannot give it a time. On top of that, the database
refuses a row whose time is more than 60 seconds earlier or 5 seconds later than the computer's clock,
or that is saved after the game started by the computer's clock. Details and limitations:
`docs\C1_FORECAST_CLOCK.md`. Keep the Windows clock synced (`w32tm /query /status`).

## 6. Daily NFL advisory run (advisory only)

The system recommends and logs. It never places a bet, order or slip, and contains no code that could.

Run it now, from the engine folder (your dev folder first, as usual):

    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -DryRun        # show only, store nothing

Or schedule it daily (10:30 AM Eastern by default; change with `-At "HH:MM"`, Eastern time):

    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -InstallTask -EngineDir "$PWD"
    powershell -ExecutionPolicy Bypass -File windows\daily_advisory.ps1 -Uninstall

What it does, in order, stopping at the first failure: C1 clock status, this season's NFL stats refresh, NFL injury
report pull, `picks.py make --refresh` (control picks, logged before kickoff), then
`hardened_cli.py advisory` (gated props logged before kickoff, gated leans, prop results filled from the stats
file once games are played, grading, calibration report).

Optional inputs:
- `-Status my_status.csv` (`team,player,status`) adds or overrides injury statuses, e.g. game-day inactives that
  are not in the nflverse file.
- `-Lines my_lines.csv` (`player,stat,line`) adds P(over) for lines you are looking at.

Read the newest folder in `advisory_out\`:

| file | what it holds |
|---|---|
| `leans_gated.csv` | each game's lean, model vs market probability, tier (NO_BET / RESEARCH_ONLY / QUALIFIED) and reasons |
| `props_gated.csv` | projections with damped backup credit, 80% and 50% ranges, tier and reasons |
| `calibration_report.json` | Brier, log loss, range coverage, CLV and mistake counts, NFL and NBA separately |

For a PrizePicks/Underdog slip or a Kalshi contract, see `docs\HARDENING_2026-11-26.md`:
`py -3 hardened_cli.py slip legs.csv --venue prizepicks` and `py -3 hardened_cli.py kalshi book.json`. Both only
read the database. Payout tables and Kalshi fees are defaults: check them in the apps.
