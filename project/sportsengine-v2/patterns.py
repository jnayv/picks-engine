"""patterns: learn from why picks win and lose, in SHADOW next to the live picks (advisory only).

Each graded pick is tagged with factors. PREGAME factors (known when the pick was logged) may become adjustments;
POSTGAME factors (closing-line move, size of the miss) are only used to explain results in the weekly summary.

  nfl_prop : stat, side (model over/under), gap (how far the model is from the line), player team home/away,
             flags (injury_boosted, qb_missing), tier
  nfl_game / nba_game : lean home/away, lean favourite/underdog, confidence band, model-vs-market gap,
             back-to-back (NBA), tier;  postgame: closing line moved toward/against the lean (NFL, when measured)

Walk-forward learning, for every logged pick, using ONLY picks whose games had settled before it was logged:
  1. the overall correction q = sigmoid(a*logit(p)+b) from recalib.py (trust-the-model weight + lean);
  2. every pregame segment (factor = value) is tested: did those picks win more or less often than q said?
     Test = sum(y - q) with a same-game cluster-robust variance (props of one game move together), two-sided p-value,
     Benjamini-Hochberg false-discovery control at 5% across all segments tested, and minimums of 40 picks and
     10 different games per segment;
  3. each surviving segment gets a logit offset, fit by maximum likelihood then shrunk by n/(n+100) and capped at
     +-0.5, so a pattern has to be large AND well supported to move anything;
  4. p_pattern = sigmoid(logit(q) + sum of offsets for the segments this pick belongs to).
p_pattern is stored (frozen at first write, `prospective` = written before kickoff) in pattern_forecasts inside the
shadow DB (recalib.db). It never feeds picks, gates or staking. Promotion bar (reported only, james decides): >= 200
graded prospective rows, game-cluster bootstrap 95% CIs of Brier AND log loss below 0 versus the current model, the
line/market, AND recalib's overall-only correction (so the patterns must add something on top).

Usage: python3 patterns.py run     --db engine.db --shadow recalib.db [--sport nfl|nba|all]
       python3 patterns.py summary --db engine.db --shadow recalib.db --out why_YYYYMMDD.md [--days 7]
"""
import argparse
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

import recalib as RC

MIN_SEG_N = 40
MIN_SEG_EVENTS = 10
FDR_Q = 0.05
SHRINK_K = 100.0
MAX_OFFSET = 0.5

PATTERN_SCHEMA = """
CREATE TABLE IF NOT EXISTS pattern_forecasts(
  stream TEXT NOT NULL, ref TEXT NOT NULL, event_id TEXT NOT NULL, created_utc TEXT NOT NULL,
  p_model REAL NOT NULL, q REAL NOT NULL, p_pattern REAL NOT NULL, p_line REAL, segments TEXT NOT NULL,
  n_fit INTEGER NOT NULL, warmup INTEGER NOT NULL, outcome INTEGER, computed_utc TEXT NOT NULL,
  prospective INTEGER NOT NULL, PRIMARY KEY(stream, ref));
CREATE TRIGGER IF NOT EXISTS pattern_no_delete BEFORE DELETE ON pattern_forecasts
  BEGIN SELECT RAISE(ABORT, 'pattern forecasts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS pattern_freeze BEFORE UPDATE ON pattern_forecasts
  WHEN NEW.p_pattern IS NOT OLD.p_pattern OR NEW.q IS NOT OLD.q OR NEW.segments IS NOT OLD.segments
       OR (OLD.outcome IS NOT NULL AND NEW.outcome IS NOT OLD.outcome)
  BEGIN SELECT RAISE(ABORT, 'pattern forecasts are frozen once written; only a missing outcome may be filled'); END;
"""

LABELS = {
    "stat": "stat", "side": "model side", "gap": "model vs line", "venue": "player's team", "flag": "flag",
    "tier": "tier", "lean_venue": "lean", "lean_role": "lean", "conf": "confidence", "mkt_gap": "model vs market",
    "b2b": "back-to-back", "clv": "closing line",
}


# ----------------------------------------------------------------------------------------------- factor tagging
def _band(x, cuts, names):
    for c, n in zip(cuts, names):
        if x < c:
            return n
    return names[-1]


def _home_team(event_id):
    parts = event_id.split(":")[-1].split("_")
    return parts[-1] if len(parts) >= 4 else None


def tag_props(conn):
    """{ref: (pregame_factors, postgame_factors, extra)} for NFL props with a line."""
    conn.row_factory = sqlite3.Row
    out = {}
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "prop_forecasts" not in names:
        return out
    has_res = "prop_results" in names
    q = ("SELECT f.prop_id, f.event_id, f.team, f.player, f.stat, f.p_over, f.line, f.proj, f.tier, f.flags"
         + (", r.actual, r.played" if has_res else ", NULL AS actual, NULL AS played")
         + " FROM prop_forecasts f"
         + (" LEFT JOIN prop_results r ON r.event_id=f.event_id AND r.player=f.player AND r.stat=f.stat" if has_res else "")
         + " WHERE f.line IS NOT NULL AND f.p_over IS NOT NULL")
    for r in conn.execute(q):
        po = float(r["p_over"])
        flags = set(json.loads(r["flags"] or "[]"))
        pre = {"stat": r["stat"], "side": "over" if po >= 0.5 else "under",
               "gap": _band(abs(po - 0.5), [0.1, 0.2], ["small (<10 pts)", "medium (10-20 pts)", "large (20+ pts)"]),
               "tier": r["tier"] or "none"}
        ht = _home_team(r["event_id"])
        if ht and r["team"]:
            pre["venue"] = "home" if r["team"] == ht else "away"
        for f in ("injury_boosted", "qb_missing"):
            if f in flags:
                pre[f"flag:{f}"] = "yes"
        post = {}
        if r["actual"] is not None and r["played"]:
            m = abs(float(r["actual"]) - float(r["line"])) / max(abs(float(r["line"])), 1.0)
            post["miss"] = _band(m, [0.25, 0.6], ["close to the line", "clear", "blowout (60%+ off the line)"])
        out[f"prop:{r['prop_id']}"] = (pre, post, dict(player=r["player"], stat=r["stat"], line=r["line"], actual=r["actual"], proj=r["proj"]))
    return out


def tag_games(conn, sport):
    conn.row_factory = sqlite3.Row
    out = {}
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    clv = {}
    if "forecast_grades" in names:
        for r in conn.execute("SELECT event_id, clv FROM forecast_grades WHERE kind='game' AND variant='model' AND clv IS NOT NULL"):
            clv[r["event_id"]] = r["clv"]
    for r in conn.execute("SELECT p.pick_id, p.event_id, p.p_model, p.p_market, p.details, e.home, e.away FROM picks p "
                          "JOIN events e USING(event_id) WHERE lower(e.sport)=?", (sport,)):
        d = json.loads(r["details"] or "{}")
        ph = float(r["p_model"])
        lean_home = ph >= 0.5
        pl = ph if lean_home else 1 - ph
        pm = r["p_market"]
        pre = {"lean_venue": "home team" if lean_home else "away team",
               "conf": _band(pl, [0.6, 0.7], ["50-60%", "60-70%", "70%+"])}
        fav_p = (pm if lean_home else 1 - pm) if pm is not None else pl
        pre["lean_role"] = "favourite" if fav_p >= 0.5 else "underdog"
        if pm is not None:
            g = ph - pm if lean_home else pm - ph
            pre["mkt_gap"] = _band(abs(g), [0.05, 0.10], ["within 5 pts", "5-10 pts", "10+ pts"])
        b2b = (d.get("back_to_back") or "none")
        if sport == "nba":
            pre["b2b"] = "none" if b2b == "none" else "yes"
        if d.get("tier"):
            pre["tier"] = d["tier"]
        post = {}
        if r["event_id"] in clv:
            c = clv[r["event_id"]]
            post["clv"] = "moved toward our lean" if c > 0.005 else "moved against our lean" if c < -0.005 else "flat"
        out[f"pick:{r['pick_id']}"] = (pre, post, dict(matchup=d.get("matchup") or r["event_id"], lean_home=lean_home))
    return out


# ----------------------------------------------------------------------------------------------- segment learning
def _segments(rows):
    seg = {}
    for i, r in enumerate(rows):
        for k, v in r["pre"].items():
            seg.setdefault((k, v), []).append(i)
    return seg


def test_segments(rows):
    """rows: dicts with y, q, event_id, pre. Returns list of segment dicts with z, p, pass (after BH)."""
    res = []
    for (k, v), idx in _segments(rows).items():
        n, ev = len(idx), {rows[i]["event_id"] for i in idx}
        obs, exp = sum(rows[i]["y"] for i in idx), sum(rows[i]["q"] for i in idx)
        per = {}
        for i in idx:
            per[rows[i]["event_id"]] = per.get(rows[i]["event_id"], 0.0) + rows[i]["y"] - rows[i]["q"]
        var = sum(x * x for x in per.values()) * len(per) / max(len(per) - 1, 1)   # small-cluster correction
        z = (obs - exp) / math.sqrt(var) if var > 0 else 0.0
        pval = math.erfc(abs(z) / math.sqrt(2))
        res.append(dict(factor=k, value=v, n=n, events=len(ev), obs=obs, exp=round(exp, 2), z=round(z, 2),
                        p=pval, eligible=n >= MIN_SEG_N and len(ev) >= MIN_SEG_EVENTS))
    el = sorted([s for s in res if s["eligible"]], key=lambda s: s["p"])
    m = len(el)
    cut = 0
    for i, s in enumerate(el, 1):
        if s["p"] <= FDR_Q * i / m:
            cut = i
    for i, s in enumerate(el, 1):
        s["pass"] = i <= cut
    for s in res:
        s.setdefault("pass", False)
    return res


def _offset(rows, idx):
    """1-D maximum-likelihood logit offset d for the rows in idx (Newton), then shrink and cap."""
    d = 0.0
    for _ in range(25):
        g = h = 0.0
        for i in idx:
            p = RC.sigmoid(RC.logit(rows[i]["q"]) + d)
            g += rows[i]["y"] - p
            h += p * (1 - p)
        if h <= 0:
            break
        step = g / h
        d += step
        if abs(step) < 1e-6:
            break
    d *= len(idx) / (len(idx) + SHRINK_K)
    return max(-MAX_OFFSET, min(MAX_OFFSET, d))


def learn(rows):
    """rows already carry q. Returns {(factor, value): offset} for segments that pass all checks."""
    tests = test_segments(rows)
    seg = _segments(rows)
    return {(s["factor"], s["value"]): _offset(rows, seg[(s["factor"], s["value"])]) for s in tests if s["pass"]}


def pattern_rows(rows, tags, min_n=RC.MIN_N, settle_hours=RC.SETTLE_HOURS):
    """Walk-forward over one stream. rows: recalib.load_streams rows; tags: {ref: (pre, post, extra)}."""
    rows = [dict(r, pre=tags.get(r["ref"], ({}, {}, {}))[0]) for r in rows]
    out, cache = [], {}
    for r in sorted(rows, key=lambda r: (r["created"], r["ref"])):
        t = RC._ts(r["created"])
        prior = [x for x in rows if x["y"] is not None and RC._ts(x["commence"]) + timedelta(hours=settle_hours) <= t]
        key = len(prior)
        if key < min_n:
            a, b, offs, warm = 1.0, 0.0, {}, 1
        else:
            if key not in cache:
                a, b = RC.fit([(x["p"], x["y"]) for x in prior])
                pr = [dict(x, q=RC.apply(a, b, x["p"])) for x in prior]
                cache[key] = (a, b, learn(pr))
            a, b, offs = cache[key]
            warm = 0
        q = RC.apply(a, b, r["p"])
        used = {f"{k}={v}": round(o, 4) for (k, v), o in offs.items() if r["pre"].get(k) == v}
        pp = RC.sigmoid(RC.logit(q) + sum(used.values()))
        out.append(dict(r, q=q, p_pattern=pp, segments=used, n_fit=key, warmup=warm))
    return out


def write_patterns(sconn, stream, rows, now=None):
    now_dt = now or datetime.now(timezone.utc)
    now = now_dt.isoformat(timespec="seconds")
    sconn.executescript(PATTERN_SCHEMA)
    new = filled = 0
    for r in rows:
        cur = sconn.execute("SELECT outcome FROM pattern_forecasts WHERE stream=? AND ref=?", (stream, r["ref"])).fetchone()
        if cur is None:
            sconn.execute("INSERT INTO pattern_forecasts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (stream, r["ref"], r["event_id"], r["created"], r["p"], r["q"], r["p_pattern"], r["line"],
                           json.dumps(r["segments"], sort_keys=True), r["n_fit"], r["warmup"], r["y"], now,
                           int(now_dt < RC._ts(r["commence"]))))
            new += 1
        elif cur[0] is None and r["y"] is not None:
            sconn.execute("UPDATE pattern_forecasts SET outcome=? WHERE stream=? AND ref=?", (r["y"], stream, r["ref"]))
            filled += 1
    sconn.commit()
    return new, filled


def evaluate(sconn, stream):
    sconn.row_factory = sqlite3.Row
    rows = [dict(r) for r in sconn.execute("SELECT * FROM pattern_forecasts WHERE stream=?", (stream,))]
    g = [dict(r, p_shadow=r["p_pattern"]) for r in rows]
    ev = RC.evaluate(g)                                    # vs current model and line/market
    gq = [r for r in g if r["outcome"] is not None and not r["warmup"]]
    if gq:
        br = lambda p, y: (p - y) ** 2
        ev["vs_overall_only"] = dict(
            brier_ci=RC._boot(gq, lambda r: br(r["p_pattern"], r["outcome"]) - br(r["q"], r["outcome"])),
            log_loss_ci=RC._boot(gq, lambda r: RC.ll(r["p_pattern"], r["outcome"]) - RC.ll(r["q"], r["outcome"])))
        ev["promote"] = bool(ev["promote"] and all(c[1] < 0 for c in ev["vs_overall_only"].values()))
    return ev


# ----------------------------------------------------------------------------------------------- weekly summary
def _pct(a, b):
    return f"{a}/{b} ({a / b:.0%})" if b else "0/0"


def _seg_sentence(s):
    what = f"{LABELS.get(s['factor'].split(':')[0], s['factor'])} {s['value']}" if not s["factor"].startswith("flag:") \
        else f"flag {s['factor'].split(':')[1]}"
    diff = s["obs"] - s["exp"]
    verdict = ("HOLDS UP after the checks, used as a shadow adjustment" if s["pass"] else
               "too few picks or games to judge yet" if not s["eligible"] else "probably noise (fails the multiple-testing check)")
    return (f"- **{what}**: {s['obs']} of {s['n']} went our way vs {s['exp']:.1f} expected "
            f"({'+' if diff >= 0 else ''}{diff:.1f}, {s['events']} games). {verdict}.")


def summary(conn, sconn, days=7, now=None, sport="all"):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    streams = RC.load_streams(conn, sport)
    tags = {"nfl_prop": tag_props(conn), "nfl_game": tag_games(conn, "nfl"), "nba_game": tag_games(conn, "nba")}
    names = {"nfl_prop": "NFL player props", "nfl_game": "NFL games", "nba_game": "NBA games"}
    L = [f"# Why we won, why we lost ({now:%Y-%m-%d})", "",
         "Advisory only. 'Went our way' = the model's side won (over/under for props, the lean for games). "
         "'Expected' is what the model's own probabilities predicted after its overall correction. Patterns only count "
         "if they survive the checks: enough picks and games, props of one game counted together, and a "
         "false-discovery check because many patterns are tested at once.", ""]
    for st, rows in streams.items():
        tg = tags.get(st, {})
        g = [r for r in rows if r["y"] is not None]
        L.append(f"## {names.get(st, st)}")
        if not g:
            L += ["No graded picks yet.", ""]
            continue
        a, b = RC.fit([(r["p"], r["y"]) for r in g]) if len(g) >= RC.MIN_N else (1.0, 0.0)
        side = []
        for r in g:
            pre, post, extra = tg.get(r["ref"], ({}, {}, {}))
            win = r["y"] if r["p"] >= 0.5 else 1 - r["y"]
            q = RC.apply(a, b, r["p"])
            qs = q if r["p"] >= 0.5 else 1 - q
            side.append(dict(r, pre=pre, post=post, extra=extra, win=win, q_side=qs, p_side=max(r["p"], 1 - r["p"]),
                             y=win, q=qs))
        wk = [s for s in side if RC._ts(s["commence"]) >= since]
        L.append(f"- All graded: model side won {_pct(sum(s['win'] for s in side), len(side))}; the model claimed "
                 f"{sum(s['p_side'] for s in side) / len(side):.0%} on average.")
        if wk:
            L.append(f"- Last {days} days: {_pct(sum(s['win'] for s in wk), len(wk))}, claimed "
                     f"{sum(s['p_side'] for s in wk) / len(wk):.0%}.")
        if len(g) >= RC.MIN_N:
            L.append(f"- Overall correction learned so far: keep {a:.0%} of the model's opinion, lean shift {b:+.2f} "
                     f"(positive = toward {'over' if st == 'nfl_prop' else 'home'}).")
        else:
            L.append(f"- Too few graded picks ({len(g)}) to learn anything yet; learning starts at {RC.MIN_N}.")
        tests = sorted(test_segments(side), key=lambda s: (not s["pass"], -abs(s["obs"] - s["exp"])))
        if tests:
            L.append("")
            L.append("Patterns (biggest differences first):")
            L += [_seg_sentence(s) for s in tests[:8]]
            if not any(s["pass"] for s in tests):
                L.append("- No pattern holds up yet, so nothing is being adjusted. That is the honest result at this sample size.")
        post = {}
        for s in side:
            for k, v in s["post"].items():
                post.setdefault((k, v), [0, 0])
                post[(k, v)][0] += s["win"]
                post[(k, v)][1] += 1
        if post:
            L += ["", "After-the-fact explanations (known only after kickoff, so never used to adjust):"]
            for (k, v), (w, n) in sorted(post.items()):
                L.append(f"- {LABELS.get(k, k) if k != 'miss' else 'result vs line'}: {v}: won {_pct(w, n)}")
        losses = sorted([s for s in wk if not s["win"]], key=lambda s: -s["p_side"])[:5]
        if losses:
            L += ["", f"Most confident losses in the last {days} days:"]
            for s in losses:
                e = s["extra"]
                if st == "nfl_prop":
                    L.append(f"- {e.get('player')} {e.get('stat')}: {('over' if s['p'] >= 0.5 else 'under')} {e.get('line')} at "
                             f"{s['p_side']:.0%}, actual {e.get('actual')} (proj {e.get('proj')}); tags "
                             f"{', '.join(f'{k}={v}' for k, v in s['pre'].items() if k in ('side', 'gap', 'venue'))}")
                else:
                    L.append(f"- {e.get('matchup')}: lean {'home' if e.get('lean_home') else 'away'} at {s['p_side']:.0%}; "
                             f"tags {', '.join(f'{k}={v}' for k, v in s['pre'].items())}")
        try:
            ev = evaluate(sconn, st)
            if ev.get("n"):
                L += ["", f"Shadow learner so far: {ev['n']} graded picks (pre-kickoff: {ev.get('prospective_n', 0)}); "
                          f"Brier current {ev['current']['brier']} vs learner {ev['shadow']['brier']}. {ev['reason']}."]
        except sqlite3.OperationalError:
            pass
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--db", required=True)
        p.add_argument("--shadow", required=True)
        p.add_argument("--sport", default="all", choices=["all", "nfl", "nba"])
        p.add_argument("--min-n", type=int, default=RC.MIN_N)
        p.add_argument("--out")
        p.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    src = sqlite3.connect(f"file:{os.path.abspath(a.db)}?mode=ro", uri=True)
    sconn = sqlite3.connect(a.shadow)
    sconn.executescript(PATTERN_SCHEMA)
    if a.cmd == "run":
        tags = {"nfl_prop": tag_props(src), "nfl_game": tag_games(src, "nfl"), "nba_game": tag_games(src, "nba")}
        res = {}
        for st, rows in RC.load_streams(src, a.sport).items():
            pr = pattern_rows(rows, tags.get(st, {}), a.min_n)
            new, filled = write_patterns(sconn, st, pr)
            last = pr[-1] if pr else {}
            res[st] = dict(forecasts=len(pr), new=new, outcomes_filled=filled,
                           active_segments_latest=last.get("segments"), evaluation=evaluate(sconn, st))
        print(json.dumps(res, indent=1, default=str))
    else:
        text = summary(src, sconn, a.days, sport=a.sport)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
        print(text)
    src.close()
    sconn.close()


if __name__ == "__main__":
    sys.exit(main())
