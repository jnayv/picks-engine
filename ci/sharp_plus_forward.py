"""Forward tally of adopted test A ("Sharp+") prop overs for status.md (james 2026-12-23: "Adopt A, overs only").
Every runs/*/props_checked.csv row with sharp_plus=1 and final_lean=over (first capture per prop), graded W-L-P against
prop_results. Review at 300 graded: one-sided 95% lower bound must beat 54.2%, else james decides on reverting.
Report only; changes no pick."""
import csv, glob, math, os, sqlite3, sys
S = sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/cloud_nfl_2026"
START, BE, REVIEW = "2026-12-23", 0.542, 300
c = sqlite3.connect(f"file:{S}/engine.db?mode=ro", uri=True)
res = {(e, p, s): (pl, a) for e, p, s, pl, a in c.execute("select event_id,player,stat,played,actual from prop_results")}
seen = set(); w = l = p = o = 0; clear = [0, 0]
for f in sorted(glob.glob(f"{S}/runs/20*/props_checked.csv")):
    if os.path.basename(os.path.dirname(f))[:10] < START:
        continue
    for r in csv.DictReader(open(f, encoding="utf-8")):
        if str(r.get("sharp_plus")) != "1" or r.get("final_lean") != "over":
            continue
        k = (r["game_id"], r["player"], r["stat"], r["line"])
        if k in seen:
            continue
        seen.add(k)
        g = res.get(("nfl:" + r["game_id"], r["player"], r["stat"]))
        if not g or not g[0] or g[1] is None:
            o += 1; continue
        a, line = float(g[1]), float(r["line"])
        hit = a > line
        if a == line:
            p += 1; continue
        w += hit; l += not hit
        if float(r.get("p_over_a") or 0) >= BE:
            clear[0] += hit; clear[1] += 1
n = w + l
lb = (w / n - 1.645 * math.sqrt(w / n * (1 - w / n) / n)) if n else None
print("## Sharp+ prop overs (test A adopted 2026-12-23; forward, first capture per prop)")
print(f"- All Sharp+ overs: {w}-{l}" + (f"-{p}P" if p else "") + (f" ({w/n:.1%})" if n else "") + (f", {o} pending/void" if o else ""))
print(f"- Rated 54.2%+ by A: {clear[0]}-{clear[1]-clear[0]}" + (f" ({clear[0]/clear[1]:.1%})" if clear[1] else ""))
print(f"- Review at {REVIEW} graded: keep if the one-sided 95% lower bound beats 54.2%, else james decides on reverting. "
      f"Graded so far: {n}" + (f"; lower bound now {lb:.1%}" if lb is not None else ""))
