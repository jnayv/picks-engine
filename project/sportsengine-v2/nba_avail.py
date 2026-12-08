"""N2 shadow: NBA home win probability adjusted for who is out tonight (RESEARCH ONLY; never changes picks).

  python3 nba_avail.py shadow --db engine.db --avail avail.db --box-dir DIR [--statuses sleeper.json]
  python3 nba_avail.py report --db engine.db --avail avail.db

shadow: for every logged NBA pick whose game has not started and has no availability row yet, value each rotation player
(player_value.NBAValuer, params/nba_avail.json; box scores of earlier games only), weight absences from Sleeper injury
statuses (Out/IR 1.0, DTD/GTD 0.5), x = missing value away - home, p_avail = sigmoid(logit(p_base) + c*x), where p_base is
the raw nba_v1 home probability logged with the pick. Rows are frozen at first write (prospective by construction).
History test that justified it: cloud_nba_2026/experiments/availability_results.json (2016-25 Brier -0.0025, 10/10 seasons).
"""
import argparse, glob, json, math, os, sqlite3, sys, unicodedata, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import player_value as V

SCHEMA = """CREATE TABLE IF NOT EXISTS avail_forecasts(event_id TEXT PRIMARY KEY, created_utc TEXT NOT NULL, tip_utc TEXT NOT NULL,
  home TEXT, away TEXT, p_base REAL NOT NULL, p_market REAL, x REAL NOT NULL, p_avail REAL NOT NULL, absences TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS af_no_update BEFORE UPDATE ON avail_forecasts BEGIN SELECT RAISE(ABORT,'frozen'); END;"""


def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = "".join(ch for ch in s if ch.isalnum() or ch == " ")
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def sleeper_statuses(path=None):
    if path:
        d = json.load(open(path))
    else:
        req = urllib.request.Request("https://api.sleeper.app/v1/players/nba", headers={"User-Agent": "research-client"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
    return {norm(v.get("full_name")): (v.get("injury_status") or "").lower() for v in d.values()
            if v.get("team") and v.get("injury_status")}


def lg(p):
    p = min(max(p, 1e-6), 1 - 1e-6); return math.log(p / (1 - p))


def adjust(p_base, x, c):
    return 1 / (1 + math.exp(-(lg(p_base) + c * x)))


def missing(team_values, statuses, prm):
    tot, who = 0.0, []
    for pid, v in team_values.items():
        if v["exp_minutes"] < prm["min_exp_minutes"] or v["value"] <= 0:
            continue
        w = prm["weights"].get(statuses.get(norm(v["name"]), ""), 0.0)
        if w > 0:
            tot += w * v["value"]; who.append(f"{v['name']} ({statuses.get(norm(v['name']))}, {v['value']:.1f})")
    return tot, who


def shadow(db, avail, box_dir, statuses_path=None, now=None):
    prm = json.load(open(os.path.join(HERE, "params", "nba_avail.json")))
    now = now or datetime.now(timezone.utc); now_iso = now.isoformat()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    todo = []
    out = sqlite3.connect(avail); out.executescript(SCHEMA)
    have = {r[0] for r in out.execute("SELECT event_id FROM avail_forecasts")}
    for eid, p_model, p_market, details in conn.execute("SELECT event_id,p_model,p_market,details FROM picks WHERE event_id LIKE 'nba:%'"):
        d = json.loads(details or "{}")
        if eid in have or not d.get("tipoff_utc") or d["tipoff_utc"] <= now_iso.replace("+00:00", "+00:00"):
            continue
        if datetime.fromisoformat(d["tipoff_utc"]) <= now:
            continue
        away, home = d["matchup"].split(" @ ")
        todo.append((eid, d["tipoff_utc"], home, away, d.get("p_home_raw", p_model), p_market))
    if not todo:
        return dict(new=0)
    season = now.year + 1 if now.month >= 8 else now.year
    paths = [p for s in (season - 1, season) for p in glob.glob(os.path.join(box_dir, f"player_box_{s}.csv"))]
    valuer = V.NBAValuer(prm["valuer"], V.load_nba_boxes(sorted(paths)))
    st = sleeper_statuses(statuses_path)
    n = 0
    for eid, tip, home, away, p_base, p_market in sorted(todo, key=lambda t: t[1]):
        mh, wh = missing(valuer.team(home, now_iso), st, prm)
        ma, wa = missing(valuer.team(away, now_iso), st, prm)
        x = ma - mh
        out.execute("INSERT INTO avail_forecasts VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (eid, now_iso, tip, home, away, p_base, p_market, round(x, 3), adjust(p_base, x, prm["c"]),
                     json.dumps(dict(home=wh, away=wa))))
        n += 1
    out.commit()
    return dict(new=n, statuses=len(st))


def report(db, avail):
    """N2 vs nba_v1, and test B: p_avail vs the pick-time (early) market and the close (prereg cloud_nba_2026/experiments/B_prereg.md)."""
    import random
    import nba
    import nba_daily as D
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True); conn.row_factory = sqlite3.Row
    won = {g["id"]: g["home_won"] for g in nba.load_nba(conn) if g["home_won"] is not None}
    rows = sqlite3.connect(f"file:{avail}?mode=ro", uri=True).execute(
        "SELECT event_id,p_base,p_avail,p_market,x,tip_utc FROM avail_forecasts").fetchall()
    g = [(int(won[e]), pb, pa, pm, x, tip) for e, pb, pa, pm, x, tip in rows if e in won]
    rep = dict(logged=len(rows), graded=len(g), switch_review_at=150)
    br = lambda rs, i: round(sum((r[i] - r[0]) ** 2 for r in rs) / len(rs), 4)
    if g:
        rep.update(brier_base=br(g, 1), brier_avail=br(g, 2), changed_side=sum((r[1] >= .5) != (r[2] >= .5) for r in g))
    m = [r for r in g if r[3] is not None]
    if m:
        ll = lambda p, y: -math.log(min(max(p if y else 1 - p, 1e-9), 1))
        by = {}
        for r in m:
            by.setdefault(r[5][:10], []).append(((r[2] - r[0]) ** 2 - (r[3] - r[0]) ** 2, ll(r[2], r[0]) - ll(r[3], r[0])))
        b = dict(n=len(m), brier_avail=br(m, 2), brier_early_market=br(m, 3), decide_at=150)
        random.seed(11); keys = list(by)
        for i, nm in ((0, "brier"), (1, "logloss")):
            ds = sorted(sum(x[i] for k in ks for x in by[k]) / sum(len(by[k]) for k in ks)
                        for ks in (random.choices(keys, k=len(keys)) for _ in range(2000)))
            b[nm + "_diff_ci95"] = [round(sum(x[i] for v in by.values() for x in v) / len(m), 5), round(ds[50], 5), round(ds[1949], 5)]
        b["verdict"] = ("INTERIM" if len(m) < 150 else "MORE ACCURATE THAN EARLY LINE"
                        if b["brier_diff_ci95"][2] < 0 and b["logloss_diff_ci95"][2] < 0 else "NO PROVEN GAIN")
        mv = []
        for e, pb, pa, pm, x, tip in rows:
            if pm is None or abs(pa - pm) < 0.03:
                continue
            pc, _ = D._snapshot_p(conn, e, tip)
            if pc is not None and abs(pc - pm) > 1e-9:
                mv.append(int((pc - pm) * (pa - pm) > 0))
        b["close_moved_toward_us"] = dict(n=len(mv), share=round(sum(mv) / len(mv), 3) if mv else None)
        rep["test_B_vs_early_line"] = b
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("shadow"); s.add_argument("--db", required=True); s.add_argument("--avail", required=True)
    s.add_argument("--box-dir", required=True); s.add_argument("--statuses")
    r = sp.add_parser("report"); r.add_argument("--db", required=True); r.add_argument("--avail", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(shadow(a.db, a.avail, a.box_dir, a.statuses) if a.cmd == "shadow" else report(a.db, a.avail), indent=1))


if __name__ == "__main__":
    main()
