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
"""
import argparse, csv, glob, json, os, sqlite3, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import propline as PL

PAUSE_UNDERS = True   # james 2026-12-08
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


def annotate(sharp_db, inp, out, recalib_dir=None):
    ab = honest_fit(recalib_dir)
    conn = sqlite3.connect(f"file:{sharp_db}?mode=ro", uri=True) if os.path.exists(sharp_db) else None
    rows = list(csv.DictReader(open(inp, encoding="utf-8")))
    n_cut = 0
    for r in rows:
        r["sharp_p_over"], r["sharp_source"], r["final_lean"], r["shadow_under"], r["p_over_honest"] = "", "", "", "", ""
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
    if rows:
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    return dict(rows=len(rows), unders_removed=n_cut)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("annotate"); a.add_argument("--sharp-db", required=True); a.add_argument("--in", dest="inp", required=True)
    a.add_argument("--out", required=True); a.add_argument("--recalib-dir", default=None)
    x = ap.parse_args(argv)
    print(annotate(x.sharp_db, x.inp, x.out, x.recalib_dir))


if __name__ == "__main__":
    main()
