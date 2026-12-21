# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-21 10:50Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT
- NFL props: IND @ TEN, MIA @ GB

## Season records

- NBA games: 88-54 (62%), model expected 96.2; TOP tier 29-16
- NFL games (2026): 37-21 (64%), model expected 38.7
- NFL props vs line (2026): 439-439-19 (50%), model expected 533.5

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 182 graded, hit 52.8% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 83 graded of 150 needed; Brier 0.2268 vs base 0.2334; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 60, "measured": 59, "prob": {"n": 59, "mean": 0.0021, "ci95": [-0.0059, 0.0101], "better": 31, "same": 1, "worse": 27}, "spread_pts": {"n": 59, "mean": -0.0085, "ci95": [-0.3223, 0.3054], "better": 13, "same": 30, "worse": 16}, "pending": 1}, "props": {"logged_with_line": 9
- NBA closing-line value: {"measured_close": 111, "with_pick_price": 56, "advisory_only": true, "mean_clv_prob": 0.0027, "better": 26, "worse": 23, "graded_with_close": 107, "brier_model": 0.2418, "brier_close": 0.2327}
- Sharp + our signals (A): 1942 graded legs, 1413 graded with fitted weights (decision at 300); latest weights [('2026_15', [0.25, 0.0, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-21)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 37/58 (64%); the model claimed 67% on average.
- Last 7 days: 10/15 (67%), claimed 66%.
- Overall correction learned so far: keep 100% of the model's opinion, lean shift +0.00 (positive = toward home).

Patterns (biggest differences first):
- **model vs market within 5 pts**: 25 of 39 went our way vs 26.8 expected (-1.8, 39 games). too few picks or games to judge yet.
- **confidence 50-60%**: 9 of 19 went our way vs 10.5 expected (-1.5, 19 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 7 went our way vs 4.0 expected (-1.0, 7 games). too few picks or games to judge yet.
- **lean home team**: 21 of 32 went our way vs 21.9 expected (-0.9, 32 games). too few picks or games to judge yet.
- **lean away team**: 16 of 26 went our way vs 16.8 expected (-0.8, 26 games). too few picks or games to judge yet.
- **lean favourite**: 34 of 51 went our way vs 34.7 expected (-0.7, 51 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 16 of 21 went our way vs 16.4 expected (-0.4, 21 games). too few picks or games to judge yet.
- **confidence 60-70%**: 12 of 18 went our way vs 11.8 expected (+0.2, 18 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 11/17 (65%)
- closing line: moved against our lean: won 14/20 (70%)
- closing line: moved toward our lean: won 11/19 (58%)

Most confident losses in the last 7 days:
- NO @ TB: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- ATL @ WAS: lean home at 68%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- CIN @ CAR: lean away at 56%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- DET @ MIN: lean home at 55%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=10+ pts
- IND @ TEN: lean away at 50%; tags lean_venue=away team, conf=50-60%, lean_role=underdog, mkt_gap=within 5 pts

## NFL player props
- All graded: model side won 440/881 (50%); the model claimed 61% on average.
- Last 7 days: 147/257 (57%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 221 of 482 went our way vs 244.2 expected (-23.2, 55 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 216 of 444 went our way vs 232.7 expected (-16.7, 55 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 248 of 501 went our way vs 260.7 expected (-12.7, 47 games). probably noise (fails the multiple-testing check).
- **player's team away**: 218 of 440 went our way vs 230.3 expected (-12.3, 55 games). probably noise (fails the multiple-testing check).
- **model side under**: 229 of 500 went our way vs 239.5 expected (-10.5, 55 games). probably noise (fails the multiple-testing check).
- **model side over**: 211 of 381 went our way vs 220.0 expected (-9.0, 55 games). probably noise (fails the multiple-testing check).
- **player's team home**: 222 of 441 went our way vs 229.2 expected (-7.2, 55 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 192 of 380 went our way vs 198.7 expected (-6.7, 44 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 167/342 (49%)
- result vs line: clear: won 145/296 (49%)
- result vs line: close to the line: won 128/243 (53%)

Most confident losses in the last 7 days:
- Jakobi Meyers receiving_yards: over 29.5 at 93%, actual 0.0 (proj 66.6); tags side=over, gap=large (20+ pts), venue=away
- Kaelon Black receiving_yards: over 0.5 at 83%, actual 0.0 (proj 4.7); tags side=over, gap=large (20+ pts), venue=away
- Christian McCaffrey rushing_yards: over 46.5 at 81%, actual 39.0 (proj 68.4); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs receiving_yards: over 26.5 at 77%, actual 19.0 (proj 50.1); tags side=over, gap=large (20+ pts), venue=away
- Travis Etienne receiving_yards: over 9.5 at 76%, actual 8.0 (proj 20.6); tags side=over, gap=large (20+ pts), venue=away


## NBA win/loss patterns
### Why we won, why we lost (2026-12-20)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 82/133 (62%); the model claimed 68% on average.
- Last 7 days: 34/48 (71%), claimed 68%.
- Overall correction learned so far: keep 45% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **confidence 60-70%**: 26 of 38 went our way vs 21.5 expected (+4.5, 38 games). too few picks or games to judge yet.
- **confidence 70%+**: 29 of 51 went our way vs 32.8 expected (-3.8, 51 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 27 of 44 went our way vs 23.2 expected (+3.8, 44 games). probably noise (fails the multiple-testing check).
- **tier AGREE**: 29 of 46 went our way vs 25.9 expected (+3.1, 46 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 73 of 119 went our way vs 70.0 expected (+3.0, 119 games). probably noise (fails the multiple-testing check).
- **model vs market 5-10 pts**: 20 of 29 went our way vs 17.4 expected (+2.6, 29 games). too few picks or games to judge yet.
- **back-to-back yes**: 19 of 28 went our way vs 16.5 expected (+2.5, 28 games). too few picks or games to judge yet.
- **lean home team**: 49 of 81 went our way vs 46.5 expected (+2.5, 81 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- CHI @ SA: lean home at 87%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- BKN @ DET: lean home at 86%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=yes, tier=TOP
- NY @ WSH: lean away at 79%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- SAC @ NO: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- PHX @ DET: lean home at 72%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=AGREE

Shadow learner so far: 80 graded picks (pre-kickoff: 80); Brier current 0.2368 vs learner 0.2396. keep in shadow: needs >= 200 graded rows computed before kickoff (has 80) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 82-88-10P (48.2%), 9 pending/void; blocked 99-112-8P (46.9%), 4 pending/void
- Since pause: kept 64-61-6P (51.2%), 8 pending/void; blocked 66-75-7P (46.8%), 3 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 266

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 60, "warmup": 59, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 58}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 932, "warmup": 164, "latest_fit": {"a": 0.25, "b": 0.2, "n_fit": 881}, "n": 717, "events": 44, "current": {"brier": 0.2582, "log_loss": 0.7132}, "shadow": {"brier": 0.2481, "log_loss": 0.6894}, "vs_current": {"brier_ci": [-0.0213, 0.0005], "log_loss_ci": [-0.0481, -0.0008]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.007, 0.0035], "log_loss_ci": [-0.014, 0.0072]}, "prospective_n": 6
- nba: {"nba_game": {"logged": 142, "warmup": 53, "latest_fit": {"a": 0.45, "b": -0.1, "n_fit": 132}, "n": 80, "events": 80, "current": {"brier": 0.2368, "log_loss": 0.6717}, "shadow": {"brier": 0.2396, "log_loss": 0.6722}, "vs_current": {"brier_ci": [-0.0237, 0.0276], "log_loss_ci": [-0.0655, 0.0606]}, "vs_line": null, "note": "market comparator available on 66/80 rows; promotion needs it on all", "prospective_n": 80, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 80) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for p
