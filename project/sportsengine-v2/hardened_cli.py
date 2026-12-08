"""Advisory, gated, range-aware view of picks and props, plus grading and calibration reports. It recommends;
it never places anything (there is no execution code in this repository).

  python3 hardened_cli.py props 2026_12_KC_BUF 2026_12_PHI_DAL --stats-dir DIR --games-csv games.csv
          [--status status.csv] [--unsettled BUF=5] [--lines lines.csv] [--out gated_props.csv] [--db engine.db --log]
  python3 hardened_cli.py sheet thanksgiving_update.csv --context context.json [--out gated_sheet.csv]
  python3 hardened_cli.py slip legs.csv --venue prizepicks|underdog [--kind power|flex] [--db engine.db]
  python3 hardened_cli.py kalshi book.json --db engine.db     (advisory: verdict and fees; nothing is placed)
  python3 hardened_cli.py advisory --db engine.db [--days 2] [--status status.csv] [--lines lines.csv] [--no-log]
          the daily run: gated props (logged before kickoff), gated leans for picks already made by
          `picks.py make`, prop results filled from the stats file, grading and a report, all to advisory_out/
  python3 hardened_cli.py grade  --db engine.db        grade picks/props that have results (append-only)
  python3 hardened_cli.py report --db engine.db [--include-unverified]

status.csv: team,player,status        (status as on the injury report: out, doubtful, questionable, ...)
lines.csv:  player,stat,line          (optional; adds P(over) from the empirical error distribution)
context.json (sheet): {"<game_id>": {"qb_known": {"PHI": false}, "unsettled": {"BUF": 5},
                       "unsettled_key": {"BUF": ["TE"]}, "statuses": {"kenneth walker iii": "out"}}}

Every row gets a tier (NO_BET / RESEARCH_ONLY / QUALIFIED) and the reasons. Unmodelled markets (TDs etc.)
get NO_BET and no number. The frozen control (picks.py make, props.py games) is not changed by this tool.
"""
import argparse
import csv
import json
import io
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import calibration_log as CL
import decision_gate as G
import projection_ranges as R

MODEL_ID = "props_hardened_v1"


def _read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _write(rows, path):
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()})


def _unsettled_counts(statuses_by_team):
    return {t: sum(1 for s in m.values() if (s or "").lower() in G.UNSETTLED) for t, m in statuses_by_team.items()}


# ------------------------------------------------------------------ props from stats (full path)
def gated_props(pg, allowed, game, statuses, lines=None, unsettled_override=None):
    """game: games.csv row. statuses: {team: {player lower: status}}. unsettled_override: {team: count of
    questionable/doubtful players} when the full report is not in the status file. Returns gated rows."""
    import props as P
    from ingest import canon_team
    home, away = canon_team(game["home_team"]), canon_team(game["away_team"])
    before = int(game["season"]) * 100 + int(game["week"])
    qb_ids = {home: game.get("home_qb_id") or None, away: game.get("away_qb_id") or None}
    qb_names = {home: game.get("home_qb_name"), away: game.get("away_qb_name")}
    rows = P.game_props(pg, allowed, home, away, before, qb_ids)
    qb_known = {t: bool(qb_ids[t]) and any(r["team"] == t and r["stat"] == "passing_yards" for r in rows)
                for t in (home, away)}
    flat = {k: v for m in statuses.values() for k, v in m.items()}
    rows = R.enrich(R.redistribute(rows, flat), lines)
    unsettled = _unsettled_counts(statuses)
    for t, n in (unsettled_override or {}).items():
        unsettled[t] = max(unsettled.get(t, 0), n)
    out = []
    for t in (home, away):
        if not qb_known[t]:
            out.append(dict(game_id=game["game_id"], team=t, player=qb_names[t] or "(no starter listed)", stat="passing_yards",
                            proj=None, **G.gate_prop(dict(sport="nfl", stat="passing_yards", proj=None))))
    for r in rows:
        g = G.gate_prop(dict(sport="nfl", stat=r["stat"], proj=r["proj"], games=r["n"], status=r["status"],
                             team_unsettled=unsettled.get(r["team"], 0), team_qb_known=qb_known[r["team"]],
                             injury_boost=r["injury_boost"], has_line=r.get("line") is not None))
        out.append(dict(game_id=game["game_id"], team=r["team"], player=r["player"], pos=r["pos"], stat=r["stat"],
                        proj_base=r["proj_base"], proj=r["proj"], gain=r["gain"], injury_boost=r["injury_boost"],
                        sd=r["sd"], low80=r["low80"], high80=r["high80"], low50=r["low50"], high50=r["high50"],
                        line=r.get("line"), p_over=r.get("p_over"), games=r["n"], status=r["status"], **g))
    return out, qb_known


def cmd_props(a):
    import props as P
    games = {r["game_id"]: r for r in _read_csv(a.games_csv)}
    seasons = sorted({int(g[:4]) for g in a.game_ids})
    pg, allowed = P.load(a.stats_dir, [seasons[0] - 1] + seasons)
    statuses = {}
    for r in (_read_csv(a.status) if a.status else []):
        statuses.setdefault(r["team"].strip().upper(), {})[r["player"].strip().lower()] = r["status"].strip().lower()
    lines = {(r["player"].strip().lower(), r["stat"].strip()): float(r["line"]) for r in (_read_csv(a.lines) if a.lines else [])}
    over = {k.strip().upper(): int(v) for k, v in (x.split("=") for x in a.unsettled)}
    allrows = []
    conn = None
    if a.log:
        from db import connect
        conn = connect(a.db)
        CL.ensure(conn)
    for gid in a.game_ids:
        rows, _ = gated_props(pg, allowed, games[gid], statuses, lines, over)
        allrows += rows
        if conn is not None:
            n = CL.log_props(conn, "nfl:" + gid, "nfl", MODEL_ID, [r for r in rows if r.get("proj") is not None],
                             datetime.now(timezone.utc))
            print(f"{gid}: {n} prop forecast(s) logged", file=sys.stderr)
    _write(allrows, a.out)
    _print_summary(allrows)
    print(f"saved {a.out}")
    return 0


# ------------------------------------------------------------------ an existing sheet (no stats needed)
_PCT = re.compile(r"([A-Z]{2,3})\s+(\d+(?:\.\d+)?)%")
_MKT = re.compile(r"market\s+([A-Z]{2,3})\s+(\d+(?:\.\d+)?)%")


def gate_sheet_rows(rows, context):
    """Rows in the tonight/thanksgiving sheet layout. Winner rows: model and market % parsed from the text.
    Prop rows: 'prediction (before injuries)' and 'prediction (with ... report)'; an injury-driven increase is
    re-done with the damped transfer (no sd on the sheet, so no range here; use `props` for ranges)."""
    out = []
    with_col = next((k for k in (rows[0] if rows else {}) if k.startswith("prediction (with")), None)
    for r in rows:
        gid = r.get("game", "")
        ctx = context.get(gid, {})
        teams = gid.split("_")[2:4] if gid.count("_") >= 3 else []
        kind = (r.get("type") or "").strip().lower()
        d = dict(r)
        if kind == "winner":
            text = r.get(with_col) or r.get("prediction (before injuries)") or ""
            m, mk = _PCT.search(text), _MKT.search(text)
            p = float(m.group(2)) / 100 if m else None
            pm = None
            if mk:
                pm = float(mk.group(2)) / 100 if mk.group(1) == m.group(1) else 1 - float(mk.group(2)) / 100
            qbk = {t: ctx.get("qb_known", {}).get(t, True) for t in teams}
            g = G.gate_game(dict(sport="nfl", market="winner", p_lean=p, p_market_lean=pm, qb_known=qbk,
                                 unsettled=ctx.get("unsettled", {}), unsettled_key=ctx.get("unsettled_key", {}),
                                 patterns_applied="after patterns" in text))
        else:
            stat = (r.get("stat") or "").strip()
            team = ctx.get("player_team", {}).get((r.get("pick_or_player") or "").lower())
            try:
                before, after = float(r["prediction (before injuries)"]), float(r.get(with_col) or r["prediction (before injuries)"])
            except (TypeError, ValueError, KeyError):
                before = after = None
            status = ctx.get("statuses", {}).get((r.get("pick_or_player") or "").lower())
            boost = 0.0
            if before and after is not None and after > before:
                t = R.transfer_for(stat, ctx.get("player_pos", {}).get((r.get("pick_or_player") or "").lower()))
                damped = before + min(t * (after - before), R.MAX_BOOST * before)
                boost = (damped - before) / before
                d["prediction (damped backup credit)"] = round(damped, 1)
            elif after is not None:
                d["prediction (damped backup credit)"] = after
            scope = [team] if team else teams          # team unknown: the whole game's injury picture applies
            g = G.gate_prop(dict(sport="nfl", stat=stat, proj=after, games=99, status=status,
                                 team_unsettled=max([ctx.get("unsettled", {}).get(x, 0) for x in scope] or [0]),
                                 team_qb_known=all(ctx.get("qb_known", {}).get(x, True) for x in scope),
                                 injury_boost=boost, has_line=False))
            if g.get("proj", 0) is None:
                d["prediction (damped backup credit)"] = ""
        d.update(tier=g["tier"], flags=";".join(g["flags"]), reasons=" | ".join(g["reasons"]))
        out.append(d)
    return out


def cmd_sheet(a):
    rows = _read_csv(a.sheet)
    ctx = json.load(open(a.context, encoding="utf-8")) if a.context else {}
    out = gate_sheet_rows(rows, ctx)
    _write(out, a.out)
    _print_summary(out)
    print(f"saved {a.out}")
    return 0


def _print_summary(rows):
    c = {}
    for r in rows:
        c[r["tier"]] = c.get(r["tier"], 0) + 1
    print("tiers:", ", ".join(f"{k} {v}" for k, v in sorted(c.items())))


# ------------------------------------------------------------------ venue evaluation (advisory; no execution code exists)
def _evidence(a, sport):
    """Read-only: track-record evidence from the database if it has graded forecasts; never creates tables."""
    import os
    import sqlite3
    import market_eval as M
    if not a.db or not os.path.exists(a.db):
        return {}
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return M.evidence_from_db(conn, sport) if "forecast_grades" in names else {}
    finally:
        conn.close()


def cmd_slip(a):
    """legs.csv: sport,game,team,player,pos,stat,side,line,proj,sd,status[,games]  (proj/sd from `props` output)."""
    import market_eval as M
    legs = []
    for r in _read_csv(a.game_ids[0]):
        l = dict(r, line=float(r["line"]), proj=float(r["proj"]), sd=float(r["sd"]), status=r.get("status") or None)
        l["gate"] = G.gate_prop(dict(sport=l["sport"], stat=l["stat"], proj=l["proj"], games=int(r.get("games") or 99),
                                     status=l["status"], has_line=True, injury_boost=float(r.get("injury_boost") or 0)))
        legs.append(l)
    print(json.dumps(M.evaluate_slip(legs, a.venue, a.kind, evidence=_evidence(a, legs[0]["sport"] if legs else "nfl")), indent=1))
    return 0


def cmd_kalshi(a):
    """book.json: {"sport": "nfl", "p_yes": 0.62, "contracts": 100, "side": "yes"|null, "maker_price": null,
                   "yes_bids": [[0.55, 200], ...], "yes_asks": [[0.57, 100], ...], "gate": {...optional}}"""
    import market_eval as M
    b = json.load(open(a.game_ids[0], encoding="utf-8"))
    ev = _evidence(a, b.get("sport", "nfl"))
    book = dict(yes_bids=[tuple(x) for x in b["yes_bids"]], yes_asks=[tuple(x) for x in b["yes_asks"]])
    print(json.dumps(M.evaluate_kalshi(b["p_yes"], book, b["contracts"], b.get("side"), b.get("maker_price"),
                                       evidence=ev, gate=b.get("gate")), indent=1))
    return 0


# ------------------------------------------------------------------ the daily advisory run
def store_statuses(conn, team, event_id, kickoff, now):
    """{player name lower: status} visible now in the injury store for this game, and whether any report is seen."""
    import injury_store as IS
    try:
        a = IS.availability(conn, "nfl", team, now, kickoff, scope=event_id)
    except Exception:                                  # database without injury tables
        return {}, False
    return ({(v.get("player_name") or "").lower(): v["status"] for v in a["players"].values() if v.get("player_name")},
            a["state"] != "missing")


def _name_key(s):
    """Loose player-name key shared by the stats and snap-count files (PFR drops suffixes such as Jr./III)."""
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", (s or "").lower())
    return re.sub(r"[^a-z]", "", s)


def load_snaps(stats_dir, seasons):
    """nflverse snap counts (run.sh setup saves them in data_cache/nfl_snaps next to nfl_stats):
    {game_id: {name_key: offense_snaps}}. Missing files give {}."""
    out = {}
    d = os.path.join(os.path.dirname(os.path.normpath(stats_dir)), "nfl_snaps")
    for s in seasons:
        path = os.path.join(d, f"snap_counts_{s}.csv")
        if not os.path.exists(path):
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    snaps = float(r.get("offense_snaps") or 0)
                except ValueError:
                    snaps = 0.0
                out.setdefault(r.get("game_id"), {})[_name_key(r.get("player"))] = snaps
    return out


def record_prop_results_from_stats(conn, stats_dir, now=None):
    """Fill prop_results for logged forecasts whose game is in the weekly stats file.
    A player with no stats row is checked against nflverse snap counts (2026-12-08 fix: the weekly stats file
    leaves out players who were on the field but recorded no stat, e.g. a WR with 0 catches). With offensive
    snaps he PLAYED and his actual is 0; with none he did not play. If snap counts for the game are not out yet,
    the row waits (up to 4 days after kickoff, then the old rule applies: no stats row = did not play)."""
    import props as P
    pending = conn.execute("SELECT DISTINCT f.event_id, f.player, f.stat, f.team, e.commence_utc FROM prop_forecasts f "
                           "JOIN events e USING(event_id) "
                           "LEFT JOIN prop_results x USING(event_id, player, stat) WHERE x.event_id IS NULL "
                           "AND f.sport='nfl'").fetchall()
    if not pending:
        return 0
    now = now or datetime.now(timezone.utc)
    seasons = sorted({int(r["event_id"].split(":")[1][:4]) for r in pending})
    pg, _ = P.load(stats_dir, seasons)
    snaps = load_snaps(stats_dir, seasons)
    by_game = {}
    for gs in pg.values():
        for g in gs:
            by_game.setdefault(g["game_id"], {})[(g["name"] or "").lower()] = g
    n = 0
    for r in pending:
        gid = r["event_id"].split(":", 1)[1]
        rows = by_game.get(gid)
        if not rows:
            continue                                   # stats not published yet
        g = rows.get(r["player"].lower())
        if g:
            CL.record_prop_result(conn, r["event_id"], r["player"], r["stat"], g[r["stat"]], played=True)
        elif gid in snaps:
            on_field = snaps[gid].get(_name_key(r["player"]), 0) > 0
            CL.record_prop_result(conn, r["event_id"], r["player"], r["stat"], 0.0 if on_field else None, played=on_field)
        else:
            kick = datetime.fromisoformat(r["commence_utc"].replace("Z", "+00:00"))
            if now - kick < timedelta(days=4):
                continue                               # snap counts not out yet: wait rather than guess DNP
            CL.record_prop_result(conn, r["event_id"], r["player"], r["stat"], None, played=False)
        n += 1
    return n


def upcoming_games(conn, games_text, now, days):
    rows = {r["game_id"]: r for r in csv.DictReader(io.StringIO(games_text.lstrip("\ufeff")))}
    end = (now + timedelta(days=days)).isoformat(timespec="seconds")
    out = []
    for e in conn.execute("SELECT event_id, commence_utc FROM events WHERE sport='nfl' AND commence_utc > ? AND commence_utc <= ? "
                          "AND event_id NOT IN (SELECT event_id FROM results) ORDER BY commence_utc",
                          (now.isoformat(timespec="seconds"), end)):
        gid = e["event_id"].split(":", 1)[1]
        if gid in rows:
            out.append((e["event_id"], e["commence_utc"], rows[gid]))
    return out


def cmd_advisory(a):
    import os
    import ingest
    import props as P
    from db import connect
    import picks
    now = datetime.now(timezone.utc)
    conn = connect(a.db)
    conn.executescript(picks.PICKS_SCHEMA)
    CL.ensure(conn)
    out_dir = os.path.join(a.out_dir, now.strftime("%Y-%m-%d_%H%M"))
    os.makedirs(out_dir, exist_ok=True)
    games = upcoming_games(conn, ingest.fetch(ingest.NFL_URL, a.cache_dir), now, a.days)
    manual = {}
    for r in (_read_csv(a.status) if a.status else []):
        manual.setdefault(r["team"].strip().upper(), {})[r["player"].strip().lower()] = r["status"].strip().lower()
    lines = {(r["player"].strip().lower(), r["stat"].strip()): float(r["line"]) for r in (_read_csv(a.lines) if a.lines else [])}
    over = {k.strip().upper(): int(v) for k, v in (x.split("=") for x in a.unsettled)}
    prop_rows, lean_rows, logged = [], [], 0
    import blend_main as BM
    main_st = BM.status(conn)
    if games:
        seasons = sorted({int(g[2]["season"]) for g in games})
        pg, allowed = P.load(a.stats_dir, [seasons[0] - 1] + seasons)
    for eid, kick, g in games:
        from ingest import canon_team
        teams = (canon_team(g["home_team"]), canon_team(g["away_team"]))
        statuses, seen = {}, {}
        for t in teams:
            st, seen[t] = store_statuses(conn, t, eid, kick, now)
            statuses[t] = {**st, **manual.get(t, {})}
            seen[t] = seen[t] or t in manual
        rows, qb_known = gated_props(pg, allowed, g, statuses, lines, over)
        prop_rows += rows
        if not a.no_log:
            logged += CL.log_props(conn, eid, "nfl", MODEL_ID, [r for r in rows if r.get("proj") is not None], now)
        pk = conn.execute("SELECT * FROM picks WHERE event_id=?", (eid,)).fetchone()
        if pk is None:
            lean_rows.append(dict(game_id=g["game_id"], kickoff_utc=kick, tier=G.NO_BET, flags="no_pick",
                                  reasons="no pick logged yet: run picks.py make first"))
            continue
        d = json.loads(pk["details"] or "{}")
        home = pk["lean"] == "home"
        pl = pk["p_model"] if home else 1 - pk["p_model"]
        pm = None if pk["p_market"] is None else (pk["p_market"] if home else 1 - pk["p_market"])
        pb = None if pk["p_blend"] is None else (pk["p_blend"] if home else 1 - pk["p_blend"])
        p_main, main_src = BM.main_prob(pl, pb, main_st)
        pick_team, p_pick, pm_pick = (teams[0] if home else teams[1]), p_main, pm
        if p_main < 0.5:                                   # the main number favours the other team
            pick_team = teams[1] if home else teams[0]
            p_pick, pm_pick = 1 - p_main, None if pm is None else 1 - pm
        unsettled = _unsettled_counts(statuses)
        for t, n in over.items():
            unsettled[t] = max(unsettled.get(t, 0), n)
        qb_names = {canon_team(g["home_team"]): g.get("home_qb_name"), canon_team(g["away_team"]): g.get("away_qb_name")}
        key = {t: ["QB"] for t in teams if (statuses[t].get((qb_names.get(t) or "").lower()) or "") in G.UNSETTLED}
        gate = G.gate_game(dict(sport="nfl", market="winner", p_lean=p_pick, p_market_lean=pm_pick, qb_known=qb_known,
                                injury_report=seen, unsettled=unsettled, unsettled_key=key,
                                low_history=bool(d.get("low_history")),
                                patterns_applied=d.get("patterns_applied", "none") != "none"))
        if not a.no_log:
            CL.log_gate(conn, eid, "winner", gate)
        lean_rows.append(dict(game_id=g["game_id"], kickoff_utc=kick, pick=pick_team, p_pick=round(p_pick, 3),
                              main_number=main_src, lean=d.get("lean"), p_lean_model=round(pl, 3),
                              p_lean_blend=None if pb is None else round(pb, 3),
                              p_lean_after_patterns=d.get("p_lean_after_patterns"),
                              p_lean_market=None if pm is None else round(pm, 3), tier=gate["tier"],
                              flags=";".join(gate["flags"]), reasons=" | ".join(gate["reasons"])))
    filled = record_prop_results_from_stats(conn, a.stats_dir)
    graded = (CL.grade_games(conn), CL.grade_props(conn))
    if prop_rows:
        _write(prop_rows, os.path.join(out_dir, "props_gated.csv"))
    if lean_rows:
        _write(lean_rows, os.path.join(out_dir, "leans_gated.csv"))
    main_st = BM.status(conn)
    with open(os.path.join(out_dir, "calibration_report.json"), "w", encoding="utf-8") as f:
        json.dump(dict(CL.report(conn), nfl_main_number=main_st), f, indent=1)
    conn.close()
    print(f"advisory run {now.isoformat(timespec='seconds')}: {len(games)} game(s) in the next {a.days} day(s)")
    if prop_rows:
        _print_summary(prop_rows)
    print(f"NFL main number: {main_st['reason']}")
    for r in lean_rows:
        print(f"  {r['game_id']:<18} {str(r.get('pick')):<4} {r.get('p_pick')} ({r.get('main_number')})  "
              f"model lean {r.get('lean')} {r.get('p_lean_model')}  market {r.get('p_lean_market')}  "
              f"{r['tier']}: {r['reasons'][:110]}")
    print(f"prop forecasts logged {logged}; prop results filled {filled}; newly graded: {graded[0]} game, {graded[1]} prop")
    print(f"saved to {out_dir}  (advisory only: nothing is placed anywhere)")
    return 0


# ------------------------------------------------------------------ grading and reports
def cmd_grade(a):
    from db import connect
    conn = connect(a.db)
    CL.ensure(conn)
    print(f"graded: {CL.grade_games(conn)} game forecast(s), {CL.grade_props(conn)} prop forecast(s) (new rows only)")
    return 0


def cmd_report(a):
    from db import connect
    conn = connect(a.db)
    CL.ensure(conn)
    print(json.dumps(CL.report(conn, include_unverified=a.include_unverified), indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["props", "sheet", "slip", "kalshi", "advisory", "grade", "report"])
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--cache-dir", default="data_cache")
    ap.add_argument("--out-dir", default="advisory_out")
    ap.add_argument("--no-log", action="store_true", help="advisory: show only; store nothing")
    ap.add_argument("--venue", default="prizepicks")
    ap.add_argument("--kind", default="power", choices=["power", "flex"])
    ap.add_argument("game_ids", nargs="*")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--games-csv")
    ap.add_argument("--status")
    ap.add_argument("--lines")
    ap.add_argument("--context")
    ap.add_argument("--unsettled", action="append", default=[], metavar="TEAM=N",
                    help="props: questionable/doubtful count for a team when the status file is partial")
    ap.add_argument("--out", default="gated.csv")
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--log", action="store_true", help="props: store the forecasts (before kickoff only)")
    ap.add_argument("--include-unverified", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd in ("sheet", "slip", "kalshi") and not a.game_ids:
        ap.error(f"{a.cmd} needs a file path")
    a.sheet = a.game_ids[0] if a.game_ids else None
    return dict(props=cmd_props, sheet=cmd_sheet, slip=cmd_slip, kalshi=cmd_kalshi, advisory=cmd_advisory, grade=cmd_grade,
                report=cmd_report)[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
