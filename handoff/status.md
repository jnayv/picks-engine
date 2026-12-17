# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-17 14:22Z

Advisory only, no bets placed.

No newly graded picks.

## Season records

- NBA games: 69-44 (61%), model expected 77.0; TOP tier 23-12
- NFL games (2026): 28-16 (64%), model expected 29.5
- NFL props vs line (2026): 299-335-14 (47%), model expected 387.7

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 111 graded, hit 54.0% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 63 graded of 150 needed; Brier 0.2183 vs base 0.2293; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 44, "measured": 44, "prob": {"n": 44, "mean": 0.0033, "ci95": [-0.0069, 0.0135], "better": 22, "same": 1, "worse": 21}, "spread_pts": {"n": 44, "mean": 0.0568, "ci95": [-0.3311, 0.4447], "better": 10, "same": 22, "worse": 12}, "pending": 0}, "props": {"logged_with_line": 66
- NBA closing-line value: {"measured_close": 88, "with_pick_price": 46, "advisory_only": true, "mean_clv_prob": 0.0031, "better": 23, "worse": 19, "graded_with_close": 88, "brier_model": 0.2398, "brier_close": 0.2252}
- Sharp + our signals (A): 1256 graded legs, 727 graded with fitted weights (decision at 300); latest weights [('2026_15', [0.25, 0.0, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-17)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 28/44 (64%); the model claimed 67% on average.
- Last 7 days: 10/15 (67%), claimed 66%.
- Too few graded picks (44) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **confidence 50-60%**: 6 of 13 went our way vs 7.3 expected (-1.3, 13 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 18 of 28 went our way vs 19.3 expected (-1.3, 28 games). too few picks or games to judge yet.
- **lean away team**: 11 of 19 went our way vs 12.2 expected (-1.2, 19 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **lean favourite**: 26 of 39 went our way vs 26.6 expected (-0.6, 39 games). too few picks or games to judge yet.
- **confidence 70%+**: 12 of 16 went our way vs 12.4 expected (-0.4, 16 games). too few picks or games to judge yet.
- **lean home team**: 17 of 25 went our way vs 17.3 expected (-0.3, 25 games). too few picks or games to judge yet.
- **confidence 60-70%**: 10 of 15 went our way vs 9.8 expected (+0.2, 15 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 9/15 (60%)
- closing line: moved against our lean: won 11/14 (79%)
- closing line: moved toward our lean: won 7/13 (54%)

Most confident losses in the last 7 days:
- LAC @ LV: lean home at 63%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- HOU @ WAS: lean away at 59%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- IND @ PHI: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- TB @ BAL: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- KC @ CIN: lean away at 57%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts

## NFL player props
- All graded: model side won 300/637 (47%); the model claimed 61% on average.
- Last 7 days: 119/245 (49%), claimed 60%.
- Overall correction learned so far: keep 15% of the model's opinion, lean shift +0.25 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 144 of 335 went our way vs 167.6 expected (-23.6, 40 games). probably noise (fails the multiple-testing check).
- **player's team away**: 145 of 317 went our way vs 161.6 expected (-16.6, 40 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 148 of 317 went our way vs 162.8 expected (-14.8, 40 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 172 of 369 went our way vs 186.5 expected (-14.5, 34 games). probably noise (fails the multiple-testing check).
- **model side over**: 145 of 272 went our way vs 157.4 expected (-12.4, 40 games). probably noise (fails the multiple-testing check).
- **model side under**: 155 of 365 went our way vs 166.4 expected (-11.4, 40 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 128 of 268 went our way vs 137.4 expected (-9.4, 32 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 56 of 129 went our way vs 63.5 expected (-7.5, 38 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 120/253 (47%)
- result vs line: clear: won 93/209 (44%)
- result vs line: close to the line: won 87/175 (50%)

Most confident losses in the last 7 days:
- Emmett Johnson rushing_yards: over 11.5 at 82%, actual 4.0 (proj 48.2); tags side=over, gap=large (20+ pts), venue=away
- Dylan Sampson rushing_yards: under 43.5 at 77%, actual 45.0 (proj 29.1); tags side=under, gap=large (20+ pts), venue=home
- Will Shipley rushing_yards: over 12.5 at 75%, actual 0.0 (proj 24.2); tags side=over, gap=large (20+ pts), venue=home
- Travis Etienne rushing_yards: over 48.5 at 74%, actual 22.0 (proj 69.8); tags side=over, gap=large (20+ pts), venue=away
- Josh Jacobs rushing_yards: under 55.5 at 74%, actual 76.0 (proj 39.5); tags side=under, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-17)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 69/113 (61%); the model claimed 68% on average.
- Last 7 days: 33/54 (61%), claimed 67%.
- Overall correction learned so far: keep 45% of the model's opinion, lean shift -0.05 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 23 of 37 went our way vs 19.5 expected (+3.5, 37 games). too few picks or games to judge yet.
- **confidence 70%+**: 28 of 47 went our way vs 30.4 expected (-2.4, 47 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 21 of 32 went our way vs 18.7 expected (+2.3, 32 games). too few picks or games to judge yet.
- **back-to-back none**: 55 of 91 went our way vs 53.1 expected (+1.9, 91 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 61 of 100 went our way vs 59.4 expected (+1.6, 100 games). probably noise (fails the multiple-testing check).
- **lean away team**: 28 of 45 went our way vs 26.4 expected (+1.6, 45 games). probably noise (fails the multiple-testing check).
- **tier AGREE**: 22 of 36 went our way vs 20.4 expected (+1.6, 36 games). too few picks or games to judge yet.
- **confidence 60-70%**: 18 of 29 went our way vs 16.5 expected (+1.5, 29 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- BKN @ DET: lean home at 86%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=yes, tier=TOP
- MIN @ SAC: lean away at 84%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=TOP
- UTAH @ LAL: lean home at 81%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=AGREE
- HOU @ CHI: lean away at 76%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- CHI @ ORL: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP

Shadow learner so far: 60 graded picks (pre-kickoff: 60); Brier current 0.2344 vs learner 0.2393. keep in shadow: needs >= 200 graded rows computed before kickoff (has 60) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 46-62-7P (42.6%), 6 pending/void; blocked 61-77-6P (44.2%), 8 pending/void
- Since pause: kept 28-35-3P (44.4%), 5 pending/void; blocked 28-40-5P (41.2%), 7 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 131

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 45, "warmup": 45, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 44}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 681, "warmup": 164, "latest_fit": {"a": 0.15, "b": 0.25, "n_fit": 637}, "n": 473, "events": 29, "current": {"brier": 0.2652, "log_loss": 0.7273}, "shadow": {"brier": 0.2479, "log_loss": 0.6892}, "vs_current": {"brier_ci": [-0.0318, -0.0031], "log_loss_ci": [-0.0695, -0.0076]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0085, 0.0048], "log_loss_ci": [-0.0169, 0.0099]}, "prospective_n
- nba: {"nba_game": {"logged": 113, "warmup": 53, "latest_fit": {"a": 0.4, "b": -0.05, "n_fit": 100}, "n": 60, "events": 60, "current": {"brier": 0.2344, "log_loss": 0.6633}, "shadow": {"brier": 0.2393, "log_loss": 0.671}, "vs_current": {"brier_ci": [-0.0269, 0.0345], "log_loss_ci": [-0.0713, 0.0796]}, "vs_line": null, "note": "market comparator available on 49/60 rows; promotion needs it on all", "prospective_n": 60, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 60) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for pi
