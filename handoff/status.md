# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-16 10:44Z

Advisory only, no bets placed.

No newly graded picks.

## Season records

- NBA games: 59-41 (59%), model expected 68.1; TOP tier 20-12
- NFL games (2026): 28-16 (64%), model expected 29.5
- NFL props vs line (2026): 299-335-14 (47%), model expected 387.7

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 111 graded, hit 54.0% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 48 graded of 150 needed; Brier 0.2238 vs base 0.2366; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 44, "measured": 44, "prob": {"n": 44, "mean": 0.0033, "ci95": [-0.0069, 0.0135], "better": 22, "same": 1, "worse": 21}, "spread_pts": {"n": 44, "mean": 0.0568, "ci95": [-0.3311, 0.4447], "better": 10, "same": 22, "worse": 12}, "pending": 0}, "props": {"logged_with_line": 66
- NBA closing-line value: {"measured_close": 73, "with_pick_price": 37, "advisory_only": true, "mean_clv_prob": 0.0009, "better": 19, "worse": 15, "graded_with_close": 73, "brier_model": 0.2474, "brier_close": 0.2348}
- Sharp + our signals (A): 1256 graded legs, 727 graded with fitted weights (decision at 300); latest weights [('2026_14', [0.1, 0.0, 0.0])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-16)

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
### Why we won, why we lost (2026-12-15)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 58/98 (59%); the model claimed 68% on average.
- Last 7 days: 24/41 (59%), claimed 66%.
- Overall correction learned so far: keep 35% of the model's opinion, lean shift +0.00 (positive = toward home).

Patterns (biggest differences first):
- **confidence 60-70%**: 17 of 26 went our way vs 14.4 expected (+2.6, 26 games). too few picks or games to judge yet.
- **lean favourite**: 53 of 89 went our way vs 51.1 expected (+1.9, 89 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 23 of 40 went our way vs 24.8 expected (-1.8, 40 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 17 of 27 went our way vs 15.2 expected (+1.8, 27 games). too few picks or games to judge yet.
- **tier AGREE**: 17 of 28 went our way vs 15.5 expected (+1.5, 28 games). too few picks or games to judge yet.
- **confidence 50-60%**: 18 of 32 went our way vs 16.7 expected (+1.3, 32 games). too few picks or games to judge yet.
- **back-to-back yes**: 13 of 20 went our way vs 11.8 expected (+1.2, 20 games). too few picks or games to judge yet.
- **lean away team**: 24 of 41 went our way vs 22.9 expected (+1.1, 41 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- BKN @ DET: lean home at 86%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=yes, tier=TOP
- MIN @ SAC: lean away at 84%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=TOP
- UTAH @ LAL: lean home at 81%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=AGREE
- HOU @ CHI: lean away at 76%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- CHI @ ORL: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP

Shadow learner so far: 45 graded picks (pre-kickoff: 45); Brier current 0.2449 vs learner 0.2479. keep in shadow: needs >= 200 graded rows computed before kickoff (has 45) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 46-62-7P (42.6%), 1 pending/void; blocked 61-77-6P (44.2%), 3 pending/void
- Since pause: kept 28-35-3P (44.4%); blocked 28-40-5P (41.2%), 2 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 131

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 44, "warmup": 44, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 43}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 662, "warmup": 164, "latest_fit": {"a": 0.2, "b": 0.25, "n_fit": 621}, "n": 473, "events": 29, "current": {"brier": 0.2652, "log_loss": 0.7273}, "shadow": {"brier": 0.2479, "log_loss": 0.6892}, "vs_current": {"brier_ci": [-0.0318, -0.0031], "log_loss_ci": [-0.0695, -0.0076]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0085, 0.0048], "log_loss_ci": [-0.0169, 0.0099]}, "prospective_n"
- nba: {"nba_game": {"logged": 100, "warmup": 53, "latest_fit": {"a": 0.35, "b": 0.0, "n_fit": 98}, "n": 45, "events": 45, "current": {"brier": 0.2449, "log_loss": 0.691}, "shadow": {"brier": 0.2479, "log_loss": 0.6891}, "vs_current": {"brier_ci": [-0.0363, 0.0392], "log_loss_ci": [-0.0993, 0.085]}, "vs_line": null, "note": "market comparator available on 34/45 rows; promotion needs it on all", "prospective_n": 45, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 45) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for picks
