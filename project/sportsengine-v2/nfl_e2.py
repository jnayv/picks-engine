"""E2-QB: seasonal fading of QB records (experimental candidate "nfl_e2_qb_fade"; the control is never changed).

Exactly what changes
- The control keeps, per QB, an exponentially weighted EPA total and play total (decayed 10% each time he
  plays). E2-QB adds one step: at each season boundary - when the control's state starts a new season,
  before that season's first game - every QB's EPA total and play total are multiplied by (1 - s).
  QB value is still (EPA total + 150 * -0.20) / (play total + 150), so stale history is pulled toward the
  replacement level. Nothing else changes: same inputs (the control's original QB records and named
  starters, not E4's), features, ratings, settings, L2 penalty and walk-forward schedule. s = 0 is the control.
- Two settings only, fixed in advance: s = 0.25 and s = 0.50. The one with lower development log loss
  (2006-2019) is chosen; it goes to the single 2020-2025 run only if it beats the control in development on
  both log loss and Brier (point estimates). 2020-2025 is PREVIOUSLY EXAMINED historical evidence, not an
  untouched confirmation set (it was looked at in the deterioration investigation).

Run:  python3 nfl_e2.py dev       both settings on 2006-2019 -> experiments/nfl/e2/dev.json
      python3 nfl_e2.py prereg    pre-registration with the chosen setting (refuses to overwrite)
      python3 nfl_e2.py confirm   the one 2020-2025 run (refuses a second run) and the reports
"""
import csv
import heapq
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nfl_experiments as X  # noqa: E402
import nfl_model as M  # noqa: E402
from db import utc  # noqa: E402

MODEL_ID = "nfl_e2_qb_fade"
EXPERIMENT_ID = "E2_qb_seasonal_fade_v1"
SETTINGS = (0.25, 0.50)
E2_DIR = os.path.join(X.OUT_DIR, "e2")
EVIDENCE_STATUS = "previously_examined"
EVIDENCE_LABEL = "previously examined historical evidence (not an untouched confirmation set)"
PRACTICAL = 0.001          # Brier change we call practically meaningful: a tenth of the ~0.010 gap to the market


# ------------------------------------------------------------------ candidate
class FadeState(M.NFLState):
    """The control's state; at each new season every QB's totals are multiplied by (1 - fade)."""

    def __init__(self, team_game, qb_game, fade, **p):
        super().__init__(team_game, qb_game, **p)
        self.fade = fade

    def new_season(self):
        super().new_season()
        if self.fade:
            k = 1.0 - self.fade
            self.qb = {pid: [e * k, pl * k] for pid, (e, pl) in self.qb.items()}


def build_features(games, team_game, qb_game, fade, **params):
    """nfl_model.build_features with FadeState: same chronological pass and availability rule."""
    st = FadeState(team_game, qb_game, fade, **params)
    out, pending, seq, last = [], [], 0, None
    for g in sorted(games, key=lambda x: (utc(x["date"]), x["id"])):
        g.setdefault("source_game_id", g["id"].split(":", 1)[-1])
        t0 = utc(g["date"])
        while pending and pending[0][0] <= t0:
            st.update(heapq.heappop(pending)[2])
        if last is not None and g.get("season") != last:
            st.new_season()
        last = g.get("season")
        out.append((g, st.features(g), min(st.n.get(g["home"], 0), st.n.get(g["away"], 0))))
        if g.get("home_won") is None and g.get("home_score") is None:
            continue
        heapq.heappush(pending, (utc(g["avail"]), seq, g))
        seq += 1
    return out


def run(ctx, fade, last_season=None):
    """Rows and walk-forward probabilities. last_season limits which seasons are built and predicted, so a
    development run never touches a later season."""
    X.control_predictions(ctx)
    key = ("e2", fade, last_season)
    if key not in ctx:
        games = [dict(g) for g in ctx["games"] if last_season is None or g["season"] <= last_season]
        rows = build_features(games, ctx["tg"], ctx["qg"], fade)
        ctx[key] = dict(rows=rows, p={g["id"]: p for g, p, _ in M.walk_forward_predict(rows, 2006)})
    return ctx[key]


def predictions(ctx, fade, last_season=None):
    return run(ctx, fade, last_season)["p"]


# ------------------------------------------------------------------ subsets (defined from the control's own inputs)
def subsets(ctx):
    """QB-change games (|control qb_change| > 0.05); returning-QB games (a named starter's first 4 starts of a
    season after fewer than 4 games with QB plays the season before). Same games for both models."""
    X.control_predictions(ctx)
    feats = {g["id"]: f for g, f, _ in ctx["rows"]}
    played = {}                                    # (pid, season) -> games with QB plays (control's QB records)
    season_of = {g["id"].split(":", 1)[1]: g["season"] for g in ctx["games"]}
    for (gid, pid) in ctx["qg"]:
        if gid in season_of:
            played[(pid, season_of[gid])] = played.get((pid, season_of[gid]), 0) + 1
    starts, returning = {}, set()
    for g in sorted(ctx["games"], key=lambda x: (utc(x["date"]), x["id"])):
        d = g["details"] or {}
        for side in ("home_qb_id", "away_qb_id"):
            pid = d.get(side)
            if not pid:
                continue
            n = starts.get((pid, g["season"]), 0)
            starts[(pid, g["season"])] = n + 1
            if n < 4 and played.get((pid, g["season"] - 1), 0) < 4:
                returning.add(g["id"])
    qb_change = {i for i, f in feats.items() if abs(f["qb_change"]) > 0.05}
    return dict(qb_change=qb_change, returning_qb=returning)


def evaluate(ctx, seasons, cand, label="e2"):
    """Overall and subset comparisons with the unchanged control, plus market reference."""
    ctrl = X.control_predictions(ctx)
    ids = [i for i in X.split_ids(ctx, seasons) if i in cand]
    sub = subsets(ctx)
    out = dict(all=X.compare(ctx, ids, cand, ctrl, label))
    out["qb_change"] = X.compare(ctx, [i for i in ids if i in sub["qb_change"]], cand, ctrl, label)
    out["other_games"] = X.compare(ctx, [i for i in ids if i not in sub["qb_change"]], cand, ctrl, label)
    out["returning_qb"] = X.compare(ctx, [i for i in ids if i in sub["returning_qb"]], cand, ctrl, label)
    spread = X.spread_market(ctx)
    mk = [i for i in ids if i in spread]
    by = ctx["by"]
    from metrics import brier
    y = [by[i]["home_won"] for i in mk]
    out["vs_spread_market"] = dict(n=len(mk), gap_control=round(brier([ctrl[i] for i in mk], y) - brier([spread[i] for i in mk], y), 5),
                                   gap_e2=round(brier([cand[i] for i in mk], y) - brier([spread[i] for i in mk], y), 5))
    return out


def practical(res):
    d = res["brier_diff"]
    return "practically meaningful" if abs(d) >= PRACTICAL else f"below the practical threshold ({PRACTICAL})"


def verdict(res):
    lo, hi = res["brier_ci95_week_blocks"]
    if hi < 0 and res["logloss_ci95"][1] <= 0:
        return "consistent with an improvement"
    if lo > 0:
        return "inconsistent with an improvement"
    return "inconclusive"


# ------------------------------------------------------------------ development
def dev(ctx, out_dir=E2_DIR):
    res = dict(model_id=MODEL_ID, settings={}, note="development seasons 2006-2019 only; nothing after 2019 is built")
    for s in SETTINGS:
        p = predictions(ctx, s, last_season=max(X.DEV))
        res["settings"][str(s)] = evaluate(ctx, X.DEV, p)
    ll = {s: res["settings"][str(s)]["all"]["logloss_diff"] for s in SETTINGS}
    chosen = min(SETTINGS, key=lambda s: (ll[s], s))
    a = res["settings"][str(chosen)]["all"]
    res["chosen_setting"] = chosen
    res["gate_passed"] = a["logloss_diff"] < 0 and a["brier_diff"] < 0
    res["gate_rule"] = "chosen setting must beat the control on 2006-2019 log loss AND Brier (point estimates)"
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "dev.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    return res


def _dev_result(out_dir=E2_DIR):
    with open(os.path.join(out_dir, "dev.json")) as f:
        return json.load(f)


# ------------------------------------------------------------------ pre-registration and the one 2020-2025 run
def prereg_dict(ctx, fade):
    sha = lambda n: X._sha(os.path.join(HERE, n))  # noqa: E731
    return dict(
        experiment_id=EXPERIMENT_ID, model_id=MODEL_ID, evidence_status=EVIDENCE_STATUS, evidence_label=EVIDENCE_LABEL,
        hypothesis="Fading every QB's EPA and play totals by a fixed share at each season boundary improves the control.",
        candidate=("nfl_e2.predictions(ctx, fade): control state, features, settings, L2 and walk-forward schedule; "
                   "control's original QB records and named starters; only change: QB totals x (1 - fade) at each new season"),
        fade=fade, settings_considered=list(SETTINGS),
        chosen_by="lower development log loss 2006-2019; gate: beats control on development log loss and Brier",
        code_sha256={n: sha(n) for n in ("nfl_e2.py", "nfl_model.py", "nfl_experiments.py")},
        inputs=dict(db_sha256=ctx["manifest"]["db_sha256"], games_sha256=ctx["manifest"]["games_sha256"],
                    stats_files=len(ctx["manifest"]["stats_sha256"])),
        games="every 2020-2025 game the control scores; identical games for both models",
        primary="Brier difference E2 minus control, 95% interval from week-block bootstrap",
        decision=("consistent with an improvement: whole Brier interval below 0 and log-loss interval upper end at or "
                  "below 0; inconsistent with an improvement: whole Brier interval above 0; otherwise inconclusive"),
        practical_threshold=PRACTICAL,
        subsets=["qb_change (|control qb_change| > 0.05)", "other games", "returning_qb (first 4 starts after < 4 games "
                 "the previous season)"], subsets_status="descriptive only",
        promotion=("none from this run; requires 'consistent with an improvement' here AND >= 200 prospective shadow games "
                   "with Brier difference <= 0 and upper interval < +0.002, calibration not worse, and james's approval"))


def write_prereg(ctx, out_dir=X.OUT_DIR):
    d = _dev_result()
    if not d["gate_passed"]:
        raise RuntimeError("development gate not passed: E2-QB stops; no 2020-2025 run")
    p = os.path.join(out_dir, "prereg", f"{EXPERIMENT_ID}.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "x") as f:
        json.dump(prereg_dict(ctx, d["chosen_setting"]), f, indent=1, sort_keys=True)
    return p


def confirm_and_report(ctx, out_dir=X.OUT_DIR):
    fade = _dev_result()["chosen_setting"]
    res = X.confirm(ctx, EXPERIMENT_ID, prereg_dict(ctx, fade), lambda c: predictions(c, fade), out_dir=out_dir)
    cand = predictions(ctx, fade)
    ev = evaluate(ctx, X.CONF, cand)
    summ = dict(model_id=MODEL_ID, fade=fade, evidence_status=EVIDENCE_STATUS, evidence_label=EVIDENCE_LABEL,
                verdict=verdict(res["vs_control"]), practical=practical(res["vs_control"]), evaluation=ev)
    d = os.path.join(out_dir, "e2")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "confirm_summary.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    _changes_csv(ctx, cand, fade, X.CONF, os.path.join(d, "prediction_changes_2020_2025.csv"))
    return res, summ


def _changes_csv(ctx, cand, fade, seasons, path):
    """Every game whose pre-game inputs differ from the control's, with both probabilities."""
    ctrl = X.control_predictions(ctx)
    cf = {g["id"]: f for g, f, _ in ctx["rows"]}
    ef = {g["id"]: f for g, f, _ in run(ctx, fade, None if max(seasons) > max(X.DEV) else max(X.DEV))["rows"]}
    by, rows = ctx["by"], []
    for i in sorted(cand, key=lambda k: (by[k]["date"], k)):
        g = by[i]
        if g["season"] not in seasons or i not in ctrl:
            continue
        if any(abs(cf[i][k] - ef[i][k]) > 1e-12 for k in M.FEATURES):
            d, y = g["details"] or {}, g["home_won"]
            rows.append(dict(season=g["season"], week=d.get("week"), game=i.split(":", 1)[1], away_qb=d.get("away_qb_name"),
                             home_qb=d.get("home_qb_name"), qb_control=round(cf[i]["qb"], 4), qb_e2=round(ef[i]["qb"], 4),
                             p_home_control=round(ctrl[i], 4), p_home_e2=round(cand[i], 4),
                             p_change=round(cand[i] - ctrl[i], 4), home_won=y,
                             brier_change=round((cand[i] - y) ** 2 - (ctrl[i] - y) ** 2, 5)))
    with open(path, "w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return len(rows)


def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else "dev"
    with X.open_inputs() as ctx:
        if cmd == "dev":
            r = dev(ctx)
            for s, v in r["settings"].items():
                a, q = v["all"], v["qb_change"]
                print(s, "all", a["brier_diff"], a["brier_ci95_week_blocks"], a["logloss_diff"],
                      "| qb_change", q["brier_diff"], q["brier_ci95_week_blocks"])
            fade = r["chosen_setting"]
            n = _changes_csv(ctx, predictions(ctx, fade, max(X.DEV)), fade, X.DEV,
                             os.path.join(E2_DIR, "prediction_changes_2006_2019.csv"))
            print("chosen", fade, "gate_passed", r["gate_passed"], "games with changed inputs", n)
        elif cmd == "prereg":
            print("written", write_prereg(ctx))
        elif cmd == "confirm":
            res, summ = confirm_and_report(ctx)
            print(json.dumps({k: v for k, v in summ.items() if k != "evaluation"}, indent=1))
        else:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
