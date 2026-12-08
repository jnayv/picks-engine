"""Shadow-unders tally for status.md: every model under lean in runs/*/props_checked.csv (first capture per prop wins),
split kept (Pinnacle agreed) / blocked, graded W-L-P against prop_results. Report only; changes no pick."""
import csv, glob, os, sqlite3, sys
S = sys.argv[1] if len(sys.argv) > 1 else "/mnt/project-files/cloud_nfl_2026"
PAUSE = "2026-12-08"
c = sqlite3.connect(f"file:{S}/engine.db?mode=ro", uri=True)
res = {(e, p, s): (pl, a) for e, p, s, pl, a in c.execute("select event_id,player,stat,played,actual from prop_results")}
seen, rows = set(), []
for f in sorted(glob.glob(f"{S}/runs/20*/props_checked.csv")):
    day = os.path.basename(os.path.dirname(f))[:10]
    for r in csv.DictReader(open(f, encoding="utf-8")):
        if not r.get("line") or not r.get("p_over") or float(r["p_over"]) >= 0.5:
            continue
        k = (r["game_id"], r["player"], r["stat"], r["line"])
        if k in seen:
            continue
        seen.add(k)
        cat = r.get("shadow_under") or ("kept" if r.get("sharp_p_over") not in ("", None) and float(r["sharp_p_over"]) < 0.5 else "blocked")
        rows.append((day, cat, r, res.get(("nfl:" + r["game_id"], r["player"], r["stat"]))))
def tally(sel):
    out = {}
    for day, cat, r, g in sel:
        t = out.setdefault(cat, [0, 0, 0, 0])  # W L P pending/void
        if not g or not g[0] or g[1] is None: t[3] += 1; continue
        a, line = float(g[1]), float(r["line"])
        t[0 if a < line else 1 if a > line else 2] += 1
    return out
def fmt(t):
    parts = []
    for cat in ("kept", "blocked"):
        w, l, p, o = t.get(cat, [0, 0, 0, 0]); n = w + l
        parts.append(f"{cat} {w}-{l}" + (f"-{p}P" if p else "") + (f" ({w/n:.1%})" if n else "") + (f", {o} pending/void" if o else ""))
    return "; ".join(parts)
allt, since = tally(rows), tally([x for x in rows if x[0] >= PAUSE])
graded = sum(v[0] + v[1] for v in since.values())
print("## Shadow unders (paused since 2026-12-08; under side W-L)")
print(f"- All tracked: {fmt(allt)}")
print(f"- Since pause: {fmt(since)}. Restore review when 100 graded since pause and win rate beats 54.2% (james decides). Graded so far: {graded}")
