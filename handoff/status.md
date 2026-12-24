# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-24 14:24Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 105-65 (62%), model expected 115.4; TOP tier 39-20
- NFL games (2026): 37-22 (63%), model expected 39.4
- NFL props vs line (2026): 447-448-19 (50%), model expected 543.6

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 187 graded, hit 51.3% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 120 graded of 150 needed; Brier 0.2269 vs base 0.2327; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 61, "measured": 60, "prob": {"n": 60, "mean": 0.0022, "ci95": [-0.0057, 0.01], "better": 32, "same": 1, "worse": 27}, "spread_pts": {"n": 60, "mean": -0.0083, "ci95": [-0.3169, 0.3002], "better": 13, "same": 31, "worse": 16}, "pending": 1}, "props": {"logged_with_line": 951
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2005 graded legs, 1476 graded with fitted weights (decision at 300); latest weights [('2026_16', [0.4, 0.0, 0.1])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-24)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 37/59 (63%); the model claimed 67% on average.
- Last 7 days: 9/15 (60%), claimed 66%.
- Overall correction learned so far: keep 90% of the model's opinion, lean shift -0.05 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 9 of 19 went our way vs 10.5 expected (-1.5, 19 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 25 of 39 went our way vs 26.1 expected (-1.1, 39 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 7 went our way vs 3.9 expected (-0.9, 7 games). too few picks or games to judge yet.
- **lean home team**: 21 of 33 went our way vs 21.8 expected (-0.8, 33 games). too few picks or games to judge yet.
- **lean away team**: 16 of 26 went our way vs 16.7 expected (-0.7, 26 games). too few picks or games to judge yet.
- **lean favourite**: 34 of 52 went our way vs 34.6 expected (-0.6, 52 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 16 of 22 went our way vs 16.6 expected (-0.6, 22 games). too few picks or games to judge yet.
- **model vs market 5-10 pts**: 6 of 10 went our way vs 6.6 expected (-0.6, 10 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 11/17 (65%)
- closing line: moved against our lean: won 14/20 (70%)
- closing line: moved toward our lean: won 11/20 (55%)

Most confident losses in the last 7 days:
- NE @ KC: lean home at 76%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts
- NO @ TB: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- ATL @ WAS: lean home at 68%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- CIN @ CAR: lean away at 56%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- DET @ MIN: lean home at 55%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=10+ pts

Shadow learner so far: 1 graded picks (pre-kickoff: 1); Brier current 0.5751 vs learner 0.5751. keep in shadow: needs >= 200 graded rows computed before kickoff (has 1) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 448/898 (50%); the model claimed 61% on average.
- Last 7 days: 148/261 (57%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 225 of 490 went our way vs 248.2 expected (-23.2, 56 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 220 of 453 went our way vs 237.6 expected (-17.6, 56 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 248 of 501 went our way vs 260.7 expected (-12.7, 47 games). probably noise (fails the multiple-testing check).
- **player's team away**: 221 of 446 went our way vs 233.4 expected (-12.4, 56 games). probably noise (fails the multiple-testing check).
- **model side under**: 232 of 508 went our way vs 243.2 expected (-11.2, 56 games). probably noise (fails the multiple-testing check).
- **model side over**: 216 of 390 went our way vs 225.2 expected (-9.2, 56 games). probably noise (fails the multiple-testing check).
- **player's team home**: 227 of 452 went our way vs 235.0 expected (-8.0, 56 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 200 of 397 went our way vs 207.7 expected (-7.7, 45 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 171/350 (49%)
- result vs line: clear: won 148/303 (49%)
- result vs line: close to the line: won 129/245 (53%)

Most confident losses in the last 7 days:
- Jakobi Meyers receiving_yards: over 29.5 at 93%, actual 0.0 (proj 66.6); tags side=over, gap=large (20+ pts), venue=away
- Kaelon Black receiving_yards: over 0.5 at 83%, actual 0.0 (proj 4.7); tags side=over, gap=large (20+ pts), venue=away
- Christian McCaffrey rushing_yards: over 46.5 at 81%, actual 39.0 (proj 68.4); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs receiving_yards: over 26.5 at 77%, actual 19.0 (proj 50.1); tags side=over, gap=large (20+ pts), venue=away

## NBA win/loss patterns
### Why we won, why we lost (2026-12-24)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 105/170 (62%); the model claimed 68% on average.
- Last 7 days: 36/57 (63%), claimed 67%.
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
- All tracked: kept 85-92-10P (48.0%), 7 pending/void; blocked 99-113-8P (46.7%), 5 pending/void
- Since pause: kept 67-65-6P (50.8%), 6 pending/void; blocked 66-76-7P (46.5%), 4 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 274

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 0-0, 6 pending/void
- Rated 54.2%+ by A: 0-0
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 0

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 61, "warmup": 59, "latest_fit": {"a": 0.9, "b": -0.05, "n_fit": 59}, "n": 1, "events": 1, "current": {"brier": 0.5751, "log_loss": 1.4204}, "shadow": {"brier": 0.5751, "log_loss": 1.4204}, "vs_current": {"brier_ci": [0.0, 0.0], "log_loss_ci": [0.0, 0.0]}, "line": {"brier": 0.6783, "log_loss": 1.735}, "vs_line": {"brier_ci": [-0.1032, -0.1032], "log_loss_ci": [-0.3147, -0.3147]}, "prospective_n": 1, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 1) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"logged": 946, "
- nba: {"nba_game": {"logged": 170, "warmup": 53, "latest_fit": {"a": 0.5, "b": -0.1, "n_fit": 155}, "n": 117, "events": 117, "current": {"brier": 0.2339, "log_loss": 0.6631}, "shadow": {"brier": 0.2347, "log_loss": 0.6617}, "vs_current": {"brier_ci": [-0.0196, 0.0199], "log_loss_ci": [-0.0518, 0.0458]}, "vs_line": null, "note": "market comparator available on 98/117 rows; promotion needs it on all", "prospective_n": 117, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 117) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used f
