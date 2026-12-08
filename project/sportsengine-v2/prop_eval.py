"""Player-forecast evaluation, separate from the game-outcome pipeline (correction 3, stage 10).

Shares the injury store and the as-of rule with the game model but NO scoring code: this module
does not import injury_eval or the game candidates, and has its own error metrics and bootstrap.
Paper-only statistical research: forecasts are scored against what happened, never against
sportsbook prices.

Rows are identical for both forecasts: the baseline's own projected player-games (props.py,
unchanged) at the same prediction time T.
  baseline   props.py projection (conditional on playing, as props.py has always produced it)
  candidate  same projection x P(plays | status at T), plus the expected opportunities of likely-
             absent teammates in the same position group, shared in proportion to baseline usage
Three layers scored separately:
  playing time   NFL: P(plays) (Brier) and snap share (2013+, matched by name)
                 NBA: P(plays) and minutes
  opportunities  NFL: targets, carries, pass attempts; NBA: FGA, 3PA, FTA
  production     NFL: receiving/rushing/passing yards, receptions; NBA: points, rebounds, assists
Two views: "all" (a player who then did not play counts with zeros) and "played".
NFL and NBA are reported separately.
"""
import csv
import math
import os
import random
import tempfile

import injury_store as S

NFL_GROUP = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WRTE", "TE": "WRTE"}
NFL_OPP = ("targets", "carries", "attempts")
NFL_PROD = ("receiving_yards", "rushing_yards", "passing_yards", "receptions")
NFL_PLAN = {"QB": ("attempts", "passing_yards", "carries", "rushing_yards"),
            "RB": ("carries", "rushing_yards", "targets", "receiving_yards", "receptions"),
            "WRTE": ("targets", "receiving_yards", "receptions")}
DRIVER = {"passing_yards": "attempts", "rushing_yards": "carries", "receiving_yards": "targets", "receptions": "targets"}
Z80 = 1.2816


# ------------------------------------------------------------------ own metrics (not shared with game eval)
def errors(pred, act):
    n = len(act)
    if not n:
        return dict(n=0)
    e = [p - a for p, a in zip(pred, act)]
    return dict(n=n, mae=round(sum(abs(x) for x in e) / n, 3), rmse=round(math.sqrt(sum(x * x for x in e) / n), 3),
                bias=round(sum(e) / n, 3))


def block_ci(diff, blocks, n_boot=1000, seed=11):
    """95% interval of the mean of per-row differences, resampling whole blocks."""
    by = {}
    for d, b in zip(diff, blocks):
        by.setdefault(b, []).append(d)
    sums = [(sum(v), len(v)) for v in by.values()]
    if not sums:
        return None
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        s = c = 0
        for _ in sums:
            a, b = sums[rng.randrange(len(sums))]
            s, c = s + a, c + b
        boots.append(s / c)
    boots.sort()
    return [round(boots[int(.025 * n_boot)], 4), round(boots[int(.975 * n_boot) - 1], 4)]


def brier(p, y):
    return round(sum((a - b) ** 2 for a, b in zip(p, y)) / len(y), 5) if y else None


# ------------------------------------------------------------------ candidate adjustment (shared by both sports)
def adjust(players, p_play, opp_keys, group_key="group"):
    """players: list of dicts with baseline values (key -> number), group and status. Returns
    {pid: {key: candidate}} where candidate = p * baseline + share of absent teammates' expected
    opportunities (same group), and production scales with its driving opportunity."""
    out = {}
    groups = {}
    for p in players:
        groups.setdefault(p[group_key], []).append(p)
    for g, mem in groups.items():
        for p in mem:
            st = p.get("status")
            # not listed / no report (None) and unreadable status: no adjustment (nothing is invented)
            p["_p"] = 1.0 if st in (None, "unknown") else p_play.get(st, 1.0)
        for p in mem:
            c = {k: p["_p"] * v for k, v in p["base"].items()}
            for k in opp_keys:
                if k not in p["base"]:
                    continue
                mine = p["_p"] * p["base"][k]
                gain = 0.0
                for q in mem:                       # each teammate's expected loss goes to the OTHERS, pro rata
                    lq = (1 - q["_p"]) * q["base"].get(k, 0.0)
                    if q is p or lq <= 0:
                        continue
                    den = sum(r["_p"] * r["base"].get(k, 0.0) for r in mem if r is not q)
                    if den > 0:
                        gain += lq * mine / den
                c[k] = mine + gain
            for prod, drv in p.get("drivers", {}).items():
                b_drv = p["base"].get(drv, 0.0)
                if b_drv > 0 and prod in c:
                    c[prod] = p["base"][prod] * c[drv] / b_drv
            c["p_plays"] = p["_p"]
            out[p["pid"]] = c
    return out


def score(rows, layers, blocks_key="block"):
    """rows: [{base:{}, cand:{}, act:{} or None, played, block, breakdown...}]. Per key: errors for
    both forecasts in the 'all' and 'played' views, the MAE difference and its block interval."""
    res = {}
    res["p_plays"] = dict(n=len(rows), baseline_brier=brier([1.0] * len(rows), [int(r["played"]) for r in rows]),
                          candidate_brier=brier([r["cand"]["p_plays"] for r in rows], [int(r["played"]) for r in rows]),
                          played_rate=round(sum(r["played"] for r in rows) / len(rows), 4) if rows else None)
    for layer, keys in layers.items():
        res[layer] = {}
        for k in keys:
            rr = [r for r in rows if k in r["base"] and (r["act"] is None or k in r["act"] or not r["played"])]
            out = {}
            for view in ("all", "played"):
                v = [r for r in rr if view == "all" or r["played"]]
                v = [r for r in v if r["act"] is None and not r["played"] or (r["act"] or {}).get(k) is not None]
                act = [0.0 if not r["played"] else r["act"][k] for r in v]
                b = [r["base"][k] for r in v]
                c = [r["cand"][k] for r in v]
                d = [abs(ci - a) - abs(bi - a) for ci, bi, a in zip(c, b, act)]
                out[view] = dict(baseline=errors(b, act), candidate=errors(c, act),
                                 mae_diff=round(sum(d) / len(d), 4) if d else None,
                                 ci95_block=block_ci(d, [r[blocks_key] for r in v]))
                if k in r_sd_keys(v):
                    out[view]["cover80_baseline"] = coverage(v, k, "base", act)
                    out[view]["cover80_candidate"] = coverage(v, k, "cand", act)
            res[layer][k] = out
    return res


def r_sd_keys(rows):
    return set().union(*[set(r.get("sd", {})) for r in rows]) if rows else set()


def coverage(rows, k, which, act):
    hits = n = 0
    for r, a in zip(rows, act):
        sd = r.get("sd", {}).get(k)
        if sd is None:
            continue
        m = r[which][k]
        n += 1
        hits += int(max(0.0, m - Z80 * sd) <= a <= m + Z80 * sd)
    return round(hits / n, 3) if n else None


def breakdown(rows, layers, fn):
    groups = {}
    for r in rows:
        groups.setdefault(fn(r), []).append(r)
    return {k: dict(n=len(v), **{lay: {kk: score(v, {lay: (kk,)})[lay][kk]["all"]["mae_diff"] for kk in keys}
                                 for lay, keys in layers.items()}) for k, v in sorted(groups.items())}


# ------------------------------------------------------------------ NFL
def _snap_shares(snaps_dir, season):
    from ingest import canon_team
    from player_value import _norm
    p = os.path.join(snaps_dir, f"snap_counts_{season}.csv")
    out = {}
    if not os.path.exists(p) or os.path.getsize(p) < 1000:
        return out
    with open(p, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[(int(r["week"]), canon_team(r["team"]), _norm(r["player"]))] = float(r.get("offense_pct") or 0)
    return out


def nfl_rows(conn, stats_dir, snaps_dir, season, p_play, mode="strict", inferred_shift_h=None):
    """Player-game rows for one NFL season: baseline from props.py (unchanged), candidate adjusted
    with injury status visible at T = kickoff minus 2 h."""
    import props as P
    from player_value import _norm
    pg, allowed = P.load(stats_dir, [season - 1, season])
    snaps, prev_snaps = _snap_shares(snaps_dir, season), _snap_shares(snaps_dir, season - 1)
    cache = {}
    real_opp = P.opp_factor

    def cached(allowed_, opp, before, stat):
        if stat not in P.STATS:                # opportunity stats (targets/carries/attempts) are not
            return 1.0                         # projected by props.py; no opponent factor for them
        k = (opp, before, stat)
        if k not in cache:
            cache[k] = real_opp(allowed_, opp, before, stat)
        return cache[k]
    P.opp_factor = cached                      # pure-function cache for speed; restored below
    try:
        games = conn.execute("SELECT e.event_id, e.home, e.away, e.commence_utc, r.home_won FROM events e "
                             "LEFT JOIN results r USING(event_id) WHERE e.sport='nfl' AND e.event_id LIKE ? "
                             "ORDER BY e.commence_utc", (f"nfl:{season}_%",)).fetchall()
        by_game = {}
        for pid, gs in pg.items():
            for g in gs:
                by_game.setdefault((g["order"], g["team"]), {})[pid] = g
        out = []
        for e in games:
            if e["home_won"] is None:
                continue
            week = int(e["event_id"].split(":", 1)[1].split("_")[1])
            before = season * 100 + week
            T = S.parse(e["commence_utc"]) - __import__("datetime").timedelta(hours=2)
            for team, opp in ((e["home"], e["away"]), (e["away"], e["home"])):
                av = S.availability(conn, "nfl", team, T, e["commence_utc"], mode=mode, scope=e["event_id"],
                                    inferred_shift_h=inferred_shift_h)
                c = P.candidates(pg, team, before)
                plist = []
                for grp, ids in (("QB", c["QB"]), ("RB", c["RB"]), ("WRTE", c["WRTE"])):
                    for pid in ids:
                        base, sd = {}, {}
                        for k in NFL_PLAN[grp]:
                            pr = P.project(pg[pid], k, opp, before, allowed)
                            if pr:
                                base[k], sd[k] = pr["proj"], pr["sd"]
                        if not base:
                            continue
                        name = _norm(pg[pid][-1]["name"])
                        hist = [v for (w, t, n), v in prev_snaps.items() if t == team and n == name][-6:] + \
                               [snaps[(w, team, name)] for w in range(max(1, week - 6), week) if (w, team, name) in snaps]
                        if hist:
                            base["snap_share"] = round(sum(hist[-6:]) / len(hist[-6:]), 3)
                        obs = av["players"].get(pid)
                        plist.append(dict(pid=pid, group=grp, base=base, sd=sd, status=obs["status"] if obs else None,
                                          drivers={p: d for p, d in DRIVER.items() if p in base and d in base},
                                          name=name))
                cand = adjust(plist, p_play, NFL_OPP)
                absent_team = any(p["_p"] < 0.5 for p in plist)
                for p in plist:
                    g = by_game.get((before, team), {}).get(p["pid"])
                    played = g is not None
                    act = {k: g[k] for k in p["base"] if k in g} if played else None
                    if played and "snap_share" in p["base"]:
                        s_ = snaps.get((week, team, p["name"]))
                        if s_ is not None:
                            act["snap_share"] = s_
                    out.append(dict(sport="nfl", event_id=e["event_id"], team=team, pid=p["pid"], base=p["base"],
                                    cand=cand[p["pid"]], sd=p["sd"], act=act, played=played, block=f"{season}_{week:02d}",
                                    status=p["status"] or ("no report" if av["state"] == "missing" else "not listed"),
                                    teammate_absent=absent_team and p["_p"] >= 0.5,
                                    tiers=av.get("tiers") or []))
        return out
    finally:
        P.opp_factor = real_opp


NFL_LAYERS = {"playing_time": ("snap_share",), "opportunities": NFL_OPP, "production": NFL_PROD}


def evaluate_nfl(conn, stats_dir, snaps_dir, seasons, p_play, mode, label, inferred_shift_h=None):
    rows = []
    for s in seasons:
        rows += nfl_rows(conn, stats_dir, snaps_dir, s, p_play, mode, inferred_shift_h)
    res = dict(sport="nfl", label=label, mode=mode, seasons=[min(seasons), max(seasons)], rows=len(rows),
               changed_rows=sum(1 for r in rows if any(abs(r["cand"].get(k, 0) - v) > 1e-9 for k, v in r["base"].items())))
    res["overall"] = score(rows, NFL_LAYERS)
    res["by_status"] = breakdown(rows, NFL_LAYERS, lambda r: r["status"])
    res["teammates_of_absent"] = breakdown(rows, NFL_LAYERS, lambda r: "teammate of a likely-absent player"
                                           if r["teammate_absent"] else "other")
    return res


# ------------------------------------------------------------------ NBA (prospective)
NBA_LAYERS = {"playing_time": ("minutes",), "opportunities": ("field_goals_attempted", "three_point_field_goals_attempted",
                                                               "free_throws_attempted"),
              "production": ("points", "rebounds", "assists")}


def nba_baseline_asof(box_paths, team_abbrs, before_iso, **kw):
    """props.nba_props, unchanged, run on box rows that started strictly before `before_iso`
    (rows are filtered into temporary copies; the function itself is not modified)."""
    import props as P
    from player_value import _parse_box_time
    cutoff = S.parse(before_iso)
    tmp = tempfile.mkdtemp(prefix="nba_asof_")
    try:
        paths = []
        for i, p in enumerate(box_paths):
            q = os.path.join(tmp, f"b{i}.csv")
            with open(p, newline="", encoding="utf-8") as a, open(q, "w", newline="", encoding="utf-8") as b:
                rd = csv.DictReader(a)
                wr = csv.DictWriter(b, fieldnames=rd.fieldnames)
                wr.writeheader()
                for r in rd:
                    try:
                        if _parse_box_time(r["game_date_time"]) < cutoff:
                            wr.writerow(r)
                    except ValueError:
                        continue
            paths.append(q)
        return P.nba_props(paths, team_abbrs, **kw)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    import argparse
    import json
    import db
    import player_value as V
    ap = argparse.ArgumentParser(description="Player-forecast evaluation (paper research)")
    ap.add_argument("cmd", choices=["nfl-history"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--inj-dir", default="data_cache/nfl_inj")
    ap.add_argument("--from", dest="lo", type=int, default=2014)
    ap.add_argument("--to", dest="hi", type=int, default=2026)
    ap.add_argument("--out", default="prop_eval_nfl_history.json")
    a = ap.parse_args(argv)
    conn = db.connect(a.db)
    q = V.load_params(os.path.join("params", "nfl_player_value.json"), V.NFL_TEST_FROM)["params"]
    pp = {k: v["p"] for k, v in q["p_plays_given_status"].items()}
    seasons = range(a.lo, a.hi + 1)
    try:
        res = dict(strict=evaluate_nfl(conn, a.stats_dir, a.inj_dir, seasons, pp, "strict", "strict"),
                   inferred=evaluate_nfl(conn, a.stats_dir, a.inj_dir, seasons, pp, "inclusive", "inferred (sensitivity only)"))
    finally:
        conn.close()
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1, default=str)
    for k, v in res.items():
        print(k, "rows", v["rows"], "changed", v["changed_rows"], "p_plays", v["overall"]["p_plays"])


if __name__ == "__main__":
    main()
