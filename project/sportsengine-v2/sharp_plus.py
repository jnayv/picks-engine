"""Test A: does adding our signals to Pinnacle's prop probability make it more accurate? (RESEARCH ONLY)
Pre-registration: cloud_nfl_2026/experiments/sharp/A_prereg.md

  python3 sharp_plus.py run --sharp-db sharp_lines.db --db engine.db --news news.db --stats-dir DIR [--out-csv legs.csv]

Everything is rebuilt "as of" each capture from time-stamped append-only sources (sharp_lines.db, prop_forecasts, news.db),
so the test needs no new logging and cannot see later information.
"""
import argparse, csv, json, math, os, random, sqlite3, sys
from collections import defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import propline as PL
import sharp_grade as SG
import projection_ranges as R

POS_BY_STAT = {"passing_yards": "QB", "rushing_yards": "RB", "receiving_yards": "WR", "receptions": "WR"}
FLAG = ("Questionable", "Doubtful")
OUTS = ("Out", "IR", "PUP", "Sus", "NA", "Doubtful")
MIN_FIT, DECIDE = 100, 300
GRID1 = [i / 20 for i in range(0, 21)]              # w1 0..1
GRID2 = [i / 10 for i in range(0, 11)]              # w2, w3 0..1 (signed by the signal)


def lg(p):
    p = min(max(p, 1e-4), 1 - 1e-4); return math.log(p / (1 - p))


def sg(z):
    return 1 / (1 + math.exp(-z))


def z(t):
    return t.replace("+00:00", "Z")


def model_signal(econn, ev, player_key, stat, line, t):
    for player, proj, sd, created in econn.execute(
            "SELECT player, proj, sd, created_utc FROM prop_forecasts WHERE event_id=? AND stat=? AND sport='nfl'", ("nfl:" + ev, stat)):
        if PL.key(player) == player_key and proj is not None and sd and z(created) < t:
            return lg(R.p_over(proj, sd, line, stat, POS_BY_STAT.get(stat)))
    return 0.0


def news_signals(nconn, player_key, t):
    if nconn is None:
        return 0.0, 0.0
    me = nconn.execute("SELECT team, pos, injury_status FROM player_news WHERE player_key=? AND observed_utc<=? "
                       "ORDER BY observed_utc DESC LIMIT 1", (player_key.replace(".", ""), t)).fetchone()
    if not me or not me[0]:
        return 0.0, 0.0
    flag = -1.0 if me[2] in FLAG else 0.0
    t0 = (datetime.fromisoformat(t.replace("Z", "+00:00")) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    import news as N
    new_out = N.team_out_asof(nconn, me[0], me[1], t) - N.team_out_asof(nconn, me[0], me[1], t0) - {player_key}
    first = nconn.execute("SELECT MIN(observed_utc) FROM news_snapshots").fetchone()[0]
    if not first or first > t0:
        new_out = set()                                 # no snapshot 48 h earlier: cannot tell what is new
    return flag, (1.0 if new_out else 0.0)


def fit(rows):
    best = None
    for w1 in GRID1:
        for w2 in GRID2:
            for w3 in GRID2:
                l = sum(-math.log(max(1e-9, p if r["y"] else 1 - p)) for r in rows
                        for p in [sg(lg(r["p_sharp"]) + w1 * r["s_model"] + w2 * r["s_flag"] + w3 * r["s_tm"])])
                if best is None or l < best[0]:
                    best = (l, (w1, w2, w3))
    return best[1]


def run(sharp_db, db, news_db, stats_dir, out_csv=None):
    sconn = sqlite3.connect(f"file:{sharp_db}?mode=ro", uri=True); sconn.row_factory = sqlite3.Row
    econn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    nconn = sqlite3.connect(f"file:{news_db}?mode=ro", uri=True) if news_db and os.path.exists(news_db) else None
    first = {}
    for t, leg in SG.legs_as_of(sconn.execute("SELECT * FROM sharp_lines ORDER BY observed_utc").fetchall()):
        first.setdefault((leg["event_id"], leg["player_key"], leg["stat"], leg["line"]), (t, leg))
    idx = SG.stats_index(stats_dir, sorted({int(k[0][:4]) for k in first}))
    rows = []
    for (ev, pk, st, line), (t, leg) in first.items():
        a = idx.get((ev, pk, st))
        y = None if a is None or a == line else int(a > line)
        f, tm = news_signals(nconn, pk, t)
        rows.append(dict(event_id=ev, week=ev[:7], player=leg["player"], stat=st, line=line, t=t, p_sharp=leg["p_over"],
                         s_model=model_signal(econn, ev, pk, st, line, t), s_flag=f, s_tm=tm, y=y))
    graded = [r for r in rows if r["y"] is not None]
    weeks = sorted({r["week"] for r in graded}); fits = {}
    for r in rows:                                      # walk-forward: weights from earlier weeks only
        prior = [g for g in graded if g["week"] < r["week"]]
        w = fits.get(r["week"])
        if w is None:
            w = fits[r["week"]] = fit(prior) if len(prior) >= MIN_FIT else (0.0, 0.0, 0.0)
        r["w"] = w
        r["p_adj"] = sg(lg(r["p_sharp"]) + w[0] * r["s_model"] + w[1] * r["s_flag"] + w[2] * r["s_tm"])
    active = [r for r in graded if any(r["w"])]
    rep = dict(legs=len(rows), graded=len(graded), graded_with_weights=len(active), weights_by_week={k: v for k, v in fits.items()},
               with_model_signal=sum(r["s_model"] != 0 for r in rows), with_flag=sum(r["s_flag"] != 0 for r in rows),
               with_teammate_out=sum(r["s_tm"] != 0 for r in rows))
    def score(rs, k):
        return dict(brier=round(sum((r[k] - r["y"]) ** 2 for r in rs) / len(rs), 4),
                    logloss=round(sum(-math.log(max(1e-9, r[k] if r["y"] else 1 - r[k])) for r in rs) / len(rs), 4))
    if graded:
        rep["sharp_vs_app_line"] = dict(sharp=score(graded, "p_sharp"), coin_flip=dict(brier=0.25, logloss=0.6931))
    if active:
        by = defaultdict(list)
        for r in active:
            pa, ps = min(max(r["p_adj"], 1e-9), 1 - 1e-9), min(max(r["p_sharp"], 1e-9), 1 - 1e-9)
            by[r["event_id"]].append(((pa - r["y"]) ** 2 - (ps - r["y"]) ** 2,
                                      -math.log(pa if r["y"] else 1 - pa) + math.log(ps if r["y"] else 1 - ps)))
        out = {}
        for i, nm in ((0, "brier"), (1, "logloss")):
            bs = SG.boot({k: [x[i] for x in v] for k, v in by.items()}, lambda xs: sum(xs) / len(xs), B=2000)
            out[nm + "_diff_ci95"] = [round(sum(x[i] for v in by.values() for x in v) / len(active), 5), round(bs[50], 5), round(bs[1949], 5)]
        both = out["brier_diff_ci95"][2] < 0 and out["logloss_diff_ci95"][2] < 0
        rep.update(adj=score(active, "p_adj"), sharp=score(active, "p_sharp"), **out,
                   verdict=("INTERIM (need %d)" % DECIDE if len(active) < DECIDE else "BEATS SHARP PRICE" if both else "NO PROVEN GAIN"))
    if out_csv and rows:
        with open(out_csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    for a in ("--sharp-db", "--db", "--stats-dir"):
        r.add_argument(a, required=True)
    r.add_argument("--news"); r.add_argument("--out-csv")
    a = ap.parse_args(argv)
    print(json.dumps(run(a.sharp_db, a.db, a.news, a.stats_dir, a.out_csv), indent=1))


if __name__ == "__main__":
    main()
