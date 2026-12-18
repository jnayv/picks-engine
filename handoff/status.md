# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-18 10:39Z

Advisory only, no bets placed.

## Still waiting on results

- NFL props: SF @ LAC

## Season records

- NBA games: 71-45 (61%), model expected 78.8; TOP tier 24-12
- NFL games (2026): 29-16 (64%), model expected 30.3
- NFL props vs line (2026): 309-341-15 (48%), model expected 397.7

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 119 graded, hit 55.5% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 63 graded of 150 needed; Brier 0.2183 vs base 0.2293; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 45, "measured": 45, "prob": {"n": 45, "mean": 0.0027, "ci95": [-0.0074, 0.0127], "better": 22, "same": 1, "worse": 22}, "spread_pts": {"n": 45, "mean": 0.0333, "ci95": [-0.3486, 0.4153], "better": 10, "same": 22, "worse": 13}, "pending": 0}, "props": {"logged_with_line": 68
- NBA closing-line value: {"measured_close": 88, "with_pick_price": 46, "advisory_only": true, "mean_clv_prob": 0.0031, "better": 23, "worse": 19, "graded_with_close": 88, "brier_model": 0.2398, "brier_close": 0.2252}
- Sharp + our signals (A): 1324 graded legs, 795 graded with fitted weights (decision at 300); latest weights [('2026_15', [0.25, 0.0, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-18)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 29/45 (64%); the model claimed 67% on average.
- Last 7 days: 10/15 (67%), claimed 67%.
- Too few graded picks (45) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **confidence 50-60%**: 6 of 13 went our way vs 7.3 expected (-1.3, 13 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 19 of 29 went our way vs 20.1 expected (-1.1, 29 games). too few picks or games to judge yet.
- **lean away team**: 12 of 20 went our way vs 13.0 expected (-1.0, 20 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **lean favourite**: 27 of 40 went our way vs 27.4 expected (-0.4, 40 games). probably noise (fails the multiple-testing check).
- **lean home team**: 17 of 25 went our way vs 17.3 expected (-0.3, 25 games). too few picks or games to judge yet.
- **confidence 70%+**: 13 of 17 went our way vs 13.2 expected (-0.2, 17 games). too few picks or games to judge yet.
- **confidence 60-70%**: 10 of 15 went our way vs 9.8 expected (+0.2, 15 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 9/15 (60%)
- closing line: moved against our lean: won 12/15 (80%)
- closing line: moved toward our lean: won 7/13 (54%)

Most confident losses in the last 7 days:
- LAC @ LV: lean home at 63%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- HOU @ WAS: lean away at 59%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- IND @ PHI: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- TB @ BAL: lean home at 58%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- KC @ CIN: lean away at 57%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts

## NFL player props
- All graded: model side won 310/653 (47%); the model claimed 61% on average.
- Last 7 days: 121/246 (49%), claimed 60%.
- Overall correction learned so far: keep 15% of the model's opinion, lean shift +0.25 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 150 of 343 went our way vs 171.8 expected (-21.8, 41 games). probably noise (fails the multiple-testing check).
- **player's team away**: 151 of 327 went our way vs 167.0 expected (-16.0, 41 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 172 of 369 went our way vs 186.5 expected (-14.5, 34 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 153 of 325 went our way vs 166.9 expected (-13.9, 41 games). probably noise (fails the multiple-testing check).
- **model side over**: 151 of 280 went our way vs 162.1 expected (-11.1, 41 games). probably noise (fails the multiple-testing check).
- **model side under**: 159 of 373 went our way vs 170.1 expected (-11.1, 41 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 138 of 284 went our way vs 145.7 expected (-7.7, 33 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 58 of 132 went our way vs 65.0 expected (-7.0, 39 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 121/256 (47%)
- result vs line: clear: won 98/217 (45%)
- result vs line: close to the line: won 91/180 (51%)

Most confident losses in the last 7 days:
- Kaelon Black receiving_yards: over 0.5 at 83%, actual 0.0 (proj 4.7); tags side=over, gap=large (20+ pts), venue=away
- Emmett Johnson rushing_yards: over 11.5 at 82%, actual 4.0 (proj 48.2); tags side=over, gap=large (20+ pts), venue=away
- Christian McCaffrey rushing_yards: over 46.5 at 81%, actual 39.0 (proj 68.4); tags side=over, gap=large (20+ pts), venue=away
- Dylan Sampson rushing_yards: under 43.5 at 77%, actual 45.0 (proj 29.1); tags side=under, gap=large (20+ pts), venue=home
- Will Shipley rushing_yards: over 12.5 at 75%, actual 0.0 (proj 24.2); tags side=over, gap=large (20+ pts), venue=home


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
- All tracked: kept 48-65-8P (42.5%), 2 pending/void; blocked 63-78-6P (44.7%), 3 pending/void
- Since pause: kept 30-38-4P (44.1%), 1 pending/void; blocked 30-41-5P (42.3%), 2 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 139

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 45, "warmup": 45, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 44}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 681, "warmup": 164, "latest_fit": {"a": 0.15, "b": 0.25, "n_fit": 637}, "n": 489, "events": 30, "current": {"brier": 0.2661, "log_loss": 0.7299}, "shadow": {"brier": 0.2478, "log_loss": 0.6888}, "vs_current": {"brier_ci": [-0.033, -0.0041], "log_loss_ci": [-0.0731, -0.0105]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0085, 0.0042], "log_loss_ci": [-0.017, 0.0086]}, "prospective_n":
- nba: {"nba_game": {"logged": 116, "warmup": 53, "latest_fit": {"a": 0.45, "b": -0.05, "n_fit": 113}, "n": 60, "events": 60, "current": {"brier": 0.2344, "log_loss": 0.6633}, "shadow": {"brier": 0.2393, "log_loss": 0.671}, "vs_current": {"brier_ci": [-0.0269, 0.0345], "log_loss_ci": [-0.0713, 0.0796]}, "vs_line": null, "note": "market comparator available on 49/60 rows; promotion needs it on all", "prospective_n": 60, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 60) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for p
