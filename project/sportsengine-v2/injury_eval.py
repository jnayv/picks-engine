"""Game-outcome evaluation of the injury candidates against the unchanged control (stage 9).

Both models are scored on IDENTICAL games at the SAME prediction time T. Every result carries a
label that decides what it may be used for:
  strict       verified historical rows only (NFL: none exist, so the result is "not available")
  prospective  our own snapshots taken before each game
  inferred     inferred-tier timestamps, incl. later-shifted variants: sensitivity only
  oracle       uses information known only at tip-off: upper bound only
Only strict and prospective results may call the promotion gates; anything else raises.

Uncertainty: paired per-game bootstrap, plus block bootstrap over weeks and over seasons; the most
cautious (highest upper bound) interval decides.
Breakdowns: severity, importance (value-lost tiers fixed on development seasons), number of
important absences, missing information; calibration per breakdown.
Paper research only.
"""
import json
import os

import metrics as MX

PROMOTABLE = ("strict", "prospective")
LABELS = ("strict", "prospective", "inferred", "oracle")


class NotPromotable(Exception):
    pass


def _stats(P, Y):
    return dict(n=len(Y), brier=round(MX.brier(P, Y), 5), log_loss=round(MX.log_loss(P, Y), 5),
                accuracy=round(MX.accuracy(P, Y), 4)) if Y else dict(n=0)


def severity(f):
    """Most severe likely-absent status in the game (either side)."""
    lv = [f["home"].get("value_lost", 0), f["away"].get("value_lost", 0)]
    if f["home"].get("important_out", 0) + f["away"].get("important_out", 0) == 0:
        return "no important absence" if max(lv) == 0 else "minor absences only"
    return "important absence"


def importance_tier(f, cuts):
    v = abs(f["diff"].get("value_lost", 0.0))
    if v == 0:
        return "0: none"
    for i, c in enumerate(cuts):
        if v <= c:
            return f"{i + 1}: <= {c:.2f}"
    return f"{len(cuts) + 1}: > {cuts[-1]:.2f}"


def n_important(f):
    n = f["home"].get("important_out", 0) + f["away"].get("important_out", 0)
    return "3+" if n >= 3 else str(n)


def missing_kind(f):
    if f["home"].get("missing_info") or f["away"].get("missing_info"):
        return "no team report"
    if f["home"].get("stale") or f["away"].get("stale"):
        return "stale list"
    if f["home"].get("unmatched", 0) + f["away"].get("unmatched", 0) > 0:
        return "unmatched names"
    tiers = set((f["home"].get("tiers") or []) + (f["away"].get("tiers") or []))
    if tiers and tiers <= {"inferred_publication"}:
        return "inferred timestamps only"
    return "complete"


def importance_cuts(dev_feats):
    """Tertiles of |value-lost difference| among dev games with any absence (fixed on dev)."""
    v = sorted(abs(f["diff"].get("value_lost", 0.0)) for f in dev_feats if f["diff"].get("value_lost", 0.0) != 0)
    if len(v) < 3:
        return [1.0, 3.0]
    return [round(v[len(v) // 3], 3), round(v[2 * len(v) // 3], 3)]


def compare(rows, label, cuts=None, n_boot=2000):
    """rows: [{id, season, week_key, y, p_control, p_candidate, feats}] on identical games.
    Returns the full comparison; gates are not called here (see gate())."""
    if label not in LABELS:
        raise ValueError(label)
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate games")
    Y = [r["y"] for r in rows]
    Pc, Pk = [r["p_candidate"] for r in rows], [r["p_control"] for r in rows]
    out = dict(label=label, promotable_label=label in PROMOTABLE, n=len(rows),
               control=_stats(Pk, Y), candidate=_stats(Pc, Y))
    if not rows:
        out["result"] = "not available: no eligible games"
        return out
    d, ci = MX.paired_brier_ci(Pc, Pk, Y, n_boot)
    dw, ciw, nw = MX.block_bootstrap_ci(Pc, Pk, Y, [r["week_key"] for r in rows], n_boot)
    ds, cis, ns = MX.block_bootstrap_ci(Pc, Pk, Y, [r["season"] for r in rows], n_boot)
    out["brier_diff"] = round(d, 6)
    out["ci95_per_game"] = [round(x, 6) for x in ci]
    out["ci95_block_week"] = [round(x, 6) for x in ciw] + [f"{nw} weeks"]
    out["ci95_block_season"] = [round(x, 6) for x in cis] + [f"{ns} seasons"]
    cand = [("per_game", ci), ("block_week", ciw), ("block_season", cis)]
    name, cautious = max(cand, key=lambda c: c[1][1])
    out["cautious_interval"] = dict(kind=name, ci95=[round(x, 6) for x in cautious])
    out["changed_games"] = sum(1 for r in rows if abs(r["p_candidate"] - r["p_control"]) > 1e-12)
    out["per_season"] = {}
    for s in sorted({r["season"] for r in rows}):
        rr = [r for r in rows if r["season"] == s]
        yy = [r["y"] for r in rr]
        out["per_season"][s] = dict(n=len(rr), control=round(MX.brier([r["p_control"] for r in rr], yy), 5),
                                    candidate=round(MX.brier([r["p_candidate"] for r in rr], yy), 5))
    out["calibration_candidate"] = [(round(c["predicted"], 3), round(c["actual"], 3), c["n"]) for c in MX.calibration(Pc, Y)]
    cuts = cuts or [1.0, 3.0]
    out["importance_cuts"] = cuts
    out["breakdowns"] = {}
    for name, fn in (("severity", severity), ("importance", lambda f: importance_tier(f, cuts)),
                     ("important_absences", n_important), ("missing_info", missing_kind)):
        groups = {}
        for r in rows:
            groups.setdefault(fn(r["feats"]), []).append(r)
        out["breakdowns"][name] = {}
        for k in sorted(groups):
            g = groups[k]
            yy = [r["y"] for r in g]
            pc, pk = [r["p_candidate"] for r in g], [r["p_control"] for r in g]
            dd, cc = MX.paired_brier_ci(pc, pk, yy, n_boot) if len(g) >= 20 else (MX.brier(pc, yy) - MX.brier(pk, yy), None)
            out["breakdowns"][name][k] = dict(n=len(g), control=round(MX.brier(pk, yy), 5), candidate=round(MX.brier(pc, yy), 5),
                                              diff=round(dd, 6), ci95=[round(x, 6) for x in cc] if cc else "n<20",
                                              calibration=[(round(c["predicted"], 3), round(c["actual"], 3), c["n"])
                                                           for c in MX.calibration(pc, yy)])
    return out


def gate(rows, label):
    """Promotion gates: only for strict or prospective results, and only with the block-bootstrap
    interval also below zero. Never promotes by itself; it reports whether the bar was met."""
    if label not in PROMOTABLE:
        raise NotPromotable(f"{label} results can never reach the promotion gate")
    Y = [r["y"] for r in rows]
    Pc, Pk = [r["p_candidate"] for r in rows], [r["p_control"] for r in rows]
    pd = MX.promotion_decision(Pc, Pk, Y)
    sg = MX.season_gate(Pc, Pk, Y, [r["season"] for r in rows])
    _, ciw, _ = MX.block_bootstrap_ci(Pc, Pk, Y, [r["week_key"] for r in rows]) if rows else (0, (0, 0), 0)
    ok = pd["promote"] and sg["passed"] and ciw[1] < 0
    return dict(passes=ok, promotion_decision=pd, season_gate=sg, block_week_ci95=ciw,
                note="passing makes the candidate eligible for review; the control stays the default until then")


def check_disjoint(fit_seasons, test_seasons):
    overlap = sorted(set(range(fit_seasons[0], fit_seasons[1] + 1)) & set(test_seasons))
    if overlap:
        raise ValueError(f"tuning and test seasons overlap: {overlap}")
    return True


# ------------------------------------------------------------------ NFL historical run
def nfl_rows_for(conn, stats_dir, inj_dir, seasons, mode, shift=None):
    import injury_candidates as C
    import player_value as V
    w = V.load_params(os.path.join(os.path.dirname(os.path.abspath(__file__)), "params", "nfl_injury_candidate.json"),
                      V.NFL_TEST_FROM)
    check_disjoint(w["fit_seasons"], seasons)
    base = C.build_nfl_rows(conn, stats_dir, inj_dir, seasons, mode, inferred_shift_h=shift)
    out = []
    for r in base:
        if r["y"] is None:
            continue
        wk = r["id"].split(":", 1)[1].split("_")[1]
        out.append(dict(id=r["id"], season=r["season"], week_key=f"{r['season']}_{wk}", y=r["y"], p_control=r["p_control"],
                        p_candidate=C.predict(w["params"]["w"], r["p_control"], r["x"]), feats=r["feats"]))
    return out


def eligible_strict(rows):
    """Games where both sides' injury information is visible under strict rules."""
    return [r for r in rows if not r["feats"]["home"]["missing_info"] and not r["feats"]["away"]["missing_info"]]


def run_nfl_history(conn, stats_dir, inj_dir, test=range(2014, 2027), out_path=None):
    import injury_candidates as C
    import player_value as V
    dev_rows = C.build_nfl_rows(conn, stats_dir, inj_dir, range(V.NFL_DEV[0], V.NFL_DEV[1] + 1), "inclusive")
    cuts = importance_cuts([r["feats"] for r in dev_rows])
    res = {}
    strict_all = nfl_rows_for(conn, stats_dir, inj_dir, test, "strict")
    strict = eligible_strict(strict_all)
    res["strict"] = compare(strict, "strict", cuts)
    res["strict"]["games_in_period"] = len(strict_all)
    res["strict"]["eligible_pct"] = round(100.0 * len(strict) / len(strict_all), 2) if strict_all else 0.0
    for name, shift in (("inferred_as_given", None), ("inferred_shift_24h", 24), ("inferred_shift_2h", 2)):
        res[name] = compare(nfl_rows_for(conn, stats_dir, inj_dir, test, "inclusive", shift), "inferred", cuts)
    signs = {k: (v["brier_diff"] < 0, v["cautious_interval"]["ci95"][1] < 0) for k, v in res.items() if k.startswith("inferred")}
    res["robust"] = len(set(signs.values())) == 1
    res["robustness_note"] = ("conclusion the same under all inferred-time variants" if res["robust"]
                              else "conclusion changes with the assumed times: NOT robust")
    if out_path:
        with open(out_path, "w") as f:
            json.dump(res, f, indent=1, default=str)
    return res


def main(argv=None):
    import argparse
    import db
    ap = argparse.ArgumentParser(description="Evaluate injury candidates vs the unchanged control")
    ap.add_argument("cmd", choices=["nfl-history"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--inj-dir", default="data_cache/nfl_inj")
    ap.add_argument("--out", default="injury_eval_nfl_history.json")
    a = ap.parse_args(argv)
    conn = db.connect(a.db)
    try:
        res = run_nfl_history(conn, a.stats_dir, a.inj_dir, out_path=a.out)
    finally:
        conn.close()
    for k, v in res.items():
        if isinstance(v, dict):
            print(k, {x: v.get(x) for x in ("label", "n", "control", "candidate", "brier_diff", "cautious_interval",
                                            "eligible_pct", "result")})
    print(res["robustness_note"])


if __name__ == "__main__":
    main()
