"""recalib: self-correcting recalibration that runs ALONGSIDE the current models (shadow only, advisory).

For every logged forecast it computes a shadow probability
    p_shadow = sigmoid(a * logit(p_model) + b)
where a (how much to trust the model; a < 1 pulls toward the line / 50%) and b (fixes a lean, e.g. toward unders or
favourites) are refit by minimum log loss on ONLY the forecasts whose events had finished before this forecast was
logged (commence_utc + settle hours <= created_utc). So the refit repeats automatically every week as results come in,
and no forecast ever sees its own or a later result. Until `min_n` earlier graded forecasts exist, it stays at the
identity (a=1, b=0) and the row is marked warmup. Rows are frozen at first write; `prospective` marks rows computed
before kickoff (backfilled rows are honest walk-forward but only prospective rows count toward promotion).

Streams (each fitted separately):
  nfl_prop  NFL player props with a pick-time line: p = p_over, outcome = actual > line (pushes/DNP skipped);
            comparator "line" = 0.5 (the line is the market median).
  nfl_game, nba_game  game picks: p = model home-win probability, outcome = home won; comparator = market no-vig
            home probability at pick time when logged, else none.

Reads engine.db read-only; writes ONLY a separate shadow DB (default recalib.db next to it). It never feeds picks,
gates, staking or any model. Promotion rule (reported, never applied automatically): >= 200 non-warmup graded rows in
a stream, with the game-cluster bootstrap 95% CI of the Brier AND log-loss difference below 0 against BOTH the current
model and the line/market comparator.

Usage: python3 recalib.py run    --db engine.db [--shadow recalib.db] [--sport nfl|nba|all]
       python3 recalib.py report --shadow recalib.db
"""
import argparse
import json
import math
import os
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

MIN_N = 50
SETTLE_HOURS = 4.0
PROMOTE_N = 200
A_GRID = [round(i * 0.05, 2) for i in range(31)]          # 0.00 .. 1.50
B_GRID = [round(-1 + i * 0.05, 2) for i in range(41)]     # -1.00 .. 1.00
EPS = 1e-4

SHADOW_SCHEMA = """
CREATE TABLE IF NOT EXISTS shadow_forecasts(
  stream TEXT NOT NULL, ref TEXT NOT NULL, event_id TEXT NOT NULL, created_utc TEXT NOT NULL,
  p_model REAL NOT NULL, p_shadow REAL NOT NULL, p_line REAL, a REAL NOT NULL, b REAL NOT NULL,
  n_fit INTEGER NOT NULL, warmup INTEGER NOT NULL, outcome INTEGER, computed_utc TEXT NOT NULL,
  prospective INTEGER NOT NULL,
  PRIMARY KEY(stream, ref));
CREATE TRIGGER IF NOT EXISTS shadow_no_delete BEFORE DELETE ON shadow_forecasts
  BEGIN SELECT RAISE(ABORT, 'shadow forecasts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS shadow_freeze BEFORE UPDATE ON shadow_forecasts
  WHEN NEW.p_shadow IS NOT OLD.p_shadow OR NEW.p_model IS NOT OLD.p_model OR NEW.a IS NOT OLD.a OR NEW.b IS NOT OLD.b
       OR (OLD.outcome IS NOT NULL AND NEW.outcome IS NOT OLD.outcome)
  BEGIN SELECT RAISE(ABORT, 'shadow forecasts are frozen once written; only a missing outcome may be filled'); END;
"""


def _clip(p):
    return min(max(float(p), EPS), 1 - EPS)


def logit(p):
    p = _clip(p)
    return math.log(p / (1 - p))


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def apply(a, b, p):
    return sigmoid(a * logit(p) + b)


def fit(rows):
    """rows: [(p, y)]. Returns (a, b) minimising total log loss on the grid; ties keep the first (smallest a, b)."""
    best = None
    pre = [(logit(p), y) for p, y in rows]
    for a in A_GRID:
        for b in B_GRID:
            s = sum(ll(sigmoid(a * x + b), y) for x, y in pre)
            if best is None or s < best[0] - 1e-12:
                best = (s, a, b)
    return best[1], best[2]


def _ts(s):
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def load_streams(conn, sport="all"):
    """Every logged forecast (graded or not) per stream: dict(ref, event_id, created, settled, p, line, y)."""
    conn.row_factory = sqlite3.Row
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    out = {}
    if "picks" in names:
        has_res = "results" in names
        q = ("SELECT p.pick_id, p.event_id, p.created_utc, p.p_model, p.p_market, e.sport, e.commence_utc, "
             + ("r.home_won" if has_res else "NULL AS home_won")
             + " FROM picks p JOIN events e USING(event_id)" + (" LEFT JOIN results r USING(event_id)" if has_res else ""))
        for r in conn.execute(q):
            sp = (r["sport"] or "").lower()
            if sp not in ("nfl", "nba") or (sport != "all" and sp != sport) or r["p_model"] is None:
                continue
            out.setdefault(f"{sp}_game", []).append(dict(
                ref=f"pick:{r['pick_id']}", event_id=r["event_id"], created=r["created_utc"], commence=r["commence_utc"],
                p=float(r["p_model"]), line=r["p_market"], y=None if r["home_won"] is None else int(r["home_won"])))
    if "prop_forecasts" in names and sport in ("all", "nfl"):
        has_res = "prop_results" in names
        q = ("SELECT f.prop_id, f.event_id, f.created_utc, f.p_over, f.line, f.sport, e.commence_utc, "
             + ("r.played, r.actual" if has_res else "NULL AS played, NULL AS actual")
             + " FROM prop_forecasts f JOIN events e USING(event_id)"
             + (" LEFT JOIN prop_results r ON r.event_id=f.event_id AND r.player=f.player AND r.stat=f.stat" if has_res else "")
             + " WHERE f.line IS NOT NULL AND f.p_over IS NOT NULL")
        for r in conn.execute(q):
            if (r["sport"] or "nfl").lower() != "nfl":
                continue
            y = None
            if r["actual"] is not None and r["played"]:
                if float(r["actual"]) == float(r["line"]):
                    continue                                   # push: no outcome, never a fit row
                y = int(float(r["actual"]) > float(r["line"]))
            elif r["played"] is not None and not r["played"]:
                continue                                       # did not play: void
            out.setdefault("nfl_prop", []).append(dict(
                ref=f"prop:{r['prop_id']}", event_id=r["event_id"], created=r["created_utc"], commence=r["commence_utc"],
                p=float(r["p_over"]), line=0.5, y=y))
    return out


def shadow_rows(rows, min_n=MIN_N, settle_hours=SETTLE_HOURS):
    """Walk-forward: each forecast is recalibrated with (a, b) fit only on graded rows settled before it was logged."""
    res, cache = [], {}
    for r in sorted(rows, key=lambda r: (r["created"], r["ref"])):
        t = _ts(r["created"])
        prior = [(x["p"], x["y"]) for x in rows if x["y"] is not None
                 and _ts(x["commence"]) + timedelta(hours=settle_hours) <= t]
        key = len(prior)
        if key < min_n:
            a, b, warm = 1.0, 0.0, 1
        else:
            if key not in cache:
                cache[key] = fit(prior)
            a, b = cache[key]
            warm = 0
        res.append(dict(r, a=a, b=b, n_fit=key, warmup=warm, p_shadow=apply(a, b, r["p"])))
    return res


def write_shadow(sconn, stream, rows, now=None):
    now_dt = now or datetime.now(timezone.utc)
    now = now_dt.isoformat(timespec="seconds")
    sconn.executescript(SHADOW_SCHEMA)
    new = filled = 0
    for r in rows:
        cur = sconn.execute("SELECT outcome FROM shadow_forecasts WHERE stream=? AND ref=?", (stream, r["ref"])).fetchone()
        if cur is None:
            sconn.execute("INSERT INTO shadow_forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (stream, r["ref"], r["event_id"], r["created"], r["p"], r["p_shadow"], r["line"], r["a"], r["b"],
                           r["n_fit"], r["warmup"], r["y"], now, int(now_dt < _ts(r["commence"]))))
            new += 1
        elif cur[0] is None and r["y"] is not None:
            sconn.execute("UPDATE shadow_forecasts SET outcome=? WHERE stream=? AND ref=?", (r["y"], stream, r["ref"]))
            filled += 1
    sconn.commit()
    return new, filled


def _boot(rows, f, n_boot=5000, seed=11):
    by = {}
    for r in rows:
        by.setdefault(r["event_id"], []).append(r)
    ev = sorted(by)
    rng, vals = random.Random(seed), []
    for _ in range(n_boot):
        s = [x for e in (rng.choice(ev) for _ in ev) for x in by[e]]
        vals.append(sum(f(x) for x in s) / len(s))
    vals.sort()
    return [round(vals[int(.025 * n_boot)], 4), round(vals[int(.975 * n_boot) - 1], 4)]


def evaluate(rows):
    """rows: dicts with p_model, p_shadow, p_line (may be None), outcome, event_id; non-warmup graded only."""
    g = [r for r in rows if r["outcome"] is not None and not r["warmup"]]
    n_prosp = sum(1 for r in g if r.get("prospective"))
    if not g:
        return dict(n=0, promote=False, reason="no graded rows past warmup yet")
    br = lambda p, y: (p - y) ** 2
    def score(k):
        return dict(brier=round(sum(br(r[k], r["outcome"]) for r in g) / len(g), 4),
                    log_loss=round(sum(ll(r[k], r["outcome"]) for r in g) / len(g), 4))
    out = dict(n=len(g), events=len({r["event_id"] for r in g}), current=score("p_model"), shadow=score("p_shadow"))
    out["vs_current"] = dict(brier_ci=_boot(g, lambda r: br(r["p_shadow"], r["outcome"]) - br(r["p_model"], r["outcome"])),
                             log_loss_ci=_boot(g, lambda r: ll(r["p_shadow"], r["outcome"]) - ll(r["p_model"], r["outcome"])))
    gl = [r for r in g if r["p_line"] is not None]
    ok = all(c[1] < 0 for c in out["vs_current"].values())
    if gl and len(gl) == len(g):
        out["line"] = score("p_line")
        out["vs_line"] = dict(brier_ci=_boot(g, lambda r: br(r["p_shadow"], r["outcome"]) - br(r["p_line"], r["outcome"])),
                              log_loss_ci=_boot(g, lambda r: ll(r["p_shadow"], r["outcome"]) - ll(r["p_line"], r["outcome"])))
        ok = ok and all(c[1] < 0 for c in out["vs_line"].values())
    else:
        out["vs_line"] = None
        out["note"] = f"market comparator available on {len(gl)}/{len(g)} rows; promotion needs it on all"
        ok = False
    out["prospective_n"] = n_prosp
    out["promote"] = bool(ok and len(g) >= PROMOTE_N and n_prosp >= PROMOTE_N)
    out["reason"] = ("meets the promotion bar (review with james before any change)" if out["promote"] else
                     f"keep in shadow: needs >= {PROMOTE_N} graded rows computed before kickoff (has {n_prosp}) and 95% CIs below 0 vs current and line")
    return out


def report(sconn):
    sconn.row_factory = sqlite3.Row
    out = {}
    for (stream,) in sconn.execute("SELECT DISTINCT stream FROM shadow_forecasts ORDER BY stream").fetchall():
        rows = [dict(r) for r in sconn.execute("SELECT * FROM shadow_forecasts WHERE stream=?", (stream,))]
        last = max(rows, key=lambda r: (r["created_utc"], r["ref"]))
        out[stream] = dict(logged=len(rows), warmup=sum(r["warmup"] for r in rows),
                           latest_fit=dict(a=last["a"], b=last["b"], n_fit=last["n_fit"]), **evaluate(rows))
    out["note"] = ("Shadow only: never used for picks. a<1 = trust the model less (pull toward line); b>0 = shift toward "
                   "over/home. Small samples are noise.")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--db", required=True)
    r.add_argument("--shadow", default=None)
    r.add_argument("--sport", default="all", choices=["all", "nfl", "nba"])
    r.add_argument("--min-n", type=int, default=MIN_N)
    p = sub.add_parser("report")
    p.add_argument("--shadow", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        src = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        shadow = a.shadow or os.path.join(os.path.dirname(a.db) or ".", "recalib.db")
        sconn = sqlite3.connect(shadow)
        summary = {}
        for stream, rows in load_streams(src, a.sport).items():
            sr = shadow_rows(rows, a.min_n)
            new, filled = write_shadow(sconn, stream, sr)
            summary[stream] = dict(forecasts=len(sr), new=new, outcomes_filled=filled)
        src.close()
        print(json.dumps(dict(shadow_db=shadow, streams=summary, report=report(sconn)), indent=1))
        sconn.close()
    else:
        sconn = sqlite3.connect(a.shadow)
        print(json.dumps(report(sconn), indent=1))
        sconn.close()


if __name__ == "__main__":
    sys.exit(main())
