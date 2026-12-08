"""linesshop.py: line shopping and stale-line detection across the books we already capture (candidate S1-shop).

Costs NO extra Odds API credits: it only reads prop_lines and game_lines that lines_capture.py already stores (each
us_dfs call returns PrizePicks, Underdog, Pick6, ParlayPlay...; each game-lines call returns ~9 sportsbooks).

Props: for each game, player and stat, take every book's latest pregame main line. The consensus for a book is the
median of the OTHER books' lines (leave-one-out, so the outlier cannot vote for itself). A book is an outlier when its
line is off the consensus by at least THRESH (receptions 1.0; yards max(2, 3% of consensus)). The value side is the
over when the book is below consensus, the under when above. P(over at the book line) treats the consensus as the
market median: p = Normal(consensus, sd) > book line, sd from the logged prop forecast when there is one, else a
per-stat fraction of the consensus. Game lines: per game, best moneyline price for each side across books and the
books whose no-vig home probability is >= 2.5 points from the median of the others.

Advisory and shadow only: never places anything. `shadow` writes outliers (one row per game/player/stat/book) into the
recalib shadow DB, stream nfl_prop_shop, with outcome = actual > book line, so the consensus probability is judged
prospectively against "the book line is 50/50" with the same promotion bar as recalib.py.

  python3 linesshop.py props --db engine.db [--hours 48] [--csv out.csv]
  python3 linesshop.py games --db engine.db [--hours 48]
  python3 linesshop.py backtest --db engine.db
  python3 linesshop.py shadow --db engine.db --shadow recalib.db
"""
import argparse
import csv
import json
import math
import sqlite3
import statistics
import sys
from datetime import datetime, timedelta, timezone

import props

SD_FRAC = {"receiving_yards": 0.62, "rushing_yards": 0.55, "passing_yards": 0.30, "receptions": 0.45}
MIN_BOOKS = 3                     # the outlier plus at least two others to form a consensus


def thresh(stat, consensus):
    return 1.0 if stat == "receptions" else max(2.0, 0.03 * consensus)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def latest_lines(conn, now=None, hours=None):
    """(event_id, player_key, stat) -> {book: dict(line, observed, commence)}; latest pregame main line per book."""
    q = ("SELECT event_id, player_key, player_src, stat, book, line, observed_utc, commence_utc FROM prop_lines "
         "WHERE alternate=0 AND event_id IS NOT NULL AND observed_utc < commence_utc")
    args = []
    if now is not None and hours is not None:
        q += " AND commence_utc > ? AND commence_utc <= ?"
        args = [_iso(now), _iso(now + timedelta(hours=hours))]
    out = {}
    for e, pk, src, stat, book, line, obs, com in conn.execute(q + " ORDER BY observed_utc, id", args):
        out.setdefault((e, pk, stat), {})[book] = dict(line=float(line), observed=obs, commence=com, player=src)
    return out


def outliers(lines, sd_lookup=None):
    """List of outlier dicts. sd_lookup(event_id, player_key, stat) -> sd or None."""
    res = []
    for (e, pk, stat), books in lines.items():
        if len(books) < MIN_BOOKS:
            continue
        for b, v in books.items():
            others = [x["line"] for bb, x in books.items() if bb != b]
            cons = statistics.median(others)
            gap = v["line"] - cons
            if abs(gap) < thresh(stat, cons) - 1e-9:
                continue
            sd = (sd_lookup(e, pk, stat) if sd_lookup else None) or max(SD_FRAC.get(stat, 0.5) * cons, 1.0)
            p_over = props.p_over(cons, sd, v["line"])
            side = "over" if gap < 0 else "under"
            res.append(dict(event_id=e, player_key=pk, player=v["player"], stat=stat, book=b, line=v["line"],
                            consensus=cons, gap=round(gap, 2), n_books=len(books), side=side,
                            p_over=round(p_over, 4), p_side=round(p_over if side == "over" else 1 - p_over, 4),
                            observed=v["observed"], commence=v["commence"]))
    return sorted(res, key=lambda r: -r["p_side"])


def _sd_lookup(conn):
    m = {}
    for e, pl, stat, sd in conn.execute("SELECT event_id, player, stat, sd FROM prop_forecasts WHERE sd IS NOT NULL"):
        m[(e, " ".join(pl.lower().replace(".", "").split()), stat)] = sd
    def f(e, pk, stat):
        return m.get((e, pk, stat))
    return f


def actuals(conn):
    m = {}
    try:
        for e, pl, stat, played, act in conn.execute("SELECT event_id, player, stat, played, actual FROM prop_results"):
            m[(e, " ".join(pl.lower().replace(".", "").split()), stat)] = (played, act)
    except sqlite3.OperationalError:
        pass
    return m


def grade(rows, acts):
    out = []
    for r in rows:
        a = acts.get((r["event_id"], r["player_key"], r["stat"]))
        if not a or not a[0] or a[1] is None or float(a[1]) == r["line"]:
            continue
        y = int(float(a[1]) > r["line"])
        out.append(dict(r, actual=float(a[1]), over=y, side_won=int(y == (r["side"] == "over"))))
    return out


def backtest_summary(graded):
    import recalib
    if not graded:
        return dict(n=0)
    n = len(graded)
    ev = [dict(event_id=r["event_id"], p_model=0.5, p_shadow=r["p_over"], p_line=0.5, outcome=r["over"], warmup=0,
               prospective=0) for r in graded]
    by_book = {}
    for r in graded:
        by_book.setdefault(r["book"], []).append(r["side_won"])
    return dict(n=n, games=len({r["event_id"] for r in graded}), value_side_won=sum(r["side_won"] for r in graded),
                value_side_rate=round(sum(r["side_won"] for r in graded) / n, 3),
                rate_ci=recalib._boot([dict(event_id=r["event_id"], v=r["side_won"]) for r in graded], lambda x: x["v"]),
                by_book={b: f"{sum(v)}/{len(v)}" for b, v in sorted(by_book.items())},
                consensus_vs_book_line=recalib.evaluate(ev),
                note="value side = over at a book below the others' consensus, under at a book above it. "
                     "DFS 2-pick breakeven is about 57.7% per leg (3x payout); one week of lines is noise.")


def game_shop(conn, now=None, hours=None):
    q = ("SELECT event_id, book, home_ml, away_ml, observed_utc, commence_utc FROM game_lines "
         "WHERE event_id IS NOT NULL AND observed_utc < commence_utc AND home_ml IS NOT NULL AND away_ml IS NOT NULL")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(game_lines)")}
    if not {"home_ml", "away_ml"} <= cols:
        return []
    args = []
    if now is not None and hours is not None:
        q += " AND commence_utc > ? AND commence_utc <= ?"
        args = [_iso(now), _iso(now + timedelta(hours=hours))]
    last = {}
    for e, b, h, a, obs, com in conn.execute(q + " ORDER BY observed_utc", args):
        last.setdefault(e, {})[b] = (float(h), float(a))
    def imp(ml):
        return 100 / (ml + 100) if ml > 0 else -ml / (-ml + 100)
    out = []
    for e, books in last.items():
        nv = {b: imp(h) / (imp(h) + imp(a)) for b, (h, a) in books.items()}
        best_h = max(books.items(), key=lambda kv: kv[1][0])
        best_a = max(books.items(), key=lambda kv: kv[1][1])
        stale = []
        if len(books) >= MIN_BOOKS:
            for b, p in nv.items():
                med = statistics.median([q for bb, q in nv.items() if bb != b])
                if abs(p - med) >= 0.025:
                    stale.append(dict(book=b, p_home_novig=round(p, 3), others_median=round(med, 3)))
        out.append(dict(event_id=e, books=len(books), consensus_p_home=round(statistics.median(nv.values()), 3),
                        best_home=dict(book=best_h[0], ml=best_h[1][0]), best_away=dict(book=best_a[0], ml=best_a[1][1]),
                        stale=stale))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["props", "games", "backtest", "shadow"])
    ap.add_argument("--db", required=True)
    ap.add_argument("--shadow")
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--csv")
    a = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    now = datetime.now(timezone.utc)
    if a.cmd == "props":
        rows = outliers(latest_lines(conn, now, a.hours or 48), _sd_lookup(conn))
        if a.csv and rows:
            with open(a.csv, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
        print(json.dumps(dict(outliers=len(rows), top=rows[:15], note="advisory only; no bets are placed"), indent=1))
    elif a.cmd == "games":
        print(json.dumps(game_shop(conn, now, a.hours or 48), indent=1))
    elif a.cmd == "backtest":
        g = grade(outliers(latest_lines(conn), _sd_lookup(conn)), actuals(conn))
        print(json.dumps(backtest_summary(g), indent=1))
    else:
        import usage
        rows = outliers(latest_lines(conn), _sd_lookup(conn))
        acts = {(r["event_id"], r["player_key"], r["stat"], r["book"]): r["over"] for r in grade(rows, actuals(conn))}
        cand = [dict(ref=f"shop:{r['event_id']}:{r['player_key']}:{r['stat']}:{r['book']}", event_id=r["event_id"],
                     created=r["observed"], commence=r["commence"], p=r["p_over"], p_current=0.5, line=0.5,
                     proj=r["consensus"], feats=dict(book=r["book"], line=r["line"], gap=r["gap"], n_books=r["n_books"]))
                for r in rows]
        outcomes = {c["ref"]: acts.get(tuple(c["ref"].split(":", 1)[1].rsplit(":", 3))) for c in cand}
        outcomes = {k: v for k, v in outcomes.items() if v is not None}
        conn.close()
        s = sqlite3.connect(a.shadow)
        new, filled = usage.write_candidates(s, "nfl_prop_shop", cand, outcomes)
        print(json.dumps(dict(stream="nfl_prop_shop", outliers=len(cand), new=new, outcomes_filled=filled,
                              report=usage.candidate_report(s, "nfl_prop_shop")), indent=1))
        s.close()


if __name__ == "__main__":
    sys.exit(main())
