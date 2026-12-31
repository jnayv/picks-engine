# Engine status (written by GitHub Actions)

## Daily grading, 2026-12-31 10:50Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 138-76 (64%), model expected 144.8; TOP tier 44-20
- NFL games (2026): 50-25 (67%), model expected 49.6
- NFL props vs line (2026): 590-576-24 (51%), model expected 706.4

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 281 graded, hit 53.0% vs 54.2% breakeven; KEEP COLLECTING
- NBA availability shadow (N2): 158 graded of 150 needed; Brier 0.2205 vs base 0.2206; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 77, "measured": 76, "prob": {"n": 76, "mean": 0.0008, "ci95": [-0.0058, 0.0074], "better": 39, "same": 1, "worse": 36}, "spread_pts": {"n": 76, "mean": -0.0197, "ci95": [-0.2697, 0.2302], "better": 17, "same": 38, "worse": 21}, "pending": 1}, "props": {"logged_with_line": 1
- NBA closing-line value: {"measured_close": 141, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 141, "brier_model": 0.2395, "brier_close": 0.2274}
- Sharp + our signals (A): 2810 graded legs, 2281 graded with fitted weights (decision at 300); latest weights [('2026_17', [0.3, 0.1, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2026-12-31)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 50/75 (67%); the model claimed 66% on average.
- Last 7 days: 13/16 (81%), claimed 63%.
- Overall correction learned so far: keep 110% of the model's opinion, lean shift -0.10 (positive = toward home).

Patterns (biggest differences first):
- **lean underdog**: 3 of 8 went our way vs 4.6 expected (-1.6, 8 games). too few picks or games to judge yet.
- **confidence 60-70%**: 20 of 28 went our way vs 18.5 expected (+1.5, 28 games). too few picks or games to judge yet.
- **lean favourite**: 47 of 67 went our way vs 45.9 expected (+1.1, 67 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 18 of 24 went our way vs 19.0 expected (-1.0, 24 games). too few picks or games to judge yet.
- **confidence 50-60%**: 12 of 23 went our way vs 13.0 expected (-1.0, 23 games). too few picks or games to judge yet.
- **model vs market within 5 pts**: 33 of 49 went our way vs 34.0 expected (-1.0, 49 games). probably noise (fails the multiple-testing check).
- **model vs market 5-10 pts**: 10 of 14 went our way vs 9.3 expected (+0.7, 14 games). too few picks or games to judge yet.
- **lean away team**: 23 of 35 went our way vs 23.4 expected (-0.4, 35 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 12/18 (67%)
- closing line: moved against our lean: won 17/25 (68%)
- closing line: moved toward our lean: won 13/22 (59%)

Most confident losses in the last 7 days:
- WAS @ MIN: lean home at 70%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- SF @ KC: lean away at 60%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- NE @ NYJ: lean away at 54%; tags lean_venue=away team, conf=50-60%, lean_role=underdog, mkt_gap=10+ pts

Shadow learner so far: 17 graded picks (pre-kickoff: 17); Brier current 0.2042 vs learner 0.2079. keep in shadow: needs >= 200 graded rows computed before kickoff (has 17) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 591/1169 (51%); the model claimed 61% on average.
- Last 7 days: 143/271 (53%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.10 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 299 of 640 went our way vs 325.3 expected (-26.3, 72 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 331 of 680 went our way vs 356.1 expected (-25.1, 62 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 292 of 587 went our way vs 307.4 expected (-15.4, 72 games). probably noise (fails the multiple-testing check).
- **player's team away**: 288 of 578 went our way vs 303.2 expected (-15.2, 72 games). probably noise (fails the multiple-testing check).
- **model side under**: 328 of 680 went our way vs 342.2 expected (-14.2, 72 games). probably noise (fails the multiple-testing check).
- **model side over**: 263 of 489 went our way vs 270.2 expected (-7.2, 72 games). probably noise (fails the multiple-testing check).
- **flag injury_boosted**: 22 of 30 went our way vs 15.8 expected (+6.2, 21 games). too few picks or games to judge yet.
- **player's team home**: 303 of 591 went our way vs 309.1 expected (-6.1, 72 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 223/457 (49%)
- result vs line: clear: won 196/389 (50%)
- result vs line: close to the line: won 172/323 (53%)

Most confident losses in the last 7 days:
- Quinshon Judkins receiving_yards: over 6.5 at 95%, actual 4.0 (proj 23.4); tags side=over, gap=large (20+ pts), venue=away
- Eli Raridon receiving_yards: over 23.5 at 83%, actual 0.0 (proj 53.5); tags side=over, gap=large (20+ pts), venue=away
- Anthony Gould receptions: under 2.5 at 79%, actual 5.0 (proj 1.7); tags side=under, gap=large (20+ pts), venue=home
- Seth McGowan rushing_yards: over 22.5 at 78%, actual 21.0 (proj 42.4); tags side=over, gap=large (20+ pts), venue=home
- Jahan Dotson receptions: under 3.0 at 78%, actual 5.0 (proj 2.6); tags side=under, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2026-12-30)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 133/208 (64%); the model claimed 68% on average.
- Last 7 days: 38/53 (72%), claimed 67%.
- Overall correction learned so far: keep 70% of the model's opinion, lean shift -0.15 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 42 of 57 went our way vs 35.9 expected (+6.1, 57 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 41 of 66 went our way vs 35.8 expected (+5.2, 66 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 48 of 75 went our way vs 53.1 expected (-5.1, 75 games). probably noise (fails the multiple-testing check).
- **tier MODEL**: 40 of 61 went our way vs 35.4 expected (+4.6, 61 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 44 of 67 went our way vs 40.3 expected (+3.7, 67 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 122 of 190 went our way vs 119.2 expected (+2.8, 190 games). probably noise (fails the multiple-testing check).
- **back-to-back none**: 91 of 151 went our way vs 93.4 expected (-2.4, 151 games). probably noise (fails the multiple-testing check).
- **lean home team**: 81 of 130 went our way vs 79.0 expected (+2.0, 130 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- UTAH @ NY: lean home at 83%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=10+ pts, b2b=none, tier=TOP
- PHI @ LAL: lean home at 74%; tags lean_venue=home team, conf=70%+, lean_role=favourite, b2b=none, tier=MODEL
- CHI @ MIA: lean home at 72%; tags lean_venue=home team, conf=70%+, lean_role=favourite, mkt_gap=within 5 pts, b2b=none, tier=TOP
- POR @ WSH: lean away at 70%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL
- OKC @ HOU: lean home at 66%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL

Shadow learner so far: 155 graded picks (pre-kickoff: 155); Brier current 0.2216 vs learner 0.2275. keep in shadow: needs >= 200 graded rows computed before kickoff (has 155) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 126-119-13P (51.4%), 6 pending/void; blocked 154-162-9P (48.7%), 15 pending/void
- Since pause: kept 108-92-9P (54.0%), 5 pending/void; blocked 121-125-8P (49.2%), 14 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 446

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 48-49-2P (49.5%), 9 pending/void
- Rated 54.2%+ by A: 23-27 (46.0%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 97; lower bound now 41.1%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 77, "warmup": 59, "latest_fit": {"a": 1.1, "b": -0.1, "n_fit": 75}, "n": 17, "events": 17, "current": {"brier": 0.2042, "log_loss": 0.6005}, "shadow": {"brier": 0.2079, "log_loss": 0.608}, "vs_current": {"brier_ci": [-0.0081, 0.0155], "log_loss_ci": [-0.0174, 0.0326]}, "line": {"brier": 0.1986, "log_loss": 0.5959}, "vs_line": {"brier_ci": [-0.0203, 0.0407], "log_loss_ci": [-0.0602, 0.0841]}, "prospective_n": 17, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 17) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"
- nba: {"nba_game": {"logged": 214, "warmup": 53, "latest_fit": {"a": 0.7, "b": -0.15, "n_fit": 208}, "n": 155, "events": 155, "current": {"brier": 0.2216, "log_loss": 0.6351}, "shadow": {"brier": 0.2275, "log_loss": 0.647}, "vs_current": {"brier_ci": [-0.0101, 0.0219], "log_loss_ci": [-0.0272, 0.0504]}, "vs_line": null, "note": "market comparator available on 98/155 rows; promotion needs it on all", "prospective_n": 155, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 155) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used f
