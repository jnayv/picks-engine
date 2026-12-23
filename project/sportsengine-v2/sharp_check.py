"""Sharp check for prop leans (2026-12-03, for james's under fix). RESEARCH ONLY.

  python3 sharp_check.py annotate --sharp-db sharp_lines.db --in props_gated.csv --out props_checked.csv

For each row with a line and p_over: Pinnacle no-vig P(over) at that line (fallback: FD/DK/MGM/Caesars/Fanatics median),
from the latest pregame capture. An UNDER lean is kept only if the sharp price also favours the under (P(under) > 0.5);
otherwise final_lean = 'none (sharp disagrees)'. No sharp price -> 'none (no sharp price)' for unders. Overs are unchanged.

2026-12-08 james chose "Stop all under leans": with PAUSE_UNDERS every under becomes final_lean 'none (unders paused)'.
The would-be result is kept in shadow_under ('kept' = sharp agreed, 'blocked' = not) so unders keep being tracked;
review restoring them once 100 tracked unders are graded and beat 0.542.

2026-12-16 james chose "Honest odds + site badge": p_over_honest = the walk-forward recalibration (recalib.py, nfl_prop
stream, latest fit in the newest runs/recalib_*.json, only once it is fit on >= 200 graded props) applied to p_over.
The site shows it instead of the raw model number. Leans are unchanged; blank when no fit is available.

2026-12-23 james chose "Adopt A, overs only" (test A passed its pre-registered bar, cloud_nfl_2026/experiments/sharp/
A_prereg.md). When a prop has a sharp price and test A has fitted weights (newest runs/sharp_plus_*.json, latest week),
p_over_a = sigmoid(logit(sharp P(over)) + w1*logit(model p_over) + w2*flag + w3*teammate_out) is its probability and
side: final_lean = 'over' if p_over_a >= 0.5, else 'none (A says under)' (unders stay paused). sharp_plus = 1 marks it.
Props without a sharp price keep the model lean (overs only) and honest odds. shadow_under tracking is unchanged.
Review: 300 graded forward Sharp+ overs must beat 54.2% (ci/sharp_plus_forward.py), else james decides on reverting.
"""
import argparse, csv, glob, json, os, sqlite3, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import propline as PL

PAUSE_UNDERS = True   # james 2026-12-08
USE_A = True          # james 2026-12-23: "Adopt A, overs only"


def a_weights(runs_dir):
    """Latest non-zero walk-forward weights (w1, w2, w3) from the newest sharp_plus_*.json, or None."""
    fs = sorted(glob.glob(os.path.join(runs_dir or "", "sharp_plus_*.json")))
    if not fs:
        return None
    try:
        wb = json.load(open(fs[-1]))["weights_by_week"]
    except Exception:
        return None
    ws = [tuple(map(float, wb[k])) for k in sorted(wb) if any(wb[k])]
    return ws[-1] if ws else None


def a_signals(nconn, player, status, now):
    """(flag, teammate_out) as sharp_plus builds them; without news.db the sheet's status gives the flag only."""
    if nconn is not None:
        import sharp_plus as SP
        return SP.news_signals(nconn, PL.key(player), now)
    return (-1.0 if (status or "").lower() in ("questionable", "doubtful") else 0.0), 0.0
HONEST_MIN_FIT = 200  # james 2026-12-16: honest prop odds only from a fit on >= 200 graded props


def honest_fit(recalib_dir):
    """(a, b) from the newest recalib_*.json nfl_prop latest_fit, or None."""
    fs = sorted(glob.glob(os.path.join(recalib_dir or "", "recalib_*.json")))
    if not fs:
        return None
    try:
        lf = json.load(open(fs[-1]))["report"]["nfl_prop"]["latest_fit"]
    except Exception:
        return None
    return (float(lf["a"]), float(lf["b"])) if lf.get("n_fit", 0) >= HONEST_MIN_FIT else None


def apply_fit(ab, p):
    import math
    p = min(max(float(p), 1e-4), 1 - 1e-4)
    return 1 / (1 + math.exp(-(ab[0] * math.log(p / (1 - p)) + ab[1])))


def sharp_p_over(conn, game_id, player, stat, line):
    pk = PL.key(player)
    rows = conn.execute("SELECT book, line, over_price, under_price FROM sharp_lines WHERE event_id=? AND player_key=? AND stat=? "
                        "AND observed_utc < commence_utc ORDER BY observed_utc", (game_id, pk, stat)).fetchall()
    latest = {}
    for b, ln, o, u in rows:
        latest[b] = (ln, o, u)
    for books in (PL.SHARP, PL.FALLBACK):
        ps = [PL.shift(nv, latest[b][0], line, stat) for b in books if b in latest
              for nv in [PL.novig_over(latest[b][1], latest[b][2])] if nv is not None]
        if ps:
            return statistics.median(ps), ("pinnacle" if books is PL.SHARP else "fallback")
    return None, None


def annotate(sharp_db, inp, out, recalib_dir=None, news_db=None, now=None):
    import math
    from datetime import datetime, timezone
    ab = honest_fit(recalib_dir)
    wa = a_weights(recalib_dir) if USE_A else None
    nconn = sqlite3.connect(f"file:{news_db}?mode=ro", uri=True) if wa and news_db and os.path.exists(news_db) else None
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lg = lambda p: math.log(min(max(p, 1e-4), 1 - 1e-4) / (1 - min(max(p, 1e-4), 1 - 1e-4)))
    conn = sqlite3.connect(f"file:{sharp_db}?mode=ro", uri=True) if os.path.exists(sharp_db) else None
    rows = list(csv.DictReader(open(inp, encoding="utf-8")))
    n_cut = 0
    for r in rows:
        r["sharp_p_over"], r["sharp_source"], r["final_lean"], r["shadow_under"], r["p_over_honest"] = "", "", "", "", ""
        r["p_over_a"], r["sharp_plus"] = "", ""
        if not r.get("line") or not r.get("p_over"):
            continue
        lean = "over" if float(r["p_over"]) >= 0.5 else "under"
        if ab:
            r["p_over_honest"] = round(apply_fit(ab, r["p_over"]), 4)
        sp, src = sharp_p_over(conn, r["game_id"], r["player"], r["stat"], float(r["line"])) if conn else (None, None)
        if sp is not None:
            r["sharp_p_over"], r["sharp_source"] = round(sp, 3), src
        if lean == "under" and (sp is None or sp >= 0.5):
            r["final_lean"] = "none (no sharp price)" if sp is None else "none (sharp disagrees)"; n_cut += 1
            r["shadow_under"] = "blocked"
        else:
            r["final_lean"] = lean
            if lean == "under":
                r["shadow_under"] = "kept"
        if lean == "under" and PAUSE_UNDERS:
            if r["final_lean"] == "under":
                n_cut += 1
            r["final_lean"] = "none (unders paused)"
        if wa and sp is not None:                       # test A adopted: A's probability and side win
            f, tm = a_signals(nconn, r["player"], r.get("status"), now)
            pa = 1 / (1 + math.exp(-(lg(sp) + wa[0] * lg(float(r["p_over"])) + wa[1] * f + wa[2] * tm)))
            r["p_over_a"], r["sharp_plus"] = round(pa, 4), 1
            r["final_lean"] = "over" if pa >= 0.5 else "none (A says under)"
    if rows:
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    return dict(rows=len(rows), unders_removed=n_cut)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("annotate"); a.add_argument("--sharp-db", required=True); a.add_argument("--in", dest="inp", required=True)
    a.add_argument("--out", required=True); a.add_argument("--recalib-dir", default=None)
    a.add_argument("--news", default=None)
    x = ap.parse_args(argv)
    print(annotate(x.sharp_db, x.inp, x.out, x.recalib_dir, x.news))


if __name__ == "__main__":
    main()
