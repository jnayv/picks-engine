"""Does the NFL model have an edge over the closing market? Read-only research report.

Usage: python3 edge_report.py engine.db STATS_DIR [--test-from 2014] [--out edge_report.json]
STATS_DIR holds nflverse stats_player_week_YYYY.csv files (see ingest_cli.py nfl-stats).

What it measures, all on held-out seasons (default 2014+; hyperparameters were tuned on 2005-2013):
 1. Accuracy: Brier / log loss of stock Elo, model v2 and the closing moneyline, on the same games.
 2. Information test: a logistic blend of logit(market) and logit(model), refitted walk-forward on
    earlier seasons only. If the model knows something the market does not, the blend beats the
    market. This is judged with the project's own gates (season_gate, promotion_decision).
 3. Paper P&L against closing prices: flat 1-unit hypothetical stakes where the model's expected value
    at the closing moneyline exceeds a threshold, and against the closing spread at an ASSUMED -110.
    Closing prices are the hardest prices to beat; a real bettor gets earlier (sometimes better,
    sometimes worse) prices. Nothing here connects to a sportsbook or suggests real bets.
"""
import argparse
import json
import math
import random
import sys
from datetime import datetime, timezone

from db import connect
from evaluation import load_games
from metrics import brier, log_loss, accuracy, paired_brier_ci, promotion_decision, season_gate
from models import EloModel, walk_forward
import nfl_model as M


def _logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def _dec(ml):
    return 1 + (ml / 100 if ml > 0 else 100 / -ml)


def _stats(P, Y):
    return dict(n=len(Y), brier=round(brier(P, Y), 5), log_loss=round(log_loss(P, Y), 5),
                accuracy=round(accuracy(P, Y), 4))


def _boot_mean_ci(x, n_boot=2000, seed=7):
    if not x:
        return None
    rng, n = random.Random(seed), len(x)
    b = sorted(sum(x[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return (round(b[int(.025 * n_boot)], 4), round(b[int(.975 * n_boot) - 1], 4))


def closing_prices(conn):
    out = {}
    for r in conn.execute(
            "SELECT o.event_id, o.home_ml, o.away_ml, o.spread_line FROM market_odds o JOIN events e USING(event_id) "
            "WHERE o.observed_utc >= e.commence_utc ORDER BY o.observed_utc, o.id"):
        out[r["event_id"]] = dict(r)          # later snapshots overwrite: the last one is the close
    return out


def walk_forward_margin(rows, first_season, features, train_from=2002, min_prior=10):
    """OLS of point margin on the same features, refitted each season on earlier seasons only."""
    out = {}
    for s in sorted({g["season"] for g, _, _ in rows if g["season"] >= first_season}):
        tr = [(f, g["home_score"] - g["away_score"]) for g, f, n in rows
              if train_from <= g["season"] < s and n >= min_prior and g.get("home_score") is not None]
        k = len(features) + 1
        A = [[0.0] * k for _ in range(k)]
        b = [0.0] * k
        for f, y in tr:
            x = [1.0] + [f[j] for j in features]
            for i in range(k):
                b[i] += x[i] * y
                for j in range(k):
                    A[i][j] += x[i] * x[j]
        for i in range(1, k):
            A[i][i] += 1.0
        w = M._solve(A, b)
        for g, f, n in rows:
            if g["season"] == s and n >= min_prior:
                out[g["id"]] = w[0] + sum(wi * f[j] for wi, j in zip(w[1:], features))
    return out


def blend_weights(train_pairs, l2=0.1):
    """Logistic weights for p = sigmoid(w0 + w1*logit(market) + w2*logit(model)), fitted on
    (game, model_p) pairs that already have results and a closing line."""
    return M.fit_logistic([[1.0, _logit(g["mkt"]), _logit(p)] for g, p in train_pairs],
                          [g["home_won"] for g, _ in train_pairs], l2=l2)


def blend_p(w, mkt, p):
    return M.sigmoid(w[0] + w[1] * _logit(mkt) + w[2] * _logit(p))


def walk_forward_probs(conn, stats_dir, test_from=2014, params=None):
    games = load_games(conn, "nfl")
    tg, qg = M.load_player_stats(stats_dir)
    rows = M.build_features([dict(g) for g in games], tg, qg, **(params or {}))
    v2 = {g["id"]: p for g, p, _ in M.walk_forward_predict(rows, 2006)}
    by = {g["id"]: g for g in games}
    blend = {}
    for s in sorted({g["season"] for g in games if g["season"] >= test_from}):
        tr = [(by[i], p) for i, p in v2.items() if 2006 <= by[i]["season"] < s and by[i]["mkt"] is not None]
        w = blend_weights(tr)
        for i, p in v2.items():
            g = by[i]
            if g["season"] == s and g["mkt"] is not None:
                blend[i] = (blend_p(w, g["mkt"], p), w)
    return games, rows, by, v2, blend


def report(conn, stats_dir, test_from=2014, params=None):
    games, rows, by, v2, blend = walk_forward_probs(conn, stats_dir, test_from, params)
    elo = {gid: p for _, p, _, prior, gid in walk_forward(games, EloModel("nfl")) if prior >= 10}
    margin = walk_forward_margin(rows, test_from, M.FEATURES)
    px = closing_prices(conn)

    ids = [i for i in v2 if by[i]["season"] >= test_from and by[i]["mkt"] is not None and i in elo and i in blend]
    Y = [by[i]["home_won"] for i in ids]
    S = [by[i]["season"] for i in ids]
    Pm, Pe, Pk, Pb = [v2[i] for i in ids], [elo[i] for i in ids], [by[i]["mkt"] for i in ids], [blend[i][0] for i in ids]
    res = dict(test_seasons=[min(S), max(S)], n_games=len(ids), params={**M.DEFAULTS, **(params or {})},
               accuracy=dict(stock_elo=_stats(Pe, Y), model_v2=_stats(Pm, Y), closing_market=_stats(Pk, Y),
                             blend_market_plus_model=_stats(Pb, Y)))
    d, ci = paired_brier_ci(Pm, Pe, Y)
    res["v2_vs_stock_elo"] = dict(mean_brier_diff=round(d, 5), ci95=[round(c, 5) for c in ci],
                                  season_gate=season_gate(Pm, Pe, Y, S), promotion_decision=promotion_decision(Pm, Pe, Y))
    d, ci = paired_brier_ci(Pm, Pk, Y)
    res["v2_vs_market"] = dict(mean_brier_diff=round(d, 5), ci95=[round(c, 5) for c in ci], season_gate=season_gate(Pm, Pk, Y, S))
    d, ci = paired_brier_ci(Pb, Pk, Y)
    res["blend_vs_market"] = dict(mean_brier_diff=round(d, 6), ci95=[round(c, 6) for c in ci],
                                  season_gate=season_gate(Pb, Pk, Y, S), promotion_decision=promotion_decision(Pb, Pk, Y),
                                  last_season_weights=dict(intercept=round(blend[ids[-1]][1][0], 3),
                                                           market=round(blend[ids[-1]][1][1], 3),
                                                           model=round(blend[ids[-1]][1][2], 3)))
    res["per_season"] = []
    for s in sorted(set(S)):
        k = [j for j, x in enumerate(S) if x == s]
        y = [Y[j] for j in k]
        res["per_season"].append(dict(season=s, n=len(k), elo=round(brier([Pe[j] for j in k], y), 4),
                                      v2=round(brier([Pm[j] for j in k], y), 4),
                                      market=round(brier([Pk[j] for j in k], y), 4),
                                      blend=round(brier([Pb[j] for j in k], y), 4)))

    # paper P&L vs closing moneylines
    ml = []
    for thr in (0.0, 0.03, 0.05, 0.10):
        pnl, seasons = [], {}
        for i in ids:
            o = px.get(i)
            if not o or o["home_ml"] is None or o["away_ml"] is None:
                continue
            p, g = v2[i], by[i]
            eh, ea = p * _dec(o["home_ml"]) - 1, (1 - p) * _dec(o["away_ml"]) - 1
            if max(eh, ea) <= thr:
                continue
            home = eh > ea
            won = g["home_won"] == (1 if home else 0)
            r = (_dec(o["home_ml"] if home else o["away_ml"]) - 1) if won else -1.0
            pnl.append(r)
            seasons.setdefault(g["season"], []).append(r)
        ml.append(dict(ev_threshold=thr, bets=len(pnl), roi=round(sum(pnl) / len(pnl), 4) if pnl else None,
                       roi_ci95=_boot_mean_ci(pnl),
                       seasons_profitable=f"{sum(1 for v in seasons.values() if sum(v) > 0)}/{len(seasons)}"))
    res["paper_moneyline_vs_close"] = ml

    # paper ATS vs closing spread at assumed -110 (break-even 52.38%)
    ats = []
    for thr in (0.0, 1.0, 2.0, 3.0):
        hits, seasons = [], {}
        for i in ids:
            o, g = px.get(i), by[i]
            if not o or o["spread_line"] is None or i not in margin or g.get("home_score") is None:
                continue
            edge = margin[i] - o["spread_line"]
            res_m = g["home_score"] - g["away_score"]
            if abs(edge) <= thr or res_m == o["spread_line"]:
                continue                                     # push or no disagreement
            hit = (res_m > o["spread_line"]) == (edge > 0)
            hits.append(1 if hit else 0)
            seasons.setdefault(g["season"], []).append(hit)
        ats.append(dict(points_disagreement_over=thr, bets=len(hits),
                        hit_rate=round(sum(hits) / len(hits), 4) if hits else None,
                        hit_rate_ci95=_boot_mean_ci(hits), break_even=0.5238,
                        roi_at_minus110=round((sum(hits) * (100 / 110) - (len(hits) - sum(hits))) / len(hits), 4) if hits else None))
    res["paper_spread_vs_close"] = ats
    res["note"] = ("Research only. Positive Brier diff = first model worse. Paper P&L uses closing prices "
                   "and flat hypothetical stakes; it is not a betting recommendation.")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db"); ap.add_argument("stats_dir")
    ap.add_argument("--test-from", type=int, default=2014); ap.add_argument("--out")
    a = ap.parse_args()
    r = report(connect(a.db), a.stats_dir, a.test_from)
    print(json.dumps(r, indent=1, default=str))
    if a.out:
        with open(a.out, "w") as f:
            json.dump(dict(generated_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), **r), f, indent=1, default=str)
    sys.exit(0)
