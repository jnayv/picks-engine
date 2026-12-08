"""Re-run the NFL v2 hyperparameter search on DEVELOPMENT seasons only (default 2005-2013).
Never point --hi at a season you report as out-of-sample. Usage:
  python3 tune_nfl.py engine.db STATS_DIR [--lo 2005] [--hi 2013]"""
import argparse

from db import connect
from evaluation import load_games
from metrics import log_loss
import nfl_model as M

GRID = dict(k_margin=[0.03, 0.045, 0.06, 0.08, 0.10], hfa=[1.0, 1.8, 2.6], regress=[0.2, 0.35, 0.5],
            epa_alpha=[0.05, 0.08, 0.10, 0.15], epa_regress=[0.2, 0.4, 0.6], qb_alpha=[0.03, 0.06, 0.1],
            qb_prior_plays=[75, 150, 300], qb_replacement=[-0.2, -0.1, 0.0])


def dev_logloss(games, tg, qg, params, lo, hi):
    rows = M.build_features([dict(g) for g in games], tg, qg, **params)
    pr = [(g, p) for g, p, _ in M.walk_forward_predict(rows, lo) if g["season"] <= hi]
    return log_loss([p for _, p in pr], [g["home_won"] for g, _ in pr])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db"); ap.add_argument("stats_dir")
    ap.add_argument("--lo", type=int, default=2005); ap.add_argument("--hi", type=int, default=2013)
    a = ap.parse_args()
    games = load_games(connect(a.db), "nfl")
    tg, qg = M.load_player_stats(a.stats_dir)
    best = dict(M.DEFAULTS)
    cur = dev_logloss(games, tg, qg, best, a.lo, a.hi)
    print("start", round(cur, 5))
    for rnd in range(2):                       # coordinate descent, two sweeps
        for k, vals in GRID.items():
            for v in vals:
                if v == best[k]:
                    continue
                s = dev_logloss(games, tg, qg, {**best, k: v}, a.lo, a.hi)
                if s < cur - 1e-5:
                    cur, best = s, {**best, k: v}
                    print(rnd, k, v, round(s, 5), flush=True)
    print("BEST", best, round(cur, 5))
