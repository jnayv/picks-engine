"""depth.py: timed lineup/role news from daily depth charts (candidate L1). Research and SHADOW only.

nflverse publishes a dated ESPN depth-chart snapshot every day (depth_charts_<season>.csv, column dt, 2025+). A player
moving up the chart (a new WR1, a back taking over RB1 because the starter is out) is role news that can arrive after
the last game's box score. For each prop row this module looks up, strictly by timestamp:
  cur_rank   the player's rank at his position in the latest snapshot at least LEAD minutes before the forecast time
             (kickoff - LEAD in backtests); 9 if not listed
  prev_rank  the same, as of 7 days earlier (roughly the previous game)
and adds two features on top of usage.py's stack: promo_x_base = clip(prev_rank - cur_rank, -3, 3) * projection and
top_x_base = (cur_rank == 1) * projection. Judged as an addition to U1 (one change at a time).

  python3 depth.py experiment --stats-dir ... --snaps-dir ... --depth-dir data_cache/nfl_depth --games-csv FILE --out F
  python3 depth.py shadow --db engine.db --shadow recalib.db ...   (stream nfl_prop_depth)
"""
import argparse
import bisect
import csv
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import props
import usage

LEAD_MIN = 60
DEPTH_FEATS = usage.FEATS + ("promo_x_base", "top_x_base")
STAT_POS = {"receiving_yards": ("WR", "TE", "RB"), "receptions": ("WR", "TE", "RB"), "rushing_yards": ("RB", "QB"),
            "passing_yards": ("QB",)}
ET = ZoneInfo("America/New_York")


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load_depth(depth_dir, seasons):
    """gsis_id -> sorted list of (dt, team, pos, rank); only dated (2025+) files are used."""
    out = {}
    for s in seasons:
        p = os.path.join(depth_dir, f"depth_charts_{s}.csv")
        if not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            rd = csv.DictReader(fh)
            if "dt" not in (rd.fieldnames or []):
                continue
            for r in rd:
                if r["pos_abb"] not in ("QB", "RB", "WR", "TE") or not r.get("gsis_id"):
                    continue
                try:
                    out.setdefault(r["gsis_id"], []).append((_dt(r["dt"]), r["team"], r["pos_abb"], int(r["pos_rank"])))
                except ValueError:
                    pass
    snaps = sorted({x[0] for v in out.values() for x in v})
    for v in out.values():
        v.sort()
    return out, snaps


def rank_asof(hist, snaps, t):
    """Rank in the latest snapshot taken at or before t. 9 if the player is not on that snapshot; None if no snapshot."""
    i = bisect.bisect_right(snaps, t) - 1
    if i < 0:
        return None
    snap_t = snaps[i]
    if t - snap_t > timedelta(days=3):
        return None                                           # no fresh chart (offseason gap): unknown, not "dropped"
    for x in reversed(hist or []):
        if x[0] == snap_t:
            return x[3]
        if x[0] < snap_t:
            break
    return 9


def kickoffs(games_csv):
    out = {}
    with open(games_csv, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            try:
                hh, mm = (r.get("gametime") or "13:00").split(":")[:2]
                d = datetime.fromisoformat(r["gameday"]).replace(hour=int(hh), minute=int(mm), tzinfo=ET)
                out[r["game_id"]] = d.astimezone(timezone.utc)
            except (KeyError, ValueError):
                pass
    return out


def add_depth(rows, depth, snaps, ko, asof=None):
    """Adds promo_x_base/top_x_base in place; rows without a dated chart get no depth fields (excluded from L1)."""
    kept = []
    for r in rows:
        k = asof(r) if asof else (ko.get(r["game_id"]) and ko[r["game_id"]] - timedelta(minutes=LEAD_MIN))
        if not k:
            continue
        h = depth.get(r["pid"])
        cur, prev = rank_asof(h, snaps, k), rank_asof(h, snaps, k - timedelta(days=7))
        if cur is None or prev is None:
            continue
        r["cur_rank"], r["prev_rank"] = cur, prev
        r["promo_x_base"] = max(-3, min(3, prev - cur)) * r["base"]
        r["top_x_base"] = (1.0 if cur == 1 else 0.0) * r["base"]
        kept.append(r)
    return kept


def compare(train, test):
    """U1 stack vs U1 + depth stack, both fit on `train` and Platt-calibrated on it; per-row score differences."""
    import recalib
    out = []
    for stat in usage.VOL:
        tr = [r for r in train if r["stat"] == stat]
        te = [r for r in test if r["stat"] == stat]
        if len(tr) < 300 or not te:
            continue
        fa, fb = usage.fit_stack(tr), usage.fit_stack(tr, feats=DEPTH_FEATS)
        def p(st, r):
            L = usage.pseudo_line(r["base"])
            return props.p_over(usage.predict(st["w"], r, st["feats"]), r["base_sd"] * st["sd_scale"], L)
        ca = [(p(fa, r), int(r["actual"] > usage.pseudo_line(r["base"]))) for r in tr]
        cb = [(p(fb, r), y) for r, (_, y) in zip(tr, ca)]
        pa, pb = recalib.fit(ca), recalib.fit(cb)
        for r in te:
            y = int(r["actual"] > usage.pseudo_line(r["base"]))
            qa, qb = recalib.apply(*pa, p(fa, r)), recalib.apply(*pb, p(fb, r))
            na, nb = usage.predict(fa["w"], r, fa["feats"]), usage.predict(fb["w"], r, fb["feats"])
            out.append(dict(game_id=r["game_id"], season=r["season"], stat=stat,
                            ae_d=abs(nb - r["actual"]) - abs(na - r["actual"]),
                            br_d=(qb - y) ** 2 - (qa - y) ** 2, ll_d=usage._ll(qb, y) - usage._ll(qa, y),
                            br_b=(qa - y) ** 2, ll_b=usage._ll(qa, y), hit=int((qb > 0.5) == bool(y)),
                            promoted=int(r["prev_rank"] > r["cur_rank"])))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("experiment")
    for x in (e,):
        x.add_argument("--stats-dir", default="data_cache/nfl_stats")
        x.add_argument("--snaps-dir", default="data_cache/nfl_snaps")
        x.add_argument("--depth-dir", default="data_cache/nfl_depth")
        x.add_argument("--games-csv", default="data_cache/raw.githubusercontent.com_nflverse_nfldata_master_data_games.csv")
    e.add_argument("--out")
    a = ap.parse_args(argv)
    seasons = [2024, 2025, 2026]
    pg, allowed, tg = usage.load(a.stats_dir, a.snaps_dir, seasons)
    rows = usage.build_rows(pg, allowed, tg, {2025, 2026})
    depth, snaps = load_depth(a.depth_dir, [2025, 2026])
    ko = kickoffs(a.games_csv)
    rows = add_depth(rows, depth, snaps, ko)
    folds = [("2025 wk10-18 (train 2025 wk1-9)", [r for r in rows if r["season"] == 2025 and r["order"] % 100 <= 9],
              [r for r in rows if r["season"] == 2025 and r["order"] % 100 >= 10]),
             ("2026 (train 2025)", [r for r in rows if r["season"] == 2025], [r for r in rows if r["season"] == 2026])]
    res, allrows = {}, []
    for name, tr, te in folds:
        o = compare(tr, te)
        allrows += o
        res[name] = usage.summarize(o).get("ALL")
    s = usage.summarize(allrows)
    s["promoted_rows_only"] = usage.summarize([r for r in allrows if r["promoted"]]).get("ALL")
    out = dict(candidate="depth_l1", reference="usage_u1", rows=len(rows), folds=res, pooled=s,
               promoted_share=round(sum(r["promoted"] for r in allrows) / max(len(allrows), 1), 3),
               note="Negative change = depth chart features help on top of U1. Pseudo-line P(over), Platt on train fold, "
                    "game-clustered CIs. Chart used = latest daily snapshot >= 60 min before kickoff.")
    txt = json.dumps(out, indent=1)
    if a.out:
        open(a.out, "w").write(txt)
    print(txt)


if __name__ == "__main__":
    sys.exit(main())
