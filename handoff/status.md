# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-13 11:14Z

Advisory only, no bets placed.

No newly graded picks.

## Season records

- NBA games: 46-35 (57%), model expected 54.7; TOP tier 14-10
- NFL games (2026): 19-11 (63%), model expected 20.2
- NFL props vs line (2026): 188-217-8 (46%), model expected 249.6

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 51 graded, hit 54.9% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 23 graded of 150 needed; Brier 0.2401 vs base 0.2614; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 30, "measured": 30, "prob": {"n": 30, "mean": 0.0033, "ci95": [-0.0114, 0.018], "better": 14, "same": 0, "worse": 16}, "spread_pts": {"n": 30, "mean": 0.0833, "ci95": [-0.4807, 0.6473], "better": 7, "same": 13, "worse": 10}, "pending": 0}, "props": {"logged_with_line": 423,
- NBA closing-line value: {"measured_close": 51, "with_pick_price": 34, "advisory_only": true, "mean_clv_prob": -0.0003, "better": 16, "worse": 15, "graded_with_close": 49, "brier_model": 0.2668, "brier_close": 0.2484}

## NFL win/loss patterns
### Why we won, why we lost (2026-12-13)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 19/30 (63%); the model claimed 67% on average.
- Last 7 days: 8/13 (62%), claimed 68%.
- Too few graded picks (30) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **confidence 70%+**: 7 of 11 went our way vs 8.5 expected (-1.5, 11 games). too few picks or games to judge yet.
- **lean away team**: 8 of 14 went our way vs 9.0 expected (-1.0, 14 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 10 of 15 went our way vs 10.8 expected (-0.8, 15 games). too few picks or games to judge yet.
- **confidence 50-60%**: 5 of 8 went our way vs 4.4 expected (+0.6, 8 games). too few picks or games to judge yet.
- **lean favourite**: 17 of 25 went our way vs 17.3 expected (-0.3, 25 games). too few picks or games to judge yet.
- **confidence 60-70%**: 7 of 11 went our way vs 7.3 expected (-0.3, 11 games). too few picks or games to judge yet.
- **model vs market 10+ pts**: 4 of 7 went our way vs 4.2 expected (-0.2, 7 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 6/11 (55%)
- closing line: moved against our lean: won 9/10 (90%)
- closing line: moved toward our lean: won 3/7 (43%)

Most confident losses in the last 7 days:
- CIN @ CLE: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- BUF @ NE: lean away at 74%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- PHI @ ARI: lean away at 67%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- WAS @ TEN: lean away at 63%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- JAX @ CHI: lean away at 53%; tags lean_venue=away team, conf=50-60%, lean_role=underdog, mkt_gap=10+ pts

## NFL player props
- All graded: model side won 189/407 (46%); the model claimed 62% on average.
- Last 7 days: 96/207 (46%), claimed 60%.
- Overall correction learned so far: keep 10% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 91 of 209 went our way vs 104.3 expected (-13.3, 26 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 92 of 203 went our way vs 103.1 expected (-11.1, 26 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 74 of 165 went our way vs 83.7 expected (-9.7, 19 games). probably noise (fails the multiple-testing check).
- **player's team away**: 94 of 205 went our way vs 103.7 expected (-9.7, 26 games). probably noise (fails the multiple-testing check).
- **model side under**: 101 of 237 went our way vs 109.8 expected (-8.8, 26 games). probably noise (fails the multiple-testing check).
- **model side over**: 88 of 170 went our way vs 95.4 expected (-7.4, 26 games). probably noise (fails the multiple-testing check).
- **player's team home**: 95 of 202 went our way vs 101.5 expected (-6.5, 26 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 33 of 80 went our way vs 39.5 expected (-6.5, 25 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 83/171 (49%)
- result vs line: clear: won 55/129 (43%)
- result vs line: close to the line: won 51/107 (48%)

Most confident losses in the last 7 days:
- Chuba Hubbard rushing_yards: over 69.5 at 91%, actual 51.0 (proj 127.8); tags side=over, gap=large (20+ pts), venue=away
- Jayden Daniels passing_yards: over 190.5 at 79%, actual 0.0 (proj 260.3); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs rushing_yards: over 105.5 at 78%, actual 34.0 (proj 148.9); tags side=over, gap=large (20+ pts), venue=away
- Jonah Coleman rushing_yards: under 77.5 at 78%, actual 90.0 (proj 52.0); tags side=under, gap=large (20+ pts), venue=home
- Jonah Coleman receiving_yards: over 16.5 at 76%, actual 3.0 (proj 32.7); tags side=over, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-12)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 42/73 (58%); the model claimed 68% on average.
- Last 7 days: 8/18 (44%), claimed 64%.
- Overall correction learned so far: keep 20% of the model's opinion, lean shift +0.05 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 15 of 23 went our way vs 11.8 expected (+3.2, 23 games). too few picks or games to judge yet.
- **lean favourite**: 40 of 68 went our way vs 37.1 expected (+2.9, 68 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 16 of 31 went our way vs 17.8 expected (-1.8, 31 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 14 of 23 went our way vs 12.3 expected (+1.7, 23 games). too few picks or games to judge yet.
- **tier MODEL**: 7 of 10 went our way vs 5.3 expected (+1.7, 10 games). too few picks or games to judge yet.
- **lean away team**: 17 of 30 went our way vs 15.7 expected (+1.3, 30 games). too few picks or games to judge yet.
- **back-to-back yes**: 9 of 14 went our way vs 7.7 expected (+1.3, 14 games). too few picks or games to judge yet.
- **tier AGREE**: 15 of 26 went our way vs 13.9 expected (+1.1, 26 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- MIN @ SAC: lean away at 84%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=TOP
- UTAH @ LAL: lean home at 81%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=AGREE
- CHI @ ORL: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- MEM @ POR: lean home at 69%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=AGREE
- SA @ BOS: lean away at 62%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=AGREE

Shadow learner so far: 20 graded picks (pre-kickoff: 20); Brier current 0.2847 vs learner 0.264. keep in shadow: needs >= 200 graded rows computed before kickoff (has 20) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 20-28-5P (41.7%), 60 pending/void; blocked 33-37-2P (47.1%), 71 pending/void
- Since pause: kept 2-1-1P (66.7%), 59 pending/void; blocked 0-0-1P, 70 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 3

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 43, "warmup": 43, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 30}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 649, "warmup": 164, "latest_fit": {"a": 0.1, "b": 0.2, "n_fit": 407}, "n": 243, "events": 15, "current": {"brier": 0.2712, "log_loss": 0.7424}, "shadow": {"brier": 0.251, "log_loss": 0.6956}, "vs_current": {"brier_ci": [-0.0417, 0.0002], "log_loss_ci": [-0.0963, -0.0017]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0074, 0.0103], "log_loss_ci": [-0.0144, 0.0213]}, "prospective_n": 2
- nba: {"nba_game": {"logged": 81, "warmup": 53, "latest_fit": {"a": 0.2, "b": 0.05, "n_fit": 73}, "n": 20, "events": 20, "current": {"brier": 0.2847, "log_loss": 0.7819}, "shadow": {"brier": 0.264, "log_loss": 0.7217}, "vs_current": {"brier_ci": [-0.0804, 0.0338], "log_loss_ci": [-0.2038, 0.0686]}, "line": {"brier": 0.2563, "log_loss": 0.7093}, "vs_line": {"brier_ci": [-0.0483, 0.0612], "log_loss_ci": [-0.1123, 0.1293]}, "prospective_n": 20, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 20) and 95% CIs below 0 vs current and line"}, "note": "Shado
