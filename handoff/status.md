# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-28 14:32Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 122-73 (63%), model expected 131.6; TOP tier 41-20
- NFL games (2026): 49-25 (66%), model expected 48.8
- NFL props vs line (2026): 582-568-24 (51%), model expected 697.0

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 281 graded, hit 53.0% vs 54.2% breakeven; KEEP COLLECTING
- NBA availability shadow (N2): 145 graded of 150 needed; Brier 0.2266 vs base 0.2293; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 76, "measured": 75, "prob": {"n": 75, "mean": 0.0007, "ci95": [-0.006, 0.0073], "better": 38, "same": 1, "worse": 36}, "spread_pts": {"n": 75, "mean": -0.0267, "ci95": [-0.2796, 0.2263], "better": 16, "same": 38, "worse": 21}, "pending": 1}, "props": {"logged_with_line": 12
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2810 graded legs, 2281 graded with fitted weights (decision at 300); latest weights [('2026_16', [0.4, 0.0, 0.1])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-28)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 49/74 (66%); the model claimed 66% on average.
- Last 7 days: 12/16 (75%), claimed 64%.
- Overall correction learned so far: keep 105% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **confidence 60-70%**: 20 of 28 went our way vs 18.3 expected (+1.7, 28 games). too few picks or games to judge yet.
- **lean underdog**: 3 of 8 went our way vs 4.6 expected (-1.6, 8 games). too few picks or games to judge yet.
- **lean favourite**: 46 of 66 went our way vs 44.7 expected (+1.3, 66 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 17 of 23 went our way vs 18.0 expected (-1.0, 23 games). too few picks or games to judge yet.
- **confidence 50-60%**: 12 of 23 went our way vs 12.9 expected (-0.9, 23 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 32 of 48 went our way vs 32.9 expected (-0.9, 48 games). probably noise (fails the multiple-testing check).
- **model vs market 5-10 pts**: 10 of 14 went our way vs 9.2 expected (+0.8, 14 games). too few picks or games to judge yet.
- **lean away team**: 23 of 35 went our way vs 23.2 expected (-0.2, 35 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 12/18 (67%)
- closing line: moved against our lean: won 17/25 (68%)
- closing line: moved toward our lean: won 12/21 (57%)

Most confident losses in the last 7 days:
- NE @ KC: lean home at 76%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=5-10 pts
- WAS @ MIN: lean home at 70%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- SF @ KC: lean away at 60%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- NE @ NYJ: lean away at 54%; tags lean_venue=away team, conf=50-60%, lean_role=underdog, mkt_gap=10+ pts

Shadow learner so far: 16 graded picks (pre-kickoff: 16); Brier current 0.2133 vs learner 0.2169. keep in shadow: needs >= 200 graded rows computed before kickoff (has 16) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 583/1153 (51%); the model claimed 61% on average.
- Last 7 days: 142/271 (52%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.15 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 295 of 628 went our way vs 318.1 expected (-23.1, 71 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 327 of 671 went our way vs 349.8 expected (-22.8, 61 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 286 of 578 went our way vs 302.3 expected (-16.3, 71 games). probably noise (fails the multiple-testing check).
- **player's team away**: 284 of 569 went our way vs 297.9 expected (-13.9, 71 games). probably noise (fails the multiple-testing check).
- **model side over**: 262 of 485 went our way vs 274.0 expected (-12.0, 71 games). probably noise (fails the multiple-testing check).
- **flag injury_boosted**: 22 of 29 went our way vs 15.1 expected (+6.9, 20 games). too few picks or games to judge yet.
- **model side under**: 321 of 668 went our way vs 327.8 expected (-6.8, 71 games). probably noise (fails the multiple-testing check).
- **player's team home**: 299 of 584 went our way vs 304.0 expected (-5.0, 71 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 221/452 (49%)
- result vs line: clear: won 191/381 (50%)
- result vs line: close to the line: won 171/320 (53%)

Most confident losses in the last 7 days:
- Quinshon Judkins receiving_yards: over 6.5 at 95%, actual 4.0 (proj 23.4); tags side=over, gap=large (20+ pts), venue=away
- Eli Raridon receiving_yards: over 23.5 at 83%, actual 0.0 (proj 53.5); tags side=over, gap=large (20+ pts), venue=away
- Anthony Gould receptions: under 2.5 at 79%, actual 5.0 (proj 1.7); tags side=under, gap=large (20+ pts), venue=home
- Seth McGowan rushing_yards: over 22.5 at 78%, actual 21.0 (proj 42.4); tags side=over, gap=large (20+ pts), venue=home
- Jahan Dotson receptions: under 3.0 at 78%, actual 5.0 (proj 2.6); tags side=under, gap=large (20+ pts), venue=home

## NBA win/loss patterns
### Why we won, why we lost (2026-12-28)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 122/195 (63%); the model claimed 67% on average.
- Last 7 days: 34/53 (64%), claimed 67%.
- Overall correction learned so far: keep 60% of the model's opinion, lean shift -0.20 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 40 of 54 went our way vs 32.8 expected (+7.2, 54 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 39 of 62 went our way vs 33.2 expected (+5.8, 62 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 44 of 71 went our way vs 47.9 expected (-3.9, 71 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 111 of 177 went our way vs 107.6 expected (+3.4, 177 games). probably noise (fails the multiple-testing check).
- **tier MODEL**: 31 of 50 went our way vs 28.1 expected (+2.9, 50 games). probably noise (fails the multiple-testing check).
- **lean home team**: 72 of 120 went our way vs 69.2 expected (+2.8, 120 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 39 of 62 went our way vs 36.2 expected (+2.8, 62 games). probably noise (fails the multiple-testing check).
- **back-to-back none**: 82 of 141 went our way vs 84.5 expected (-2.5, 141 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- UTAH @ NY: lean home at 83%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=TOP
- PHX @ MIN: lean home at 75%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- POR @ BKN: lean away at 75%; tags lean_venue=away team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=yes, tier=TOP
- PHI @ LAL: lean home at 74%; tags lean_venue=home team, conf=70%+, lean_role=favourite, b2b=none, tier=MODEL
- CHI @ MIA: lean home at 72%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP

Shadow learner so far: 142 graded picks (pre-kickoff: 142); Brier current 0.23 vs learner 0.2319. keep in shadow: needs >= 200 graded rows computed before kickoff (has 142) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 126-119-13P (51.4%), 3 pending/void; blocked 147-157-9P (48.4%), 16 pending/void
- Since pause: kept 108-92-9P (54.0%), 2 pending/void; blocked 114-120-8P (48.7%), 15 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 434

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 48-49-2P (49.5%)
- Rated 54.2%+ by A: 23-27 (46.0%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 97; lower bound now 41.1%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 76, "warmup": 59, "latest_fit": {"a": 1.05, "b": -0.1, "n_fit": 74}, "n": 16, "events": 16, "current": {"brier": 0.2133, "log_loss": 0.6206}, "shadow": {"brier": 0.2169, "log_loss": 0.628}, "vs_current": {"brier_ci": [-0.0085, 0.0165], "log_loss_ci": [-0.0185, 0.0343]}, "line": {"brier": 0.2067, "log_loss": 0.6141}, "vs_line": {"brier_ci": [-0.0198, 0.0426], "log_loss_ci": [-0.0593, 0.0889]}, "prospective_n": 16, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 16) and 95% CIs below 0 vs current and line"}, "nfl_prop": {
- nba: {"nba_game": {"logged": 195, "warmup": 53, "latest_fit": {"a": 0.55, "b": -0.2, "n_fit": 183}, "n": 142, "events": 142, "current": {"brier": 0.23, "log_loss": 0.6537}, "shadow": {"brier": 0.2319, "log_loss": 0.6562}, "vs_current": {"brier_ci": [-0.0155, 0.0184], "log_loss_ci": [-0.04, 0.0418]}, "vs_line": null, "note": "market comparator available on 98/142 rows; promotion needs it on all", "prospective_n": 142, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 142) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used for 
