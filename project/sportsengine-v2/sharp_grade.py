"""Grade the PropLine sharp-vs-DFS comparison (pre-registered test S2: cloud_nfl_2026/experiments/sharp/prereg.md).

  python3 sharp_grade.py run --sharp-db sharp_lines.db --stats-dir DIR [--out-csv legs.csv]

Rebuilds every leg "as of" each pregame capture from the append-only sharp_lines.db (read-only), so no later data leaks
into a pick. PICK = first capture where fair_p >= 0.542 with a standard payout and a half-point app line; one pick per
(game, player, stat, line, side) across apps. Graded from nflverse stats_player_week_<season>.csv; missing row = void.
RESEARCH ONLY: changes no pick, gate or stake.
"""
import argparse, csv, json, math, os, random, sqlite3, statistics, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import propline as PL

FLEX, POWER2 = PL.BREAKEVEN["flex_5_6"], PL.BREAKEVEN["power_2"]
MIN_DECIDE = 200


def legs_as_of(rows):
    """rows: sharp_lines rows ordered by observed_utc. Yields (t, leg dict) for each capture time t, for games not started."""
    times = sorted({r["observed_utc"] for r in rows})
    latest, i = {}, 0
    for t in times:
        while i < len(rows) and rows[i]["observed_utc"] <= t:
            r = rows[i]; latest[(r["event_id"], r["book"], r["player_key"], r["stat"])] = r; i += 1
        for (ev, bk, pk, st), r in list(latest.items()):
            if bk not in PL.APPS or r["commence_utc"].replace("Z", "") <= t.replace("Z", ""):
                continue
            sharp = [latest[(ev, s, pk, st)] for s in PL.SHARP if (ev, s, pk, st) in latest]; src = "pinnacle"
            if not sharp:
                sharp = [latest[(ev, s, pk, st)] for s in PL.FALLBACK if (ev, s, pk, st) in latest]; src = "fallback"
            ps = [PL.shift(nv, s["line"], r["line"], st) for s in sharp
                  for nv in [PL.novig_over(s["over_price"], s["under_price"])] if nv is not None]
            if not ps:
                continue
            p_over = statistics.median(ps)
            side, pside = ("over", p_over) if p_over >= 0.5 else ("under", 1 - p_over)
            mult = (r["over_mult"] if side == "over" else r["under_mult"]) or 1.0
            ok = abs(mult - 1.0) < 1e-9 and not float(r["line"]).is_integer()
            yield t, dict(event_id=ev, app=bk, player=r["player"], player_key=pk, stat=st, line=r["line"], side=side,
                          p_over=p_over, fair_p=pside, standard=ok, source=src)


def stats_index(stats_dir, seasons):
    idx = {}
    for s in seasons:
        p = os.path.join(stats_dir, f"stats_player_week_{s}.csv")
        if not os.path.exists(p):
            continue
        for r in csv.DictReader(open(p, encoding="utf-8")):
            k = PL.key(r.get("player_display_name") or r.get("player_name"))
            for st in PL.MARKETS.values():
                try:
                    idx[(r["game_id"], k, st)] = float(r.get(st) or 0)
                except ValueError:
                    pass
    return idx


def boot(groups, stat, B=5000, seed=7):
    keys = list(groups); random.seed(seed); out = []
    for _ in range(B):
        xs = [x for k in random.choices(keys, k=len(keys)) for x in groups[k]]
        out.append(stat(xs))
    out.sort()
    return out


def run(sharp_db, stats_dir, out_csv=None):
    conn = sqlite3.connect(f"file:{sharp_db}?mode=ro", uri=True); conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM sharp_lines ORDER BY observed_utc").fetchall()
    first_pick, first_any, last_any = {}, {}, {}
    for t, leg in legs_as_of(rows):
        lk = (leg["event_id"], leg["player_key"], leg["stat"], leg["line"], leg["app"])
        first_any.setdefault(lk, (t, leg)); last_any[lk] = (t, leg)
        pk = (leg["event_id"], leg["player_key"], leg["stat"], leg["line"], leg["side"])
        if leg["standard"] and leg["fair_p"] >= FLEX and pk not in first_pick:
            first_pick[pk] = (t, leg)
    seasons = sorted({int(k[0][:4]) for k in first_any} | {int(k[0][:4]) for k in first_pick})
    idx = stats_index(stats_dir, seasons)

    def outcome(ev, pk, st, line):
        a = idx.get((ev, pk, st))
        if a is None:
            return None, None
        return a, (None if a == line else int(a > line))

    picks, void, pending = [], 0, 0
    for (ev, pk, st, line, side), (t, leg) in first_pick.items():
        close = max((v for k, v in last_any.items() if k[:4] == (ev, pk, st, line)), key=lambda v: v[0])[1]
        close_side = close["p_over"] if side == "over" else 1 - close["p_over"]
        a, over = outcome(ev, pk, st, line)
        rec = dict(event_id=ev, player=leg["player"], stat=st, line=line, side=side, app=leg["app"], source=leg["source"],
                   picked_utc=t, fair_p=round(leg["fair_p"], 4), close_fair_p=round(close_side, 4), actual=a, won=None)
        if a is None:
            done = any(k[0] == ev for k in idx)          # game graded but player missing -> void; else pending
            void += done; pending += not done
        elif over is not None:
            rec["won"] = int(over == (side == "over"))
        picks.append(rec)
    g = [p for p in picks if p["won"] is not None]
    by = defaultdict(list)
    for p in g:
        by[p["event_id"]].append(p["won"])
    rep = dict(picks_logged=len(picks), graded=len(g), void=void, pending=pending, breakeven=FLEX)
    if g:
        hr = sum(p["won"] for p in g) / len(g)
        bs = boot(by, lambda xs: sum(xs) / len(xs))
        lo, hi = bs[int(0.05 * len(bs))], bs[int(0.95 * len(bs)) - 1]
        verdict = ("INTERIM (need %d graded)" % MIN_DECIDE if len(g) < MIN_DECIDE else
                   "EDGE CONFIRMED" if lo > FLEX else "NO EDGE" if hi < FLEX else "KEEP COLLECTING")
        rep.update(hit_rate=round(hr, 4), claimed=round(sum(p["fair_p"] for p in g) / len(g), 4),
                   one_sided_90_band=[round(lo, 4), round(hi, 4)], verdict=verdict,
                   mean_close_move=round(sum(p["close_fair_p"] - p["fair_p"] for p in g) / len(g), 4),
                   power2=dict(n=sum(p["fair_p"] >= POWER2 for p in g), won=sum(p["won"] for p in g if p["fair_p"] >= POWER2)),
                   by_source={s: dict(n=sum(p["source"] == s for p in g), won=sum(p["won"] for p in g if p["source"] == s))
                              for s in ("pinnacle", "fallback")})
    # secondary: all compared legs (first appearance per app leg), fair_p as P(over) vs 0.5
    al = defaultdict(list)
    for (ev, pk, st, line, app), (t, leg) in first_any.items():
        a, over = outcome(ev, pk, st, line)
        if over is None:
            continue
        p = min(max(leg["p_over"], 1e-4), 1 - 1e-4)
        al[ev].append(((p - over) ** 2 - 0.25, -math.log(p if over else 1 - p) - math.log(2)))
    n = sum(len(v) for v in al.values())
    if n:
        bb = boot({k: [x[0] for x in v] for k, v in al.items()}, lambda xs: sum(xs) / len(xs), B=2000)
        rep["all_legs_vs_line"] = dict(n=n, games=len(al), brier_minus_coinflip=round(sum(x[0] for v in al.values() for x in v) / n, 4),
                                       ci95=[round(bb[50], 4), round(bb[1949], 4)],
                                       logloss_minus_coinflip=round(sum(x[1] for v in al.values() for x in v) / n, 4))
    if out_csv and picks:
        with open(out_csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(picks[0])); w.writeheader(); w.writerows(picks)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run"); r.add_argument("--sharp-db", required=True); r.add_argument("--stats-dir", required=True)
    r.add_argument("--out-csv")
    a = ap.parse_args(argv)
    print(json.dumps(run(a.sharp_db, a.stats_dir, a.out_csv), indent=1))


if __name__ == "__main__":
    main()
