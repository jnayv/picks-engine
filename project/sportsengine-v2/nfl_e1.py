"""E1: recency-weighted refit (experimental candidate "nfl_e1_recency"; the control is never changed).

What E1 changes, and nothing else
- The control refits its logistic weights before each season on every game from 2002 to the season
  before, all counted equally. E1 refits on the same games, but a game from k seasons before the most
  recent one counts 0.5 ** (k / h): with half-life h = 4, last season counts 1, four seasons back 0.5,
  eight back 0.25. The weights (home advantage, QB, margin...) can therefore follow changes in the game.
- Same features, same ratings, same QB records (the control's original data, NOT E4's), same L2 penalty,
  same walk-forward schedule. h = infinity reproduces the control exactly (tested).
- One setting, h, chosen from a fixed grid on development seasons 2006-2019 only (lowest log loss), then
  frozen in the pre-registration before the single confirmation run on 2020-2025.

Run:  python3 nfl_e1.py dev       grid on development seasons -> experiments/nfl/e1/dev.json
      python3 nfl_e1.py prereg    write the pre-registration with the chosen h (refuses to overwrite)
      python3 nfl_e1.py confirm   the one confirmation look (refuses a second run)
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nfl_experiments as X  # noqa: E402
import nfl_model as M  # noqa: E402
from metrics import brier, log_loss  # noqa: E402

MODEL_ID = "nfl_e1_recency"
EXPERIMENT_ID = "E1_recency_weighting_v1"
GRID = (2, 3, 4, 6, 8, 12, math.inf)          # half-life in seasons; inf = control
E1_DIR = os.path.join(X.OUT_DIR, "e1")


# ------------------------------------------------------------------ weighted fit
def fit_logistic_weighted(X_, y, wts, l2=1.0, iters=25):
    """nfl_model.fit_logistic with a weight per row. With every weight 1.0 the arithmetic is identical,
    so the result equals the control's fit bit for bit."""
    k = len(X_[0])
    w = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        H = [[0.0] * k for _ in range(k)]
        for x, t, c in zip(X_, y, wts):
            z = sum(a * b for a, b in zip(w, x))
            pr = 1 / (1 + math.exp(-max(-30, min(30, z))))
            r = pr * (1 - pr)
            for i in range(k):
                g[i] += (pr - t) * x[i] * c
                xi = x[i] * r * c
                Hi = H[i]
                for j in range(k):
                    Hi[j] += xi * x[j]
        for i in range(1, k):
            g[i] += l2 * w[i]
            H[i][i] += l2
        step = M._solve(H, g)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return w


def season_weight(age, half_life):
    return 1.0 if math.isinf(half_life) else 0.5 ** (age / half_life)


def walk_forward_predict(rows, first_season, half_life, train_from=2002, features=M.FEATURES,
                         min_prior=10, l2=1.0, last_season=None):
    """nfl_model.walk_forward_predict with recency weights. Season s is fitted on seasons
    [train_from, s-1] only; a game from season s-1-age gets weight 0.5 ** (age / half_life)."""
    seasons = sorted({g["season"] for g, _, _ in rows if g["season"] >= first_season
                      and (last_season is None or g["season"] <= last_season)})
    out = []
    for s in seasons:
        tr = [(f, g["home_won"], season_weight(s - 1 - g["season"], half_life))
              for g, f, n in rows if train_from <= g["season"] < s and n >= min_prior]
        w = fit_logistic_weighted([[1.0] + [f[k] for k in features] for f, _, _ in tr],
                                  [t for _, t, _ in tr], [c for _, _, c in tr], l2=l2)
        for g, f, n in rows:
            if g["season"] == s and n >= min_prior:
                out.append((g, M.sigmoid(w[0] + sum(wi * f[k] for wi, k in zip(w[1:], features))), w))
    return out


def predictions(ctx, half_life, last_season=None):
    X.control_predictions(ctx)                       # control rows: original data and QB records
    return {g["id"]: p for g, p, _ in walk_forward_predict(ctx["rows"], 2006, half_life, last_season=last_season)}


# ------------------------------------------------------------------ development
def dev_grid(ctx, out_dir=E1_DIR):
    """Every half-life on development seasons only; the fits never see a season after 2019."""
    ctrl = X.control_predictions(ctx)
    ids = X.split_ids(ctx, X.DEV)
    y = [ctx["by"][i]["home_won"] for i in ids]
    grid = []
    for h in GRID:
        p = predictions(ctx, h, last_season=max(X.DEV))
        grid.append(dict(half_life="inf" if math.isinf(h) else h,
                         log_loss=round(log_loss([p[i] for i in ids], y), 5),
                         brier=round(brier([p[i] for i in ids], y), 5), _p=p))
    best = min(grid, key=lambda r: (r["log_loss"], r["half_life"] == "inf"))
    res = dict(model_id=MODEL_ID, grid=[{k: v for k, v in r.items() if k != "_p"} for r in grid],
               chosen_half_life=best["half_life"],
               control=dict(log_loss=round(log_loss([ctrl[i] for i in ids], y), 5),
                            brier=round(brier([ctrl[i] for i in ids], y), 5)),
               chosen_vs_control=X.dev_compare(ctx, best["_p"], "e1"),
               note="development seasons 2006-2019 only; h chosen by lowest log loss; ties go to the finite h")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "dev.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    return res


def chosen_half_life(out_dir=E1_DIR):
    with open(os.path.join(out_dir, "dev.json")) as f:
        h = json.load(f)["chosen_half_life"]
    return math.inf if h == "inf" else h


# ------------------------------------------------------------------ pre-registration and confirmation
def prereg_dict(ctx, half_life):
    sha = lambda n: X._sha(os.path.join(HERE, n))  # noqa: E731
    return dict(
        experiment_id=EXPERIMENT_ID, model_id=MODEL_ID,
        hypothesis=("Weighting recent seasons more when refitting the control's logistic weights improves its "
                    "probabilities on 2020-2025, where the control drifted (home advantage, calibration)."),
        candidate=("nfl_e1.predictions(ctx, half_life): control rows (original data and QB records, not E4), "
                   "same features, L2 and walk-forward schedule; training game weight 0.5 ** (age / half_life)"),
        half_life=half_life,
        half_life_chosen_by="lowest development log loss 2006-2019 over grid 2, 3, 4, 6, 8, 12, inf",
        code_sha256={n: sha(n) for n in ("nfl_e1.py", "nfl_model.py", "nfl_experiments.py")},
        inputs=dict(db_sha256=ctx["manifest"]["db_sha256"], games_sha256=ctx["manifest"]["games_sha256"],
                    stats_files=len(ctx["manifest"]["stats_sha256"])),
        games="every confirmation game (2020-2025) the control scores; identical games for both models",
        primary="Brier difference E1 minus control, 95% interval from week-block bootstrap",
        decision=("improved: the whole Brier interval is below 0 and the log-loss interval's upper end is at or "
                  "below 0; worse: the whole Brier interval is above 0; otherwise inconclusive"),
        secondary=["log loss difference and interval", "calibration intercept/slope", "mean home probability vs "
                   "home win rate", "seasons improved of 6", "comparison with the closing moneyline"],
        promotion="none from this run; an improved result goes to prospective shadow next to the control")


def write_prereg(ctx, out_dir=X.OUT_DIR):
    h = chosen_half_life()
    if math.isinf(h):
        raise RuntimeError("development chose h = inf (no recency weighting): nothing to confirm")
    p = os.path.join(out_dir, "prereg", f"{EXPERIMENT_ID}.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "x") as f:
        json.dump(prereg_dict(ctx, h), f, indent=1, sort_keys=True)
    return p


def verdict(res):
    lo, hi = res["brier_ci95_week_blocks"]
    if hi < 0 and res["logloss_ci95"][1] <= 0:
        return "improved"
    if lo > 0:
        return "worse"
    return "inconclusive"


def confirm_and_report(ctx, out_dir=X.OUT_DIR):
    h = chosen_half_life()
    res = X.confirm(ctx, EXPERIMENT_ID, prereg_dict(ctx, h), lambda c: predictions(c, h), out_dir=out_dir)
    p, ctrl = predictions(ctx, h), X.control_predictions(ctx)
    ids = X.split_ids(ctx, X.CONF)
    y = [ctx["by"][i]["home_won"] for i in ids]
    summ = dict(model_id=MODEL_ID, half_life=h, verdict=verdict(res["vs_control"]),
                home=dict(mean_p_e1=round(sum(p[i] for i in ids) / len(ids), 4),
                          mean_p_control=round(sum(ctrl[i] for i in ids) / len(ids), 4),
                          home_win_rate=round(sum(y) / len(y), 4)),
                weights_by_season={s: [round(v, 4) for v in w] for s, w in _weights(ctx, h).items()})
    os.makedirs(os.path.join(out_dir, "e1"), exist_ok=True)
    with open(os.path.join(out_dir, "e1", "confirm_summary.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    return res, summ


def _weights(ctx, h):
    """Fitted weights per season for E1 and the control (for the report: e.g. how the home weight moves)."""
    out = {}
    for name, hh in (("e1", h), ("control", math.inf)):
        seen = set()
        for g, _, w in walk_forward_predict(ctx["rows"], 2006, hh):
            if g["season"] not in seen:
                seen.add(g["season"])
                out[f"{name}_{g['season']}"] = w
    return out


def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else "dev"
    with X.open_inputs() as ctx:
        if cmd == "dev":
            r = dev_grid(ctx)
            print(json.dumps({k: v for k, v in r.items() if k != "chosen_vs_control"}, indent=1, default=str))
        elif cmd == "prereg":
            print("written", write_prereg(ctx))
        elif cmd == "confirm":
            res, summ = confirm_and_report(ctx)
            print(json.dumps(dict(summary={k: v for k, v in summ.items() if k != "weights_by_season"},
                                  vs_control={k: res["vs_control"][k] for k in res["vs_control"] if k != "per_season"}),
                             indent=1, default=str))
        else:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
