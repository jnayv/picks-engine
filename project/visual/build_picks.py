#!/usr/bin/env python3
"""Build picks.json for the Picks Engine artifact (read-only on every source).
Sources: NBA game picks (cloud_nba_2026/engine.db), NFL game picks (cloud_nfl_2026/engine.db),
NFL model props (daily_grading/reports/grade_*.csv graded + newest runs/*/props_checked.csv pending),
NFL research picks (cloud_nfl_2026/notes.db, graded from prop_results), manual pre-cloud picks (visual/manual_picks.json).
usage: python3 build_picks.py [--out /mnt/project-files/visual/picks.json]"""
import csv, glob, hashlib, json, math, os, re, shutil, sqlite3, sys, tempfile, datetime as dt
from zoneinfo import ZoneInfo
P = "/mnt/project-files"; ET = ZoneInfo("America/New_York")
out_path = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else f"{P}/visual/picks.json"
tmp = tempfile.mkdtemp()

def ro(path):  # copy DB locally so we never lock or write the shared file
    if not os.path.exists(path): return None
    d = os.path.join(tmp, os.path.basename(path) + str(len(os.listdir(tmp))))
    shutil.copy(path, d); c = sqlite3.connect(d); c.row_factory = sqlite3.Row; return c

def etdate(iso):
    try: return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ET).strftime("%Y-%m-%d")
    except Exception: return (iso or "")[:10]

def hid(k): return hashlib.sha1(repr(k).encode()).hexdigest()[:8]
def fl(x): return f"{float(x):g}"  # 2026-12-08: "4.0" -> "4" so a pick keeps ONE id before and after grading
def settle(actual, line, over):
    """W/L, or 'push' when a whole-number line is hit exactly (james 2026-12-08: Rice under 4.0, actual 4 = push)."""
    if float(actual) == float(line): return "push"
    return "W" if (float(actual) > float(line)) == over else "L"
def pct(x): return None if x in (None, "") else round(float(x) * 100, 1)
picks = []

# manual pre-cloud picks
try: picks += [dict(d, kind=d.get("kind") or ("parlay" if d.get("sport") == "Parlay" else "game"), src="manual")
               for d in json.load(open(f"{P}/visual/manual_picks.json"))["picks"]]
except Exception as e: print("manual skipped:", e, file=sys.stderr)

def games(db, sport, label):
    c = ro(db)
    if not c: return
    for r in c.execute("SELECT p.*, e.commence_utc, r.home_won, d.home_score, d.away_score FROM picks p JOIN events e USING(event_id) "
                       "LEFT JOIN results r USING(event_id) LEFT JOIN result_details d USING(event_id) WHERE e.sport=? ORDER BY e.commence_utc", (sport,)):
        det = json.loads(r["details"] or "{}"); m = det.get("matchup", "")
        away, _, home = m.partition(" @ ")
        if sport == "nba":
            side = det.get("pick")
            if not side: continue  # SPLIT tier: no pick
            prob, mkt, tier = det.get("p_model_side"), det.get("p_market_side"), det.get("tier")
        else:
            ph = r["p_blend"] if r["p_blend"] is not None else r["p_model"]; side = home if ph >= .5 else away
            prob = max(ph, 1 - ph); pmk = r["p_market"]; mkt = None if pmk is None else (pmk if side == home else 1 - pmk)
            tier = det.get("tier") or "RESEARCH_ONLY"
        res = "P" if r["home_won"] is None else ("W" if (side == home) == bool(r["home_won"]) else "L")
        final = "" if r["home_score"] is None else f"{away} {r['away_score']:.0f} - {home} {r['home_score']:.0f}"
        picks.append(dict(id=f"{label}-{r['event_id'].split(':',1)[1]}", date=etdate(r["commence_utc"]), start=r["commence_utc"],
                          sport=label, kind="game", pick=f"{side} ML", matchup=m, prob=pct(prob), market=pct(mkt), tier=tier,
                          res=res, final=final, mult=None, stake=None, src="engine"))

games(f"{P}/cloud_nba_2026/engine.db", "nba", "NBA")
games(f"{P}/cloud_nfl_2026/engine.db", "nfl", "NFL")

# 2027-01-01: an NFL tie has no winner, so the engine never grades it and the moneyline pick sat "open" forever (BAL @ PIT 13-13,
# week 15). Show a tie as a push with its score. ties.json is also read by ci/catchup.sh so it stops re-grading the same game.
def nfl_ties():
    import urllib.request
    f = os.path.join(os.path.dirname(out_path), "ties.json"); known = {}
    try: known = json.load(open(f))
    except Exception: pass
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=10)).isoformat()
    stuck = [d for d in picks if d["sport"] == "NFL" and d["id"].startswith("NFL-") and d["res"] == "P" and (d.get("start") or "9") < old]
    if any(d["id"][4:] not in known for d in stuck):
        try:
            with urllib.request.urlopen("https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv", timeout=60) as r:
                for g in csv.DictReader(r.read().decode().splitlines()):
                    if g["season"] == "2026" and g["home_score"] and g["home_score"] == g["away_score"]: known[g["game_id"]] = f"{g['away_team']} {g['away_score']} - {g['home_team']} {g['home_score']}"
            json.dump(known, open(f, "w"))
        except Exception as e: print("tie check skipped:", e, file=sys.stderr)
    for d in stuck:
        if d["id"][4:] in known: d.update(final=f"push · tie, {known[d['id'][4:]]}", push=True)
nfl_ties()

# NBA preliminary picks (model-only, 8:37 AM ET; never graded). Shown until the final pick for that game exists.
try:
    today = dt.datetime.now(ET).date().isoformat(); byid = {d["id"]: d for d in picks}
    for f in sorted(glob.glob(f"{P}/cloud_nba_2026/picks/prelim_20*.csv")):
        if os.path.basename(f)[7:17] < today: continue
        for r in csv.DictReader(open(f)):
            if not r.get("pick"): continue
            pid = f"NBA-{r['game_id']}"; pre = dict(pick=f"{r['pick']} ML", tier=r["tier"], prob=pct(r["p_model_side"]))
            if pid in byid:
                fin = byid[pid]; fin["prelim"] = pre
                if fin["pick"] != pre["pick"] or fin.get("tier") != pre["tier"]: fin["changed"] = True
                continue
            d = dict(id=pid, date=etdate(r["tipoff_utc"]), start=r["tipoff_utc"], sport="NBA", kind="game", pick=pre["pick"],
                     matchup=r["matchup"], prob=pre["prob"], market=None, tier=r["tier"], res="P", final="", mult=None, stake=None,
                     src="prelim", prelim_only=True, note="Preliminary model-only pick from the morning run. The final pick with market odds replaces this around 6:15 PM ET.")
            picks.append(d); byid[pid] = d
except Exception as e: print("prelim skipped:", e, file=sys.stderr)

# 2026-12-16 james chose "Honest odds + site badge": a prop shows p_over_honest (walk-forward recalibration written by
# sharp_check.py) for its side when the run has it; the raw model number stays in prob_raw. Leans are unchanged.
HONEST = {}
for f in sorted(glob.glob(f"{P}/cloud_nfl_2026/runs/20*/props_checked.csv")):
    for r in csv.DictReader(open(f)):
        if r.get("final_lean") not in ("over", "under"): continue
        a_ok = bool(r.get("sharp_plus")) and r.get("p_over_a") not in (None, "")   # 2026-12-23 james: "Adopt A, overs only"
        if not a_ok and not r.get("p_over_honest"): continue
        ov = r["final_lean"] == "over"; ph, po = float(r["p_over_a"] if a_ok else r["p_over_honest"]), float(r["p_over"])
        HONEST[f"{r['player']} {r['final_lean']} {fl(r['line'])} {r['stat'].replace('_',' ')}"] = (
            pct(ph if ov else 1 - ph), pct(po if ov else 1 - po), a_ok)
def honest(d):
    m = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", d["pick"])
    k = f"{m.group(1)} {m.group(2)} {fl(m.group(3))} {m.group(4)}" if m else d["pick"]
    if k in HONEST:
        d.update(prob=HONEST[k][0], prob_raw=HONEST[k][1], honest=True)
        if HONEST[k][2]: d["sharp_plus"] = True
    return d
# NFL model props: graded rows from daily reports, pending from newest props_checked
seen = set(); NFL0 = ro(f"{P}/cloud_nfl_2026/engine.db")
for f in sorted(glob.glob(f"{P}/daily_grading/reports/grade_*.csv")):
    for r in csv.DictReader(open(f)):
        if r["sport"] != "nfl" or r["kind"] != "prop": continue
        k = (r["start"], r["pick"]);
        if k in seen: continue
        seen.add(k)
        picks.append(dict(id="PR-" + hid(k), date=etdate(r["start"]), start=r["start"], sport="NFL", kind="prop",
                          pick=r["pick"], matchup=r["matchup"], prob=pct(r["p_model"]), market=pct(r["p_market"]), tier=r["tier"],
                          res=r["result"] if r["result"] in ("W", "L") else "P", final=f"actual {r['actual']}" if r["actual"] else "",
                          mult=None, stake=None, src="engine"))
        honest(picks[-1])
        res0 = r["result"]
        mm = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", r["pick"])
        if mm and NFL0:   # 2026-12-08: the engine's current result wins over the day-of report (corrections flow through)
            cur = NFL0.execute("SELECT x.played, x.actual FROM prop_results x JOIN events e USING(event_id) WHERE x.player=? AND x.stat=? "
                               "AND e.commence_utc=?", (mm.group(1), mm.group(4).replace(" ", "_"), r["start"])).fetchone()
            if cur and cur["played"]:
                res0 = settle(cur["actual"], mm.group(3), mm.group(2) == "over"); res0 = "P" if res0 == "push" else res0
                picks[-1].update(res=res0 if res0 in ("W", "L") else "P", final=f"actual {cur['actual']:g}")
            elif cur:
                res0 = "DNP"; picks[-1].update(res="P")
            if float(mm.group(3)).is_integer():   # id it had while pending (line written "4.0")
                picks[-1]["aka"] = ["PR-" + hid((r["start"], f"{mm.group(1)} {mm.group(2)} {float(mm.group(3))} {mm.group(4)}"))]
        if res0 == "P": picks[-1].update(final="push · " + picks[-1]["final"], push=True)
        elif res0 == "DNP": picks[-1].update(final="did not play · void", push=True, dnp=True)
runs = sorted(glob.glob(f"{P}/cloud_nfl_2026/runs/20*/props_checked.csv"))
nfl = ro(f"{P}/cloud_nfl_2026/engine.db")
def kick(gid):
    r = nfl.execute("SELECT commence_utc FROM events WHERE event_id=?", ("nfl:" + gid,)).fetchone() if nfl else None
    return r[0] if r else ""
def actual(gid, player, stat):
    r = nfl.execute("SELECT played, actual FROM prop_results WHERE event_id=? AND player=? AND stat=?", ("nfl:" + gid, player, stat)).fetchone() if nfl else None
    return r
if runs:
    for r in csv.DictReader(open(runs[-1])):
        if r["final_lean"] not in ("over", "under"): continue
        st = kick(r["game_id"]); txt = f"{r['player']} {r['final_lean']} {fl(r['line'])} {r['stat'].replace('_',' ')}"
        raw = f"{r['player']} {r['final_lean']} {r['line']} {r['stat'].replace('_',' ')}"
        old = next((p for p in picks if p["kind"] == "prop" and p["pick"] == txt), None)
        if old:
            if raw != txt and "PR-" + hid((st, raw)) not in old.get("aka", []): old.setdefault("aka", []).append("PR-" + hid((st, raw)))
            continue
        a = actual(r["game_id"], r["player"], r["stat"]); res, final, extra = "P", "", {}
        if a and a["played"]:
            res = settle(a["actual"], r["line"], r["final_lean"] == "over"); final = f"actual {a['actual']:g}"
            if res == "push": res, final, extra = "P", f"push · actual {a['actual']:g}", dict(push=True)
        elif a:
            final, extra = "did not play · void", dict(push=True, dnp=True)
        po = float(r["p_over"]); prob = po if r["final_lean"] == "over" else 1 - po
        picks.append(dict(id="PR-" + hid((st, txt)), date=etdate(st), start=st, sport="NFL", kind="prop", pick=txt,
                          matchup=r["game_id"].split("_", 2)[-1].replace("_", " @ "), prob=pct(prob), market=None, tier=r["tier"],
                          res=res, final=final, mult=None, stake=None, src="engine", **extra))
        honest(picks[-1])
        if raw != txt: picks[-1]["aka"] = ["PR-" + hid((st, raw))]

# research picks (hand-style, news-reviewed)
n = ro(f"{P}/cloud_nfl_2026/notes.db")
if n:
    for r in n.execute("SELECT * FROM notes WHERE source LIKE 'research_pick%' ORDER BY note_id"):
        m = re.search(r"\b(OVER|UNDER)\s+(\d+(?:\.\d+)?)", r["text"] or "", re.I)
        if m: line = float(m.group(2)); side = m.group(1).lower()
        else:  # shorthand like "o14.5" / "u4"; side from the lean column
            m2 = re.search(r"(?<![A-Za-z#])([ou])(\d+(?:\.\d+)?)\b", r["text"] or "")
            lean = (r["lean"] if "lean" in r.keys() else None) or ""
            if not m2: continue
            line = float(m2.group(2)); side = lean.lower() if lean.lower() in ("over", "under") else ("over" if m2.group(1) == "o" else "under")
        if not r["player"]: continue
        st = kick(r["game"] or "")
        a = actual(r["game"] or "", r["player"], r["stat"]); res, final, extra = "P", "", {}
        if a and a["played"]:
            res = settle(a["actual"], line, side == "over"); final = f"actual {a['actual']:g}"
            if res == "push": res, final, extra = "P", f"push · actual {a['actual']:g}", dict(push=True)
        elif a:
            final, extra = "did not play · void", dict(push=True, dnp=True)
        picks.append(dict(**extra, id=f"R-{r['note_id']}", date=etdate(st or r["logged_utc"]), start=st, sport="NFL", kind="research",
                          pick=f"{r['player']} {side} {line:g} {(r['stat'] or '').replace('_',' ')}",
                          matchup=(r["game"] or "").split("_", 2)[-1].replace("_", " @ "), prob=None, market=None, tier="RESEARCH",
                          res=res, final=final, note=re.sub(r"^.*?\):\s*", "", r["text"])[:220], mult=None, stake=None, src="research"))

# teams + model detail for props (PrizePicks/Underdog need 2+ teams per slip); latest run wins
TEAM, DET = {}, {}
if nfl:
    for r in nfl.execute("SELECT player, team FROM prop_forecasts WHERE team IS NOT NULL ORDER BY prop_id"): TEAM[r[0]] = r[1]
if n:
    for r in n.execute("SELECT player, team FROM notes WHERE player IS NOT NULL AND team IS NOT NULL ORDER BY note_id"): TEAM[r[0]] = r[1]
for f in runs:
    for r in csv.DictReader(open(f)):
        TEAM[r["player"]] = r["team"]
        if r.get("final_lean") in ("over", "under"):
            txt = f"{r['player']} {r['final_lean']} {fl(r['line'])} {r['stat'].replace('_',' ')}"
            sp = r.get("sharp_p_over")
            sharp = None if sp in (None, "") else round((float(sp) if r["final_lean"] == "over" else 1 - float(sp)) * 100, 1)
            DET[txt] = dict(proj=round(float(r["proj"]), 1), low80=round(float(r["low80"]), 1), high80=round(float(r["high80"]), 1),
                            games=r.get("games"), sharp=sharp, pos=r.get("pos"))
for d in picks:
    if d["kind"] == "game":
        d["team"] = d["pick"].replace(" ML", "")
    elif d["kind"] in ("prop", "research"):
        m = re.match(r"^(.*?)\s(over|under)\s", d["pick"])
        if m and m.group(1) in TEAM: d["team"] = TEAM[m.group(1)]
        if d["pick"] in DET: d["detail"] = DET[d["pick"]]
# last-10 game logs for NFL player props (nflverse weekly stats, free; cached 12h in visual/cache)
def nfl_logs():
    import urllib.request, time
    c = os.path.join(os.path.dirname(out_path), "cache", "stats_player_week_2026.csv")
    try:
        os.makedirs(os.path.dirname(c), exist_ok=True)
        if not os.path.exists(c) or time.time() - os.path.getmtime(c) > 12 * 3600:
            urllib.request.urlretrieve("https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_2026.csv", c + ".tmp"); os.replace(c + ".tmp", c)
        L = {}
        for r in csv.DictReader(open(c)):
            if r.get("season_type") != "REG": continue
            L.setdefault(r["player_display_name"], []).append(r)
        return L
    except Exception as e:
        print("logs skipped:", e, file=sys.stderr); return {}
STATK = {"rushing yards": "rushing_yards", "passing yards": "passing_yards", "receiving yards": "receiving_yards", "receptions": "receptions", "rushing attempts": "carries", "passing attempts": "attempts", "completions": "completions"}
LOGS = nfl_logs()
for d in picks:
    if d["sport"] != "NFL" or d["kind"] not in ("prop", "research"): continue
    m = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", d["pick"])
    if not m or m.group(1) not in LOGS or m.group(4) not in STATK: continue
    wk = (dt.date.fromisoformat(d["date"]) - dt.date(2026, 9, 8)).days // 7 + 1
    rows = sorted([r for r in LOGS[m.group(1)] if int(r["week"]) < wk], key=lambda r: int(r["week"]))[-10:]
    d["log"] = [[int(r["week"]), r["opponent_team"], round(float(r[STATK[m.group(4)]] or 0), 1)] for r in rows]
# fallback grading for NFL props/research picks the engine has no prop_results row for (e.g. research picks on players
# the model didn't forecast): use nflverse weekly stats. Display only; the engine DBs are untouched.
now_utc = dt.datetime.now(dt.timezone.utc)
for d in picks:
    if d["sport"] != "NFL" or d["kind"] not in ("prop", "research") or d["res"] != "P" or d.get("final"): continue
    try:
        if not d.get("start") or dt.datetime.fromisoformat(d["start"].replace("Z", "+00:00")) > now_utc - dt.timedelta(hours=5): continue
    except Exception: continue
    m = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", d["pick"])
    if not m or m.group(1) not in LOGS or m.group(4) not in STATK: continue
    wk = (dt.date.fromisoformat(d["date"]) - dt.date(2026, 9, 8)).days // 7 + 1
    row = next((r for r in LOGS[m.group(1)] if int(r["week"]) == wk), None)
    if not row: continue
    act, line = float(row[STATK[m.group(4)]] or 0), float(m.group(3))
    if act == line: d["final"] = f"push · actual {act:g}"; d["push"] = True; continue
    d["res"] = "W" if (act > line) == (m.group(2) == "over") else "L"; d["final"] = f"actual {act:g}"; d["graded_by"] = "nflverse"
for d in picks:
    m = re.match(r"^.*?\s(?:over|under)\s([\d.]+)\s", d.get("pick") or ""); a = re.match(r"^actual\s(-?[\d.]+)$", d.get("final") or "")
    if d["res"] == "P" and m and a and float(m.group(1)) == float(a.group(1)): d["final"] = "push · " + d["final"]; d["push"] = True
# line shopping (james 2026-12-04, idea F): best available price per pick across books, from lines already captured
# (engine game_lines for games, sharp_lines.db for NFL props). Read-only; no new API calls.
BK = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "caesars": "Caesars", "williamhill_us": "Caesars", "betrivers": "BetRivers",
      "betonlineag": "BetOnline", "bovada": "Bovada", "lowvig": "LowVig", "mybookieag": "MyBookie", "pinnacle": "Pinnacle", "fanatics": "Fanatics",
      "espnbet": "ESPN BET", "betus": "BetUS", "ballybet": "Bally", "hardrockbet": "Hard Rock", "prizepicks": "PrizePicks", "underdog": "Underdog", "pick6": "Pick6", "polymarket_us": "Polymarket", "polymarket": "Polymarket", "kalshi": "Kalshi", "hardrock": "Hard Rock", "sleeper": "Sleeper", "dabble": "Dabble", "betr": "Betr", "novig": "Novig", "fliff": "Fliff"}
DFS = {"PrizePicks", "Underdog", "Pick6", "Sleeper", "Dabble", "Betr"}
bk = lambda b: BK.get(b, b.replace("_", " ").title())
try:
    for label, db in (("NBA", f"{P}/cloud_nba_2026/engine.db"), ("NFL", f"{P}/cloud_nfl_2026/engine.db")):
        c = ro(db)
        if not c: continue
        for d in picks:
            if d["sport"] != label or d["kind"] != "game" or not d["id"].startswith(label + "-"): continue
            ev = label.lower() + ":" + d["id"].split("-", 1)[1]; side = d["pick"].replace(" ML", "")
            rows = c.execute("SELECT book, home_team, away_team, home_ml, away_ml, observed_utc FROM game_lines WHERE event_id=? AND observed_utc<=commence_utc "
                             "AND observed_utc=(SELECT MAX(observed_utc) FROM game_lines WHERE event_id=? AND observed_utc<=commence_utc)", (ev, ev)).fetchall()
            if not rows: continue
            away, _, home = (d.get("matchup") or "").partition(" @ ")
            isHome = side == home
            px = sorted([(r["home_ml"] if isHome else r["away_ml"], bk(r["book"])) for r in rows if (r["home_ml"] if isHome else r["away_ml"]) is not None], reverse=True)
            if px: d["books"] = [[b, int(v)] for v, b in px[:8]]; d["best"] = {"book": px[0][1], "price": int(px[0][0]), "at": rows[0]["observed_utc"]}
    sc = ro(f"{P}/cloud_nfl_2026/sharp_lines.db")
    if sc:
        for d in picks:
            if d["sport"] != "NFL" or d["kind"] not in ("prop", "research") or not d.get("start"): continue
            m = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", d["pick"])
            if not m: continue
            stat = m.group(4).replace(" ", "_"); over = m.group(2) == "over"; st = d["start"].replace("+00:00", "Z")
            rows = sc.execute("SELECT book, line, over_price, under_price, over_mult, under_mult, observed_utc FROM sharp_lines WHERE lower(player)=lower(?) AND stat=? "
                              "AND replace(commence_utc,'+00:00','Z')=? AND cap_id=(SELECT MAX(cap_id) FROM sharp_lines WHERE lower(player)=lower(?) AND stat=? AND replace(commence_utc,'+00:00','Z')=?)",
                              (m.group(1), stat, st, m.group(1), stat, st)).fetchall()
            out = []
            for r in rows:
                pr = r["over_price"] if over else r["under_price"]
                if pr is None and r["line"] is None: continue
                out.append([bk(r["book"]), r["line"], None if (pr is None or bk(r["book"]) in DFS) else int(pr)])
            L0 = float(m.group(3)); tol = max(2.0, L0 * 0.12); per = {}
            for o in out:  # one line per book (closest to the pick's line); ignore far alternate-ladder lines
                if o[1] is None or abs(o[1] - L0) > tol: continue
                if o[0] not in per or abs(o[1] - L0) < abs(per[o[0]][1] - L0): per[o[0]] = o
            out = list(per.values())
            # best = most favourable line for the side, then best price
            out.sort(key=lambda x: ((x[1] if over else -x[1]) if x[1] is not None else 1e9, -(x[2] or -10000)))
            if out: d["books"] = out[:8]; d["best"] = {"book": out[0][0], "line": out[0][1], "price": out[0][2], "at": rows[0]["observed_utc"]}
except Exception as e: print("line shopping skipped:", e, file=sys.stderr)
picks.sort(key=lambda d: (d.get("start") or d.get("date") or "", d["id"]))
# Engine report for the website (2026-12-08, replaces Claude's daily posts): latest grading summary, today's automatic
# research picks, and the status of the running tests. Read-only.
def newest(pat):
    f = sorted(glob.glob(pat), key=os.path.getmtime); return f[-1] if f else None
rep = {}
try:
    f = newest(f"{P}/daily_grading/reports/grade_*.md")
    if f: rep["daily"] = open(f).read()[:6000]
    f = newest(f"{P}/cloud_nfl_2026/runs/auto_research_*.json")
    if f: rep["research"] = [x["logged"] for x in json.load(open(f)).get("picks", []) if x.get("logged")]
    T = []
    f = newest(f"{P}/cloud_nfl_2026/runs/sharp_grade_*.json")
    if f:
        g = json.load(open(f)); T.append(f"Pinnacle vs app lines: {g.get('graded')} graded, hit {100*(g.get('hit_rate') or 0):.1f}%; needs 54.2% to break even. {str(g.get('verdict') or '').capitalize()}")
    f = newest(f"{P}/cloud_nba_2026/runs/avail_*.json")
    if f:
        txt = open(f).read(); i = txt.find("}\n{")
        try:
            g = json.loads(txt[i + 2:] if i >= 0 else txt); b2 = g.get("test_B_vs_early_line", {})
            T.append(f"NBA player availability: {g.get('graded')} games graded (review at 150). Error score {g.get('brier_avail')} with it, {g.get('brier_base')} without; lower is better")
        except Exception: pass
    for sp in ("nfl", "nba"):
        f = newest(f"{P}/cloud_{sp}_2026/runs/clv_*.json")
        if f:
            g = json.load(open(f)); q = (g.get("game_picks") or {}).get("prob") or g
            n, m = q.get("n", g.get("with_pick_price")), q.get("mean", g.get("mean_clv_prob"))
            if n and m is not None: T.append(f"{sp.upper()} picks vs the closing line: {n} measured, {m*100:+.1f} points on average ({q.get('better')} better, {q.get('worse')} worse)")
    sp = [d for d in picks if d.get("sharp_plus") and d["kind"] == "prop" and d["res"] in ("W", "L")]
    if sp:
        w = sum(d["res"] == "W" for d in sp); T.insert(0, f"Sharp+ props on this site: {w}-{len(sp)-w} ({100*w/len(sp):.0f}%) so far; needs 54.2% to break even, review at 300 graded")
    # 2027-01-02 james: "track the average". Half our model, half the market (logit average) vs our model alone, on NBA
    # picks logged from now on with a market price. Report only: changes no pick or chance. At 200 graded, james decides.
    c = ro(f"{P}/cloud_nba_2026/engine.db")
    if c:
        lo = lambda p: math.log(min(max(p, 1e-4), 1 - 1e-4) / (1 - min(max(p, 1e-4), 1 - 1e-4)))
        sc = [(r[0], 1 / (1 + math.exp(-(lo(r[0]) + lo(r[1])) / 2)), r[2]) for r in c.execute(
            "SELECT p.p_model, p.p_market, r.home_won FROM picks p JOIN events e USING(event_id) JOIN results r USING(event_id) "
            "WHERE e.sport='nba' AND p.p_market IS NOT NULL AND p.created_utc >= '2027-01-02T05:00' AND r.home_won IS NOT NULL")]
        txt = f"NBA half model, half market: {len(sc)} of 200 new picks graded"
        if len(sc) > 1:
            m, a = (sum((x[i] - x[2]) ** 2 for x in sc) / len(sc) for i in (0, 1)); df = [(x[1] - x[2]) ** 2 - (x[0] - x[2]) ** 2 for x in sc]
            mean = sum(df) / len(df); half = 1.96 * (sum((v - mean) ** 2 for v in df) / (len(df) - 1) / len(df)) ** .5
            txt += f". Error score {a:.4f} averaged, {m:.4f} our model alone; lower is better (difference {mean:+.4f}, likely range {mean-half:+.4f} to {mean+half:+.4f})"
        T.append(txt)
    rep["tests"] = T
except Exception as e: print("report skipped:", e, file=sys.stderr)
# when the evening NBA run (final picks with market odds) last finished, so the page knows instead of guessing from the clock
nba_final = None
for f in sorted(glob.glob(f"{P}/cloud_nba_2026/picks/picks_20*.csv")):
    t = dt.datetime.strptime(os.path.basename(f)[6:19], "%Y%m%dT%H%M").replace(tzinfo=dt.timezone.utc).astimezone(ET)
    if t.hour >= 17: nba_final = t.isoformat(timespec="minutes")
doc = dict(updated=dt.datetime.now(ET).strftime("%Y-%m-%d %I:%M %p ET"), picks=picks, report=rep, nba_final=nba_final)
tmpf = out_path + ".tmp"; json.dump(doc, open(tmpf, "w"), indent=0); os.replace(tmpf, out_path)
print(json.dumps(dict(out=out_path, total=len(picks), pending=sum(p["res"] == "P" for p in picks),
                      by_kind={k: sum(p["kind"] == k for p in picks) for k in {p["kind"] for p in picks}})))
