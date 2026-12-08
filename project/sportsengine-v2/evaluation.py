"""Chronological walk-forward evaluation of the Elo baselines on imported history.

Method (no look-ahead)
- One pass through ALL games in time order. Each game is predicted before it is learned from, and a
  result is only used once its (assumed) availability time has passed (see models.walk_forward).
- Seasons before `test_from` are burn-in (the model learns, nothing is scored). Only games in test
  seasons where BOTH sides already have >= min_prior games are scored; every baseline is scored on
  exactly the same games.
- Baselines: 50/50; home-win rate measured on TRAINING seasons only; NFL closing-market probability
  (when moneylines exist); tennis ranking-logistic fitted on TRAINING seasons only.
- Parameters are the stock defaults in models.SPORT_PARAMS. Nothing is tuned on test data.
- This module only reads the database. It never promotes a model.
"""
import json
import math

from metrics import accuracy, brier, calibration, log_loss, paired_brier_ci, season_gate
from models import EloModel, walk_forward

MIN_PRIOR = 10
STATUS = ("EVALUATION ONLY. No model was promoted or changed. Promotion requires shadow-mode "
          "out-of-sample predictions and db.promote_model; a historical backtest is never enough.")


def load_games(conn, sport):
    """Market probability = CLOSING line only (latest odds snapshot observed at/after kickoff, see
    db.closing_odds). An early line stored before kickoff is never used as the market baseline."""
    rows = conn.execute(
        "SELECT e.event_id, e.home, e.away, e.commence_utc, e.context, r.home_won, r.recorded_utc, "
        "d.home_score, d.away_score, d.details, "
        "(SELECT o.home_p FROM market_odds o WHERE o.event_id=e.event_id AND o.observed_utc >= e.commence_utc "
        " ORDER BY o.observed_utc DESC, o.id DESC LIMIT 1) AS close_p, "
        "(SELECT o.spread_line FROM market_odds o WHERE o.event_id=e.event_id AND o.observed_utc >= e.commence_utc "
        " ORDER BY o.observed_utc DESC, o.id DESC LIMIT 1) AS close_spread "
        "FROM events e JOIN results r USING(event_id) LEFT JOIN result_details d USING(event_id) "
        "WHERE e.sport=? ORDER BY e.commence_utc, e.event_id", (sport,)).fetchall()
    games = []
    for r in rows:
        c = json.loads(r["context"])
        games.append(dict(id=r["event_id"], date=r["commence_utc"], avail=r["recorded_utc"],
                          home=r["home"], away=r["away"], home_won=r["home_won"],
                          season=c.get("season"), surface=c.get("surface"), neutral=c.get("neutral", False),
                          mkt=r["close_p"], close_spread=r["close_spread"],
                          home_score=r["home_score"], away_score=r["away_score"],
                          details=json.loads(r["details"]) if r["details"] else {},
                          rank_home=c.get("rank_home"), rank_away=c.get("rank_away")))
    return games


def _stats(p, y):
    return dict(n=len(y), brier=brier(p, y), log_loss=log_loss(p, y), accuracy=accuracy(p, y))


def fit_rank_baseline(train, min_rows=200):
    """p(home) = sigmoid(b * (ln rank_away - ln rank_home)); b fitted by grid search on TRAINING games."""
    rows = [(math.log(g["rank_away"]) - math.log(g["rank_home"]), g["home_won"]) for g in train
            if g["rank_home"] and g["rank_away"] and g["rank_home"] >= 1 and g["rank_away"] >= 1]
    if len(rows) < min_rows:
        return None
    best = None
    for i in range(0, 151):
        b = i / 100
        ll = log_loss([1 / (1 + math.exp(-b * d)) for d, _ in rows], [y for _, y in rows])
        if best is None or ll < best[0]:
            best = (ll, b)
    return best[1]


def evaluate(conn, sport, test_from, min_prior=MIN_PRIOR, n_boot=2000, seed=7, **overrides):
    games = load_games(conn, sport)
    if not games:
        return dict(sport=sport, error="no results in database for this sport", status=STATUS)
    by_id = {g["id"]: g for g in games}
    model = EloModel(sport, **overrides)
    out = walk_forward(games, model)
    train = [g for g in games if (g["season"] or 0) < test_from]
    base = sum(g["home_won"] for g in train) / len(train) if train else 0.5
    test, cold = [], 0
    for _, p, _, prior, gid in out:
        g = by_id[gid]
        if (g["season"] or 0) < test_from:
            continue
        if prior < min_prior:
            cold += 1
            continue
        test.append((g, p))
    if not test:
        return dict(sport=sport, error="no scorable test games", n_train_games=len(train),
                    excluded_cold_start=cold, status=STATUS)
    P, Y, S = [p for _, p in test], [g["home_won"] for g, _ in test], [g["season"] for g, _ in test]
    B = [base] * len(Y)
    res = dict(sport=sport, test_from=test_from, min_prior=min_prior, model_params=model.p,
               n_train_games=len(train), n_test=len(Y), excluded_cold_start=cold,
               test_seasons=sorted(set(S)), params_tuned_on_test_data=False,
               model=_stats(P, Y), baseline_50_50=_stats([0.5] * len(Y), Y),
               baseline_train_home_rate=dict(rate=base, **_stats(B, Y)))
    d, ci = paired_brier_ci(P, B, Y, n_boot, seed)
    res["model_vs_home_rate"] = dict(mean_brier_diff=d, ci95=ci)
    res["per_season"] = [dict(season=s, **{k: v for k, v in _stats([p for (g, p) in test if g["season"] == s],
                                                                    [g["home_won"] for (g, p) in test if g["season"] == s]).items()},
                              brier_home_rate=brier([base] * sum(1 for x in S if x == s),
                                                    [g["home_won"] for (g, p) in test if g["season"] == s]))
                         for s in res["test_seasons"]]
    res["calibration"] = [dict(c, reliable=c["n"] >= 30) for c in calibration(P, Y)]
    res["gate_vs_home_rate"] = season_gate(P, B, Y, S, n_boot=n_boot, seed=seed)
    mk = [(p, g) for g, p in test if g["mkt"] is not None]
    if mk:
        mp, mm, my, ms = [p for p, _ in mk], [g["mkt"] for _, g in mk], [g["home_won"] for _, g in mk], [g["season"] for _, g in mk]
        d2, ci2 = paired_brier_ci(mp, mm, my, n_boot, seed)
        res["vs_closing_market"] = dict(n=len(mk), model=_stats(mp, my), market=_stats(mm, my),
                                        mean_brier_diff=d2, ci95=ci2,
                                        gate=season_gate(mp, mm, my, ms, n_boot=n_boot, seed=seed))
    if sport == "tennis":
        b = fit_rank_baseline(train)
        rk = [(p, g) for g, p in test if g["rank_home"] and g["rank_away"]]
        if b is not None and rk:
            rp = [1 / (1 + math.exp(-b * (math.log(g["rank_away"]) - math.log(g["rank_home"])))) for _, g in rk]
            mp, my = [p for p, _ in rk], [g["home_won"] for _, g in rk]
            d3, ci3 = paired_brier_ci(mp, rp, my, n_boot, seed)
            res["vs_ranking_baseline"] = dict(n=len(rk), fitted_b=b, model=_stats(mp, my), ranking=_stats(rp, my),
                                              mean_brier_diff=d3, ci95=ci3,
                                              gate=season_gate(mp, rp, my, [g["season"] for _, g in rk],
                                                               n_boot=n_boot, seed=seed))
    res["status"] = STATUS
    return res


def coverage(conn):
    out = {}
    for (sport,) in conn.execute("SELECT DISTINCT sport FROM events").fetchall():
        seasons = {}
        for r in conn.execute("SELECT e.context, r.home_won IS NOT NULL AS has FROM events e "
                              "LEFT JOIN results r USING(event_id) WHERE e.sport=?", (sport,)):
            s = str(json.loads(r["context"]).get("season"))
            d = seasons.setdefault(s, dict(events=0, results=0))
            d["events"] += 1
            d["results"] += int(r["has"])
        mm = conn.execute("SELECT MIN(commence_utc), MAX(commence_utc), COUNT(*) FROM events WHERE sport=?", (sport,)).fetchone()
        out[sport] = dict(events=mm[2], first=mm[0], last=mm[1], seasons=dict(sorted(seasons.items())))
    out["import_batches"] = [dict(r) for r in conn.execute("SELECT * FROM import_batches ORDER BY batch_id")]
    out["reject_reasons"] = {r[0]: r[1] for r in conn.execute("SELECT reason, COUNT(*) FROM rejected_rows GROUP BY reason")}
    return out
