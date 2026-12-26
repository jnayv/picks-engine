# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-26 10:31Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 108-67 (62%), model expected 118.6; TOP tier 39-20
- NFL games (2026): 41-22 (65%), model expected 42.0
- NFL props vs line (2026): 488-479-21 (50%), model expected 587.1

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 230 graded, hit 53.9% vs 54.2% breakeven; KEEP COLLECTING
- NBA availability shadow (N2): 122 graded of 150 needed; Brier 0.2252 vs base 0.2307; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 66, "measured": 64, "prob": {"n": 64, "mean": 0.0015, "ci95": [-0.0059, 0.009], "better": 33, "same": 1, "worse": 30}, "spread_pts": {"n": 64, "mean": -0.0156, "ci95": [-0.3052, 0.2739], "better": 13, "same": 34, "worse": 17}, "pending": 2}, "props": {"logged_with_line": 10
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2274 graded legs, 1745 graded with fitted weights (decision at 300); latest weights [('2026_16', [0.4, 0.0, 0.1])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-26)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 41/63 (65%); the model claimed 67% on average.
- Last 7 days: 12/18 (67%), claimed 65%.
- Overall correction learned so far: keep 105% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 9 of 19 went our way vs 10.7 expected (-1.7, 19 games). too few picks or games to judge yet.
- **confidence 60-70%**: 16 of 22 went our way vs 14.4 expected (+1.6, 22 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 27 of 41 went our way vs 28.3 expected (-1.3, 41 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 16 of 22 went our way vs 17.2 expected (-1.2, 22 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 7 went our way vs 4.0 expected (-1.0, 7 games). too few picks or games to judge yet.
- **lean away team**: 18 of 28 went our way vs 18.8 expected (-0.8, 28 games). too few picks or games to judge yet.
- **lean home team**: 23 of 35 went our way vs 23.6 expected (-0.6, 35 games). too few picks or games to judge yet.
- **lean favourite**: 38 of 56 went our way vs 38.4 expected (-0.4, 56 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 12/18 (67%)
- closing line: moved against our lean: won 16/22 (73%)
- closing line: moved toward our lean: won 11/20 (55%)

Most confident losses in the last 7 days:
- NE @ KC: lean home at 76%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts
- NO @ TB: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- ATL @ WAS: lean home at 68%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- CIN @ CAR: lean away at 56%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts
- DET @ MIN: lean home at 55%; tags lean_venue=home team, conf=50-60%, lean_role=favourite, mkt_gap=10+ pts

Shadow learner so far: 5 graded picks (pre-kickoff: 5); Brier current 0.2111 vs learner 0.2173. keep in shadow: needs >= 200 graded rows computed before kickoff (has 5) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 489/970 (50%); the model claimed 61% on average.
- Last 7 days: 179/317 (56%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 245 of 528 went our way vs 267.3 expected (-22.3, 60 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 242 of 489 went our way vs 256.1 expected (-14.1, 60 games). probably noise (fails the multiple-testing check).
- **player's team away**: 239 of 482 went our way vs 251.9 expected (-12.9, 60 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 277 of 556 went our way vs 289.1 expected (-12.1, 51 games). probably noise (fails the multiple-testing check).
- **model side over**: 232 of 418 went our way vs 241.3 expected (-9.3, 60 games). probably noise (fails the multiple-testing check).
- **model side under**: 257 of 552 went our way vs 264.3 expected (-7.3, 60 games). probably noise (fails the multiple-testing check).
- **model vs line medium (10-20 pts)**: 172 of 317 went our way vs 167.2 expected (+4.8, 60 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 212 of 414 went our way vs 216.4 expected (-4.4, 47 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 184/374 (49%)
- result vs line: clear: won 162/331 (49%)
- result vs line: close to the line: won 143/265 (54%)

Most confident losses in the last 7 days:
- Jakobi Meyers receiving_yards: over 29.5 at 93%, actual 0.0 (proj 66.6); tags side=over, gap=large (20+ pts), venue=away
- Jahmyr Gibbs receiving_yards: over 26.5 at 77%, actual 19.0 (proj 50.1); tags side=over, gap=large (20+ pts), venue=away
- Travis Etienne receiving_yards: over 9.5 at 76%, actual 8.0 (proj 20.6); tags side=over, gap=large (20+ pts), venue=away
- Geno Smith passing_yards: under 229.5 at 76%, actual 261.0 (proj 191.1); tags side=under, gap=large (20+ pts), venue=away

## NBA win/loss patterns
### Why we won, why we lost (2026-12-25)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 107/172 (62%); the model claimed 68% on average.
- Last 7 days: 36/56 (64%), claimed 68%.
- Overall correction learned so far: keep 55% of the model's opinion, lean shift -0.15 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 32 of 44 went our way vs 26.7 expected (+5.3, 44 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 39 of 65 went our way vs 43.4 expected (-4.4, 65 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 33 of 54 went our way vs 28.8 expected (+4.2, 54 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 35 of 53 went our way vs 30.8 expected (+4.2, 53 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 96 of 154 went our way vs 93.3 expected (+2.7, 154 games). probably noise (fails the multiple-testing check).
- **lean away team**: 45 of 68 went our way vs 42.5 expected (+2.5, 68 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 36 of 56 went our way vs 34.0 expected (+2.0, 56 games). probably noise (fails the multiple-testing check).
- **tier MODEL**: 18 of 29 went our way vs 16.2 expected (+1.8, 29 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- CHI @ SA: lean home at 87%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- UTAH @ NY: lean home at 83%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=TOP
- NY @ WSH: lean away at 79%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- PHX @ MIN: lean home at 75%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- POR @ BKN: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP

Shadow learner so far: 119 graded picks (pre-kickoff: 119); Brier current 0.2319 vs learner 0.2334. keep in shadow: needs >= 200 graded rows computed before kickoff (has 119) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 102-101-11P (50.2%), 13 pending/void; blocked 107-123-9P (46.5%), 20 pending/void
- Since pause: kept 84-74-7P (53.2%), 12 pending/void; blocked 74-86-8P (46.2%), 19 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 318

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 17-11-1P (60.7%), 18 pending/void
- Rated 54.2%+ by A: 9-5 (64.3%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 28; lower bound now 45.5%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 66, "warmup": 59, "latest_fit": {"a": 1.05, "b": -0.1, "n_fit": 63}, "n": 5, "events": 5, "current": {"brier": 0.2111, "log_loss": 0.6237}, "shadow": {"brier": 0.2173, "log_loss": 0.6376}, "vs_current": {"brier_ci": [-0.0055, 0.0173], "log_loss_ci": [-0.0116, 0.0384]}, "line": {"brier": 0.2333, "log_loss": 0.6885}, "vs_line": {"brier_ci": [-0.0644, 0.0245], "log_loss_ci": [-0.1942, 0.0596]}, "prospective_n": 5, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 5) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"lo
- nba: {"nba_game": {"logged": 175, "warmup": 53, "latest_fit": {"a": 0.55, "b": -0.2, "n_fit": 171}, "n": 119, "events": 119, "current": {"brier": 0.2319, "log_loss": 0.6588}, "shadow": {"brier": 0.2334, "log_loss": 0.6591}, "vs_current": {"brier_ci": [-0.0182, 0.0206], "log_loss_ci": [-0.0475, 0.0465]}, "vs_line": null, "note": "market comparator available on 98/119 rows; promotion needs it on all", "prospective_n": 119, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 119) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used 
