# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-14 11:52Z

Advisory only, no bets placed.

## Still waiting on results

- NFL props: BUF @ GB, CHI @ MIA, KC @ CIN, LAC @ LV, TB @ BAL, TEN @ DET

## Season records

- NBA games: 50-37 (57%), model expected 59.1; TOP tier 16-11
- NFL games (2026): 27-16 (63%), model expected 28.8
- NFL props vs line (2026): 292-326-14 (47%), model expected 378.2

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 104 graded, hit 52.9% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 33 graded of 150 needed; Brier 0.2271 vs base 0.2426; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 44, "measured": 43, "prob": {"n": 43, "mean": 0.0038, "ci95": [-0.0067, 0.0142], "better": 22, "same": 1, "worse": 20}, "spread_pts": {"n": 43, "mean": 0.0698, "ci95": [-0.3264, 0.466], "better": 10, "same": 22, "worse": 11}, "pending": 1}, "props": {"logged_with_line": 667
- NBA closing-line value: {"measured_close": 61, "with_pick_price": 34, "advisory_only": true, "mean_clv_prob": -0.0003, "better": 16, "worse": 15, "graded_with_close": 58, "brier_model": 0.2533, "brier_close": 0.2385}

## NFL win/loss patterns
### Why we won, why we lost (2026-12-14)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 27/43 (63%); the model claimed 67% on average.
- Last 7 days: 9/14 (64%), claimed 66%.
- Too few graded picks (43) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **model vs market within 5 pts**: 17 of 27 went our way vs 18.6 expected (-1.6, 27 games). too few picks or games to judge yet.
- **confidence 50-60%**: 6 of 13 went our way vs 7.3 expected (-1.3, 13 games). too few picks or games to judge yet.
- **lean away team**: 11 of 19 went our way vs 12.2 expected (-1.2, 19 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **lean favourite**: 25 of 38 went our way vs 25.9 expected (-0.9, 38 games). too few picks or games to judge yet.
- **confidence 70%+**: 11 of 15 went our way vs 11.7 expected (-0.7, 15 games). too few picks or games to judge yet.
- **lean home team**: 16 of 24 went our way vs 16.6 expected (-0.6, 24 games). too few picks or games to judge yet.
- **confidence 60-70%**: 10 of 15 went our way vs 9.8 expected (+0.2, 15 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 9/15 (60%)
- closing line: moved against our lean: won 10/13 (77%)
- closing line: moved toward our lean: won 7/13 (54%)

Most confident losses in the last 7 days:
- LAC @ LV: lean home at 63%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- HOU @ WAS: lean away at 59%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- IND @ PHI: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- TB @ BAL: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- KC @ CIN: lean away at 57%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts

## NFL player props
- All graded: model side won 293/621 (47%); the model claimed 61% on average.
- Last 7 days: 112/229 (49%), claimed 60%.
- Overall correction learned so far: keep 20% of the model's opinion, lean shift +0.25 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 140 of 325 went our way vs 163.2 expected (-23.2, 39 games). probably noise (fails the multiple-testing check).
- **player's team away**: 139 of 309 went our way vs 159.3 expected (-20.3, 39 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 167 of 358 went our way vs 182.8 expected (-15.8, 33 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 144 of 308 went our way vs 159.7 expected (-15.7, 39 games). probably noise (fails the multiple-testing check).
- **model side under**: 152 of 358 went our way vs 165.4 expected (-13.4, 39 games). probably noise (fails the multiple-testing check).
- **model side over**: 141 of 263 went our way vs 153.7 expected (-12.7, 39 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 126 of 263 went our way vs 136.3 expected (-10.3, 31 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 56 of 128 went our way vs 63.7 expected (-7.7, 38 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 117/244 (48%)
- result vs line: clear: won 91/205 (44%)
- result vs line: close to the line: won 85/172 (49%)

Most confident losses in the last 7 days:
- Emmett Johnson rushing_yards: over 11.5 at 82%, actual 4.0 (proj 48.2); tags side=over, gap=large (20+ pts), venue=away
- Dylan Sampson rushing_yards: under 43.5 at 77%, actual 45.0 (proj 29.1); tags side=under, gap=large (20+ pts), venue=home
- Will Shipley rushing_yards: over 12.5 at 75%, actual 0.0 (proj 24.2); tags side=over, gap=large (20+ pts), venue=home
- Travis Etienne rushing_yards: over 48.5 at 74%, actual 22.0 (proj 69.8); tags side=over, gap=large (20+ pts), venue=away
- Josh Jacobs rushing_yards: under 55.5 at 74%, actual 76.0 (proj 39.5); tags side=under, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-13)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 48/83 (58%); the model claimed 68% on average.
- Last 7 days: 14/26 (54%), claimed 64%.
- Overall correction learned so far: keep 30% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **lean favourite**: 46 of 78 went our way vs 43.4 expected (+2.6, 78 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 16 of 25 went our way vs 13.8 expected (+2.2, 25 games). too few picks or games to judge yet.
- **confidence 60-70%**: 14 of 22 went our way vs 12.1 expected (+1.9, 22 games). too few picks or games to judge yet.
- **tier AGREE**: 17 of 28 went our way vs 15.2 expected (+1.8, 28 games). too few picks or games to judge yet.
- **confidence 50-60%**: 16 of 28 went our way vs 14.5 expected (+1.5, 28 games). too few picks or games to judge yet.
- **confidence 70%+**: 18 of 33 went our way vs 19.4 expected (-1.4, 33 games). too few picks or games to judge yet.
- **lean home team**: 27 of 48 went our way vs 25.9 expected (+1.1, 48 games). probably noise (fails the multiple-testing check).
- **tier TOP_MODEL**: 2 of 5 went our way vs 3.0 expected (-1.0, 5 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- MIN @ SAC: lean away at 84%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=TOP
- UTAH @ LAL: lean home at 81%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=AGREE
- CHI @ ORL: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- SA @ BOS: lean away at 62%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=AGREE
- POR @ DAL: lean away at 61%; tags lean_venue=away team, conf=60-70%, lean_role=underdog, mkt_gap=10+ pts, b2b=none, tier=SPLIT

Shadow learner so far: 30 graded picks (pre-kickoff: 30); Brier current 0.2552 vs learner 0.2547. keep in shadow: needs >= 200 graded rows computed before kickoff (has 30) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 45-61-7P (42.5%), 1 pending/void; blocked 59-74-6P (44.4%), 10 pending/void
- Since pause: kept 27-34-3P (44.3%); blocked 26-37-5P (41.3%), 9 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 124

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 44, "warmup": 44, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 43}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 662, "warmup": 164, "latest_fit": {"a": 0.2, "b": 0.25, "n_fit": 621}, "n": 457, "events": 28, "current": {"brier": 0.2644, "log_loss": 0.7258}, "shadow": {"brier": 0.2477, "log_loss": 0.6887}, "vs_current": {"brier_ci": [-0.032, -0.0022], "log_loss_ci": [-0.0702, -0.0057]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0088, 0.0045], "log_loss_ci": [-0.0176, 0.0092]}, "prospective_n":
- nba: {"nba_game": {"logged": 87, "warmup": 53, "latest_fit": {"a": 0.25, "b": -0.1, "n_fit": 81}, "n": 30, "events": 30, "current": {"brier": 0.2552, "log_loss": 0.7123}, "shadow": {"brier": 0.2547, "log_loss": 0.7028}, "vs_current": {"brier_ci": [-0.0457, 0.0404], "log_loss_ci": [-0.1173, 0.0874]}, "vs_line": null, "note": "market comparator available on 24/30 rows; promotion needs it on all", "prospective_n": 30, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 30) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for pic
