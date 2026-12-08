# Hardening picks and props (2026-11-26)

Advisory mode: the system outputs candidate picks, probabilities, edge versus platform thresholds, data-completeness
flags and grading logs for a person to review. Nothing places a bet, order or slip; there is no execution code. The frozen control (picks.py `make`,
props.py, nfl_model.py, feedback.py, staking.py, evaluation.py) is byte-identical; tests/test_control_unchanged.py
and the golden files are unchanged. All new behaviour lives in four new modules.

## 1. Audit: how the known failure modes were handled before

| Failure mode | Where | What the code did |
|---|---|---|
| Thin leans treated like real signals (BUF 60% vs market 58%) | picks.py `cmd_make`, staking.py | Every game gets a lean and a rank. A bet suggestion needs EV >= 2% on the market-blended probability, but the sheet still lists thin leans with no "do not act" label. No data-completeness check at all. |
| Control trails the market since 2019 | picks.py report, edge_report | Blend puts ~95% weight on the market, and the live gate needs 200 graded picks, but nothing marks individual rows as research-only. |
| Unmodelled markets (TDs) | props.py | No TD model. Nothing refuses a TD question either: the sheet is silent, so a guess can be filled in by hand. |
| Raw point estimates, "9/16 in range" | props.py `project` | Ranges are proj +- 0.674 sd = a 50% range, symmetric under a normal curve. 9 of 16 NFL props in range (and 136/210 NBA) is what a 50% range should do; the sheet did not say so. No P(over) except a normal approximation when a line is typed. |
| Backup over-credit (Emmett Johnson 50.4 -> 136.4 with Walker out) | legacy_injury.apply_injuries | 100% of the absent player's projection goes to the listed teammates in his group (only the top 2 RBs are listed), with no cap and no extra uncertainty. prop_eval history already showed full redistribution makes played-player errors worse (receiving MAE +1.13, rushing +0.86, 95% intervals above 0). |
| Questionable clusters (5 BUF players incl. Kincaid) | injury_features, prop_eval | Questionable players are expected-value scaled (P(plays) 0.61). Nothing flags a team whose injury picture is unsettled. |
| Missing starting-QB projection (Joe Milton III, PHI @ DAL) | props.game_props, nfl_model | The listed starter with fewer than 4 qualifying games silently gets no projection; PHI receivers are still projected off a QB who is not playing. nfl_model treats a QB with no history as replacement level, with no flag. |
| Feedback adjustments never graded | feedback.py, picks.py | `p_lean_after_patterns` is printed and stored in picks.details but never scored. |
| CLV biased ~2 points low, NFL and NBA mixed | picks.py `cmd_report` | No-vig close compared with the vigged price taken; one number across sports. |
| Props never stored or graded | props.py | Output CSV only. |
| Calibration not tracked live | metrics.py, evaluation.py | Calibration exists for backtests only; no per-forecast log, no cohorts, no mistake labels. |
| Forecast clock | forecast_clock.py | Correct for predictions and picks (C1). Not applied to anything else because nothing else was stored. |

## 2. What changed

**decision_gate.py**: every signal gets `NO_BET`, `RESEARCH_ONLY` or `QUALIFIED`, with reasons.
- NO_BET: unmodelled market (exact whitelist; every TD/scorer/combo/alt market is refused and its number blanked),
  starting QB not named or not projected (game, and that team's passing/receiving props), 3+ questionable/doubtful
  players on a team, QB questionable, no injury report seen, low model history, player's own status unsettled or out.
- RESEARCH_ONLY: complete inputs but thin lean (< 58%), model-market gap < 3 points or >= 10 points (more often
  model error), no market price, projection
  raised > 25% by teammates' absences, or no credible track record. Today every complete signal lands here.
- QUALIFIED: only through `track_record()`: >= 200 graded pre-event forecasts whose Brier beats the market with a
  95% paired-bootstrap interval below zero (metrics.promotion_decision, unchanged). There is no flag to force it.

**projection_ranges.py**: damped backup credit and calibrated ranges.
- Only TRANSFER of an absent regular's expected volume is handed on, capped at +60% of the receiver's own baseline,
  and every listed teammate of an absent player gets a wider sd. Both measured on history (section 3).
- 80% and 50% ranges and P(over) from the empirical distribution of (actual - projection) / sd, by position group and
  stat (section 3). Floors at 0; skewed right as the data are.

**calibration_log.py**: new append-only tables `prop_forecasts`, `prop_results`, `gate_log`, `forecast_grades`.
- Prop forecasts and gate entries take created_utc from db.forecast_time() and are refused by the database if off
  the database clock (C1's 60 s / 5 s window), at or after the event start, or on any update/delete.
- Grades: Brier, log loss, residual, z, in-80%-range, market delta, de-vigged CLV, tier, cohort tags (feedback.py
  segments + sport, tier, stat, injury-boosted, clock status) and mistake labels (confident_miss, against_market_miss,
  miss_with_questionable_cluster, miss_with_qb_missing, below_range, above_range, backup_overcredit, did_not_play,
  wrong_side_of_line, ...).
- The feedback-adjusted number is graded as its own variant (`after_patterns`) next to the control (`model`).
- A pick counts as verified pre-event only with a C1 forecast_clock row and created_utc before kickoff; older rows
  are graded but excluded from headlines unless `--include-unverified`. NFL and NBA are always reported separately.

**market_eval.py** (advisory only, per james 2026-11-26 22:01 UTC): PrizePicks/Underdog and Kalshi priced by
their own mechanics, in separate functions. The system recommends and logs; there is no bet, order or slip placement,
no venue API and no network code anywhere (a test checks the new modules import no network library). staking.py is a
frozen control file; its Kelly helper only feeds an informational `reference_stake_frac`.

Each play gets a **verdict** and, separately, a **confidence**:
- verdict: `CLEARS_THRESHOLD` (EV beats the platform's break-even or all-in Kalshi cost by the safety margin: 5% per
  slip unit, 2% per Kalshi dollar), `WEAK_LEAN` (priced but below the margin or negative), `MISSING_DATA` (a leg or the
  contract is NO_BET in the gate), `NOT_MODELLED` (TDs etc.; no number), `ILLIQUID` (Kalshi spread > 4c, book cannot
  fill the size, or slippage > 2c).
- confidence: `RESEARCH_ONLY` unless the inputs are QUALIFIED and the graded record passes both the calibration test
  (Brier beats market, 95% interval) and credibly positive closing-line value (n >= 100, 95% interval above 0); then
  `QUALIFIED`. A CLEARS_THRESHOLD play at RESEARCH_ONLY means "clears the platform's bar if the model is right".

Pick'em (PrizePicks / Underdog): `leg_board` shows each leg's P(side) against the per-leg break-even of the chosen slip
(2-pick power 57.7% at 3x). `evaluate_slip` prices the whole slip: leg P(win / lose / void), with void = DNP (injury
status, 1% late-scratch floor) or a push on a whole-number line; voided legs revert the slip to the smaller size and
below two live legs the entry is refunded; same-game legs correlated through a Gaussian copula (priors in RHO: QB + own
receiver +0.35, same player +0.60, same-group teammates -0.10, opponents +0.08). Output: payout distribution, EV, sd,
P(lose entry). Payout tables are defaults to verify in the app on the day.

Kalshi: walks the order book for the size (slippage), adds the taker or maker fee (round-up-to-cent of 7% / 1.75% x
C x P x (1-P); verify current schedule), prices NO off the YES bids. Maker EV is an upper bound (adverse selection not
modelled).

**hardened_cli.py**: `props` (re-project with damping, ranges and gate; optional `--log`), `sheet` (gate an existing
sheet), `slip`, `kalshi` (read-only on the database), `grade`, `report`.

## 3. Evidence for the new parameters

All measured on nflverse weekly stats with the unchanged props.py projections; fitted on 2010-2019 (dev), checked
on 2020-2025. Scripts: /mnt/project-files/hardening_2026-11-26/fit/ (fit_transfer.py, fit_ranges.py).

Backup credit (team-games where a listed regular did not play; share of his projection his listed teammates gained):

| Group, stat | dev n | dev transfer | 2020-25 transfer | old code | error/sd for teammates (dev, 2020-25) |
|---|---|---|---|---|---|
| RB rushing yards | 1,106 | 0.297 | 0.274 | 1.00 | 1.47, 1.50 |
| RB receiving yards | 1,086 | 0.231 | 0.212 | 1.00 | 2.07, 2.37 |
| WR/TE receiving yards | 2,449 | 0.004 | 0.019 | 1.00 | 1.21, 1.26 |
| WR/TE receptions | 2,449 | 0.030 | 0.046 | 1.00 | 1.22, 1.20 |

So an RB backup gets about 30% of the starter's rushing, not 100%; a WR/TE gets essentially none of an absent
pass-catcher's volume (it spreads across the roster). Emmett Johnson tonight: 50.4 -> 75.8 rushing (old: 136.4),
80% range 7-169.

Ranges (10%-90% of (actual - projection)/sd, regulars who played):

| Group, stat | dev n | 2020-25 coverage, new 80% range | 2020-25 coverage, normal 80% range | median error / sd |
|---|---|---|---|---|
| QB passing yards | 4,200 | 78.0% | 83.6% | -0.09 |
| RB rushing yards | 8,133 | 79.0% | 77.8% | -0.21 |
| RB receiving yards | 8,133 | 79.6% | 80.1% | -0.26 |
| WR/TE receiving yards | 13,022 | 80.0% | 76.1% | -0.22 |
| WR/TE receptions | 13,022 | 80.5% | 75.5% | -0.17 |

The negative medians matter for pick'em: a line set at the projection is hit on the over only ~42% of the time
for an RB, because yards are skewed (a few big games pull the average above the typical game).

## 4. Next steps (one at a time)

1. Log tonight's and future props with `hardened_cli.py props --log`, grade with `grade`, read `report` weekly.
2. After ~4 weeks, check the 80% range coverage and `backup_overcredit` rate on live data against section 3.
3. Starting-QB source for the listed starter (the ESPN depth-chart check in nfl_starter_source.py) so `qb_known`
   is filled automatically instead of by hand.
