# Engine status (written by GitHub Actions)

## Daily grading, 2027-01-01 14:27Z

Advisory only, no bets placed.

## Still waiting on results

- NFL games: BAL @ PIT

## Season records

- NBA games: 144-79 (65%), model expected 150.7; TOP tier 45-20
- NFL games (2026): 51-25 (67%), model expected 50.3
- NFL props vs line (2026): 599-588-24 (50%), model expected 719.1

## Running tests and CLV
- Pinnacle-vs-app legs (S2): 289 graded, hit 53.3% vs 54.2% breakeven; KEEP COLLECTING
- NBA availability shadow (N2): 173 graded of 150 needed; Brier 0.2122 vs base 0.2141; test B INTERIM
- NFL closing-line value: {"game_picks": {"logged": 77, "measured": 77, "prob": {"n": 77, "mean": 0.0008, "ci95": [-0.0057, 0.0074], "better": 40, "same": 1, "worse": 36}, "spread_pts": {"n": 77, "mean": -0.0325, "ci95": [-0.2804, 0.2155], "better": 17, "same": 38, "worse": 22}, "pending": 0}, "props": {"logged_with_line": 1
- NBA closing-line value: {"measured_close": 144, "with_pick_price": 71, "advisory_only": true, "mean_clv_prob": 0.0024, "better": 31, "worse": 28, "graded_with_close": 144, "brier_model": 0.2374, "brier_close": 0.2262}
- Sharp + our signals (A): 2881 graded legs, 2352 graded with fitted weights (decision at 300); latest weights [('2026_17', [0.3, 0.1, 0.2])]

## NFL win/loss patterns
### Why we won, why we lost (2027-01-01)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NFL games
- All graded: model side won 51/76 (67%); the model claimed 66% on average.
- Last 7 days: 13/16 (81%), claimed 64%.
- Overall correction learned so far: keep 110% of the model's opinion, lean shift -0.05 (positive = toward home).

Patterns (biggest differences first):
- **lean underdog**: 3 of 8 went our way vs 4.6 expected (-1.6, 8 games). too few picks or games to judge yet.
- **confidence 60-70%**: 20 of 28 went our way vs 18.6 expected (+1.4, 28 games). too few picks or games to judge yet.
- **lean favourite**: 48 of 68 went our way vs 46.7 expected (+1.3, 68 games). probably noise (fails the multiple-testing check).
- **model vs market within 5 pts**: 33 of 49 went our way vs 34.0 expected (-1.0, 49 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 12 of 23 went our way vs 12.9 expected (-0.9, 23 games). too few picks or games to judge yet.
- **model vs market 5-10 pts**: 11 of 15 went our way vs 10.1 expected (+0.9, 15 games). too few picks or games to judge yet.
- **confidence 70%+**: 19 of 25 went our way vs 19.8 expected (-0.8, 25 games). too few picks or games to judge yet.
- **lean home team**: 28 of 41 went our way vs 28.3 expected (-0.3, 41 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- closing line: flat: won 13/19 (68%)
- closing line: moved against our lean: won 17/25 (68%)
- closing line: moved toward our lean: won 13/22 (59%)

Most confident losses in the last 7 days:
- WAS @ MIN: lean home at 70%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- SF @ KC: lean away at 60%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, mkt_gap=within 5 pts
- NE @ NYJ: lean away at 54%; tags lean_venue=away team, conf=50-60%, lean_role=underdog, mkt_gap=10+ pts

Shadow learner so far: 18 graded picks (pre-kickoff: 18); Brier current 0.1966 vs learner 0.2. keep in shadow: needs >= 200 graded rows computed before kickoff (has 18) and 95% CIs below 0 vs current and line.

## NFL player props
- All graded: model side won 600/1190 (50%); the model claimed 61% on average.
- Last 7 days: 145/279 (52%), claimed 60%.
- Overall correction learned so far: keep 25% of the model's opinion, lean shift +0.15 (positive = toward over).

Patterns (biggest differences first):
- **model vs line small (<10 pts)**: 304 of 653 went our way vs 330.6 expected (-26.6, 73 games). probably noise (fails the multiple-testing check).
- **tier RESEARCH_ONLY**: 340 of 701 went our way vs 365.1 expected (-25.1, 63 games). probably noise (fails the multiple-testing check).
- **stat receiving_yards**: 296 of 597 went our way vs 311.9 expected (-15.9, 73 games). probably noise (fails the multiple-testing check).
- **player's team away**: 294 of 589 went our way vs 308.1 expected (-14.1, 73 games). probably noise (fails the multiple-testing check).
- **model side over**: 267 of 496 went our way vs 280.2 expected (-13.2, 73 games). probably noise (fails the multiple-testing check).
- **model side under**: 333 of 694 went our way vs 340.5 expected (-7.5, 73 games). probably noise (fails the multiple-testing check).
- **player's team home**: 306 of 601 went our way vs 312.6 expected (-6.6, 73 games). probably noise (fails the multiple-testing check).
- **flag injury_boosted**: 22 of 30 went our way vs 15.6 expected (+6.4, 21 games). too few picks or games to judge yet.
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

After-the-fact explanations (known only after kickoff, so never used to adjust):
- result vs line: blowout (60%+ off the line): won 226/463 (49%)
- result vs line: clear: won 201/401 (50%)
- result vs line: close to the line: won 173/326 (53%)

Most confident losses in the last 7 days:
- Quinshon Judkins receiving_yards: over 6.5 at 95%, actual 4.0 (proj 23.4); tags side=over, gap=large (20+ pts), venue=away
- Eli Raridon receiving_yards: over 23.5 at 83%, actual 0.0 (proj 53.5); tags side=over, gap=large (20+ pts), venue=away
- Anthony Gould receptions: under 2.5 at 79%, actual 5.0 (proj 1.7); tags side=under, gap=large (20+ pts), venue=home
- Seth McGowan rushing_yards: over 22.5 at 78%, actual 21.0 (proj 42.4); tags side=over, gap=large (20+ pts), venue=home
- Jahan Dotson receptions: under 3.0 at 78%, actual 5.0 (proj 2.6); tags side=under, gap=large (20+ pts), venue=home


## NBA win/loss patterns
### Why we won, why we lost (2027-01-01)

Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). 'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count if they survive the checks: enough picks and games, props of one game counted together, and a false-discovery check because many patterns are tested at once.

## NBA games
- All graded: model side won 144/223 (65%); the model claimed 68% on average.
- Last 7 days: 39/53 (74%), claimed 67%.
- Overall correction learned so far: keep 75% of the model's opinion, lean shift -0.15 (positive = toward home).

Patterns (biggest differences first):
- **back-to-back yes**: 45 of 62 went our way vs 39.6 expected (+5.4, 62 games). probably noise (fails the multiple-testing check).
- **tier MODEL**: 49 of 74 went our way vs 43.9 expected (+5.1, 74 games). probably noise (fails the multiple-testing check).
- **confidence 70%+**: 54 of 81 went our way vs 58.4 expected (-4.4, 81 games). probably noise (fails the multiple-testing check).
- **confidence 50-60%**: 42 of 69 went our way vs 37.7 expected (+4.3, 69 games). probably noise (fails the multiple-testing check).
- **confidence 60-70%**: 48 of 73 went our way vs 44.5 expected (+3.5, 73 games). probably noise (fails the multiple-testing check).
- **lean favourite**: 133 of 205 went our way vs 130.5 expected (+2.5, 205 games). probably noise (fails the multiple-testing check).
- **tier TOP**: 35 of 52 went our way vs 37.3 expected (-2.3, 52 games). probably noise (fails the multiple-testing check).
- **back-to-back none**: 99 of 161 went our way vs 101.0 expected (-2.0, 161 games). probably noise (fails the multiple-testing check).
- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.

Most confident losses in the last 7 days:
- PHI @ LAL: lean home at 74%; tags lean_venue=home team, conf=70%+, lean_role=favourite, b2b=none, tier=MODEL
- POR @ WSH: lean away at 70%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL
- OKC @ HOU: lean home at 66%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL
- CHA @ ATL: lean home at 63%; tags lean_venue=home team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL
- MIN @ GS: lean away at 61%; tags lean_venue=away team, conf=60-70%, lean_role=favourite, b2b=none, tier=MODEL

Shadow learner so far: 170 graded picks (pre-kickoff: 170); Brier current 0.2151 vs learner 0.2224. keep in shadow: needs >= 200 graded rows computed before kickoff (has 170) and 95% CIs below 0 vs current and line.

## Shadow unders (paused since 2026-12-08; under side W-L)
- All tracked: kept 128-122-13P (51.2%), 3 pending/void; blocked 157-168-9P (48.3%), 4 pending/void
- Since pause: kept 110-95-9P (53.7%), 2 pending/void; blocked 124-131-8P (48.6%), 3 pending/void. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: 460

## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)
- All Sharp+ overs: 52-51-2P (50.5%)
- Rated 54.2%+ by A: 25-29 (46.3%)
- Review at 300 graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. Graded so far: 103; lower bound now 42.4%

## Shadow recalibration
- nfl: {"nfl_game": {"logged": 77, "warmup": 59, "latest_fit": {"a": 1.1, "b": -0.1, "n_fit": 75}, "n": 18, "events": 18, "current": {"brier": 0.1966, "log_loss": 0.5839}, "shadow": {"brier": 0.2, "log_loss": 0.5909}, "vs_current": {"brier_ci": [-0.0075, 0.0145], "log_loss_ci": [-0.0165, 0.0304]}, "line": {"brier": 0.1894, "log_loss": 0.5738}, "vs_line": {"brier_ci": [-0.0172, 0.0396], "log_loss_ci": [-0.05, 0.084]}, "prospective_n": 18, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 18) and 95% CIs below 0 vs current and line"}, "nfl_prop": {"logge
- nba: {"nba_game": {"logged": 224, "warmup": 53, "latest_fit": {"a": 0.75, "b": -0.15, "n_fit": 223}, "n": 170, "events": 170, "current": {"brier": 0.2151, "log_loss": 0.6204}, "shadow": {"brier": 0.2224, "log_loss": 0.636}, "vs_current": {"brier_ci": [-0.0077, 0.0213], "log_loss_ci": [-0.0207, 0.0498]}, "vs_line": null, "note": "market comparator available on 98/170 rows; promotion needs it on all", "prospective_n": 170, "promote": false, "reason": "keep in shadow: needs >= 200 graded rows computed before kickoff (has 170) and 95% CIs below 0 vs current and line"}, "note": "Shadow only: never used 
