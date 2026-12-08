# NFL experiment E4: historical QB record correction

Paper-only research. E4 is a separate experimental candidate. It changes no production model,
prediction, pick, control, golden file, C1 safeguard or test. It has not been promoted.

## What E4 does

- **History only.** When the starter named in games.csv took no QB plays in a game, the control credits
  that game's QB plays to nobody. E4 credits them to the players who took them. Passers that the stats
  file labels with another position (Taysom Hill, Kendall Hinton, Terrelle Pryor) are credited too.
- **Pre-game input unchanged.** Before kickoff E4 still uses the starter named in games.csv. A game's
  own stats are never used for that game's prediction.
- **No parameters.** Features, settings and the walk-forward fit are the control's.

## Files

| File | What it is |
|---|---|
| `nfl_e4.py` | The candidate, its pre-registration and reports. Byte-identical to the pre-registered version (SHA-256 `4dcf59f7…6a65`, full hash in the pre-registration). |
| `nfl_starter_source.py` | Checks whether pre-kickoff depth charts name the starter (2025, 2026). |
| `tests/test_nfl_e4.py` | 8 tests: identical to the control when records are right, wrong records corrected, a game's own stats never reach its pre-game input, no look-ahead, decision rule, depth snapshots after kickoff ignored, control unchanged on real data. |
| `experiments/nfl/prereg/E4_qb_record_correction_v1.json` | Pre-registration, written before the confirmation run. |
| `experiments/nfl/confirm/E4_qb_record_correction_v1.json` | The one confirmation result. A second run is refused. |
| `experiments/nfl/e4/corrections_all_seasons.csv` | Every corrected record: old and corrected QB credit. |
| `experiments/nfl/e4/prediction_changes_2006_2019.csv`, `..._2020_2025.csv` | Every game whose pre-game inputs changed: control and E4 probabilities. |
| `experiments/nfl/e4/dev.json`, `confirm_summary.json` | Summaries. |
| `experiments/nfl/starter_source/check.json` | Starter-source results. |

## Release checklist

1. Linux: `python3 tests/run_all.py` gives `ran=246 passed=246 failed=0 errors=0 skipped=0` (done
   2026-11-26, Python 3.12).
2. **Windows (to do, on james's PC):** in the new folder, run `py -3 tests\run_all.py`.
   - Expected: `SUMMARY ran=246 passed=246 failed=0 errors=0 skipped=0`.
   - `skipped` must be 0. If it is not, the real-data tests did not find the data folder; set
     `SPORTSENGINE_DATA` as in the Windows runbook.
   - Until this is done, E4 counts as verified on Linux only.
3. Windows: `py -3 tests\test_control_unchanged.py` passes (it is included in step 2, listed here
   because it guards the control).
4. Windows: `py -3 forecast_clock.py verify --db engine.db` still reports OK (C1 unchanged).
5. Do not run `nfl_e4.py prereg` or `confirm` again. Both refuse, by design.
