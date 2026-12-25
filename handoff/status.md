# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-25 14:21Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 105-65 (62%), model expected 115.4; TOP tier 39-20
- NFL games (2026): 38-22 (63%), model expected 40.1
- NFL props vs line (2026): 454-454-20 (50%), model expected 551.6

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 196 graded, hit 53.1% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 120 graded of 150 needed; Brier 0.2269 vs base 0.2327; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 64, "measured": 61, "prob": {"n": 61, "mean": 0.0017, "ci95": [-0.0061, 0.0095], "better": 32, "same": 1, "worse": 28}, "spread_pts": {"n": 61, "mean": -0.0164, "ci95": [-0.3203, 0.2875], "better": 13, "same": 31, "worse": 17}, "pending": 3}, "props": {"logged_with_line": 1
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2060 graded legs, 1531 graded with fitted weights (decision at 300); latest weights [('2026_16', [0.4, 0.0, 0.1])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-25)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 38/60 (63%); the model claimed 67% on average.
- Last 7 days: 9/15 (60%), claimed 65%.
- Overall correction learned so far: keep 95% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 9 of 19 went our way vs 10.6 expected (-1.6, 19 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 25 of 39 went our way vs 26.4 expected (-1.4, 39 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 7 went our way vs 4.0 expected (-1.0, 7 games). too few picks or games to judge yet.
- **lean away team**: 17 of 27 went our way vs 17.8 expected (-0.8, 27 games). too few picks or games to judge yet.
- **confidence 60-70%**: 13 of 19 went our way vs 12.2 expected (+0.8, 19 games). too few picks or games to judge yet.
- **confidence 70%+**: 16 of 22 went our way vs 16.8 expected (-0.8, 22 games). too few picks or games to judge yet.
- **lean home team**: 21 of 33 went our way vs 21.7 expected (-0.7, 33 games). too few picks or games to judge yet.
- **lean favourite**: 35 of 53 went our way vs 35.6 expected (-0.6, 53 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 11/17 (65%)
- closing line: moved against our lean: won 15/21 (71%)
- closing line: moved toward our lean: won 11/20 (55%)

Most confident losses in the last 7 days:
- NE @ KC: lean home at 76%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts
- NO @ TB: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- ATL @ WAS: lean home at 68%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- CIN @ CAR: lean away at 56%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- DET @ MIN: lean home at 55%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=10+ pts

Shadow learner so far: 2 graded picks (pre-kickoff: 2); Brier current 0.3445 vs learner 0.3459. keep in shadow: needs >= 200 graded rows computed before kickoff (has 2) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 455/911 (50%); the model claimed 61% on average.
- Last 7 days: 145/258 (56%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 227 of 496 went our way vs 251.3 expected (-24.3, 57 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 225 of 461 went our way vs 241.9 expected (-16.9, 57 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 251 of 508 went our way vs 264.6 expected (-13.6, 48 games). probably noise (fails the multiple-testing check).
- **player's team away**: 224 of 453 went our way vs 237.2 expected (-13.2, 57 games). probably noise (fails the multiple-testing check).
- **model side over**: 219 of 397 went our way vs 229.2 expected (-10.2, 57 games). probably noise (fails the multiple-testing check).
- **model side under**: 236 of 514 went our way vs 246.1 expected (-10.1, 57 games). probably noise (fails the multiple-testing check).
- **player's team home**: 231 of 458 went our way vs 238.1 expected (-7.1, 57 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 204 of 403 went our way vs 210.8 expected (-6.8, 46 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 175/357 (49%)
- result vs line: clear: won 150/306 (49%)
- result vs line: close to the line: won 130/248 (52%)

Most confident losses in the last 7 days:
- Jakobi Meyers receiving_yards: over 29.5 at 93%, actual 0.0 (proj 66.6); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs receiving_yards: over 26.5 at 77%, actual 19.0 (proj 50.1); tags side=over, gap=large (20+ pts), venue=away
- Travis Etienne receiving_yards: over 9.5 at 76%, actual 8.0 (proj 20.6); tags side=over, gap=large (20+ pts), venue=away
- Geno Smith passing_yards: under 229.5 at 76%, actual 261.0 (proj 191.1); tags side=under, gap=large (20+ pts), venue=away

## NBA win/loss patterns
### Why we won, why we lost (2026-12-25)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 105/170 (62%); the model claimed 68% on average.
- Last 7 days: 34/54 (63%), claimed 68%.
- Overall correction learned so far: keep 55% of the model's opinion, lean shift -0.15 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 32 of 44 went our way vs 26.7 expected (+5.3, 44 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 38 of 64 went our way vs 42.8 expected (-4.8, 64 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 35 of 53 went our way vs 30.8 expected (+4.2, 53 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 32 of 53 went our way vs 28.2 expected (+3.8, 53 games). probably noise (fails the multiple-testing check).
- **back-to-back none**: 73 of 126 went our way vs 75.2 expected (-2.2, 126 games). probably noise (fails the multiple-testing check).
- **lean away team**: 44 of 67 went our way vs 42.0 expected (+2.0, 67 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 36 of 56 went our way vs 34.0 expected (+2.0, 56 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 94 of 152 went our way vs 92.1 expected (+1.9, 152 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- CHI @ SA: lean home at 87%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- UTAH @ NY: lean home at 83%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=TOP
- NY @ WSH: lean away at 79%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- PHX @ MIN: lean home at 75%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- POR @ BKN: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP

Shadow learner so far: 117 graded picks (pre-kickoff: 117); Brier current 0.2339 vs learner 0.2347. keep in shadow: needs >= 200 graded rows computed before kickoff (has 117) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 88-92-10P (48.9%), 24 pending/void; blocked 100-115-9P (46.5%), 20 pending/void
- Since pause: kept 70-65-6P (51.9%), 23 pending/void; blocked 67-78-8P (46.2%), 19 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 280

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 4-4-1P (50.0%), 22 pending/void
- Rated 54.2%+ by A: 4-1 (80.0%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 8; lower bound now 20.9%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 64, "warmup": 59, "latest_fit": {"a": 0.95, "b": -0.1, "n_fit": 60}, "n": 2, "events": 2, "current": {"brier": 0.3445, "log_loss": 0.9161}, "shadow": {"brier": 0.3459, "log_loss": 0.919}, "vs_current": {"brier_ci": [0.0, 0.0027], "log_loss_ci": [0.0, 0.0059]}, "line": {"brier": 0.3725, "log_loss": 1.017}, "vs_line": {"brier_ci": [-0.1032, 0.0498], "log_loss_ci": [-0.3147, 0.1188]}, "prospective_n": 2, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 2) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"logged": 100
- nba: {"nba_game": {"logged": 173, "warmup": 53, "latest_fit": {"a": 0.55, "b": -0.15, "n_fit": 170}, "n": 117, "events": 117, "current": {"brier": 0.2339, "log_loss": 0.6631}, "shadow": {"brier": 0.2347, "log_loss": 0.6617}, "vs_current": {"brier_ci": [-0.0196, 0.0199], "log_loss_ci": [-0.0518, 0.0458]}, "vs_line": null, "note": "market comparator available on 98/117 rows; promotion needs it on all", "prospective_n": 117, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 117) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used
