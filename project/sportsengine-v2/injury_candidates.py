"""Injury candidates (stage 8). The control is never refitted or modified:

    p_candidate = sigmoid( logit(p_control) + w . x )

where p_control is the unchanged control probability (NFL v2 / NBA v1, walk-forward as today) and x
are home-minus-away injury features at the shared prediction time T. w is FROZEN:
- NFL candidate `nfl_v2_inj_c1`: w fitted once on development seasons 2009-2013 (the only NFL injury
  history, all inferred-tier), with the control probability as a fixed offset.
- NBA `nba_v1_inj_prior_c1`: w from nba_injury_priors.json, written before any data; nothing learned.
- NBA `nba_v1_inj_fit_c1`: w fitted once on the first 300 graded prospective games, then frozen; it may
  only be scored on games after that window.
When a side's report is missing, its features are zero (no adjustment) and the flag is carried.
Paper research only.
"""
import json
import math
import os

import player_value as V
from nfl_model import _solve, sigmoid

NFL_MODEL_ID = "nfl_v2_inj_c1"
NBA_PRIOR_ID = "nba_v1_inj_prior_c1"
NBA_FIT_ID = "nba_v1_inj_fit_c1"
NFL_X = ("value_lost_QB", "value_lost_skill", "starters_out_OL", "starters_out_DL", "starters_out_LB",
         "starters_out_DB", "same_role_multi")
NBA_X = ("value_lost", "same_role_multi", "both_handlers_out")


def logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def nfl_x(diff):
    d = dict(diff)
    d["value_lost_skill"] = sum(d.get(f"value_lost_{r}", 0.0) for r in ("RB", "WR", "TE"))
    return [float(d.get(k, 0.0)) for k in NFL_X]


def nba_x(diff):
    return [float(diff.get(k, 0.0)) for k in NBA_X]


def fit_offset_logistic(X, offset, y, l2=1.0, iters=30):
    """Newton-Raphson logistic regression with a fixed offset and no intercept (the control already
    carries home edge and strength); L2 penalty on every weight."""
    k = len(X[0])
    w = [0.0] * k
    for _ in range(iters):
        g = [-l2 * wi for wi in w]
        H = [[(l2 if i == j else 0.0) for j in range(k)] for i in range(k)]
        for x, o, t in zip(X, offset, y):
            pr = sigmoid(o + sum(a * b for a, b in zip(w, x)))
            r = pr * (1 - pr)
            for i in range(k):
                g[i] += (t - pr) * x[i]
                for j in range(k):
                    H[i][j] += r * x[i] * x[j]
        step = _solve(H, g)
        w = [a + b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-9:
            break
    return w


def predict(w, p_control, x):
    return sigmoid(logit(p_control) + sum(a * b for a, b in zip(w, x)))


# ------------------------------------------------------------------ NFL
def fit_nfl(rows, dev=V.NFL_DEV, l2=1.0):
    """rows: [{season, p_control, x, y}] from development seasons only."""
    V.require_dev(rows, dev, "fit_nfl candidate")
    w = fit_offset_logistic([r["x"] for r in rows], [logit(r["p_control"]) for r in rows], [r["y"] for r in rows], l2)
    return dict(features=list(NFL_X), w=w, l2=l2, n=len(rows))


def build_nfl_rows(conn, stats_dir, inj_dir, seasons, mode, inferred_shift_h=None):
    """Control probabilities (unchanged walk-forward NFL v2) joined with injury features."""
    import edge_report as E
    import injury_features as F
    games, rows, by, v2, _ = E.walk_forward_probs(conn, stats_dir)
    sel = [g for g in games if g["season"] in seasons and g["id"] in v2]
    q = V.load_params(os.path.join(os.path.dirname(os.path.abspath(__file__)), "params", "nfl_player_value.json"),
                      V.NFL_TEST_FROM)["params"]
    stats = V.load_nfl_stats(stats_dir, range(min(seasons) - 2, max(seasons) + 1))
    depth = V.load_depth_charts(inj_dir, range(min(seasons) - 1, max(seasons) + 1))
    feats = F.nfl_features(conn, sel, V.NFLValuer(q, stats, depth), {k: v["p"] for k, v in q["p_plays_given_status"].items()},
                           mode=mode, inferred_shift_h=inferred_shift_h)
    return [dict(id=g["id"], season=g["season"], date=g["date"], p_control=v2[g["id"]], x=nfl_x(feats[g["id"]]["diff"]),
                 y=g["home_won"], feats=feats[g["id"]], mkt=g.get("mkt")) for g in sel]


# ------------------------------------------------------------------ NBA
def nba_prior_weights(priors):
    s = priors["margin_points_to_logit"] * priors["value_lost_to_margin_points"]
    return [-s, 0.0, 0.0]                  # home value lost lowers the home team's chance; others unset


def fit_nba_window(rows, window_games, l2=1.0):
    """Fit the NBA candidate on the FIRST `window_games` graded prospective games (time order) and
    record the window's end, after which alone it may be scored."""
    rows = sorted(rows, key=lambda r: r["date"])
    if len(rows) < window_games:
        raise ValueError(f"only {len(rows)} graded prospective games; the fit window needs {window_games}")
    win = rows[:window_games]
    w = fit_offset_logistic([r["x"] for r in win], [logit(r["p_control"]) for r in win], [r["y"] for r in win], l2)
    return dict(features=list(NBA_X), w=w, l2=l2, n=window_games, window_end_utc=win[-1]["date"])


def scorable_after_window(params, game_date):
    """The fitted NBA candidate may be scored only on games after its fit window."""
    return game_date > params["window_end_utc"]


def main(argv=None):
    import argparse
    import db
    ap = argparse.ArgumentParser(description="Fit and freeze the NFL injury candidate on development seasons")
    ap.add_argument("cmd", choices=["fit-nfl"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--inj-dir", default="data_cache/nfl_inj")
    ap.add_argument("--out", default=os.path.join("params", "nfl_injury_candidate.json"))
    a = ap.parse_args(argv)
    conn = db.connect(a.db)
    seasons = range(V.NFL_DEV[0], V.NFL_DEV[1] + 1)
    try:
        rows = build_nfl_rows(conn, a.stats_dir, a.inj_dir, seasons, mode="inclusive")
    finally:
        conn.close()
    params = fit_nfl(rows)
    h = V.data_hash(rows, ("id", "p_control", "x", "y"))
    doc = V.save_params(a.out, "nfl", params, V.NFL_DEV, V.NFL_TEST_FROM, h)
    doc["dev_rows"] = len(rows)
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
