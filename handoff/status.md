# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-27 10:34Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT
- NFL props: CIN @ IND

## Season records

- NBA games: 114-69 (62%), model expected 123.5; TOP tier 39-20
- NFL games (2026): 42-23 (65%), model expected 43.4
- NFL props vs line (2026): 501-504-21 (50%), model expected 609.8

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 242 graded, hit 54.5% vs 54.2% breakeven; KEEP COLLECTING
- NBA availability shadow (N2): 126 graded of 150 needed; Brier 0.2303 vs base 0.236; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 75, "measured": 66, "prob": {"n": 66, "mean": 0.0013, "ci95": [-0.0059, 0.0086], "better": 34, "same": 1, "worse": 31}, "spread_pts": {"n": 66, "mean": 0.0, "ci95": [-0.2823, 0.2823], "better": 14, "same": 35, "worse": 17}, "pending": 9}, "props": {"logged_with_line": 1199,
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2402 graded legs, 1873 graded with fitted weights (decision at 300); latest weights [('2026_16', [0.4, 0.0, 0.1])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-27)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 42/65 (65%); the model claimed 67% on average.
- Last 7 days: 11/18 (61%), claimed 64%.
- Overall correction learned so far: keep 100% of the model's opinion, lean shift -0.15 (positive = toward home).

Patterns (biggest differences first):
- **confidence 50-60%**: 9 of 19 went our way vs 10.7 expected (-1.7, 19 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 27 of 42 went our way vs 28.5 expected (-1.5, 42 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 17 of 24 went our way vs 15.5 expected (+1.5, 24 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 7 went our way vs 4.0 expected (-1.0, 7 games). too few picks or games to judge yet.
- **confidence 70%+**: 16 of 22 went our way vs 17.0 expected (-1.0, 22 games). too few picks or games to judge yet.
- **lean away team**: 19 of 29 went our way vs 19.6 expected (-0.6, 29 games). too few picks or games to judge yet.
- **lean home team**: 23 of 36 went our way vs 23.6 expected (-0.6, 36 games). too few picks or games to judge yet.
- **model vs market 10+ pts**: 7 of 11 went our way vs 6.6 expected (+0.4, 11 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 12/18 (67%)
- closing line: moved against our lean: won 16/23 (70%)
- closing line: moved toward our lean: won 12/21 (57%)

Most confident losses in the last 7 days:
- NE @ KC: lean home at 76%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts
- NO @ TB: lean home at 73%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts
- WAS @ MIN: lean home at 70%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- ATL @ WAS: lean home at 68%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- CIN @ CAR: lean away at 56%; tags lean_venue=away team, conf=50-60%, lean_role=favourite, mkt_gap=within 5 pts

Shadow learner so far: 7 graded picks (pre-kickoff: 7); Brier current 0.2424 vs learner 0.2413. keep in shadow: needs >= 200 graded rows computed before kickoff (has 7) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 502/1008 (50%); the model claimed 61% on average.
- Last 7 days: 174/321 (54%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.20 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 250 of 547 went our way vs 276.7 expected (-26.7, 62 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 247 of 506 went our way vs 264.7 expected (-17.7, 62 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 284 of 580 went our way vs 301.6 expected (-17.6, 53 games). probably noise (fails the multiple-testing check).
- **player's team away**: 247 of 500 went our way vs 260.7 expected (-13.7, 62 games). probably noise (fails the multiple-testing check).
- **model side over**: 236 of 430 went our way vs 248.2 expected (-12.2, 62 games). probably noise (fails the multiple-testing check).
- **model side under**: 266 of 578 went our way vs 276.6 expected (-10.6, 62 games). probably noise (fails the multiple-testing check).
- **player's team home**: 255 of 508 went our way vs 264.1 expected (-9.1, 62 games). probably noise (fails the multiple-testing check).
- **tier NO_BET**: 218 of 428 went our way vs 223.2 expected (-5.2, 48 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 190/392 (48%)
- result vs line: clear: won 166/340 (49%)
- result vs line: close to the line: won 146/276 (53%)

Most confident losses in the last 7 days:
- Jakobi Meyers receiving_yards: over 29.5 at 93%, actual 0.0 (proj 66.6); tags side=over, gap=large (20+ pts), venue=away
- Anthony Gould receptions: under 2.5 at 79%, actual 5.0 (proj 1.7); tags side=under, gap=large (20+ pts), venue=home
- Seth McGowan rushing_yards: over 22.5 at 78%, actual 21.0 (proj 42.4); tags side=over, gap=large (20+ pts), venue=home
- Jahmyr Gibbs receiving_yards: over 26.5 at 77%, actual 19.0 (proj 50.1); tags side=over, gap=large (20+ pts), venue=away

## NBA win/loss patterns
### Why we won, why we lost (2026-12-26)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 108/176 (61%); the model claimed 68% on average.
- Last 7 days: 29/47 (62%), claimed 67%.
- Overall correction learned so far: keep 55% of the model's opinion, lean shift -0.20 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 32 of 44 went our way vs 26.6 expected (+5.4, 44 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 39 of 66 went our way vs 43.7 expected (-4.7, 66 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 34 of 56 went our way vs 29.8 expected (+4.2, 56 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 35 of 54 went our way vs 31.4 expected (+3.6, 54 games). probably noise (fails the multiple-testing check).
- **back-to-back none**: 76 of 132 went our way vs 78.3 expected (-2.3, 132 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 36 of 56 went our way vs 34.0 expected (+2.0, 56 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 97 of 158 went our way vs 95.2 expected (+1.8, 158 games). probably noise (fails the multiple-testing check).
- **lean home team**: 62 of 106 went our way vs 60.3 expected (+1.7, 106 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- UTAH @ NY: lean home at 83%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=TOP
- PHX @ MIN: lean home at 75%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- POR @ BKN: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- PHI @ LAL: lean home at 74%; tags lean_venue=home team, conf=70%+, lean_role=favourite, b2b=none, tier=MODEL
- CHI @ MIA: lean home at 72%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP

Shadow learner so far: 123 graded picks (pre-kickoff: 123); Brier current 0.2369 vs learner 0.2356. keep in shadow: needs >= 200 graded rows computed before kickoff (has 123) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 107-109-11P (49.5%), 34 pending/void; blocked 111-132-9P (45.7%), 65 pending/void
- Since pause: kept 89-82-7P (52.0%), 33 pending/void; blocked 78-95-8P (45.1%), 64 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 344

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 27-20-1P (57.4%), 49 pending/void
- Rated 54.2%+ by A: 15-12 (55.6%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 47; lower bound now 45.6%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 75, "warmup": 59, "latest_fit": {"a": 1.0, "b": -0.15, "n_fit": 65}, "n": 7, "events": 7, "current": {"brier": 0.2424, "log_loss": 0.6878}, "shadow": {"brier": 0.2413, "log_loss": 0.6855}, "vs_current": {"brier_ci": [-0.013, 0.0104], "log_loss_ci": [-0.0287, 0.0231]}, "line": {"brier": 0.2532, "log_loss": 0.7234}, "vs_line": {"brier_ci": [-0.058, 0.0342], "log_loss_ci": [-0.1625, 0.0835]}, "prospective_n": 7, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 7) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"logg
- nba: {"nba_game": {"logged": 183, "warmup": 53, "latest_fit": {"a": 0.55, "b": -0.2, "n_fit": 176}, "n": 123, "events": 123, "current": {"brier": 0.2369, "log_loss": 0.6694}, "shadow": {"brier": 0.2356, "log_loss": 0.6637}, "vs_current": {"brier_ci": [-0.0209, 0.0172], "log_loss_ci": [-0.0536, 0.0394]}, "vs_line": null, "note": "market comparator available on 98/123 rows; promotion needs it on all", "prospective_n": 123, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 123) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used 
