"""usage.py: usage-based features for NFL player props (candidate U1). Research and SHADOW only.

The current prop model (props.py, unchanged) projects a stat from the player's own recent totals. That misses how a
player's ROLE is changing: a receiver whose target share and snap share jumped in the last two games, or a back who
took over the carries. This module adds, strictly from games played BEFORE the forecast week:

  share_ew       exponentially weighted share of the team's volume (targets / carries / pass attempts)
  share_recent   share over the last 2 games (role change signal)
  ay_share       share of the team's receiving air yards (deep usage), receivers only
  snap_trend     snap share in the last 2 games minus games 3-8 (nflverse snap counts, 2013+)
  team_vol       exponentially weighted team volume (how many targets/carries/attempts the team generates)
  eff            yards per unit of volume, shrunk toward the position average (receptions: catch rate)

usage_proj = team_vol x share x eff x opponent factor (same opponent factor as props.py). The final projection is a
walk-forward linear stack of [props.py projection, usage projections, snap trend x projection], refit each season on
earlier seasons only. Not used for any pick or gate: `experiment` scores it out of sample; `shadow` writes candidate
P(over) for logged props into the recalib shadow DB (stream nfl_prop_usage) so it is judged prospectively against the
current model and the market line with the same promotion bar as recalib.py.

Data: nflverse stats_player_week (already used) + snap_counts (free, published after each game). Routes run (nflverse
participation) and red-zone usage are NOT used: participation has no 2026 file, so it could not be used live, and
red-zone touches mainly move touchdowns, which no prop we track depends on.

  python3 usage.py experiment --stats-dir data_cache/nfl_stats --snaps-dir data_cache/nfl_snaps --out FILE.json
  python3 usage.py shadow --db engine.db --shadow recalib.db --stats-dir ... --snaps-dir ...
"""
import argparse
import bisect
import csv
import json
import math
import os
import random
import re
import sqlite3
import sys
from datetime import datetime, timezone

import props
from ingest import canon_team

VOL = {"passing_yards": "attempts", "rushing_yards": "carries", "receiving_yards": "targets", "receptions": "targets"}
SHRINK_K = {"targets": 25.0, "carries": 40.0, "attempts": 120.0}
POS_GROUP = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}
FEATS = ("base", "u_ew", "u_recent", "snap_x_base", "ay_x_base")
MODEL_ID = "usage_u1"
# Walk-forward 2018-2026 ablation (experiments/usage/U1_ablation.json): usage features beat a projection-only stack
# for receiving and rushing yards (CIs below 0), not for receptions or passing yards. Shadow covers only those two.
SHADOW_STATS = ("receiving_yards", "rushing_yards")
SNAP_FIRST = 2013


def _norm(name):
    return re.sub(r"[^a-z]", "", re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", (name or "").lower()))


def load_snaps(snaps_dir, seasons):
    """(game_id, team, normalized name) -> offense snap share."""
    out = {}
    for s in seasons:
        p = os.path.join(snaps_dir or "", f"snap_counts_{s}.csv")
        if not snaps_dir or not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    out[(r["game_id"], canon_team(r["team"]), _norm(r["player"]))] = float(r["offense_pct"] or 0)
                except (KeyError, ValueError):
                    pass
    return out


_ORIG_OPP_FACTOR = props.opp_factor


def fast_opp_factor(allowed):
    """Exact equivalent of props.opp_factor for one `allowed` dict, indexed so long backtests run in minutes.
    Same dict-insertion order for 'mine', same 200-order league window; tests check equality with the original."""
    by_team, by_order = {}, {}
    for (t, o), a in allowed.items():
        by_team.setdefault(t, []).append((o, a))
        by_order.setdefault(o, []).append(a)
    orders = sorted(by_order)
    cache = {}

    def f(allowed_arg, opp, before, stat):
        if allowed_arg is not allowed:
            return _ORIG_OPP_FACTOR(allowed_arg, opp, before, stat)
        key = (opp, before, stat)
        if key not in cache:
            mine = [a[stat] for o, a in by_team.get(opp, []) if o < before]
            lo, hi = bisect.bisect_left(orders, before - 200), bisect.bisect_left(orders, before)
            league = [a[stat] for o in orders[lo:hi] for a in by_order[o]]
            if len(mine) < 3 or not league:
                cache[key] = 1.0
            else:
                fac = props._ew(mine[-props.LOOKBACK:]) / (sum(league) / len(league))
                cache[key] = 1 + props.OPP_SHRINK * (fac - 1)
        return cache[key]
    return f


def load(stats_dir, snaps_dir, seasons):
    """props.load plus team volumes, shares, air yards and snap share on every player-game row."""
    pg, allowed = props.load(stats_dir, seasons)
    props.opp_factor = fast_opp_factor(allowed)          # in-process speed-up only; props.py file is unchanged
    ay = {}
    for s in seasons:
        path = os.path.join(stats_dir, f"stats_player_week_{s}.csv")
        if os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    ay[(r["player_id"], r["game_id"])] = props._f(r.get("receiving_air_yards"))
    team = {}
    for pid, gs in pg.items():
        for g in gs:
            g["air_yards"] = max(ay.get((pid, g["game_id"]), 0.0), 0.0)
            t = team.setdefault((g["team"], g["game_id"]), dict(targets=0.0, carries=0.0, attempts=0.0, air_yards=0.0, order=g["order"]))
            for k in ("targets", "carries", "attempts", "air_yards"):
                t[k] += g[k]
    snaps = load_snaps(snaps_dir, seasons)
    for pid, gs in pg.items():
        for g in gs:
            t = team[(g["team"], g["game_id"])]
            g["team_vol"] = {k: t[k] for k in ("targets", "carries", "attempts")}
            for k in ("targets", "carries", "attempts"):
                g["share_" + k] = g[k] / t[k] if t[k] > 0 else 0.0
            g["ay_share"] = g["air_yards"] / t["air_yards"] if t["air_yards"] > 0 else 0.0
            g["snap"] = snaps.get((g["game_id"], g["team"], _norm(g["name"])))
    team_games = {}
    for (tm, gid), t in team.items():
        team_games.setdefault(tm, []).append((t["order"], t))
    for v in team_games.values():
        v.sort(key=lambda x: x[0])
    return pg, allowed, team_games


def _ew(vals, alpha=props.ALPHA):
    w, s, tot = 1.0, 0.0, 0.0
    for v in reversed(vals):
        s += w * v
        tot += w
        w *= 1 - alpha
    return s / tot if tot else 0.0


def pos_eff(pg, before, span=200):
    """League yards per volume unit and catch rate by position group over the two seasons before `before`."""
    acc = {}
    for gs in pg.values():
        for g in gs:
            if not (before - span <= g["order"] < before):
                continue
            pgp = POS_GROUP.get(g["pos"])
            if not pgp:
                continue
            a = acc.setdefault(pgp, dict(targets=0.0, carries=0.0, attempts=0.0, receiving_yards=0.0,
                                         rushing_yards=0.0, passing_yards=0.0, receptions=0.0))
            for k in a:
                a[k] += g[k]
    out = {}
    for p, a in acc.items():
        out[p] = dict(receiving_yards=a["receiving_yards"] / max(a["targets"], 1),
                      receptions=a["receptions"] / max(a["targets"], 1),
                      rushing_yards=a["rushing_yards"] / max(a["carries"], 1),
                      passing_yards=a["passing_yards"] / max(a["attempts"], 1))
    return out


def features(games, team_games, stat, opp, before, allowed, peff, base=None):
    """Usage features for one player from games strictly before `before`. None if too little history."""
    base = base or props.project(games, stat, opp, before, allowed)
    if not base:
        return None
    prior = [g for g in games if g["order"] < before][-props.LOOKBACK:]
    if len(prior) < props.MIN_GAMES:
        return None
    vol = VOL[stat]
    tm = prior[-1]["team"]
    tg = [t for o, t in team_games.get(tm, []) if o < before][-8:]
    if len(tg) < 3:
        return None
    team_vol = _ew([t[vol] for t in tg])
    sh = [g["share_" + vol] for g in prior]
    share_ew, share_recent = _ew(sh), sum(sh[-2:]) / len(sh[-2:])
    k = SHRINK_K[vol]
    pe = (peff.get(POS_GROUP.get(prior[-1]["pos"]), {}) or {}).get(stat)
    if pe is None:
        return None
    eff = (sum(g[stat] for g in prior) + k * pe) / (sum(g[vol] for g in prior) + k)
    of = props.opp_factor(allowed, opp, before, stat)
    sn = [g["snap"] for g in prior if g.get("snap") is not None]
    snap_trend = (sum(sn[-2:]) / 2 - sum(sn[-8:-2]) / len(sn[-8:-2])) if len(sn) >= 5 else 0.0
    ays = [g["ay_share"] for g in prior]
    ay_trend = (sum(ays[-2:]) / 2 - _ew(ays[:-2])) if len(ays) >= 4 and vol == "targets" else 0.0
    return dict(base=base["proj"], base_sd=base["sd"], u_ew=team_vol * share_ew * eff * of,
                u_recent=team_vol * share_recent * eff * of, snap_x_base=snap_trend * base["proj"],
                ay_x_base=ay_trend * base["proj"], share_ew=round(share_ew, 3), share_recent=round(share_recent, 3),
                snap_trend=round(snap_trend, 3), team_vol=round(team_vol, 1), eff=round(eff, 3))


# ------------------------------------------------------------------ linear stack (ridge, closed form, stdlib)
def _solve(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        if abs(M[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for j in range(c, n + 1):
                    M[r][j] -= f * M[c][j]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(n)]


def fit_stack(rows, lam=1.0, feats=FEATS):
    """Ridge on [1, feats] -> actual, shrinking all weights toward 'projection = base' (w_base=1, others 0)."""
    d = len(feats) + 1
    prior = [0.0, 1.0] + [0.0] * (len(feats) - 1)
    A = [[0.0] * d for _ in range(d)]
    b = [0.0] * d
    for r in rows:
        x = [1.0] + [r[f] for f in feats]
        for i in range(d):
            b[i] += x[i] * r["actual"]
            for j in range(d):
                A[i][j] += x[i] * x[j]
    n = max(len(rows), 1)
    for i in range(1, d):
        A[i][i] += lam * n
        b[i] += lam * n * prior[i]
    w = _solve(A, b)
    res_b = [r["actual"] - r["base"] for r in rows]
    res_n = [r["actual"] - predict(w, r, feats) for r in rows]
    rmse = lambda e: math.sqrt(sum(x * x for x in e) / max(len(e), 1))
    return dict(w=w, feats=list(feats), sd_scale=(rmse(res_n) / rmse(res_b)) if rows and rmse(res_b) > 0 else 1.0, n=len(rows))


def predict(w, r, feats=FEATS):
    return max(0.0, w[0] + sum(wi * r[f] for wi, f in zip(w[1:], feats)))


# ------------------------------------------------------------------ dataset
def _candidate_ids(pg, by_team_season, team, before):
    """props.candidates restricted to players who played for `team` in this or last season (same rule, faster)."""
    sub = {pid: pg[pid] for pid in by_team_season.get((team, before // 100), set()) | by_team_season.get((team, before // 100 - 1), set())}
    c = props.candidates(sub, team, before)
    return {pid: grp for grp, ids in c.items() for pid in ids}


def build_rows(pg, allowed, team_games, seasons):
    """One row per (candidate player, stat it would be offered on, game it was played in)."""
    by_team_season, peff_cache, rows = {}, {}, []
    for pid, gs in pg.items():
        for g in gs:
            by_team_season.setdefault((g["team"], g["order"] // 100), set()).add(pid)
    games = {}
    for pid, gs in pg.items():
        for g in gs:
            if g["order"] // 100 in seasons:
                games.setdefault((g["team"], g["order"], g["game_id"], g["opp"]), []).append((pid, g))
    plan = {"QB": ("passing_yards",), "RB": ("rushing_yards", "receiving_yards"), "WRTE": ("receiving_yards", "receptions")}
    for (team, order, gid, opp), played in sorted(games.items()):
        if order % 100 > 18:
            continue                                            # regular season only
        cand = _candidate_ids(pg, by_team_season, team, order)
        if order // 100 not in peff_cache:
            peff_cache[order // 100] = pos_eff(pg, (order // 100) * 100 + 1)
        peff = peff_cache[order // 100]
        for pid, g in played:
            grp = cand.get(pid)
            if not grp:
                continue
            for stat in plan[grp]:
                f = features(pg[pid], team_games, stat, opp, order, allowed, peff)
                if f:
                    rows.append(dict(f, pid=pid, name=g["name"], stat=stat, game_id=gid, season=order // 100,
                                     order=order, actual=g[stat]))
    return rows


# ------------------------------------------------------------------ scoring
def pseudo_line(proj):
    return math.floor(proj) + 0.5


def _ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def _platt(pairs):
    import recalib
    return recalib.fit(pairs) if len(pairs) >= 50 else (1.0, 0.0)


def _boot(rows, key, n_boot=2000, seed=7):
    by = {}
    for r in rows:
        by.setdefault(r["game_id"], []).append(r[key])
    ev = list(by.values())
    rng, vals = random.Random(seed), []
    for _ in range(n_boot):
        s = c = 0.0
        for _ in ev:
            v = ev[rng.randrange(len(ev))]
            s += sum(v)
            c += len(v)
        vals.append(s / c)
    vals.sort()
    return [round(vals[int(.025 * n_boot)], 5), round(vals[int(.975 * n_boot) - 1], 5)]


def experiment(rows, test_seasons, first_train=2014, ref="current"):
    """Walk-forward: for test season s, the stack and the Platt calibration are fit on seasons [first_train, s).
    ref='current': compare against props.py as is. ref='base_stack': against a stack that uses ONLY the props.py
    projection (intercept + weight, i.e. shrinkage), so any remaining gain comes from the usage features themselves."""
    import recalib
    out_rows = []
    fits = {}
    for s in test_seasons:
        for stat in VOL:
            tr = [r for r in rows if first_train <= r["season"] < s and r["stat"] == stat]
            te = [r for r in rows if r["season"] == s and r["stat"] == stat]
            if len(tr) < 500 or not te:
                continue
            st = fit_stack(tr)
            rs = fit_stack(tr, feats=("base",)) if ref == "base_stack" else None
            # calibration of P(actual > pseudo line) for BOTH models, fit on the training seasons only
            def probs(r):
                L = pseudo_line(r["base"])
                if rs:
                    pb = props.p_over(predict(rs["w"], r, rs["feats"]), r["base_sd"] * rs["sd_scale"], L)
                else:
                    pb = props.p_over(r["base"], r["base_sd"], L)
                pn = props.p_over(predict(st["w"], r), r["base_sd"] * st["sd_scale"], L)
                return L, pb, pn
            cb, cn = [], []
            for r in tr[-6000:]:
                L, pb, pn = probs(r)
                if r["actual"] != L:
                    y = int(r["actual"] > L)
                    cb.append((pb, y))
                    cn.append((pn, y))
            ab, an = recalib.fit(cb), recalib.fit(cn)
            fits[f"{s}:{stat}"] = dict(w=[round(x, 3) for x in st["w"]], sd_scale=round(st["sd_scale"], 3),
                                       n_train=st["n"], platt_base=ab, platt_new=an)
            for r in te:
                L, pb, pn = probs(r)
                y = int(r["actual"] > L)
                qb, qn = recalib.apply(*ab, pb), recalib.apply(*an, pn)
                new = predict(st["w"], r)
                old = predict(rs["w"], r, rs["feats"]) if rs else r["base"]
                out_rows.append(dict(game_id=r["game_id"], season=s, stat=stat,
                                     ae_d=abs(new - r["actual"]) - abs(old - r["actual"]),
                                     br_d=(qn - y) ** 2 - (qb - y) ** 2, ll_d=_ll(qn, y) - _ll(qb, y),
                                     br_b=(qb - y) ** 2, ll_b=_ll(qb, y), hit=int((qn > 0.5) == bool(y))))
    return out_rows, fits


def summarize(out_rows):
    res = {}
    groups = {"ALL": out_rows}
    for stat in VOL:
        groups[stat] = [r for r in out_rows if r["stat"] == stat]
    for s in sorted({r["season"] for r in out_rows}):
        groups[f"season_{s}"] = [r for r in out_rows if r["season"] == s]
    for k, g in groups.items():
        if not g:
            continue
        n = len(g)
        res[k] = dict(n=n, games=len({r["game_id"] for r in g}),
                      mae_change=round(sum(r["ae_d"] for r in g) / n, 3), mae_change_ci=_boot(g, "ae_d"),
                      brier_base=round(sum(r["br_b"] for r in g) / n, 5),
                      brier_change=round(sum(r["br_d"] for r in g) / n, 5), brier_change_ci=_boot(g, "br_d"),
                      logloss_base=round(sum(r["ll_b"] for r in g) / n, 5),
                      logloss_change=round(sum(r["ll_d"] for r in g) / n, 5), logloss_change_ci=_boot(g, "ll_d"),
                      side_hit_rate=round(sum(r["hit"] for r in g) / n, 4))
    return res


# ------------------------------------------------------------------ prospective shadow against logged market lines
def market_rows(conn, pg, allowed, team_games, fits_by_stat):
    """Logged props (with a market line) -> usage candidate P(over), as of the forecast week (games before it only)."""
    conn.row_factory = sqlite3.Row
    names = {}
    for pid, gs in pg.items():
        names.setdefault((_norm(gs[-1]["name"]), gs[-1]["team"]), pid)
        for g in gs:
            names.setdefault((_norm(g["name"]), g["team"]), pid)
    out = []
    q = ("SELECT f.prop_id, f.event_id, f.created_utc, f.team, f.player, f.stat, f.line, f.p_over, e.commence_utc "
         "FROM prop_forecasts f JOIN events e USING(event_id) WHERE f.sport='nfl' AND f.line IS NOT NULL AND f.p_over IS NOT NULL")
    peff_cache = {}
    for r in conn.execute(q):
        gid = r["event_id"].split(":", 1)[-1]
        try:
            season, week, away, home = gid.split("_")
            before = int(season) * 100 + int(week)
        except ValueError:
            continue
        pid = names.get((_norm(r["player"]), canon_team(r["team"])))
        stat = r["stat"]
        if not pid or stat not in VOL or stat not in fits_by_stat:
            continue
        team = canon_team(r["team"])
        opp = canon_team(home) if canon_team(away) == team else canon_team(away)
        if season not in peff_cache:
            peff_cache[season] = pos_eff(pg, int(season) * 100 + 1)
        f = features(pg[pid], team_games, stat, opp, before, allowed, peff_cache[season])
        if not f:
            continue
        import recalib
        st = fits_by_stat[stat]
        pn = props.p_over(predict(st["w"], f), f["base_sd"] * st["sd_scale"], float(r["line"]))
        pn = recalib.apply(*st["platt_new"], pn)
        out.append(dict(ref=f"prop:{r['prop_id']}", event_id=r["event_id"], created=r["created_utc"],
                        commence=r["commence_utc"], p=pn, p_current=float(r["p_over"]), line=0.5,
                        proj=round(predict(st["w"], f), 1), feats=f))
    return out


USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS candidate_forecasts(
  stream TEXT NOT NULL, ref TEXT NOT NULL, event_id TEXT NOT NULL, created_utc TEXT NOT NULL,
  p_candidate REAL NOT NULL, p_current REAL NOT NULL, p_line REAL, proj REAL, features TEXT,
  outcome INTEGER, computed_utc TEXT NOT NULL, prospective INTEGER NOT NULL, PRIMARY KEY(stream, ref));
CREATE TRIGGER IF NOT EXISTS cand_no_delete BEFORE DELETE ON candidate_forecasts
  BEGIN SELECT RAISE(ABORT, 'candidate forecasts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS cand_freeze BEFORE UPDATE ON candidate_forecasts
  WHEN NEW.p_candidate IS NOT OLD.p_candidate OR NEW.p_current IS NOT OLD.p_current
       OR (OLD.outcome IS NOT NULL AND NEW.outcome IS NOT OLD.outcome)
  BEGIN SELECT RAISE(ABORT, 'candidate forecasts are frozen once written; only a missing outcome may be filled'); END;
"""


def write_candidates(sconn, stream, rows, outcomes, now=None):
    """Frozen at first write. `prospective` = computed before kickoff (only those count toward promotion)."""
    import recalib
    now_dt = now or datetime.now(timezone.utc)
    sconn.executescript(USAGE_SCHEMA)
    new = filled = 0
    for r in rows:
        y = outcomes.get(r["ref"])
        cur = sconn.execute("SELECT outcome FROM candidate_forecasts WHERE stream=? AND ref=?", (stream, r["ref"])).fetchone()
        if cur is None:
            sconn.execute("INSERT INTO candidate_forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (stream, r["ref"], r["event_id"], r["created"], r["p"], r["p_current"], r["line"], r.get("proj"),
                           json.dumps(r.get("feats"), default=float), y, now_dt.isoformat(timespec="seconds"),
                           int(now_dt < recalib._ts(r["commence"]))))
            new += 1
        elif cur[0] is None and y is not None:
            sconn.execute("UPDATE candidate_forecasts SET outcome=? WHERE stream=? AND ref=?", (y, stream, r["ref"]))
            filled += 1
    sconn.commit()
    return new, filled


def candidate_report(sconn, stream):
    """Same bar as recalib.evaluate: p_model = current, p_shadow = candidate, p_line = 0.5 market median."""
    import recalib
    sconn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in sconn.execute("SELECT * FROM candidate_forecasts WHERE stream=?", (stream,))]
    except sqlite3.OperationalError:
        return dict(n=0)
    ev = [dict(event_id=r["event_id"], p_model=r["p_current"], p_shadow=r["p_candidate"], p_line=r["p_line"],
               outcome=r["outcome"], warmup=0, prospective=r["prospective"]) for r in rows]
    return dict(logged=len(rows), prospective_logged=sum(r["prospective"] for r in rows), **recalib.evaluate(ev))


def _years(spec):
    lo, hi = (int(x) for x in spec.split("-"))
    return list(range(lo, hi + 1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("experiment")
    e.add_argument("--stats-dir", default="data_cache/nfl_stats")
    e.add_argument("--snaps-dir", default="data_cache/nfl_snaps")
    e.add_argument("--seasons", default="2013-2026", help="loaded seasons (features need the prior season)")
    e.add_argument("--test", default="2018-2026")
    e.add_argument("--ref", default="current", choices=["current", "base_stack"])
    e.add_argument("--out")
    s = sub.add_parser("shadow")
    s.add_argument("--db", required=True)
    s.add_argument("--shadow", required=True)
    s.add_argument("--stats-dir", default="data_cache/nfl_stats")
    s.add_argument("--snaps-dir", default="data_cache/nfl_snaps")
    s.add_argument("--season", type=int, default=2026)
    a = ap.parse_args(argv)
    if a.cmd == "experiment":
        seasons = _years(a.seasons)
        pg, allowed, tg = load(a.stats_dir, a.snaps_dir, seasons)
        rows = build_rows(pg, allowed, tg, set(seasons[1:]))
        out_rows, fits = experiment(rows, _years(a.test), ref=a.ref)
        res = dict(candidate=MODEL_ID, reference=a.ref, rows=len(rows), test_rows=len(out_rows), summary=summarize(out_rows), fits=fits,
                   note="Negative change = candidate better than current props.py. Brier/log loss are for P(actual > "
                        "pseudo line at floor(current projection)+0.5), both models Platt-calibrated on earlier seasons. "
                        "CIs resample whole games.")
        txt = json.dumps(res, indent=1)
        if a.out:
            open(a.out, "w").write(txt)
        print(txt)
    else:
        seasons = list(range(a.season - 3, a.season + 1))
        pg, allowed, tg = load(a.stats_dir, a.snaps_dir, seasons)
        rows = build_rows(pg, allowed, tg, set(seasons[1:-1]))
        fits = {}
        for stat in SHADOW_STATS:
            tr = [r for r in rows if r["stat"] == stat and r["season"] < a.season]
            st = fit_stack(tr)
            cn = []
            for r in tr[-6000:]:
                L = pseudo_line(r["base"])
                if r["actual"] != L:
                    cn.append((props.p_over(predict(st["w"], r), r["base_sd"] * st["sd_scale"], L), int(r["actual"] > L)))
            import recalib
            fits[stat] = dict(st, platt_new=recalib.fit(cn))
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        mrows = market_rows(src, pg, allowed, tg, fits)
        outcomes = {}
        import recalib
        for r in recalib.load_streams(src, "nfl").get("nfl_prop", []):
            if r["y"] is not None:
                outcomes[r["ref"]] = r["y"]
        src.close()
        sconn = sqlite3.connect(a.shadow)
        new, filled = write_candidates(sconn, "nfl_prop_usage", mrows, outcomes)
        print(json.dumps(dict(stream="nfl_prop_usage", forecasts=len(mrows), new=new, outcomes_filled=filled,
                              report=candidate_report(sconn, "nfl_prop_usage")), indent=1))
        sconn.close()


if __name__ == "__main__":
    sys.exit(main())
