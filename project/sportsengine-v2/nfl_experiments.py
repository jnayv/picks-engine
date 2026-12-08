"""NFL Phase A: frozen evaluation set, baseline, data audit, factor screen, and the guarded runner that
later experiments use. Paper-only research. Nothing here changes the control model (nfl_model.py),
production picks, or any database: inputs are opened read-only.

    python3 nfl_experiments.py baseline   # control + market benchmarks on each split
    python3 nfl_experiments.py audit      # data coverage and starting-QB data quality
    python3 nfl_experiments.py screen     # which factors add information beyond the control (development only)
    python3 nfl_experiments.py all        # all three; writes experiments/nfl/phase_a.json

Inputs, frozen so every computer gets the same numbers:
  * games, results, closing odds: the golden fixture tests/golden/fixture/engine.db.gz (frozen 2026-11-25)
  * weekly player stats 1999-2025: the 27 frozen files (SPORTSENGINE_DATA or data_cache/nfl_stats),
    checked against tests/golden/real_inputs_sha256.txt before anything is computed
Only seasons up to 2025 are used. 2026 is reserved for prospective (shadow) evaluation.

Splits (every season is predicted walk-forward from earlier seasons only):
  DEV  2006-2019  tuning and exploration; may be looked at as often as needed
  CONF 2020-2025  opened ONCE per experiment, through confirm(), after a pre-registration is frozen
"""
import contextlib
import csv
import gzip
import hashlib
import heapq
import json
import math
import os
import random
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nfl_model as M  # noqa: E402
from db import utc  # noqa: E402
from evaluation import load_games  # noqa: E402
from ingest import canon_team  # noqa: E402
from metrics import brier, log_loss, accuracy, calibration, paired_brier_ci, block_bootstrap_ci, season_gate  # noqa: E402

DEV = tuple(range(2006, 2020))
CONF = tuple(range(2020, 2026))
LAST_SEASON = 2025
FIXTURE_DB = os.path.join(HERE, "tests", "golden", "fixture", "engine.db.gz")
STATS_HASHES = os.path.join(HERE, "tests", "golden", "real_inputs_sha256.txt")
OUT_DIR = os.path.join(HERE, "experiments", "nfl")


# ------------------------------------------------------------------ inputs
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def data_dir():
    return os.environ.get("SPORTSENGINE_DATA", os.path.join(HERE, "data_cache", "nfl_stats"))


def check_stats(stats_dir):
    """The 27 stats files must be byte-identical to the frozen ones. Returns {name: sha256}."""
    want = dict(reversed(line.split()) for line in open(STATS_HASHES) if line.strip())
    got = {}
    for name, h in sorted(want.items()):
        p = os.path.join(stats_dir, name)
        if not os.path.exists(p):
            raise RuntimeError(f"missing frozen stats file {p}")
        got[name] = _sha(p)
        if got[name] != h:
            raise RuntimeError(f"{name} differs from the frozen copy (sha256 {got[name][:12]} != {h[:12]})")
    return got


@contextlib.contextmanager
def open_inputs(db_path=None, stats_dir=None):
    """Yields ctx: games (seasons <= 2025), stats dir, and a manifest of input hashes."""
    stats_dir = stats_dir or data_dir()
    tmp = None
    if db_path is None:
        tmp = tempfile.mkdtemp(prefix="nfl_phase_a_")
        db_path = os.path.join(tmp, "engine.db")
        with gzip.open(FIXTURE_DB, "rb") as a, open(db_path, "wb") as b:
            shutil.copyfileobj(a, b)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        stats_hashes = check_stats(stats_dir)
        games = [g for g in load_games(conn, "nfl") if g["season"] is not None and g["season"] <= LAST_SEASON]
        gh = hashlib.sha256(json.dumps([[g["id"], g["date"], g["avail"], g["home"], g["away"], g["home_won"],
                                         g["mkt"], g["close_spread"], g["home_score"], g["away_score"]]
                                        for g in games], default=str).encode()).hexdigest()
        yield dict(games=games, stats_dir=stats_dir, by={g["id"]: g for g in games},
                   manifest=dict(db=os.path.basename(FIXTURE_DB) if tmp else db_path,
                                 db_sha256=_sha(FIXTURE_DB) if tmp else _sha(db_path),
                                 games_sha256=gh, n_games=len(games), stats_sha256=stats_hashes))
    finally:
        conn.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ control and markets
def control_predictions(ctx):
    """nfl_v2 walk-forward probabilities, computed exactly as edge_report.walk_forward_probs does."""
    if "ctrl" not in ctx:
        tg, qg = M.load_player_stats(ctx["stats_dir"])
        ctx["tg"], ctx["qg"] = tg, qg
        rows = M.build_features([dict(g) for g in ctx["games"]], tg, qg)
        ctx["rows"] = rows
        ctx["ctrl"] = {g["id"]: p for g, p, _ in M.walk_forward_predict(rows, 2006)}
    return ctx["ctrl"]


def _logit(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def spread_market(ctx):
    """Closing spread turned into a home-win probability by a logistic curve fitted walk-forward
    (season s uses seasons 1999..s-1 only). Available for every season, unlike the moneyline."""
    games = [g for g in ctx["games"] if g["close_spread"] is not None]
    out = {}
    for s in sorted({g["season"] for g in games if g["season"] >= 2006}):
        tr = [g for g in games if g["season"] < s]
        w = M.fit_logistic([[1.0, g["close_spread"]] for g in tr], [g["home_won"] for g in tr], l2=0.0)
        for g in games:
            if g["season"] == s:
                out[g["id"]] = M.sigmoid(w[0] + w[1] * g["close_spread"])
    return out


# ------------------------------------------------------------------ comparison
def calib_line(p, y):
    """Calibration intercept and slope: logistic fit of the outcome on logit(p). Perfect = (0, 1)."""
    w = M.fit_logistic([[1.0, _logit(q)] for q in p], y, l2=0.0)
    return round(w[0], 4), round(w[1], 4)


def _paired_ll_ci(p_a, p_b, y, n_boot=2000, seed=7):
    def ll(p, t):
        p = min(max(p, 1e-9), 1 - 1e-9)
        return -(t * math.log(p) + (1 - t) * math.log(1 - p))
    d = [ll(a, t) - ll(b, t) for a, b, t in zip(p_a, p_b, y)]
    n, rng = len(d), random.Random(seed)
    boots = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return sum(d) / n, (boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1])


def summary(p, y):
    return dict(n=len(y), brier=round(brier(p, y), 5), log_loss=round(log_loss(p, y), 5),
                accuracy=round(accuracy(p, y), 4), calib_intercept_slope=calib_line(p, y))


def compare(ctx, ids, cand, base, label_cand="candidate", label_base="control"):
    """Paired comparison of two probability sets on exactly the same games."""
    by = ctx["by"]
    ids = sorted(ids)
    y = [by[i]["home_won"] for i in ids]
    pa, pb = [cand[i] for i in ids], [base[i] for i in ids]
    seasons = [by[i]["season"] for i in ids]
    weeks = [f"{by[i]['season']}-{(by[i]['details'] or {}).get('week')}" for i in ids]
    d, ci = paired_brier_ci(pa, pb, y)
    dw, ciw, _nblocks = block_bootstrap_ci(pa, pb, y, weeks)
    dl, cil = _paired_ll_ci(pa, pb, y)
    per = []
    for s in sorted(set(seasons)):
        k = [j for j, x in enumerate(seasons) if x == s]
        yy = [y[j] for j in k]
        per.append(dict(season=s, n=len(k), **{label_cand: round(brier([pa[j] for j in k], yy), 4),
                                                 label_base: round(brier([pb[j] for j in k], yy), 4)}))
    return {label_cand: summary(pa, y), label_base: summary(pb, y),
            "brier_diff": round(d, 5), "brier_ci95_games": [round(c, 5) for c in ci],
            "brier_ci95_week_blocks": [round(c, 5) for c in ciw],
            "logloss_diff": round(dl, 5), "logloss_ci95": [round(c, 5) for c in cil],
            "season_gate": season_gate(pa, pb, y, seasons), "per_season": per,
            "note": "negative diff = first model better; identical games for both"}


def split_ids(ctx, seasons, need_market=False):
    ctrl = control_predictions(ctx)
    return [i for i in ctrl if ctx["by"][i]["season"] in seasons
            and (not need_market or ctx["by"][i]["mkt"] is not None)]


# ------------------------------------------------------------------ guarded runner for experiments
def dev_compare(ctx, cand, label="candidate"):
    """Development seasons only. Candidates may be compared here as often as needed."""
    ids = [i for i in split_ids(ctx, DEV) if i in cand]
    return compare(ctx, ids, cand, control_predictions(ctx), label)


def confirm(ctx, experiment_id, prereg, cand_fn, out_dir=OUT_DIR):
    """The ONE look at the confirmation seasons for an experiment. prereg (dict) must already be saved
    to <out_dir>/prereg/<id>.json, byte-identical; the result is written to <out_dir>/confirm/<id>.json
    and a second call for the same id is refused. cand_fn(ctx) returns {game_id: p} for all games."""
    pre_path = os.path.join(out_dir, "prereg", f"{experiment_id}.json")
    res_path = os.path.join(out_dir, "confirm", f"{experiment_id}.json")
    if os.path.exists(res_path):
        raise RuntimeError(f"confirmation for {experiment_id} already run: {res_path}")
    if not os.path.exists(pre_path):
        raise RuntimeError(f"no pre-registration saved at {pre_path}")
    with open(pre_path, "rb") as f:
        raw = f.read()
    if json.loads(raw) != prereg:
        raise RuntimeError("pre-registration on disk differs from the one passed in")
    cand = cand_fn(ctx)
    ids = [i for i in split_ids(ctx, CONF) if i in cand]
    res = dict(experiment_id=experiment_id, prereg_sha256=hashlib.sha256(raw).hexdigest(),
               run_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), inputs=ctx["manifest"],
               vs_control=compare(ctx, ids, cand, control_predictions(ctx)))
    mk = [i for i in ids if ctx["by"][i]["mkt"] is not None]
    res["vs_closing_moneyline"] = compare(ctx, mk, cand, {i: ctx["by"][i]["mkt"] for i in mk}, "candidate", "market")
    os.makedirs(os.path.dirname(res_path), exist_ok=True)
    with open(res_path, "x") as f:                    # "x": never overwrite
        json.dump(res, f, indent=1, default=str)
    return res


# ------------------------------------------------------------------ baseline
def baseline(ctx):
    ctrl = control_predictions(ctx)
    spread = spread_market(ctx)
    by = ctx["by"]
    out = {}
    for name, seasons in (("development_2006_2019", DEV), ("confirmation_2020_2025", CONF)):
        ids = [i for i in split_ids(ctx, seasons) if i in spread]
        mk = [i for i in ids if by[i]["mkt"] is not None]
        y = [by[i]["home_won"] for i in ids]
        out[name] = dict(
            control_all_games=summary([ctrl[i] for i in ids], y),
            control_vs_spread_market=compare(ctx, ids, ctrl, spread, "control", "spread_market"),
            control_vs_moneyline=compare(ctx, mk, ctrl, {i: by[i]["mkt"] for i in mk}, "control", "moneyline"),
            reliability=calibration([ctrl[i] for i in ids], y),
            home=dict(mean_p_control=round(sum(ctrl[i] for i in ids) / len(ids), 4),
                      home_win_rate=round(sum(y) / len(y), 4),
                      mean_p_spread_market=round(sum(spread[i] for i in ids) / len(ids), 4)))
    return out


# ------------------------------------------------------------------ team-game stats from the stats files
NUM = ["passing_epa", "rushing_epa", "attempts", "sacks_suffered", "carries", "passing_interceptions",
       "sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost"]


def _f(x):
    try:
        v = float(x)
        return 0.0 if math.isnan(v) else v
    except (TypeError, ValueError):
        return 0.0


def team_games(stats_dir):
    """{(game_id, team): dict(pass_epa, rush_epa, dropbacks, carries, turnovers, qbs={pid: plays})}"""
    out = {}
    for y in range(1999, LAST_SEASON + 1):
        with open(os.path.join(stats_dir, f"stats_player_week_{y}.csv"), newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                gid, team = r.get("game_id"), canon_team(r.get("team"))
                if not gid or not team:
                    continue
                v = {k: _f(r.get(k)) for k in NUM}
                t = out.setdefault((gid, team), dict(pass_epa=0.0, rush_epa=0.0, dropbacks=0.0, carries=0.0,
                                                     turnovers=0.0, qbs={}, players=set()))
                t["players"].add(r.get("player_id"))
                t["pass_epa"] += v["passing_epa"]
                t["rush_epa"] += v["rushing_epa"]
                t["dropbacks"] += v["attempts"] + v["sacks_suffered"]
                t["carries"] += v["carries"]
                t["turnovers"] += (v["passing_interceptions"] + v["sack_fumbles_lost"] + v["rushing_fumbles_lost"]
                                   + v["receiving_fumbles_lost"])
                if r.get("position") == "QB":
                    plays = v["attempts"] + v["sacks_suffered"] + v["carries"]
                    if plays > 0:
                        t["qbs"][r["player_id"]] = t["qbs"].get(r["player_id"], 0.0) + plays
    return out


# ------------------------------------------------------------------ data audit
def audit(ctx):
    if "tgm" not in ctx:
        ctx["tgm"] = team_games(ctx["stats_dir"])
    tgm = ctx["tgm"]
    by_season = {}
    examples = []
    for g in ctx["games"]:
        s, d = g["season"], g["details"] or {}
        b = by_season.setdefault(s, dict(games=0, qb_slots=0, listed_absent=0, listed_not_in_game=0,
                                         listed_not_labelled_qb=0, listed_minor=0, team_stats_missing=0,
                                         moneyline=0, spread=0))
        b["games"] += 1
        b["moneyline"] += g["mkt"] is not None
        b["spread"] += g["close_spread"] is not None
        gid = g["id"].split(":", 1)[1]
        for side, team in (("home", g["home"]), ("away", g["away"])):
            t = tgm.get((gid, team))
            pid = d.get(f"{side}_qb_id")
            b["qb_slots"] += 1
            if not t:
                b["team_stats_missing"] += 1
                continue
            tot = sum(t["qbs"].values())
            share = t["qbs"].get(pid, 0.0) / tot if tot else 0.0
            if pid not in t["qbs"]:
                b["listed_absent"] += 1
                b["listed_not_labelled_qb" if pid in t["players"] else "listed_not_in_game"] += 1
                if len(examples) < 12:
                    top = max(t["qbs"], key=t["qbs"].get) if t["qbs"] else None
                    examples.append(dict(game=gid, team=team, listed=d.get(f"{side}_qb_name"), listed_id=pid,
                                         actual_primary_id=top))
            elif share < 0.5:
                b["listed_minor"] += 1
    return dict(per_season=by_season, listed_absent_examples=examples,
                note=("listed_absent: the starting QB named in games.csv has no QB stats in that game, either because "
                      "he did not play at all (listed_not_in_game: the listed starter is wrong) or because the stats "
                      "file labels him with another position (listed_not_labelled_qb, e.g. Taysom Hill as TE), so the "
                      "control never credits his QB plays; listed_minor: he played but had under half of his team's "
                      "QB plays (pulled, injured, benched)"))


def qb_study(ctx):
    """Does the control's QB value capture QB quality, or the team around him? On development seasons:
    (1) how well the pre-game QB value predicts that game's pass EPA per dropback, against the team's own
    pre-game pass rating; (2) the same when a team changes QB (new QB with a track record elsewhere)."""
    if "tgm" not in ctx:
        ctx["tgm"] = team_games(ctx["stats_dir"])
    tgm = ctx["tgm"]
    control_predictions(ctx)               # loads tg/qg once and caches them in ctx
    st = M.NFLState(ctx["tg"], ctx["qg"])
    team_pass = {}                          # EW pass EPA per dropback, per team
    last_qb = {}
    rec_all, rec_change = [], []
    pending, seq, last = [], 0, None
    for g in sorted([dict(x) for x in ctx["games"]], key=lambda x: (utc(x["date"]), x["id"])):
        g.setdefault("source_game_id", g["id"].split(":", 1)[-1])
        t0 = utc(g["date"])
        while pending and pending[0][0] <= t0:
            _, _, pg = heapq.heappop(pending)
            st.update(pg)
            for team in (pg["home"], pg["away"]):
                t = tgm.get((pg["source_game_id"], team))
                if t and t["dropbacks"] > 0:
                    team_pass[team] = 0.85 * team_pass.get(team, 0.0) + 0.15 * (t["pass_epa"] / t["dropbacks"])
                if t and t["qbs"]:
                    last_qb[team] = max(t["qbs"], key=t["qbs"].get)
        if last is not None and g["season"] != last:
            st.new_season()
            team_pass = {k: 0.6 * v for k, v in team_pass.items()}
        last = g["season"]
        d = g["details"] or {}
        for side, team in (("home", g["home"]), ("away", g["away"])):
            t = tgm.get((g["source_game_id"], team))
            if g["season"] in DEV and t and t["dropbacks"] >= 15 and t["qbs"]:
                actual = max(t["qbs"], key=t["qbs"].get)
                rec = (st.qb_value(actual), team_pass.get(team, 0.0), t["pass_epa"] / t["dropbacks"])
                rec_all.append(rec)
                prior_plays = st.qb.get(actual, [0, 0])[1]
                if last_qb.get(team) and last_qb[team] != actual and prior_plays >= 100:
                    rec_change.append(rec)
        heapq.heappush(pending, (utc(g["avail"]), seq, g))
        seq += 1

    def fit(recs):
        if len(recs) < 30:
            return dict(n=len(recs))
        y = [r[2] for r in recs]
        out = dict(n=len(recs))
        for name, cols in (("qb_value_only", [0]), ("team_pass_rating_only", [1]), ("both", [0, 1])):
            X = [[1.0] + [r[c] for c in cols] for r in recs]
            b = _ols(X, y)
            pred = [sum(bi * xi for bi, xi in zip(b, x)) for x in X]
            my = sum(y) / len(y)
            r2 = 1 - sum((a - p) ** 2 for a, p in zip(y, pred)) / sum((a - my) ** 2 for a in y)
            out[name] = dict(r2=round(r2, 4), coef=[round(v, 4) for v in b])
        return out
    return dict(all_games=fit(rec_all), qb_changes=fit(rec_change),
                note="outcome: that game's pass EPA per dropback; predictors are known before kickoff")


def _ols(X, y):
    k = len(X[0])
    A = [[sum(x[i] * x[j] for x in X) for j in range(k)] for i in range(k)]
    b = [sum(x[i] * t for x, t in zip(X, y)) for i in range(k)]
    return M._solve(A, b)


# ------------------------------------------------------------------ factor screen (development only)
def signals(ctx, alpha=0.15, regress=0.40):
    """Pre-game factor values for every game, home minus away, built in one chronological pass that
    only uses games whose result was available before kickoff (same rule as the control)."""
    if "tgm" not in ctx:
        ctx["tgm"] = team_games(ctx["stats_dir"])
    tgm = ctx["tgm"]
    R = {}                                   # team -> EW ratings
    keys = ["off_pass", "off_rush", "def_pass", "def_rush", "off_epp", "def_epp", "to_comm", "to_forced",
            "adj_off", "adj_def"]
    home_hist = []                           # (season, home margin) of games already available
    out = {}
    pending, seq, last = [], 0, None

    def ew(team, k, v):
        r = R.setdefault(team, {})
        r[k] = (1 - alpha) * r.get(k, 0.0) + alpha * v

    for g in sorted(ctx["games"], key=lambda x: (utc(x["date"]), x["id"])):
        t0 = utc(g["date"])
        while pending and pending[0][0] <= t0:
            _, _, pg = heapq.heappop(pending)
            gid = pg["id"].split(":", 1)[1]
            sides = ((pg["home"], pg["away"]), (pg["away"], pg["home"]))
            stats = {tm: tgm.get((gid, tm)) for tm in (pg["home"], pg["away"])}
            if all(stats.values()):
                snap = {tm: dict(R.get(tm, {})) for tm in (pg["home"], pg["away"])}
                for tm, op in sides:
                    a, b = stats[tm], stats[op]
                    plays_a, plays_b = a["dropbacks"] + a["carries"], b["dropbacks"] + b["carries"]
                    if plays_a <= 0 or plays_b <= 0:
                        continue
                    off = (a["pass_epa"] + a["rush_epa"]) / plays_a
                    dfn = (b["pass_epa"] + b["rush_epa"]) / plays_b
                    ew(tm, "off_epp", off)
                    ew(tm, "def_epp", dfn)
                    if a["dropbacks"] > 0:
                        ew(tm, "off_pass", a["pass_epa"] / a["dropbacks"])
                    if a["carries"] > 0:
                        ew(tm, "off_rush", a["rush_epa"] / a["carries"])
                    if b["dropbacks"] > 0:
                        ew(tm, "def_pass", b["pass_epa"] / b["dropbacks"])
                    if b["carries"] > 0:
                        ew(tm, "def_rush", b["rush_epa"] / b["carries"])
                    ew(tm, "to_comm", a["turnovers"])
                    ew(tm, "to_forced", b["turnovers"])
                    # opponent-adjusted: how much better than the opponent usually allows / produces
                    ew(tm, "adj_off", off - snap[op].get("def_epp", 0.0))
                    ew(tm, "adj_def", dfn - snap[op].get("off_epp", 0.0))
            if pg["home_score"] is not None and not pg["neutral"]:
                home_hist.append((pg["season"], pg["home_score"] - pg["away_score"]))
        if last is not None and g["season"] != last:
            for r in R.values():
                for k in r:
                    r[k] *= (1 - regress)
        last = g["season"]
        h, a = R.get(g["home"], {}), R.get(g["away"], {})
        d = g["details"] or {}
        diff = {k: h.get(k, 0.0) - a.get(k, 0.0) for k in keys}
        recent = [m for s, m in home_hist if g["season"] - 2 <= s < g["season"]]
        allh = [m for s, m in home_hist if s < g["season"]]
        diff["recent_home_edge"] = ((sum(recent) / len(recent)) - (sum(allh) / len(allh))) if recent and allh else 0.0
        diff["recent_home_edge"] *= 0.0 if g["neutral"] else 1.0
        diff["div_game"] = float(d.get("div_game") or 0)
        diff["dome"] = 1.0 if (d.get("roof") in ("dome", "closed")) else 0.0
        diff["week_frac"] = min((d.get("week") or 1), 18) / 18.0
        out[g["id"]] = diff
        heapq.heappush(pending, (utc(g["avail"]), seq, g))
        seq += 1
    return out


SCREEN = {
    # name: (plain description, function(signal dict, control logit) -> extra feature values)
    "recalibration_only": ("refit the control's own probability on recent seasons (no new information)", lambda s, z: []),
    "recent_home_edge": ("home margin over the last 2 seasons vs all earlier seasons", lambda s, z: [s["recent_home_edge"]]),
    "off_def_epa_per_play": ("offense and defense EPA per play, separately", lambda s, z: [s["off_epp"], s["def_epp"]]),
    "pass_rush_split": ("pass and rush EPA per play, offense and defense", lambda s, z: [s["off_pass"], s["off_rush"], s["def_pass"], s["def_rush"]]),
    "opponent_adjusted_epa": ("EPA per play relative to what each opponent usually allows / produces", lambda s, z: [s["adj_off"], s["adj_def"]]),
    "turnovers": ("recent turnovers committed and forced", lambda s, z: [s["to_comm"], s["to_forced"]]),
    "season_progress": ("is the control too cautious or too bold as the season goes on (week x logit)", lambda s, z: [s["week_frac"] * z, s["week_frac"]]),
    "divisional_dome": ("divisional game, dome", lambda s, z: [s["div_game"], s["dome"]]),
}


def screen(ctx, first=2010):
    """For each factor: does adding it to the control's own probability improve out-of-sample predictions
    on development seasons? Each season s in [first, 2019] is predicted by a logistic model fitted on
    2006..s-1 (control walk-forward probability as an offset-like input, plus the factor). Compared with
    the same model WITHOUT the factor ('recalibration_only'), so a gain is new information, not just
    recalibration. Factor values are standardised on the training seasons only."""
    ctrl = control_predictions(ctx)
    sig = ctx.setdefault("signals", signals(ctx))
    by = ctx["by"]
    ids = sorted(i for i in ctrl if by[i]["season"] in DEV)
    res, preds = {}, {}
    for name, (desc, fn) in SCREEN.items():
        p_out = {}
        for s in range(first, DEV[-1] + 1):
            tr = [i for i in ids if by[i]["season"] < s]
            te = [i for i in ids if by[i]["season"] == s]
            feat = lambda i: [_logit(ctrl[i])] + fn(sig[i], _logit(ctrl[i]))  # noqa: E731
            Xtr = [feat(i) for i in tr]
            k = len(Xtr[0])
            mu = [sum(x[j] for x in Xtr) / len(Xtr) for j in range(k)]
            sd = [max(1e-9, math.sqrt(sum((x[j] - mu[j]) ** 2 for x in Xtr) / len(Xtr))) for j in range(k)]
            mu[0], sd[0] = 0.0, 1.0                   # keep the control logit on its own scale
            z = lambda x: [1.0] + [(v - m) / q for v, m, q in zip(x, mu, sd)]  # noqa: E731
            w = M.fit_logistic([z(x) for x in Xtr], [by[i]["home_won"] for i in tr], l2=1.0)
            for i in te:
                p_out[i] = M.sigmoid(sum(a * b for a, b in zip(w, z(feat(i)))))
        preds[name] = p_out
    test_ids = sorted(preds["recalibration_only"])
    y = [by[i]["home_won"] for i in test_ids]
    base = [preds["recalibration_only"][i] for i in test_ids]
    raw = [ctrl[i] for i in test_ids]
    for name, (desc, _) in SCREEN.items():
        p = [preds[name][i] for i in test_ids]
        ref = raw if name == "recalibration_only" else base
        d, ci = paired_brier_ci(p, ref, y)
        dl, cil = _paired_ll_ci(p, ref, y)
        res[name] = dict(description=desc, compared_with="control as is" if name == "recalibration_only"
                         else "control recalibrated (same model without the factor)",
                         n=len(y), brier_diff=round(d, 5), brier_ci95=[round(c, 5) for c in ci],
                         logloss_diff=round(dl, 5), logloss_ci95=[round(c, 5) for c in cil])
    return dict(seasons=[first, DEV[-1]], factors=res,
                note="development seasons only; negative diff = the factor adds information")


# ------------------------------------------------------------------ CLI
def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["baseline", "audit", "screen", "all"])
    ap.add_argument("--db", help="default: the frozen golden fixture")
    ap.add_argument("--stats-dir")
    ap.add_argument("--out", help=f"write JSON here (default for 'all': {OUT_DIR}/phase_a.json)")
    a = ap.parse_args(argv)
    with open_inputs(a.db, a.stats_dir) as ctx:
        res = dict(inputs=ctx["manifest"])
        control_predictions(ctx)
        if a.cmd in ("baseline", "all"):
            res["baseline"] = baseline(ctx)
        if a.cmd in ("audit", "all"):
            res["audit"] = audit(ctx)
            res["qb_study"] = qb_study(ctx)
        if a.cmd in ("screen", "all"):
            res["screen"] = screen(ctx)
    out = a.out or (os.path.join(OUT_DIR, "phase_a.json") if a.cmd == "all" else None)
    text = json.dumps(res, indent=1, default=str)
    if out:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w") as f:
            f.write(text)
        print("written", out)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
