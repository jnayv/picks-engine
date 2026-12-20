# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-20 10:29Z

Advisory only, no bets placed.

No newly graded picks.

## Season records

- NBA games: 81-51 (61%), model expected 89.6; TOP tier 26-15
- NFL games (2026): 31-16 (66%), model expected 31.8
- NFL props vs line (2026): 327-357-15 (48%), model expected 417.4

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 128 graded, hit 52.3% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 78 graded of 150 needed; Brier 0.2283 vs base 0.2374; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 47, "measured": 47, "prob": {"n": 47, "mean": 0.0027, "ci95": [-0.0069, 0.0124], "better": 24, "same": 1, "worse": 22}, "spread_pts": {"n": 47, "mean": 0.0319, "ci95": [-0.3336, 0.3975], "better": 10, "same": 24, "worse": 13}, "pending": 0}, "props": {"logged_with_line": 72
- NBA closing-line value: {"measured_close": 104, "with_pick_price": 56, "advisory_only": true, "mean_clv_prob": 0.0027, "better": 26, "worse": 23, "graded_with_close": 103, "brier_model": 0.2438, "brier_close": 0.2326}
- Sharp + our signals (A): 1442 graded legs, 913 graded with fitted weights (decision at 300); latest weights [('2026_15', [0.25, 0.0, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-20)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 31/47 (66%); the model claimed 68% on average.
- Last 7 days: 12/17 (71%), claimed 68%.
- Too few graded picks (47) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **confidence 50-60%**: 6 of 13 went our way vs 7.3 expected (-1.3, 13 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **lean away team**: 13 of 21 went our way vs 13.9 expected (-0.9, 21 games). too few picks or games to judge yet.
- **confidence 60-70%**: 11 of 16 went our way vs 10.4 expected (+0.6, 16 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 21 of 31 went our way vs 21.6 expected (-0.6, 31 games). too few picks or games to judge yet.
- **model vs market 10+ pts**: 4 of 7 went our way vs 4.2 expected (-0.2, 7 games). too few picks or games to judge yet.
- **lean favourite**: 29 of 42 went our way vs 28.9 expected (+0.1, 42 games). probably noise (fails the multiple-testing check).
- **lean home team**: 18 of 26 went our way vs 17.9 expected (+0.1, 26 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 10/16 (62%)
- closing line: moved against our lean: won 12/15 (80%)
- closing line: moved toward our lean: won 8/14 (57%)

Most confident losses in the last 7 days:
- LAC @ LV: lean home at 63%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- HOU @ WAS: lean away at 59%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- IND @ PHI: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- TB @ BAL: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- KC @ CIN: lean away at 57%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts

## NFL player props
- All graded: model side won 328/687 (48%); the model claimed 61% on average.
- Last 7 days: 139/280 (50%), claimed 60%.
- Overall correction learned so far: keep 15% of the model's opinion, lean shift +0.25 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 163 of 367 went our way vs 183.7 expected (-20.7, 43 games). probably noise (fails the multiple-testing check).
- **player's team away**: 159 of 345 went our way vs 176.3 expected (-17.3, 43 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 161 of 342 went our way vs 175.4 expected (-14.4, 43 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 182 of 385 went our way vs 194.7 expected (-12.7, 36 games). probably noise (fails the multiple-testing check).
- **model side under**: 167 of 393 went our way vs 179.1 expected (-12.1, 43 games). probably noise (fails the multiple-testing check).
- **model side over**: 161 of 294 went our way vs 170.2 expected (-9.2, 43 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 146 of 302 went our way vs 154.6 expected (-8.6, 35 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 63 of 138 went our way vs 68.0 expected (-5.0, 41 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 129/271 (48%)
- result vs line: clear: won 104/228 (46%)
- result vs line: close to the line: won 95/188 (51%)

Most confident losses in the last 7 days:
- Kaelon Black receiving_yards: over 0.5 at 83%, actual 0.0 (proj 4.7); tags side=over, gap=large (20+ pts), venue=away
- Emmett Johnson rushing_yards: over 11.5 at 82%, actual 4.0 (proj 48.2); tags side=over, gap=large (20+ pts), venue=away
- Christian McCaffrey rushing_yards: over 46.5 at 81%, actual 39.0 (proj 68.4); tags side=over, gap=large (20+ pts), venue=away
- Dylan Sampson rushing_yards: under 43.5 at 77%, actual 45.0 (proj 29.1); tags side=under, gap=large (20+ pts), venue=home
- Will Shipley rushing_yards: over 12.5 at 75%, actual 0.0 (proj 24.2); tags side=over, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-19)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 78/128 (61%); the model claimed 68% on average.
- Last 7 days: 35/54 (65%), claimed 68%.
- Overall correction learned so far: keep 45% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **confidence 70%+**: 29 of 51 went our way vs 32.8 expected (-3.8, 51 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 24 of 36 went our way vs 20.4 expected (+3.6, 36 games). too few picks or games to judge yet.
- **confidence 50-60%**: 25 of 41 went our way vs 21.7 expected (+3.3, 41 games). probably noise (fails the multiple-testing check).
- **tier AGREE**: 27 of 44 went our way vs 24.8 expected (+2.2, 44 games). probably noise (fails the multiple-testing check).
- **model vs market 5-10 pts**: 19 of 28 went our way vs 16.9 expected (+2.1, 28 games). too few picks or games to judge yet.
- **back-to-back yes**: 16 of 24 went our way vs 14.3 expected (+1.7, 24 games). too few picks or games to judge yet.
- **lean favourite**: 69 of 114 went our way vs 67.4 expected (+1.6, 114 games). probably noise (fails the multiple-testing check).
- **lean home team**: 46 of 77 went our way vs 44.4 expected (+1.6, 77 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- CHI @ SA: lean home at 87%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- BKN @ DET: lean home at 86%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=yes, tier=TOP
- NY @ WSH: lean away at 79%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- HOU @ CHI: lean away at 76%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- SAC @ NO: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP

Shadow learner so far: 75 graded picks (pre-kickoff: 75); Brier current 0.2409 vs learner 0.2413. keep in shadow: needs >= 200 graded rows computed before kickoff (has 75) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 55-74-8P (42.6%), 40 pending/void; blocked 64-81-6P (44.1%), 77 pending/void
- Since pause: kept 37-47-4P (44.0%), 39 pending/void; blocked 31-44-5P (41.3%), 76 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 159

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 59, "warmup": 59, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 47}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 916, "warmup": 164, "latest_fit": {"a": 0.15, "b": 0.25, "n_fit": 687}, "n": 523, "events": 32, "current": {"brier": 0.2652, "log_loss": 0.7276}, "shadow": {"brier": 0.2469, "log_loss": 0.687}, "vs_current": {"brier_ci": [-0.0324, -0.0048], "log_loss_ci": [-0.0705, -0.0115]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0091, 0.0031], "log_loss_ci": [-0.0183, 0.0064]}, "prospective_n"
- nba: {"nba_game": {"logged": 132, "warmup": 53, "latest_fit": {"a": 0.45, "b": -0.1, "n_fit": 128}, "n": 75, "events": 75, "current": {"brier": 0.2409, "log_loss": 0.6807}, "shadow": {"brier": 0.2413, "log_loss": 0.6754}, "vs_current": {"brier_ci": [-0.0272, 0.0259], "log_loss_ci": [-0.0747, 0.057]}, "vs_line": null, "note": "market comparator available on 64/75 rows; promotion needs it on all", "prospective_n": 75, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 75) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for pi
