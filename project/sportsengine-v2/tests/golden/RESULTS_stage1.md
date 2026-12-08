# NFL results on real data (run 2026-11-25)

Data: nflverse games.csv (7,548 games, 1999 to week 12 of 2026; 7,423 with a winner) and nflverse
weekly player stats 1999-2026. Closing moneylines exist for 2006+. Research only, no betting.

## Protocol
- Hyperparameters of model v2 were tuned on development seasons 2005-2013 only (`tune_nfl.py`).
- 2014-2026 is the held-out test period. It was scored **once**, after tuning was frozen.
- Logistic weights are refitted each season on earlier seasons only. Features use only results
  available before kickoff (tested in `tests/test_nfl_model.py`). The market is never a model input.
- Market = closing line only (latest odds snapshot taken at/after kickoff). Before this fix, games
  that were first imported while unplayed kept their early line.

## Accuracy on 2014-2026 (same 3,445 games)
| Model | Brier | Log loss | Accuracy |
|---|---|---|---|
| Stock Elo (original) | 0.2265 | 0.6443 | 62.6% |
| **Model v2** | **0.2176** | **0.6241** | **65.0%** |
| Closing moneyline | 0.2117 | 0.6110 | 66.2% |
| Blend market + v2 | 0.2117 | 0.6110 | 66.2% |

- **v2 vs stock Elo:** Brier -0.0089, 95% CI [-0.0116, -0.0059], better in 13 of 13 seasons.
  Passes `season_gate` and `promotion_decision`. A real, credible improvement.
- **v2 vs closing market:** Brier +0.0059, 95% CI [+0.0036, +0.0082]. The market is still better;
  v2 closed about 60% of the old gap (+0.0146). v2 beat the market in only 4 of 13 seasons.
- **Does v2 know anything the market doesn't?** No. The walk-forward blend puts weight 0.99 on the
  market and 0.05 on v2, and the blend's improvement over the market is -0.00001, CI [-0.0005, +0.0005].
  Gate not passed.

## Paper results against closing prices (flat 1-unit hypothetical stakes)
| Moneyline, model EV over | Bets | ROI | 95% CI |
|---|---|---|---|
| 0% | 2,804 | -3.4% | [-8.2%, +1.3%] |
| 5% | 2,014 | -3.5% | [-9.4%, +2.3%] |
| 10% | 1,443 | -2.9% | [-10.4%, +4.3%] |

| Spread (assumed -110), model disagrees by over | Bets | Hit rate | Break-even |
|---|---|---|---|
| 0 pts | 3,358 | 49.6% | 52.4% |
| 2 pts | 1,392 | 50.1% | 52.4% |
| 3 pts | 726 | 51.0% (CI 47.4-54.6%) | 52.4% |

## Plain conclusion
There is **no measured edge over NFL closing lines**. The losses are roughly the bookmaker margin,
which is what a model with no information beyond the market produces. This is the expected outcome
for public-data models against closing lines; the improvements are still worth keeping because v2
is a much better probability model than the original.

## What could plausibly find an edge (not done, each needs data or live testing)
1. **Earlier prices.** Closing lines are the sharpest. A model is more likely to add value against
   opening or midweek lines. Needs timestamped historical odds (paid; see PROPS_PLAN.md).
2. **Live shadow test.** Log v2 predictions for the rest of 2026 before kickoff (append-only
   predictions table) and grade them against closing lines. This is the only truly out-of-sample test.
3. **Information the market prices slowly:** injury reports and inactives, weather, travel. Needs
   new data feeds.
4. **Player props** are generally softer markets than sides. See PROPS_PLAN.md.

Reproduce:
    python3 ingest_cli.py nfl --db engine.db
    python3 ingest_cli.py nfl-stats --out-dir data_cache/nfl_stats
    python3 backtest.py engine.db nfl 2006
    python3 edge_report.py engine.db data_cache/nfl_stats --out edge_report.json

## Staking backtest 2014-2026 (closing moneylines, start 1,000, one slate = one week)
| Policy | End bankroll | Bets | Worst drawdown |
|---|---|---|---|
| Full Kelly on model probabilities, no caps | 0.63 (lost 99.9%) | 1,439 | 100% |
| Quarter Kelly + caps on model probabilities | 316 (lost 68%) | 2,446 | 84% |
| Quarter Kelly + caps on market-blended probabilities (default) | 1,082 (+8%) | 544 | 13% |
The default's +8% is NOT evidence of an edge: flat-stake ROI on those 544 bets is -0.5%, 95% CI
[-13%, +11%]. What the table does show: sizing bets from an overconfident model destroys a bankroll,
and the market-blended sizing mostly sits out, which is what it should do with no proven edge.

## Which picks win (feedback.py, 3,446 straight-up leans 2014-2026)
The model is well calibrated by confidence level (each band hits within ~3 points of its stated
probability). Two patterns passed the trust test:
- When the model's pick is the market UNDERDOG (it disagrees with the market), it won 44.2% vs the
  55% it expected (405 picks). The market is right more often in those disagreements.
- Away-team picks won 64.9% vs 62.0% expected (1,152 picks).
Trusted patterns adjust ranking by a shrunk amount. Everything else was within chance.

## NBA model v1 (2026-11-25)
Data: 30,000+ games 2003 to Nov 2026, ESPN via sportsdataverse. Tuned on 2006-2015, tested once on
2016-2026 (14,392 games): **65.5% correct, Brier 0.2153** vs stock Elo 63.2%/0.2209 (diff -0.0056,
CI [-0.0067, -0.0044], passes the season gate). No market comparison possible (no lines in the data).

## NBA injury adjustment (2026-11-25, experimental)
Value lost from missing rotation players (Game Score per minute above replacement x minutes), fitted on
2023-24 and 2024-25 using who actually sat out, tested on 2025-26: Brier 0.2068 -> 0.2031
(diff -0.0037, 95% CI [-0.0075, +0.0003]); on the 261 games of 2026-27 so far: no change (+0.0008,
CI [-0.0070, +0.0087]). Promising, not yet proven. Live use relies on the pre-game injury list, which
is less exact than who actually sat out.

## Prop projections (2026-11-25)
On 2025 regulars, projection error vs a plain season average: receiving yards 26.3 vs 26.4,
rushing 26.2 vs 25.9, passing 60.3 vs 61.1. So the projections are about as good as a season average.
Game-to-game noise dominates. Not tested against prop lines.

## Tennis
Not run. Jeff Sackmann's tennis_atp / tennis_wta files return 404 at their GitHub URLs as of
2026-11-25, so the tennis download path cannot work as written. Archives exist elsewhere (e.g. a
Hugging Face mirror) but their provenance and licence need checking first.
