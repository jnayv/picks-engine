# NFL experiment E2-QB: seasonal fading of QB records (closed)

Paper-only research. A separate candidate (`nfl_e2.py`, model id `nfl_e2_qb_fade`). The production model,
control, golden files, C1 safeguards and existing tests are unchanged. Not promoted; closed 2026-11-26.

## Exactly how seasonal fading is applied

- The control keeps, per QB, an EPA total and a play total, each multiplied by 0.90 every time that QB is
  credited with a new game (the control's QB records: named starter, labelled QB in the stats file).
- E2-QB adds one step: when the rating state starts a new season (before that season's first game), every
  QB's EPA total and play total are multiplied by (1 - s). Nothing else changes.
- QB value stays (EPA total + 150 x -0.20) / (play total + 150); features, ratings, L2, walk-forward
  schedule and inputs are the control's. s = 0 reproduces the control bit for bit (tested).
- Example, s = 0.50: a veteran ending a season at 400 effective plays and +0.10 EPA/play (total 40) has
  value (40 - 30)/550 = +0.018 in the control and (20 - 30)/350 = -0.029 in week 1 of the next season.

## Protocol and result

- Settings fixed in advance: s = 0.25 and 0.50. Development 2006-2019 chose 0.50 (lower log loss) and it
  passed the gate (better Brier and log loss than the control as point estimates).
- One pre-registered run on 2020-2025, labelled previously examined historical evidence (not an untouched
  confirmation set): Brier -0.00029 [-0.00108, +0.00044] (week blocks), log loss -0.00075
  [-0.00241, +0.00093], 3 of 6 seasons better: INCONCLUSIVE, and below the 0.001 practical threshold.
- Closed per james: no repeatable improvement, so no further QB feature expansion and no shadow logging.

## Files

`nfl_e2.py`, `tests/test_nfl_e2.py` (6 tests), `experiments/nfl/e2/` (dev.json, confirm_summary.json,
prediction_changes_*.csv, status.json), `experiments/nfl/prereg/E2_qb_seasonal_fade_v1.json`,
`experiments/nfl/confirm/E2_qb_seasonal_fade_v1.json`.
