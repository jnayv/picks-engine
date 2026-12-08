"""E4: correct the historical QB records (experimental candidate; the control is never changed).

What E4 changes, and nothing else
- History (after a game): when the starting QB named in games.csv is missing or took no QB plays in
  that game, the control credits that game's QB plays to nobody and carries the named QB's value into
  the team's QB average. E4 credits the plays to the players who actually took them, read from the
  stats file. A player counts as taking QB plays if the stats file labels him QB or he threw a pass, so
  passers labelled with another position (e.g. Taysom Hill as TE) are credited too.
- Pre-game input: unchanged. The QB value used before kickoff is still that of the starter named in
  games.csv. The game's own stats are never used to decide who starts it (james's rule 2). E4 can
  therefore improve later games' ratings, not the game whose listing is wrong.
- No parameter, no new feature, no tuning: same features, settings and walk-forward fit as the control.

Run:  python3 nfl_e4.py dev        development no-harm check, correction list (no confirmation data)
      python3 nfl_e4.py prereg     write the pre-registration (refuses to overwrite)
      python3 nfl_e4.py confirm    the one confirmation look (refuses a second run), then the report
      python3 nfl_e4.py source     how well pre-kickoff depth charts name the starter (2025, 2026)
"""
import csv
import glob
import hashlib
import heapq
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nfl_experiments as X  # noqa: E402
import nfl_model as M  # noqa: E402
from db import utc  # noqa: E402
from ingest import canon_team  # noqa: E402

EXPERIMENT_ID = "E4_qb_record_correction_v1"
E4_DIR = os.path.join(X.OUT_DIR, "e4")
DEPTH_DIR = os.path.join(HERE, "data_cache", "nfl_inj")


# ------------------------------------------------------------------ inputs
def load_passers(stats_dir):
    """Same play and EPA definitions as nfl_model.load_player_stats, but a player is included when he is
    labelled QB OR threw a pass. Returns (qb_game, team_passers, names, relabelled):
    qb_game[(gid, pid)] = (epa, plays); team_passers[(gid, team)] = [pid, ...] most plays first;
    relabelled = {(gid, pid)} of passers the stats file labels with a position other than QB."""
    qg, tp, names, relabelled = {}, {}, {}, set()
    for path in sorted(glob.glob(os.path.join(stats_dir, "stats_player_week_*.csv"))):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                gid, team, pid = r.get("game_id"), canon_team(r.get("team")), r.get("player_id")
                if not gid or not team or not pid:
                    continue
                att = M._f(r.get("attempts"))
                if r.get("position") != "QB" and att <= 0:
                    continue
                if r.get("position") != "QB":
                    relabelled.add((gid, pid))
                plays = att + M._f(r.get("sacks_suffered")) + M._f(r.get("carries"))
                if plays <= 0:
                    continue
                epa = M._f(r.get("passing_epa")) + M._f(r.get("rushing_epa"))
                e, p = qg.get((gid, pid), (0.0, 0.0))
                qg[(gid, pid)] = (e + epa, p + plays)
                d = tp.setdefault((gid, team), {})
                d[pid] = d.get(pid, 0.0) + plays
                names[pid] = r.get("player_display_name") or r.get("player_name") or pid
    return qg, {k: sorted(v, key=lambda q: (-v[q], q)) for k, v in tp.items()}, names, relabelled


# ------------------------------------------------------------------ rating state
class E4State(M.NFLState):
    """The control's state with one change in update(): a corrected side credits the players who
    actually took the QB plays. features() is inherited unchanged."""

    def __init__(self, team_game, qb_game, team_passers, relabelled=frozenset(), **p):
        super().__init__(team_game, qb_game, **p)
        self.passers, self.relabelled = team_passers, relabelled
        self.log = []

    def update(self, g):
        d, gid = g.get("details") or {}, g.get("source_game_id")
        fix = {}
        for side, team in (("home_qb_id", g["home"]), ("away_qb_id", g["away"])):
            pid = d.get(side)
            if (not pid or (gid, pid) not in self.qg) and self.passers.get((gid, team)):
                fix[side] = (team, pid)
            elif (gid, pid) in self.relabelled:      # named starter passed, but is not labelled QB
                self.log.append(dict(kind="label", game=gid, season=g.get("season"), team=team, listed_id=pid,
                                     listed_name=d.get(side.replace("_id", "_name")),
                                     credited=[(pid, round(self.qg[(gid, pid)][1], 1))]))
        if not fix:
            return super().update(g)
        super().update(dict(g, details={**d, **{s: None for s in fix}}))   # control path for everything else
        decay = 1 - self.p["qb_alpha"]
        for side, (team, pid) in fix.items():
            ps = self.passers[(gid, team)]
            for q in ps:
                e, pl = self.qg[(gid, q)]
                s = self.qb.get(q, [0.0, 0.0])
                self.qb[q] = [s[0] * decay + e, s[1] * decay + pl]
            v = self.qb_value(ps[0])
            self.team_qb[team] = 0.8 * self.team_qb.get(team, v) + 0.2 * v
            self.log.append(dict(kind="starter", game=gid, season=g.get("season"), team=team, listed_id=pid,
                                 listed_name=d.get(side.replace("_id", "_name")),
                                 credited=[(q, round(self.qg[(gid, q)][1], 1)) for q in ps]))


def build_features(games, team_game, qb_game, team_passers, relabelled=frozenset(), **params):
    """nfl_model.build_features with E4State; same chronological pass and availability rule."""
    st = E4State(team_game, qb_game, team_passers, relabelled, **params)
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
    return out, st.log


def e4_run(ctx):
    """Builds E4 rows and walk-forward probabilities for every season; caches in ctx."""
    if "e4" not in ctx:
        X.control_predictions(ctx)
        qg, tp, names, rel = load_passers(ctx["stats_dir"])
        rows, log = build_features([dict(g) for g in ctx["games"]], ctx["tg"], qg, tp, rel)
        ctx["e4"] = dict(rows=rows, log=log, names=names,
                         p={g["id"]: p for g, p, _ in M.walk_forward_predict(rows, 2006)})
    return ctx["e4"]


def e4_predictions(ctx):
    return e4_run(ctx)["p"]


# ------------------------------------------------------------------ pre-registration
def _sha(path):
    return X._sha(path)


def prereg_dict(ctx):
    return dict(
        experiment_id=EXPERIMENT_ID,
        hypothesis=("Crediting historical QB plays to the players who actually took them, when the named starter "
                    "is missing or took no QB plays (and counting passers labelled with another position), "
                    "improves the control's probabilities on 2020-2025."),
        candidate="nfl_e4.e4_predictions: control features/settings/fit unchanged; only historical QB crediting "
                  "differs; the pre-game QB is still the starter named in games.csv",
        parameters="none (no tuning)",
        code_sha256={"nfl_e4.py": _sha(os.path.join(HERE, "nfl_e4.py")),
                     "nfl_model.py": _sha(os.path.join(HERE, "nfl_model.py")),
                     "nfl_experiments.py": _sha(os.path.join(HERE, "nfl_experiments.py"))},
        inputs=dict(db_sha256=ctx["manifest"]["db_sha256"], games_sha256=ctx["manifest"]["games_sha256"],
                    stats_files=len(ctx["manifest"]["stats_sha256"])),
        games="every confirmation game (2020-2025) the control scores; identical games for both models",
        primary="Brier difference E4 minus control, 95% interval from week-block bootstrap",
        decision=("improved: the whole Brier interval is below 0 and the log-loss interval's upper end is at or "
                  "below 0; worse: the whole Brier interval is above 0; otherwise inconclusive"),
        secondary=["log loss difference and interval", "calibration intercept/slope", "seasons improved of 6",
                   "comparison with the closing moneyline", "per-game changes (descriptive only)"],
        promotion="none from this run; live use needs a pre-kickoff starter source and prospective shadow results")


def write_prereg(ctx, out_dir=X.OUT_DIR):
    p = os.path.join(out_dir, "prereg", f"{EXPERIMENT_ID}.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "x") as f:                         # never overwrite a pre-registration
        json.dump(prereg_dict(ctx), f, indent=1, sort_keys=True)
    return p


def verdict(res):
    lo, hi = res["brier_ci95_week_blocks"]
    if hi < 0 and res["logloss_ci95"][1] <= 0:
        return "improved"
    if lo > 0:
        return "worse"
    return "inconclusive"


# ------------------------------------------------------------------ reports
def corrections(ctx):
    """Every corrected starter slot (2006-2025, plus earlier for context): old vs corrected assignment."""
    run = e4_run(ctx)
    nm = run["names"]
    out = []
    for r in run["log"]:
        old = ("nobody: the named starter took no QB plays in this game" if r["kind"] == "starter" else
               "nobody: the named starter passed, but the stats file labels him with another position")
        out.append(dict(season=r["season"], game=r["game"], team=r["team"], problem=r["kind"],
                        old_listed_qb=r["listed_name"] or "(none)", old_listed_id=r["listed_id"] or "",
                        old_credit=old,
                        corrected_credit="; ".join(f"{nm.get(q, q)} ({q}, {pl:g} plays)" for q, pl in r["credited"])))
    return out


def prediction_changes(ctx, seasons):
    """Games whose pre-game features differ between E4 and the control (direct effect), with both
    probabilities. Other games move only because the walk-forward weights are refitted (indirect)."""
    ctrl, e4 = X.control_predictions(ctx), e4_predictions(ctx)
    cf = {g["id"]: f for g, f, _ in ctx["rows"]}
    ef = {g["id"]: f for g, f, _ in e4_run(ctx)["rows"]}
    by, direct, indirect = ctx["by"], [], []
    for i in sorted(ctrl, key=lambda k: (by[k]["date"], k)):
        g = by[i]
        if g["season"] not in seasons or i not in e4:
            continue
        d = e4[i] - ctrl[i]
        if any(abs(cf[i][k] - ef[i][k]) > 1e-12 for k in M.FEATURES):
            y = g["home_won"]
            det = g["details"] or {}
            direct.append(dict(season=g["season"], week=det.get("week"), game=i.split(":", 1)[1], away=g["away"],
                               home=g["home"], away_qb=det.get("away_qb_name"), home_qb=det.get("home_qb_name"),
                               qb_feature_control=round(cf[i]["qb"], 4), qb_feature_e4=round(ef[i]["qb"], 4),
                               qb_change_control=round(cf[i]["qb_change"], 4), qb_change_e4=round(ef[i]["qb_change"], 4),
                               p_home_control=round(ctrl[i], 4), p_home_e4=round(e4[i], 4), p_change=round(d, 4),
                               home_won=y, brier_change=round((e4[i] - y) ** 2 - (ctrl[i] - y) ** 2, 5)))
        else:
            indirect.append(abs(d))
    return direct, dict(n=len(indirect), max_abs_p_change=round(max(indirect, default=0.0), 5),
                        mean_abs_p_change=round(sum(indirect) / len(indirect), 6) if indirect else 0.0)


def _write_csv(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        if not rows:
            f.write("(none)\n")
            return
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _subset(ctx, ids, cand):
    from metrics import brier
    by = ctx["by"]
    y = [by[i]["home_won"] for i in ids]
    ctrl = X.control_predictions(ctx)
    return dict(n=len(ids), brier_control=round(brier([ctrl[i] for i in ids], y), 5) if ids else None,
                brier_e4=round(brier([cand[i] for i in ids], y), 5) if ids else None)


def dev_report(ctx, out_dir=E4_DIR):
    """Development seasons only: no-harm check, every correction, per-game changes 2006-2019."""
    e4 = e4_predictions(ctx)
    cmp_ = X.dev_compare(ctx, e4, "e4")
    corr = corrections(ctx)
    direct, indirect = prediction_changes(ctx, X.DEV)
    _write_csv(os.path.join(out_dir, "corrections_all_seasons.csv"), corr)     # no outcomes involved
    _write_csv(os.path.join(out_dir, "prediction_changes_2006_2019.csv"), direct)
    per = {}
    for c in corr:
        per[c["season"]] = per.get(c["season"], 0) + 1
    lo, hi = cmp_["brier_ci95_week_blocks"]
    res = dict(vs_control=cmp_, no_harm_passed=lo <= 0,
               corrections_per_season=dict(sorted(per.items())),
               direct_changes=_subset(ctx, [f"nfl:{r['game']}" for r in direct], e4),
               indirect=indirect)
    with open(os.path.join(out_dir, "dev.json"), "w") as f:
        json.dump(res, f, indent=1, default=str)
    return res


def confirm_and_report(ctx, out_dir=X.OUT_DIR):
    pre = prereg_dict(ctx)
    res = X.confirm(ctx, EXPERIMENT_ID, pre, e4_predictions, out_dir=out_dir)
    e4 = e4_predictions(ctx)
    direct, indirect = prediction_changes(ctx, X.CONF)
    _write_csv(os.path.join(out_dir, "e4", "prediction_changes_2020_2025.csv"), direct)
    summ = dict(verdict=verdict(res["vs_control"]), confirm_file=os.path.join("confirm", f"{EXPERIMENT_ID}.json"),
                direct_changes=_subset(ctx, [f"nfl:{r['game']}" for r in direct], e4), indirect=indirect)
    with open(os.path.join(out_dir, "e4", "confirm_summary.json"), "w") as f:
        json.dump(summ, f, indent=1, default=str)
    return res, summ


# ------------------------------------------------------------------ live starter source
def depth_qb1(depth_dir, seasons=(2025, 2026)):
    """ESPN depth-chart snapshots (dt = capture time): {team: [(dt, gsis_id_of_QB1)]} sorted by time."""
    out = {}
    for s in seasons:
        p = os.path.join(depth_dir, f"depth_charts_{s}.csv")
        if not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("pos_abb") == "QB" and str(r.get("pos_rank")) == "1" and r.get("gsis_id"):
                    out.setdefault(canon_team(r["team"]), {})[r["dt"]] = r["gsis_id"]
    return {t: sorted(v.items()) for t, v in out.items()}


def source_check(games_csv, stats_dir, depth_dir=DEPTH_DIR, seasons=(2025, 2026)):
    """For each played game in `seasons`: who actually took most QB plays (stats), who games.csv names,
    and who was QB1 on the last depth-chart snapshot captured BEFORE kickoff. Measures how often each
    source names the actual starter. Uses no model and no outcomes."""
    qg, tp, names, _ = load_passers(stats_dir)
    depth = depth_qb1(depth_dir, seasons)
    rows = []
    with open(games_csv, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                season = int(r["season"])
            except (KeyError, ValueError):
                continue
            if season not in seasons or r.get("game_type") not in ("REG", None, ""):
                continue
            gid = r["game_id"]
            ko = _kickoff(r)
            for side in ("home", "away"):
                team = canon_team(r[f"{side}_team"])
                ps = tp.get((gid, team))
                if not ps or ko is None:
                    continue
                snaps = [q for dt, q in depth.get(team, []) if _dt(dt) < ko]
                last_dt = max((dt for dt, _ in depth.get(team, []) if _dt(dt) < ko), default=None)
                rows.append(dict(season=season, game=gid, team=team, actual=ps[0],
                                 games_csv=r.get(f"{side}_qb_id") or None,
                                 depth_qb1=snaps[-1] if snaps else None,
                                 depth_hours_before=round((ko - _dt(last_dt)).total_seconds() / 3600, 1) if last_dt else None))
    out = {}
    for s in seasons:
        rs = [x for x in rows if x["season"] == s]
        if not rs:
            continue
        has_d = [x for x in rs if x["depth_qb1"]]
        hrs = sorted(x["depth_hours_before"] for x in has_d)
        out[s] = dict(slots=len(rs),
                      games_csv_correct=sum(x["games_csv"] == x["actual"] for x in rs),
                      depth_available=len(has_d),
                      depth_correct=sum(x["depth_qb1"] == x["actual"] for x in has_d),
                      depth_median_hours_before_kickoff=hrs[len(hrs) // 2] if hrs else None,
                      depth_wrong_examples=[dict(game=x["game"], team=x["team"], depth=names.get(x["depth_qb1"], x["depth_qb1"]),
                                                 actual=names.get(x["actual"], x["actual"]))
                                            for x in has_d if x["depth_qb1"] != x["actual"]][:15])
    return out


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _kickoff(r):
    """games.csv gameday + gametime are US Eastern (same reading as ingest._parse_nfl)."""
    from ingest import ET
    try:
        day = datetime.strptime(r["gameday"].strip(), "%Y-%m-%d")
        hh, mm = (int(x) for x in (r.get("gametime") or "13:00").strip().split(":")[:2])
        return day.replace(hour=hh, minute=mm, tzinfo=ET).astimezone(timezone.utc)
    except (KeyError, ValueError):
        return None


# ------------------------------------------------------------------ CLI
def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else "dev"
    if cmd == "source":
        res = source_check(os.path.join(HERE, "data_cache", "nfl_stats", "games.csv"), X.data_dir())
        os.makedirs(E4_DIR, exist_ok=True)
        with open(os.path.join(E4_DIR, "starter_source_check.json"), "w") as f:
            json.dump(res, f, indent=1, default=str)
        print(json.dumps(res, indent=1, default=str))
        return
    with X.open_inputs() as ctx:
        if cmd == "dev":
            print(json.dumps(dev_report(ctx), indent=1, default=str))
        elif cmd == "prereg":
            print("written", write_prereg(ctx))
        elif cmd == "confirm":
            res, summ = confirm_and_report(ctx)
            print(json.dumps(dict(summary=summ, vs_control=res["vs_control"]), indent=1, default=str))
        else:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
