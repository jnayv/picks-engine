"""Make NFL picks, enter results, and track how the picks do. Paper/research tool: it never connects
to a sportsbook. You decide what, if anything, to do with a pick.

  python3 picks.py bankroll --set 1000                 # starting bankroll (any later --set is logged too)
  python3 picks.py make [--days 7] [--odds my_odds.csv] [--refresh]
  python3 picks.py results --file results.csv          # or: python3 picks.py results --refresh
  python3 picks.py report
  python3 picks.py update [--retune]                   # show what the latest results changed

How it adapts
- Every `make` rebuilds team margin/EPA ratings and QB values from ALL results entered so far, and
  refits the feature weights on all games with results. New results always move the model.
- The stake is sized from a BLEND of the model and the market price. The blend's weights are refitted
  every run on all past games, including your graded picks. If the model really starts beating the
  market, the blend shifts weight toward the model automatically; if not, it keeps trusting the market
  and suggests few bets. (On 2014-2026 the blend put ~95% of the weight on the market.)
- Hyperparameter changes (`update --retune`) are adopted only if they pass the project's season gate
  on the latest three seasons. Nothing is adopted because of a few lucky weeks.

Files: odds CSV columns  game_id,home_ml,away_ml   (American odds you were offered; optional)
       results CSV       game_id,home_score,away_score[,home_ml_close,away_ml_close]
game_id is the nflverse id printed by `make`, e.g. 2026_12_KC_BUF (away_home).
"""
import argparse
import csv
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ingest
import nfl_model as M
import staking as S
from db import connect, register_model, add_prediction, utc, forecast_time
from edge_report import blend_p, blend_weights
from evaluation import load_games
from metrics import brier, promotion_decision, season_gate

MODEL_ID = "nfl_v2"
PARAMS_FILE = "model_params.json"
PICKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS picks(
  pick_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE REFERENCES events(event_id),
  created_utc TEXT NOT NULL, lean TEXT NOT NULL, p_model REAL NOT NULL, p_blend REAL, p_market REAL,
  bet_side TEXT, price REAL, ev REAL, stake REAL NOT NULL DEFAULT 0, bankroll REAL, details TEXT);
CREATE TRIGGER IF NOT EXISTS picks_no_update BEFORE UPDATE ON picks
  BEGIN SELECT RAISE(ABORT, 'picks are immutable'); END;
CREATE TRIGGER IF NOT EXISTS picks_no_delete BEFORE DELETE ON picks
  BEGIN SELECT RAISE(ABORT, 'picks are immutable'); END;
CREATE TRIGGER IF NOT EXISTS picks_before_start BEFORE INSERT ON picks
  WHEN NEW.created_utc >= (SELECT commence_utc FROM events WHERE event_id = NEW.event_id)
  BEGIN SELECT RAISE(ABORT, 'pick made after kickoff'); END;
CREATE TABLE IF NOT EXISTS bankroll_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, utc TEXT NOT NULL, amount REAL NOT NULL, note TEXT);
CREATE TRIGGER IF NOT EXISTS bank_no_update BEFORE UPDATE ON bankroll_log
  BEGIN SELECT RAISE(ABORT, 'bankroll log is append-only'); END;
"""


def open_db(path):
    conn = connect(path)
    conn.executescript(PICKS_SCHEMA)
    if not conn.execute("SELECT 1 FROM models WHERE model_id=?", (MODEL_ID,)).fetchone():
        register_model(conn, MODEL_ID, "nfl", "2", load_params(), "experimental",
                       "NFL v2 (margin, EPA, QB, rest); live paper picks")
    return conn


def load_params():
    if os.path.exists(PARAMS_FILE):
        with open(PARAMS_FILE) as f:
            return {**M.DEFAULTS, **json.load(f)}
    return dict(M.DEFAULTS)


def stats_dir(a):
    return a.stats_dir


def games_text(a, refresh=False):
    """nflverse games.csv text (schedule, results, starting QBs, current lines)."""
    return ingest.fetch(ingest.NFL_URL, a.cache_dir, refresh)


def bankroll(conn):
    base = conn.execute("SELECT amount FROM bankroll_log ORDER BY id DESC LIMIT 1").fetchone()
    if base is None:
        return None, 0.0
    since = conn.execute("SELECT utc FROM bankroll_log ORDER BY id DESC LIMIT 1").fetchone()[0]
    pnl = sum(x["pnl"] for x in graded(conn) if x["created_utc"] >= since)
    return base[0] + pnl, pnl


def graded(conn):
    out = []
    for r in conn.execute(
            "SELECT p.*, r.home_won, e.commence_utc FROM picks p JOIN results r USING(event_id) "
            "JOIN events e USING(event_id) ORDER BY e.commence_utc"):
        d = dict(r)
        d["lean_right"] = (r["lean"] == "home") == (r["home_won"] == 1)
        if r["bet_side"] and r["stake"] > 0:
            won = (r["bet_side"] == "home") == (r["home_won"] == 1)
            d["won"] = won
            d["pnl"] = r["stake"] * (S.decimal_odds(r["price"]) - 1) if won else -r["stake"]
        else:
            d["won"], d["pnl"] = None, 0.0
        out.append(d)
    return out


# ---------------------------------------------------------------- model state
def upcoming_from_csv(text, conn, now, days):
    """Unplayed games kicking off within `days`, with starting QBs/rest from the latest file."""
    rows = {r["game_id"]: r for r in csv.DictReader(io.StringIO(text.lstrip("﻿")))}
    end = utc(now + timedelta(days=days))
    out = []
    for e in conn.execute("SELECT * FROM events WHERE sport='nfl' AND commence_utc > ? AND commence_utc <= ? "
                          "AND event_id NOT IN (SELECT event_id FROM results) ORDER BY commence_utc",
                          (utc(now), end)).fetchall():
        c = json.loads(e["context"])
        gid = e["event_id"].split(":", 1)[1]
        r = rows.get(gid, {})
        num = lambda k: ingest._num(r.get(k)) if r.get(k) not in (None, "") else None  # noqa: E731
        out.append(dict(id=e["event_id"], source_game_id=gid, date=e["commence_utc"], avail=e["commence_utc"],
                        home=e["home"], away=e["away"], season=c.get("season"), neutral=c.get("neutral", False),
                        home_won=None, home_score=None, away_score=None, mkt=None,
                        details=dict(home_qb_id=r.get("home_qb_id") or None, away_qb_id=r.get("away_qb_id") or None,
                                     home_qb_name=r.get("home_qb_name"), away_qb_name=r.get("away_qb_name"),
                                     home_rest=num("home_rest"), away_rest=num("away_rest"),
                                     div_game=num("div_game"), week=num("week"), game_type=r.get("game_type")),
                        file_ml=(num("home_moneyline"), num("away_moneyline"))))
    return out


def fit_state(conn, sdir, upcoming, params):
    games = load_games(conn, "nfl")
    tg, qg = M.load_player_stats(sdir)
    rows = M.build_features([dict(g) for g in games] + [dict(u) for u in upcoming], tg, qg, **params)
    w = M.fit_current(rows)
    oos = {g["id"]: p for g, p, _ in M.walk_forward_predict([r for r in rows if r[0].get("home_won") is not None], 2006)}
    by = {g["id"]: g for g in games}
    pairs = [(by[i], p) for i, p in oos.items() if by[i]["mkt"] is not None]
    bw = blend_weights(pairs)
    feats = {g["id"]: (f, n) for g, f, n in rows}
    return w, bw, feats, rows


# ---------------------------------------------------------------- commands
def cmd_make(conn, a):
    now = datetime.now(timezone.utc)
    text = games_text(a, a.refresh)
    if a.refresh:
        r = ingest.import_nfl(conn, text, observed=now)
        print(f"schedule/results refreshed: +{r.get('results_added', 0)} results, +{r.get('added', 0)} games")
    up = upcoming_from_csv(text, conn, now, a.days)
    if not up:
        print("No unplayed NFL games in the next", a.days, "days.")
        return 0
    my_odds = {}
    if a.odds:
        for r in csv.DictReader(open(a.odds, newline="")):
            my_odds["nfl:" + r["game_id"].strip()] = (float(r["home_ml"]), float(r["away_ml"]))
    params = load_params()
    w, bw, feats, _ = fit_state(conn, a.stats_dir, up, params)
    import feedback as F
    patterns = F.analyze(F.history_records(conn, a.stats_dir) + F.live_records(conn))
    bank, _ = bankroll(conn)
    if bank is None:
        print("No bankroll set; stakes shown as a fraction of bankroll. Set one: picks.py bankroll --set 1000")
    risk = dict(S.RISK)
    rows_out, bets = [], []
    for u in up:
        f, n = feats[u["id"]]
        p = M.predict_with(w, f)
        hm, am = my_odds.get(u["id"], u["file_ml"])
        price_src = "yours" if u["id"] in my_odds else ("nflverse current line" if hm is not None else "none")
        pm = pb = None
        b = None
        if hm is not None and am is not None:
            pm = ingest.devig_ml(hm, am)
            pb = blend_p(bw, pm, p)
            b = S.choose_bet(pb, hm, am, risk)
        home = p >= 0.5
        pl = p if home else 1 - p
        dd = u["details"]
        tags = F.tag(pl, home, None if pm is None else (pm if home else 1 - pm), dd.get("div_game"), dd.get("week"),
                     dd.get("game_type"))
        p_adj, why = F.adjust(pl, tags, patterns)
        row = dict(game_id=u["source_game_id"], kickoff_utc=u["date"], matchup=f"{u['away']} @ {u['home']}",
                   lean=u["home"] if home else u["away"], p_lean_model=round(pl, 3),
                   p_lean_after_patterns=round(p_adj, 3), patterns_applied="; ".join(why) or "none",
                   week=dd.get("week"), div_game=dd.get("div_game"), game_type=dd.get("game_type"),
                   p_home_model=round(p, 3),
                   p_home_market=round(pm, 3) if pm is not None else None,
                   p_home_blend=round(pb, 3) if pb is not None else None, home_ml=hm, away_ml=am,
                   price_source=price_src, qbs=f"{u['details'].get('away_qb_name')} @ {u['details'].get('home_qb_name')}",
                   low_history=n < 10, bet="no bet", stake_frac=0.0, stake=0.0, ev=None)
        if b and n >= 10:
            row.update(bet=f"{u['home'] if b['side'] == 'home' else u['away']} {b['price']:+.0f}",
                       ev=b["ev"], _b=b)
            bets.append(b)
        rows_out.append((u, p, pm, pb, b if n >= 10 else None, row))
    S.size_slate(bets, bank if bank else 1.0, risk)
    data_asof = utc(now)                       # when the inputs were read; created_utc comes from the clock at insert
    new = 0
    for u, p, pm, pb, b, row in rows_out:
        if b:
            row["stake_frac"] = round(b["stake"] / (bank if bank else 1.0), 4)
            row["stake"] = b["stake"] if bank else None
        row.pop("_b", None)
        if not a.dry_run and not conn.execute("SELECT 1 FROM picks WHERE event_id=?", (u["id"],)).fetchone():
            conn.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_blend,p_market,bet_side,price,ev,stake,bankroll,details) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (u["id"], forecast_time(), "home" if p >= 0.5 else "away", p, pb, pm,
                          b["side"] if b else None, b["price"] if b else None, b["ev"] if b else None,
                          (b["stake"] if (b and bank) else 0.0), bank, json.dumps(row)))
            add_prediction(conn, u["id"], MODEL_ID, min(max(p, 0.001), 0.999), data_asof=data_asof,
                           evidence=json.dumps(dict(p_blend=pb, p_market=pm)))
            new += 1
    conn.commit()
    print(f"Blend weights now: market {bw[1]:.2f}, model {bw[2]:.2f} (1.00/0.00 = trust market fully)")
    hdr = ["game_id", "lean", "p_lean_model", "p_lean_after_patterns", "p_home_market", "bet", "stake_frac", "stake"]
    rows_out.sort(key=lambda x: -x[-1]["p_lean_after_patterns"])      # most likely to hit first
    print("Ranked by chance the lean wins (after trusted patterns):")
    print("  ".join(f"{h:<14}" for h in hdr))
    for *_, row in rows_out:
        print("  ".join(f"{str(row[h]):<14}" for h in hdr))
    out = Path(a.out_dir) / f"picks_{now:%Y-%m-%d_%H%M}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows_out[0][-1].keys()))
        wr.writeheader()
        for *_, row in rows_out:
            wr.writerow(row)
    print(f"\n{new} new pick(s) logged (picks already logged for a game are never changed). Saved {out}")
    return 0


def cmd_results(conn, a):
    now = datetime.now(timezone.utc)
    if a.refresh:
        r = ingest.import_nfl(conn, games_text(a, True), observed=now)
        print(json.dumps({k: r.get(k) for k in ("results_added", "conflicts", "odds_snapshots", "reject_reasons")}))
        return 0
    lines = [",".join(["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score",
                       "home_team", "home_score", "location", "home_moneyline", "away_moneyline"])]
    for r in csv.DictReader(open(a.file, newline="")):
        eid = "nfl:" + r["game_id"].strip()
        e = conn.execute("SELECT * FROM events WHERE event_id=?", (eid,)).fetchone()
        if e is None:
            print("unknown game_id (not in schedule):", r["game_id"])
            continue
        c = json.loads(e["context"])
        k = datetime.fromisoformat(e["commence_utc"]).astimezone(ingest.ET)
        lines.append(",".join(str(x) for x in [
            r["game_id"].strip(), c["season"], c.get("game_type") or "REG", "", k.strftime("%Y-%m-%d"), k.strftime("%H:%M"),
            e["away"], r["away_score"], e["home"], r["home_score"], "Neutral" if c.get("neutral") else "Home",
            r.get("home_ml_close", ""), r.get("away_ml_close", "")]))
    res = ingest.import_nfl(conn, "\n".join(lines) + "\n", source=f"manual results {a.file}", observed=now)
    print(json.dumps({k: res.get(k) for k in ("rows_read", "results_added", "conflicts", "rejected", "reject_reasons")}))
    return cmd_report(conn, a)


def cmd_report(conn, a):
    g = graded(conn)
    pend = conn.execute("SELECT COUNT(*) FROM picks WHERE event_id NOT IN (SELECT event_id FROM results)").fetchone()[0]
    bank, pnl = bankroll(conn)
    print(f"graded picks {len(g)}, waiting for results {pend}")
    if not g:
        return 0
    print(f"straight-up leans right: {sum(x['lean_right'] for x in g)}/{len(g)}")
    bets = [x for x in g if x["won"] is not None]
    if bets:
        st = sum(x["stake"] for x in bets)
        print(f"bets {len(bets)}: won {sum(x['won'] for x in bets)}, staked {st:.2f}, P&L {pnl:+.2f}, ROI {pnl / st:+.1%}")
    if bank is not None:
        print(f"bankroll now {bank:.2f}")
    # closing line value: did the price we took beat the closing price? (best early sign of a real edge)
    clv = []
    for x in bets:
        from db import closing_odds
        c = closing_odds(conn, x["event_id"])
        if c and c["home_p"] is not None:
            p_close = c["home_p"] if x["bet_side"] == "home" else 1 - c["home_p"]
            implied_taken = 1 / S.decimal_odds(x["price"])
            clv.append(p_close - implied_taken)
    if clv:
        print(f"closing line value: avg {sum(clv) / len(clv):+.3f} prob points; beat the close on "
              f"{sum(1 for v in clv if v > 0)}/{len(clv)} bets")
    ys = [x["home_won"] for x in g]
    pm = [x["p_model"] for x in g]
    mk = [(x["p_model"], x["p_market"], x["home_won"]) for x in g if x["p_market"] is not None]
    print(f"Brier model {brier(pm, ys):.4f}" + (f" vs market at pick time {brier([m for _, m, _ in mk], [y for *_, y in mk]):.4f} (n={len(mk)})" if mk else ""))
    if len(mk) >= 200:
        d = promotion_decision([p for p, _, _ in mk], [m for _, m, _ in mk], [y for *_, y in mk])
        print("live gate (model vs market):", d["reason"], d.get("ci95"))
    else:
        print(f"live gate: needs 200 graded picks with market prices before any claim of an edge (have {len(mk)})")
    return 0


def cmd_update(conn, a):
    params = load_params()
    _, bw, _, rows = fit_state(conn, a.stats_dir, [], params)
    w = M.fit_current(rows)
    print("feature weights:", {k: round(v, 3) for k, v in zip(["intercept"] + M.FEATURES, w)})
    print(f"blend weights: market {bw[1]:.3f}, model {bw[2]:.3f}")
    if not a.retune:
        return 0
    import tune_nfl as T
    games = load_games(conn, "nfl")
    tg, qg = M.load_player_stats(a.stats_dir)
    last = max(g["season"] for g in games)
    lo, hi = 2005, last - 3
    print(f"retuning on {lo}-{hi}, judging on {hi + 1}-{last} ...")
    best, cur = dict(params), T.dev_logloss(games, tg, qg, params, lo, hi)
    for k, vals in T.GRID.items():
        for v in vals:
            if v != best[k]:
                s = T.dev_logloss(games, tg, qg, {**best, k: v}, lo, hi)
                if s < cur - 1e-5:
                    cur, best = s, {**best, k: v}
    if best == params:
        print("no better parameters found; nothing changed")
        return 0

    def preds(pp):
        rr = M.build_features([dict(g) for g in games], tg, qg, **pp)
        return {g["id"]: (p, g) for g, p, _ in M.walk_forward_predict(rr, hi + 1)}
    old, new = preds(params), preds(best)
    ids = [i for i in new if i in old]
    gate = season_gate([new[i][0] for i in ids], [old[i][0] for i in ids], [new[i][1]["home_won"] for i in ids],
                       [new[i][1]["season"] for i in ids], min_seasons=3)
    print("candidate:", best, "\ngate:", gate["reason"])
    if gate["passed"]:
        with open(PARAMS_FILE, "w") as f:
            json.dump(best, f, indent=1)
        print("adopted; saved to", PARAMS_FILE)
    else:
        print("not adopted; current parameters kept")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["make", "results", "report", "update", "bankroll"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--cache-dir", default="data_cache")
    ap.add_argument("--out-dir", default="picks_out")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--odds"); ap.add_argument("--file")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="show picks without logging them")
    ap.add_argument("--retune", action="store_true")
    ap.add_argument("--set", type=float)
    ap.add_argument("--with-injury-candidate", action="store_true",
                    help="make: also show and log the experimental injury candidate under its own model id")
    ap.add_argument("--inj-dir", default="data_cache/nfl_inj", help="depth charts (only with --with-injury-candidate)")
    a = ap.parse_args(argv)
    conn = open_db(a.db)
    if a.cmd == "make" and not a.dry_run:          # C1: backup, then forecast-clock triggers (once per database)
        import forecast_clock
        forecast_clock.ensure_for_cli(conn, a.dry_run, log=lambda m: print(m, file=sys.stderr))
    if a.cmd == "bankroll":
        if a.set is not None:
            conn.execute("INSERT INTO bankroll_log(utc,amount,note) VALUES (?,?,?)", (utc(), a.set, "set by user"))
            conn.commit()
        print("bankroll:", bankroll(conn)[0])
        return 0
    if a.cmd == "results" and not (a.file or a.refresh):
        print("give --file results.csv or --refresh")
        return 1
    rc = dict(make=cmd_make, results=cmd_results, report=cmd_report, update=cmd_update)[a.cmd](conn, a)
    if a.cmd == "make" and a.with_injury_candidate:
        import injury_live
        injury_live.nfl(conn, a)
    return rc


if __name__ == "__main__":
    sys.exit(main())
