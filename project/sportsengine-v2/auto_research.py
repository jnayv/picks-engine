"""Automatic research prop picks (2026-12-08, james: "I no longer want it to rely on Claude at all").
Codes the research_pick_step.md procedure without the web-news review: from the ranker's output (research_pick.py,
which already flags injury-report/Sleeper news, returning players and their teammates as CAUTION), per NFL game:
  1. drop CAUTION rows; one row per player+stat (best p_side; PrizePicks on ties)
  2. rule 2b (james 2026-12-03): an UNDER stands only if the sharp price agrees (Pinnacle no-vig, else FD/DK/MGM median,
     P(over) < 0.50); no sharp price -> no under. Overs unchanged. 2026-12-08: while sharp_check.PAUSE_UNDERS is True, no unders at all.
  3. pick #1 = best remaining; runner-up = best remaining from the OTHER team (rule 2c, 2+ teams per slip)
  4. log both to notes.db (append-only), source research_pick_auto, text "OVER/UNDER <line>" (the visual parses it),
     only before kickoff and only for games without research picks yet.
Research only, 0 Odds API credits, never places bets.
  python3 auto_research.py --ranked runs/research_rank_X.csv --notes notes.db --sharp-db sharp_lines.db [--dry-run]"""
import argparse, csv, json, os, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import notes as N
import sharp_check as SC

BOOK = {"prizepicks": "PrizePicks", "underdog": "Underdog"}


def choose(rows, sharp):
    """rows: ranked dicts for ONE game. sharp(row) -> P(over) or None. Returns [pick, runner_up] (0-2 rows)."""
    ok = qualifying(rows, sharp)
    if not ok:
        return []
    pick = ok[0]
    other = next((r for r in ok[1:] if r["team"] != pick["team"]), None)
    return [pick] + ([other] if other else [])


def qualifying(rows, sharp):
    """Every prop of one game that passes the rules (no CAUTION, sharp agrees on unders), best first."""
    best = {}
    for r in rows:
        if (r.get("caution") or "").strip():
            continue
        k = (r["player"], r["stat"])
        p = float(r["p_side"])
        if k not in best or p > float(best[k]["p_side"]) or (p == float(best[k]["p_side"]) and r["book"] == "prizepicks"):
            best[k] = r
    ok = []
    for r in sorted(best.values(), key=lambda r: -float(r["p_side"])):
        sp = sharp(r)
        r = dict(r, sharp_p_over=sp)
        if r["side"] == "under" and (SC.PAUSE_UNDERS or sp is None or sp >= 0.5):   # james 2026-12-08: unders paused
            continue
        ok.append(r)
    return ok


def text(r, n):
    sp = r.get("sharp_p_over")
    sh = "no sharp price" if sp is None else f"sharp P(over) {sp:.2f}"
    lab = "Auto research pick #1" if n == 0 else "Auto runner-up"
    return (f"{lab} (research only, no news review): {r['player']} {r['side'].upper()} {float(r['line']):g} "
            f"{r['stat'].replace('_', ' ')}, {BOOK.get(r['book'], r['book'])}; proj {float(r['projection']):.1f}, "
            f"season median {r.get('season_median')}, last5 {r.get('last5')}, model {float(r['p_side']):.2f}, {sh}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ranked", required=True); ap.add_argument("--notes", required=True)
    ap.add_argument("--sharp-db"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--candidates-out", help="write the top qualifying props per game (for the optional news check)")
    ap.add_argument("--override", help="news-check file: {date, games: {game_id: 'skip' | [{player, stat, side}, ...]}}")
    ap.add_argument("--within-hours", type=float, help="only log games kicking off within this many hours")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    rows = list(csv.DictReader(open(a.ranked)))
    sc = sqlite3.connect(f"file:{a.sharp_db}?mode=ro", uri=True) if a.sharp_db and os.path.exists(a.sharp_db) else None
    def sharp(r):
        if sc is None:
            return None
        try:
            return SC.sharp_p_over(sc, r["game_id"], r["player"], r["stat"], float(r["line"]))[0]
        except Exception:
            return None
    nc = sqlite3.connect(a.notes)
    N.ensure(nc) if hasattr(N, "ensure") else None
    done = {g for (g,) in nc.execute("SELECT DISTINCT game FROM notes WHERE source LIKE 'research_pick%' AND game IS NOT NULL")}
    games = {}
    for r in rows:
        games.setdefault(r["game_id"], []).append(r)
    ov = {}
    if a.override and os.path.exists(a.override):
        try:
            o = json.load(open(a.override))
            if o.get("date") == now.strftime("%Y-%m-%d") or o.get("date") == (now - timedelta(hours=10)).strftime("%Y-%m-%d"):
                ov = o.get("games") or {}
        except Exception as e:
            print(f"override ignored: {e}", file=sys.stderr)
    out, cands = [], {}
    for gid, g in sorted(games.items(), key=lambda kv: kv[1][0]["commence_utc"]):
        kick = datetime.fromisoformat(g[0]["commence_utc"].replace("Z", "+00:00"))
        cands[gid] = dict(kickoff=g[0]["commence_utc"], auto=[{k: r[k] for k in ("player", "team", "stat", "side", "line", "book")}
                                                            for r in choose(g, sharp)],
                          options=[{k: r[k] for k in ("player", "team", "stat", "side", "line", "book", "p_side", "projection")}
                                   for r in qualifying(g, sharp)[:8]])
        if gid in done or kick <= now:
            out.append(dict(game=gid, skipped="already has research picks" if gid in done else "kicked off")); continue
        if a.within_hours is not None and (kick - now).total_seconds() > a.within_hours * 3600:
            out.append(dict(game=gid, skipped=f"kicks off later than {a.within_hours} h; logged by the later run")); continue
        chosen = choose(g, sharp)
        if gid in ov:
            if ov[gid] == "skip":
                out.append(dict(game=gid, skipped="news check: skip this game")); continue
            q = qualifying(g, sharp); want = []
            for w in ov[gid][:2]:
                m = next((r for r in q if r["player"] == w.get("player") and r["stat"] == w.get("stat") and r["side"] == w.get("side")), None)
                if m: want.append(m)
            if want and (len(want) < 2 or want[0]["team"] != want[1]["team"]):
                chosen = want                                  # news check's choice (must still pass every rule)
        for i, r in enumerate(chosen):
            t = text(r, i)
            if not a.dry_run:
                N.add(nc, "nfl", t, source="research_pick_auto", game=gid, team=r["team"], player=r["player"],
                      stat=r["stat"], lean=r["side"])
            out.append(dict(game=gid, logged=t))
    nc.commit()
    if a.candidates_out:
        json.dump(dict(date=now.strftime("%Y-%m-%d"), made_utc=now.isoformat(timespec="seconds"), games=cands), open(a.candidates_out, "w"), indent=1)
    print(json.dumps(dict(dry_run=a.dry_run, override_games=sorted(ov), picks=out), indent=1))


if __name__ == "__main__":
    main()
