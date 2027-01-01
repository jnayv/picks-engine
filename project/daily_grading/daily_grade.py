"""Daily grading summary for every logged pick (NBA games, NFL games, NFL props). Read-only on the engine DBs.

    python3 daily_grade.py [--nfl-db PATH] [--nba-db PATH] [--state state.json] [--out-dir reports] [--seed]

Reports each pick that has a result and has not been reported before (state file), lists picks whose game
started 6+ hours ago but has no result yet (pending), and gives season records. Writes
reports/grade_<UTC>.md and .csv and prints the markdown. --seed marks everything graded now as reported
without printing a summary (first install). ADVISORY ONLY: nothing here places or sizes a bet.
"""
import argparse, csv, json, os, shutil, sqlite3, sys, tempfile
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc)


def ro(path):
    tmp = os.path.join(tempfile.mkdtemp(), os.path.basename(path))
    shutil.copy(path, tmp)                       # copy first: never touch the shared file
    c = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def games(conn, sport):
    out = []
    q = ("SELECT p.*, e.home, e.away, e.commence_utc, r.home_won, d.home_score, d.away_score FROM picks p "
         "JOIN events e USING(event_id) LEFT JOIN results r USING(event_id) LEFT JOIN result_details d USING(event_id) "
         "WHERE e.sport=? AND e.event_id LIKE ? ORDER BY e.commence_utc")
    pat = "nfl:2026_%" if sport == "nfl" else "nba:%"
    gate = {}
    if sport == "nfl":
        gate = {r["event_id"]: r["tier"] for r in conn.execute("SELECT event_id, tier FROM gate_log WHERE kind='winner'")}
    for r in conn.execute(q, (sport, pat)):
        d = json.loads(r["details"] or "{}")
        lh = r["lean"] == "home"
        away, home = (d["matchup"].split(" @ ") if " @ " in d.get("matchup", "") else (r["away"], r["home"]))
        side = home if lh else away
        pm = r["p_market"]
        p_side = r["p_model"] if lh else 1 - r["p_model"]
        pm_side = None if pm is None else (pm if lh else 1 - pm)
        tier = d.get("tier") or gate.get(r["event_id"]) or ("MODEL" if sport == "nba" else "ungated")
        res = None if r["home_won"] is None else ("W" if bool(r["home_won"]) == lh else "L")
        score = ""
        if r["home_score"] is not None:
            score = f"{away} {r['away_score']:.0f} - {home} {r['home_score']:.0f}"
        out.append(dict(key=f"game:{r['event_id']}", sport=sport, kind="game", event=r["event_id"],
                        start=r["commence_utc"], matchup=f"{away} @ {home}", pick=side if tier != "SPLIT" else f"({side}, split)",
                        tier=tier, p_model=round(p_side, 3), p_market=None if pm_side is None else round(pm_side, 3),
                        line="", actual=score, result=res))
    return out


def props(conn):
    out = []
    q = ("SELECT f.*, e.commence_utc, e.home, e.away, pr.played, pr.actual FROM prop_forecasts f JOIN events e USING(event_id) "
         "LEFT JOIN prop_results pr ON pr.event_id=f.event_id AND pr.player=f.player AND pr.stat=f.stat "
         "WHERE f.sport='nfl' AND f.line IS NOT NULL AND f.p_over IS NOT NULL AND f.event_id LIKE 'nfl:2026_%' ORDER BY e.commence_utc")
    for r in conn.execute(q):
        if abs(r["p_over"] - 0.5) < 1e-9:
            continue
        over = r["p_over"] > 0.5
        res = None
        if r["played"] is not None:
            if r["played"] == 0 or r["actual"] is None:
                res = "DNP"
            elif r["actual"] == r["line"]:
                res = "P"
            else:
                res = "W" if (r["actual"] > r["line"]) == over else "L"
        out.append(dict(key=f"prop:{r['event_id']}:{r['player']}:{r['stat']}", sport="nfl", kind="prop", event=r["event_id"],
                        start=r["commence_utc"], matchup=f"{r['away']} @ {r['home']}",
                        pick=f"{r['player']} {'over' if over else 'under'} {r['line']:g} {r['stat'].replace('_', ' ')}",
                        tier=r["tier"], p_model=round(r["p_over"] if over else 1 - r["p_over"], 3), p_market=None,
                        line=r["line"], actual="" if r["actual"] is None else f"{r['actual']:g}", result=res,
                        in80=None if r["actual"] is None or r["low80"] is None else int(r["low80"] <= r["actual"] <= r["high80"])))
    return out


def rec(rows):
    w = sum(r["result"] == "W" for r in rows); l = sum(r["result"] == "L" for r in rows)
    p = sum(r["result"] == "P" for r in rows)
    exp = sum(r["p_model"] for r in rows if r["result"] in ("W", "L"))
    s = f"{w}-{l}" + (f"-{p}" if p else "")
    return s, w, l, exp


def pct(p):
    return "" if p is None else f"{100 * p:.0f}%"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--nfl-db", default="/mnt/project-files/cloud_nfl_2026/engine.db")
    ap.add_argument("--nba-db", default="/mnt/project-files/cloud_nba_2026/engine.db")
    ap.add_argument("--state", default="/mnt/project-files/daily_grading/state.json")
    ap.add_argument("--out-dir", default="/mnt/project-files/daily_grading/reports")
    ap.add_argument("--seed", action="store_true")
    a = ap.parse_args(argv)
    state = json.load(open(a.state)) if os.path.exists(a.state) else {"reported": []}
    done = set(state["reported"])
    nba = games(ro(a.nba_db), "nba") if os.path.exists(a.nba_db) else []
    nflc = ro(a.nfl_db)
    nfl, prp = games(nflc, "nfl"), props(nflc)
    allrows = nba + nfl + prp
    graded = [r for r in allrows if r["result"] is not None]
    new = [r for r in graded if r["key"] not in done]
    pend = [r for r in allrows if r["result"] is None and ts(r["start"]) < NOW - timedelta(hours=6)]
    try: ties = set(json.load(open("/mnt/project-files/visual/ties.json")))   # ties are pushes, not "waiting"
    except Exception: ties = set()
    pend = [r for r in pend if r["event"].split(":", 1)[1] not in ties]
    if a.seed:
        state["reported"] = sorted(done | {r["key"] for r in graded}); state["updated_utc"] = NOW.isoformat()
        json.dump(state, open(a.state, "w"), indent=1); print(f"seeded {len(graded)} graded picks"); return
    L = [f"# Daily grading, {NOW:%Y-%m-%d %H:%MZ}", "", "Advisory only, no bets placed.", ""]
    if not new and not pend:
        L += ["No newly graded picks.", ""]
    for title, sel in (("NBA games", [r for r in new if r["sport"] == "nba"]),
                       ("NFL games", [r for r in new if r["sport"] == "nfl" and r["kind"] == "game"])):
        if not sel:
            continue
        s, w, l, exp = rec(sel)
        L += [f"## {title}: {s} (model expected {exp:.1f} wins)", ""]
        for r in sorted(sel, key=lambda r: -(r["p_market"] or r["p_model"])):
            L.append(f"- {r['result']} {r['matchup']}: {r['pick']} [{r['tier']}] model {pct(r['p_model'])}"
                     + (f", market {pct(r['p_market'])}" if r["p_market"] is not None else "") + (f"; final {r['actual']}" if r["actual"] else ""))
        L.append("")
    ps = [r for r in new if r["kind"] == "prop"]
    if ps:
        played = [r for r in ps if r["result"] != "DNP"]
        s, w, l, exp = rec(played)
        in80 = [r["in80"] for r in played if r.get("in80") is not None]
        L += [f"## NFL props vs line: {s} (model expected {exp:.1f} wins), {sum(r['result']=='DNP' for r in ps)} DNP"
              + (f", {sum(in80)}/{len(in80)} inside the 80% range" if in80 else ""), ""]
        for m in sorted({r["matchup"] for r in ps}):
            g = [r for r in played if r["matchup"] == m]
            if g:
                L.append(f"- {m}: {rec(g)[0]}")
        L += ["", "Most confident props:"]
        for r in sorted(played, key=lambda r: -r["p_model"])[:5]:
            L.append(f"- {r['result']} {r['pick']} (model {pct(r['p_model'])}, actual {r['actual']})")
        L.append("")
    if pend:
        L += ["## Still waiting on results", ""]
        byk = {}
        for r in pend:
            byk.setdefault((r["sport"], r["kind"]), set()).add(r["matchup"])
        for (sp, k), ms in sorted(byk.items()):
            L.append(f"- {sp.upper()} {k}s: {', '.join(sorted(ms))}")
        L.append("")
    L += ["## Season records", ""]
    nbag = [r for r in graded if r["sport"] == "nba"]
    if nbag:
        s, w, l, exp = rec(nbag); top = [r for r in nbag if r["tier"] in ("TOP", "TOP_MODEL")]
        L.append(f"- NBA games: {s} ({100*w/max(1,w+l):.0f}%), model expected {exp:.1f}; TOP tier {rec(top)[0]}")
    nflg = [r for r in graded if r["sport"] == "nfl" and r["kind"] == "game"]
    if nflg:
        s, w, l, exp = rec(nflg); L.append(f"- NFL games (2026): {s} ({100*w/max(1,w+l):.0f}%), model expected {exp:.1f}")
    pg = [r for r in graded if r["kind"] == "prop" and r["result"] != "DNP"]
    if pg:
        s, w, l, exp = rec(pg); L.append(f"- NFL props vs line (2026): {s} ({100*w/max(1,w+l):.0f}%), model expected {exp:.1f}")
    os.makedirs(a.out_dir, exist_ok=True)
    stamp = NOW.strftime("%Y%m%dT%H%MZ")
    md = "\n".join(L) + "\n"
    open(os.path.join(a.out_dir, f"grade_{stamp}.md"), "w").write(md)
    if new:
        with open(os.path.join(a.out_dir, f"grade_{stamp}.csv"), "w", newline="") as f:
            cols = ["sport", "kind", "start", "matchup", "pick", "tier", "p_model", "p_market", "line", "actual", "result", "in80"]
            wr = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); wr.writeheader(); wr.writerows(new)
    state["reported"] = sorted(done | {r["key"] for r in new}); state["updated_utc"] = NOW.isoformat()
    json.dump(state, open(a.state, "w"), indent=1)
    print(md)


if __name__ == "__main__":
    main()
