"""Closing-line value (CLV) for logged NFL game picks and prop forecasts. Measurement only.

CLV asks: did the market move toward our side after we logged the pick? Beating the closing line
consistently is the standard early sign of a real edge, long before win/loss records mean anything.

  python3 clv.py close --db engine.db --close-db lines_close.db [--minutes 100] [--reserve 150]
          read-only Odds API snapshot of prop lines shortly before kickoff, ONLY for games that have
          logged prop forecasts with a line, and only for the stat markets that were logged (credits =
          markets per game). Stored append-only in a SEPARATE database (same tables and pregame trigger
          as lines_capture.py), so engine.db is never written. Skips a game already closed, and stops
          before the credit balance falls under --reserve (keeps credits for pick-time captures).
  python3 clv.py report --db engine.db [--close-db lines_close.db] [--csv clv.csv]
          per-pick CLV and a summary, NFL only, JSON on stdout.

Game picks (free, no credits): market = nflverse games.csv lines already stored in market_odds.
  at pick  = latest snapshot observed at or before the pick's created_utc
  close    = latest snapshot for the game, counted only once an nflverse import was fetched at or
             after kickoff (snapshots are stored only when the line changes, so an unchanged line
             after kickoff has no row of its own)
  clv_prob = no-vig closing probability of the lean side minus no-vig probability at pick time
  clv_pts  = spread move toward the lean side, in points (nflverse spread_line = home expected margin)
Prop forecasts: side = over if P(over) >= 0.5 else under; pick line = the logged line.
  close    = latest pregame main line from the same book (the book whose pick-time line matched the
             logged line, else book priority prizepicks, underdog, pick6, sportsbooks), observed after
             the pick, from lines_close.db or later engine.db captures
  clv_pts  = close - line for an over, line - close for an under (positive = we got the better number)

Nothing here feeds a model, a probability or a gate. No account, bet or order code of any kind.
"""
import argparse
import csv
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import lines_capture as L

ADVISORY_ONLY = True
STAT_MARKET = {v: k for k, v in L.PROP_MARKETS.items()}


def _t(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _has(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


# ------------------------------------------------------------------ game picks
def game_clv(conn):
    out = []
    last_fetch = conn.execute("SELECT MAX(fetched_utc) FROM import_batches WHERE kind='nfl'").fetchone()[0]
    rows = conn.execute("SELECT p.pick_id, p.event_id, p.created_utc, p.lean, e.commence_utc FROM picks p "
                        "JOIN events e USING(event_id) WHERE e.sport='nfl' ORDER BY e.commence_utc").fetchall()
    for r in rows:
        snaps = conn.execute("SELECT observed_utc, home_p, spread_line FROM market_odds WHERE event_id=? "
                             "ORDER BY observed_utc, id", (r["event_id"],)).fetchall()
        at = [s for s in snaps if _t(s["observed_utc"]) <= _t(r["created_utc"])]
        d = dict(kind="game", ref_id=r["pick_id"], event_id=r["event_id"], created_utc=r["created_utc"],
                 commence_utc=r["commence_utc"], side=r["lean"], book="nflverse", pick_line=None, close_line=None,
                 p_pick=None, p_close=None, clv_prob=None, clv_pts=None, status="")
        kicked = last_fetch is not None and _t(last_fetch) >= _t(r["commence_utc"])
        if not at:
            d["status"] = "no_line_at_pick"
        elif not kicked or not snaps:
            d["status"] = "not_closed_yet"
        else:
            a, c = at[-1], snaps[-1]
            home = r["lean"] == "home"
            sgn = 1 if home else -1
            if a["home_p"] is not None and c["home_p"] is not None:
                d["p_pick"] = a["home_p"] if home else 1 - a["home_p"]
                d["p_close"] = c["home_p"] if home else 1 - c["home_p"]
                d["clv_prob"] = round(d["p_close"] - d["p_pick"], 4)
            if a["spread_line"] is not None and c["spread_line"] is not None:
                d["pick_line"], d["close_line"] = a["spread_line"], c["spread_line"]
                d["clv_pts"] = round(sgn * (c["spread_line"] - a["spread_line"]), 2)
            d["status"] = "ok"
        out.append(d)
    return out


# ------------------------------------------------------------------ props
def _main_lines(conn, event_id, pkey, stat):
    if conn is None or not _has(conn, "prop_lines"):
        return []
    return [dict(x) for x in conn.execute(
        "SELECT book, line, observed_utc, commence_utc FROM prop_lines WHERE event_id=? AND player_key=? AND stat=? "
        "AND alternate=0 ORDER BY observed_utc", (event_id, pkey, stat))]


def prop_clv(conn, close_conn=None, books=L.DEFAULT_BOOKS):
    rank = {b: i for i, b in enumerate(books)}
    out = []
    if not _has(conn, "prop_forecasts"):
        return out
    rows = conn.execute("SELECT f.prop_id, f.event_id, f.created_utc, f.player, f.stat, f.line, f.p_over, "
                        "e.commence_utc FROM prop_forecasts f JOIN events e USING(event_id) "
                        "WHERE f.sport='nfl' AND f.line IS NOT NULL AND f.p_over IS NOT NULL "
                        "ORDER BY e.commence_utc, f.prop_id").fetchall()
    for r in rows:
        pkey = L.player_key(r["player"])
        side = "over" if r["p_over"] >= 0.5 else "under"
        lines = _main_lines(conn, r["event_id"], pkey, r["stat"]) + _main_lines(close_conn, r["event_id"], pkey, r["stat"])
        created, kick = _t(r["created_utc"]), _t(r["commence_utc"])
        before = [x for x in lines if _t(x["observed_utc"]) <= created]
        after = [x for x in lines if created < _t(x["observed_utc"]) < kick]
        # book whose latest pick-time line equals the logged line (highest priority), else priority order
        latest_before = {}
        for x in before:
            latest_before[x["book"]] = x
        match = sorted((b for b, x in latest_before.items() if x["line"] == r["line"] and b in rank), key=rank.get)
        d = dict(kind="prop", ref_id=r["prop_id"], event_id=r["event_id"], created_utc=r["created_utc"],
                 commence_utc=r["commence_utc"], player=r["player"], stat=r["stat"], side=side, book=None,
                 pick_line=r["line"], close_line=None, close_observed_utc=None, p_pick=r["p_over"],
                 clv_pts=None, status="")
        latest_after = {}
        for x in after:
            latest_after[x["book"]] = x
        order = match + [b for b in sorted(latest_after, key=lambda b: rank.get(b, 99)) if b not in match]
        pick = next((b for b in order if b in latest_after), None)
        if pick is None:
            d["status"] = "no_closing_line"
        else:
            c = latest_after[pick]
            d.update(book=pick, close_line=c["line"], close_observed_utc=c["observed_utc"],
                     clv_pts=round((c["line"] - r["line"]) * (1 if side == "over" else -1), 2),
                     status="ok" if pick in match else "ok_book_assumed")
        out.append(d)
    return out


# ------------------------------------------------------------------ summary
def _mean_ci(v):
    n = len(v)
    if not n:
        return None, None
    m = sum(v) / n
    if n < 2:
        return round(m, 4), None
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))
    h = 1.96 * sd / math.sqrt(n)
    return round(m, 4), [round(m - h, 4), round(m + h, 4)]


def summarize(games, props):
    def block(rows, key):
        v = [r[key] for r in rows if r.get(key) is not None]
        m, ci = _mean_ci(v)
        return dict(n=len(v), mean=m, ci95=ci, better=sum(1 for x in v if x > 0), same=sum(1 for x in v if x == 0),
                    worse=sum(1 for x in v if x < 0))
    out = dict(
        game_picks=dict(logged=len(games), measured=sum(1 for g in games if g["status"] == "ok"),
                        prob=block(games, "clv_prob"), spread_pts=block(games, "clv_pts"),
                        pending=sum(1 for g in games if g["status"] != "ok")),
        props=dict(logged_with_line=len(props), measured=sum(1 for p in props if p["clv_pts"] is not None),
                   pts=block(props, "clv_pts"), no_closing_line=sum(1 for p in props if p["status"] == "no_closing_line"),
                   by_stat={}),
        note=("Positive = the market moved toward our side after the pick. Evidence of an edge needs a mean "
              "above 0 with the 95% interval above 0 over about 100+ picks; small samples are noise."))
    for st in sorted({p["stat"] for p in props}):
        out["props"]["by_stat"][st] = block([p for p in props if p["stat"] == st], "clv_pts")
    return out


# ------------------------------------------------------------------ closing capture
def close_targets(conn):
    """{event_id: set(stats)} for NFL prop forecasts that carry a line."""
    t = {}
    for r in conn.execute("SELECT event_id, stat FROM prop_forecasts WHERE sport='nfl' AND line IS NOT NULL"):
        if r["stat"] in STAT_MARKET:
            t.setdefault(r["event_id"], set()).add(r["stat"])
    return t


def games_rows_from_events(conn):
    """match_game() rows from the events table: nfl:<season>_<week>_<AWAY>_<HOME>."""
    out = []
    for r in conn.execute("SELECT event_id, commence_utc FROM events WHERE sport='nfl'"):
        parts = r["event_id"].split(":", 1)[1].split("_")
        if len(parts) >= 4:
            out.append(dict(game_id=r["event_id"].split(":", 1)[1], away_team=parts[2], home_team=parts[3],
                            gameday=r["commence_utc"][:10]))
    return out


def capture_close(cconn, api, targets, games_rows, now=None, minutes=100, reserve=150, raw_dir="lines_raw_close",
                  regions="us_dfs", clock=None):
    clock = clock or (lambda: datetime.now(timezone.utc))
    L.ensure(cconn)
    start = now or clock()
    s = dict(events_in_window=0, targeted=0, captured=0, prop_rows=0, skipped_done=0, stopped=None, credits_used=0)
    events = [e for e in json.loads(api.get("/events"))                    # free endpoint
              if start < _t(e["commence_time"]) <= start + timedelta(minutes=minutes)]
    s["events_in_window"] = len(events)
    for e in sorted(events, key=lambda x: x["commence_time"]):
        gid = L.match_game(games_rows, e["home_team"], e["away_team"], e["commence_time"])
        eid = gid and "nfl:" + gid
        if eid not in targets:
            continue
        s["targeted"] += 1
        kick = _t(e["commence_time"])
        if cconn.execute("SELECT 1 FROM line_batches WHERE odds_event_id=? AND endpoint='event_odds_close' "
                         "AND observed_utc>=? LIMIT 1", (e["id"], L._iso(kick - timedelta(hours=4)))).fetchone():
            s["skipped_done"] += 1
            continue
        markets = ",".join(sorted(STAT_MARKET[x] for x in targets[eid]))
        cost = len(markets.split(",")) * len(regions.split(","))
        if api.remaining is not None and api.remaining - cost < reserve:
            s["stopped"] = f"credit reserve reached ({api.remaining} left, reserve {reserve})"
            break
        body = api.get(f"/events/{e['id']}/odds", regions=regions, markets=markets, oddsFormat="american",
                       dateFormat="iso")
        t = clock()
        s["credits_used"] += api.used_last or 0
        if t >= kick:
            continue
        rows = L.parse_prop_lines(json.loads(body))
        path, sha = L._archive(raw_dir, t, f"close_{e['id']}", body)
        b = L._batch(cconn, t, "event_odds_close", e["id"], regions, markets, api, len(rows), path, sha)
        for r in rows:
            cconn.execute("INSERT INTO prop_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,"
                          "book_update_utc,market,stat,alternate,player_src,player_key,line,over_price,under_price) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (b, L._iso(t), e["commence_time"], e["id"], eid, r["book"], r["book_update_utc"], r["market"],
                           r["stat"], r["alternate"], r["player_src"], r["player_key"], r["line"], r.get("over_price"),
                           r.get("under_price")))
        cconn.commit()
        s["captured"] += 1
        s["prop_rows"] += len(rows)
    s["credits_remaining"] = api.remaining
    return s


# ------------------------------------------------------------------ CLI
def _open(path, ro=False):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True) if ro else sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["close", "report"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--close-db", default="lines_close.db")
    ap.add_argument("--minutes", type=float, default=100)
    ap.add_argument("--reserve", type=int, default=150)
    ap.add_argument("--raw-dir", default="lines_raw_close")
    ap.add_argument("--csv")
    a = ap.parse_args(argv)
    conn = _open(a.db, ro=True)                     # engine.db is only ever read here
    if a.cmd == "close":
        cconn = _open(a.close_db)
        targets = close_targets(conn)
        api = L.Api(os.environ.get("ODDS_API_KEY"))
        print(json.dumps(capture_close(cconn, api, targets, games_rows_from_events(conn), minutes=a.minutes,
                                       reserve=a.reserve, raw_dir=a.raw_dir)))
        cconn.close()
    else:
        cconn = _open(a.close_db, ro=True) if os.path.exists(a.close_db) else None
        g, p = game_clv(conn), prop_clv(conn, cconn)
        if a.csv:
            keys = ["kind", "ref_id", "event_id", "created_utc", "commence_utc", "player", "stat", "side", "book",
                    "pick_line", "close_line", "close_observed_utc", "p_pick", "p_close", "clv_prob", "clv_pts", "status"]
            with open(a.csv, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
                w.writeheader()
                w.writerows(g + p)
        print(json.dumps(summarize(g, p), indent=1))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
