# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-10 13:46Z

Advisory only, no bets placed.

No newly graded picks.

## Season records

- NBA games: 36-23 (61%), model expected 40.9; TOP tier 11-8
- NFL games (2026): 18-11 (62%), model expected 19.6
- NFL props vs line (2026): 180-210-6 (46%), model expected 240.4

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 45 graded, hit 55.6% vs 54.2% breakeven; INTERIM (need 200 graded)
- NBA availability shadow (N2): 9 graded of 150 needed; Brier 0.146 vs base 0.1693; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 29, "measured": 29, "prob": {"n": 29, "mean": 0.0036, "ci95": [-0.0116, 0.0188], "better": 14, "same": 0, "worse": 15}, "spread_pts": {"n": 29, "mean": 0.0862, "ci95": [-0.4976, 0.67], "better": 7, "same": 12, "worse": 10}, "pending": 0}, "props": {"logged_with_line": 406, 
- NBA closing-line value: {"measured_close": 35, "with_pick_price": 27, "advisory_only": true, "mean_clv_prob": -0.0016, "better": 12, "worse": 13, "graded_with_close": 35, "brier_model": 0.2465, "brier_close": 0.229}

## NFL win/loss patterns
### Why we won, why we lost (2026-12-10)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 18/29 (62%); the model claimed 68% on average.
- Last 7 days: 7/13 (54%), claimed 67%.
- Too few graded picks (29) to learn anything yet; learning starts at 50.

Patterns (biggest differences first):
- **confidence 70%+**: 7 of 11 went our way vs 8.5 expected (-1.5, 11 games). too few picks or games to judge yet.
- **lean away team**: 7 of 13 went our way vs 8.4 expected (-1.4, 13 games). too few picks or games to judge yet.
- **lean underdog**: 2 of 5 went our way vs 2.9 expected (-0.9, 5 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 10 of 15 went our way vs 10.8 expected (-0.8, 15 games). too few picks or games to judge yet.
- **lean favourite**: 16 of 24 went our way vs 16.7 expected (-0.7, 24 games). too few picks or games to judge yet.
- **model vs market 10+ pts**: 3 of 6 went our way vs 3.6 expected (-0.6, 6 games). too few picks or games to judge yet.
- **confidence 60-70%**: 7 of 11 went our way vs 7.3 expected (-0.3, 11 games). too few picks or games to judge yet.
- **confidence 50-60%**: 4 of 7 went our way vs 3.8 expected (+0.2, 7 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 5/10 (50%)
- closing line: moved against our lean: won 9/10 (90%)
- closing line: moved toward our lean: won 3/7 (43%)

Most confident losses in the last 7 days:
- CIN @ CLE: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- BUF @ NE: lean away at 74%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- PHI @ ARI: lean away at 67%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- WAS @ TEN: lean away at 63%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- KC @ LA: lean home at 55%; tags lean_venue=home team, conf=50-60%, lean_role=underdog, mkt_gap=5-10 pts

## NFL player props
- All graded: model side won 181/392 (46%); the model claimed 62% on average.
- Last 7 days: 99/209 (47%), claimed 61%.
- Overall correction learned so far: keep 10% of the model's opinion, lean shift +0.25 (positive = toward over).

Patterns (biggest differences first):
- **stat receiving_yards**: 86 of 194 went our way vs 98.0 expected (-12.0, 25 games). probably noise (fails the multiple-testing check).
- **model vs line small (<10 pts)**: 89 of 203 went our way vs 101.0 expected (-12.0, 25 games). probably noise (fails the multiple-testing check).
- **player's team away**: 89 of 197 went our way vs 99.0 expected (-10.0, 25 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 71 of 160 went our way vs 80.8 expected (-9.8, 18 games). probably noise (fails the multiple-testing check).
- **model side over**: 82 of 158 went our way vs 90.6 expected (-8.6, 25 games). probably noise (fails the multiple-testing check).
- **model side under**: 99 of 234 went our way vs 105.5 expected (-6.5, 25 games). probably noise (fails the multiple-testing check).
- **stat receptions**: 33 of 79 went our way vs 38.5 expected (-5.5, 24 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 110 of 232 went our way vs 115.2 expected (-5.2, 20 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 79/166 (48%)
- result vs line: clear: won 54/123 (44%)
- result vs line: close to the line: won 48/103 (47%)

Most confident losses in the last 7 days:
- Chuba Hubbard rushing_yards: over 69.5 at 91%, actual 51.0 (proj 127.8); tags side=over, gap=large (20+ pts), venue=away
- Patrick Mahomes passing_yards: under 245.5 at 85%, actual 315.0 (proj 171.2); tags side=under, gap=large (20+ pts), venue=away
- Jayden Daniels passing_yards: over 190.5 at 79%, actual 0.0 (proj 260.3); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs rushing_yards: over 105.5 at 78%, actual 34.0 (proj 148.9); tags side=over, gap=large (20+ pts), venue=away
- Jonah Coleman rushing_yards: under 77.5 at 78%, actual 90.0 (proj 52.0); tags side=under, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-09)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 36/59 (61%); the model claimed 69% on average.
- Last 7 days: 13/20 (65%), claimed 71%.
- Overall correction learned so far: keep 30% of the model's opinion, lean shift +0.00 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 12 of 17 went our way vs 8.8 expected (+3.2, 17 games). too few picks or games to judge yet.
- **lean favourite**: 35 of 57 went our way vs 32.2 expected (+2.8, 57 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 11 of 16 went our way vs 9.0 expected (+2.0, 16 games). too few picks or games to judge yet.
- **back-to-back none**: 27 of 45 went our way vs 25.2 expected (+1.8, 45 games). probably noise (fails the multiple-testing check).
- **tier MODEL**: 7 of 10 went our way vs 5.4 expected (+1.6, 10 games). too few picks or games to judge yet.
- **tier AGREE**: 12 of 19 went our way vs 10.4 expected (+1.6, 19 games). too few picks or games to judge yet.
- **lean away team**: 12 of 19 went our way vs 10.6 expected (+1.4, 19 games). too few picks or games to judge yet.
- **lean home team**: 24 of 40 went our way vs 22.7 expected (+1.3, 40 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- BKN @ OKC: lean home at 91%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=TOP
- IND @ ATL: lean home at 78%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=yes, tier=AGREE
- NY @ MIL: lean away at 76%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- MEM @ POR: lean home at 69%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=5-10 pts, b2b=none, tier=AGREE
- BOS @ DET: lean home at 54%; tags lean_venue=home team, conf=50-60%, lean_role=underdog, mkt_gap=10+ pts, b2b=none, tier=SPLIT

Shadow learner so far: 6 graded picks (pre-kickoff: 6); Brier current 0.2082 vs learner 0.258. keep in shadow: needs >= 200 graded rows computed before kickoff (has 6) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 18-27-4P (40.0%), 5 pending/void; blocked 33-37-1P (47.1%), 2 pending/void
- Since pause: kept 0-0, 4 pending/void; blocked 0-0, 1 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 0

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 30, "warmup": 30, "latest_fit": {"a": 1.0, "b": 0.0, "n_fit": 29}, "n": 0, "promote": false, "reason": "no graded rows past warmup yet"}, "nfl_prop": {"logged": 418, "warmup": 164, "latest_fit": {"a": 0.1, "b": 0.25, "n_fit": 392}, "n": 228, "events": 14, "current": {"brier": 0.2731, "log_loss": 0.7468}, "shadow": {"brier": 0.2507, "log_loss": 0.6949}, "vs_current": {"brier_ci": [-0.0462, -0.001], "log_loss_ci": [-0.1051, -0.0048]}, "line": {"brier": 0.25, "log_loss": 0.6931}, "vs_line": {"brier_ci": [-0.0082, 0.0106], "log_loss_ci": [-0.0162, 0.0218]}, "prospective_n":
- nba: {"nba_game": {"logged": 59, "warmup": 53, "latest_fit": {"a": 0.25, "b": 0.1, "n_fit": 57}, "n": 6, "events": 6, "current": {"brier": 0.2082, "log_loss": 0.6043}, "shadow": {"brier": 0.258, "log_loss": 0.7094}, "vs_current": {"brier_ci": [-0.033, 0.1257], "log_loss_ci": [-0.0744, 0.2736]}, "line": {"brier": 0.1655, "log_loss": 0.5121}, "vs_line": {"brier_ci": [0.0099, 0.166], "log_loss_ci": [0.0244, 0.3527]}, "prospective_n": 6, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 6) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: 
