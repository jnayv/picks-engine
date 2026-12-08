"""Research prop ranker v2: validated factors only, scored at PrizePicks / Underdog lines (RESEARCH ONLY, never bets).

Projection (validated on 2013-2025, see cloud_nfl_2026/experiments/ranker_factors/):
  B   = player's EWMA of prior games (this + last season, half-life 6 games, >=4 of his last 16 games)
  F2  = opponent defense, opponent-adjusted: log(yards/receptions allowed to the position / those players' own baselines),
        this season's prior games, shrunk n/(n+8)                                   (ADOPTED: test Brier CI < 0, 6/6 seasons)
  F5  = teammates out: share of the team's prior targets (receiving) or carries (rushing) held by same-team players listed
        Out/Doubtful on this week's injury report (not used for QB passing)        (ADOPTED: CI < 0, 6/6 seasons)
  log((y+1)/(B+1)) = beta . [1, F2, F5]; P(over line) from the fitted residual distribution (params/ranker_factors.json).
Tested and NOT adopted (no reliable gain): past results vs this opponent, opponent defensive injuries, own O-line injuries,
weather. Returning players were tested in another thread (P2) and not adopted, so a returning player or a teammate of one
is flagged CAUTION and kept out of the automatic picks (the news review decides).

Breakevens (fixed payouts): PrizePicks/Underdog 2-pick power 3x -> 57.7% per leg; 3-pick 6x -> 55.0%; 5/6-pick flex ~54.2%.

  python3 research_pick.py run (--db engine.db | --lines lines.csv) --stats-dir DIR [--news news.db] [--out ranked.csv]
                           [--hours 30] [--top 2] [--min-p 0.55] [--season 2026]
Free data only (nflverse stats + injury reports); no Odds API credits.
"""
import argparse, bisect, csv, json, math, os, re, sqlite3, urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
GRP = {("QB", "passing_yards"): "QB_pass", ("RB", "rushing_yards"): "RB_rush", ("RB", "receiving_yards"): "RB_rec",
       ("WR", "receiving_yards"): "WR_rec", ("TE", "receiving_yards"): "TE_rec", ("WR", "receptions"): "WR_recp",
       ("TE", "receptions"): "TE_recp"}
COL = {g: s for (p, s), g in GRP.items()}
BREAKEVEN = {"flex_5_6": 0.542, "power_3": 0.550, "power_2": 0.577}


def nk(s):
    s = re.sub(r"[^a-z ]", "", str(s or "").lower())
    return re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s).replace(" ", "")


def fetch(stats_dir, rel, name, max_age_h=6):
    os.makedirs(stats_dir, exist_ok=True)
    path = os.path.join(stats_dir, name)
    if not os.path.exists(path) or (datetime.now().timestamp() - os.path.getmtime(path)) > max_age_h * 3600:
        urllib.request.urlretrieve(BASE + rel, path + ".tmp"); os.replace(path + ".tmp", path)
    return path


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def load_stats(stats_dir, season):
    rows = []
    for s in (season - 1, season):
        p = fetch(stats_dir, f"stats_player/stats_player_week_{s}.csv", f"stats_player_week_{s}.csv")
        for r in csv.DictReader(open(p)):
            if r.get("season_type") != "REG" or r["position"] not in ("QB", "RB", "WR", "TE"):
                continue
            rows.append(dict(pid=r["player_id"], name=r["player_display_name"], k=nk(r["player_display_name"]), pos=r["position"],
                             season=int(r["season"]), week=int(r["week"]), team=r["team"], opp=r["opponent_team"],
                             passing_yards=num(r["passing_yards"]), rushing_yards=num(r["rushing_yards"]),
                             receiving_yards=num(r["receiving_yards"]), receptions=num(r["receptions"]),
                             targets=num(r["targets"]), carries=num(r["carries"])))
    rows.sort(key=lambda r: (r["season"], r["week"]))
    return rows


def ewma(vals, seasons, cur_season, hl):
    """vals/seasons = the player's prior games in order; returns B or None (same rule as the backtest)."""
    idx = [j for j in range(max(0, len(vals) - 16), len(vals)) if seasons[j] >= cur_season - 1]
    if len(idx) < 4:
        return None
    n = len(vals); w = [0.5 ** ((n - j - 1) / hl) for j in idx]
    return sum(wi * vals[j] for wi, j in zip(w, idx)) / sum(w)


def build_context(rows, season, P):
    hl = P["half_life"]; by_p = defaultdict(list)
    for r in rows:
        by_p[r["pid"]].append(r)
    # F2 aggregates: this season, every qualified player-game (B from games before it)
    agg = defaultdict(lambda: [0.0, 0.0, set()])
    for pid, L in by_p.items():
        for i, r in enumerate(L):
            if r["season"] != season:
                continue
            for (pos, col), g in GRP.items():
                if r["pos"] != pos:
                    continue
                prev = [x for x in L[:i] if x["pos"] == pos]
                B = ewma([x[col] for x in prev], [x["season"] for x in prev], season, hl)
                if B is None:
                    continue
                a = agg[(r["opp"], g)]; a[0] += r[col]; a[1] += B; a[2].add(r["week"])
    return by_p, agg


def injuries_out(stats_dir, season):
    p = fetch(stats_dir, f"injuries/injuries_{season}.csv", f"injuries_{season}.csv")
    rows = [r for r in csv.DictReader(open(p)) if r.get("game_type") == "REG"]
    if not rows:
        return {}, {}
    latest = defaultdict(int)
    for r in rows:
        latest[r["team"]] = max(latest[r["team"]], int(r["week"]))
    out = defaultdict(set); status = {}
    for r in rows:
        if int(r["week"]) == latest[r["team"]]:
            status[(r["team"], nk(r["full_name"]))] = r.get("report_status") or ""
            if r.get("report_status") in ("Out", "Doubtful"):
                out[r["team"]].add(r["gsis_id"])
    return out, status


def p_over(P, g, B, line, feats):
    G = P["groups"][g]; b = G["beta"]
    m = b[0] + sum(bi * feats[c] for bi, c in zip(b[1:], G["cols"]))
    thr = math.log((max(line, 0) + 1) / (max(B, 0) + 1)) - m
    q = G["resid_q"]; n = len(q) - 1
    k = bisect.bisect_right(q, thr)
    if k == 0:
        cdf = 0.0
    elif k > n:
        cdf = 1.0
    else:  # linear interpolation between quantiles
        lo, hi = q[k - 1], q[k]; cdf = ((k - 1) + ((thr - lo) / (hi - lo) if hi > lo else 0)) / n
    med = q[n // 2]  # median projection (what a fair over/under line would be)
    return min(0.99, max(0.01, 1 - cdf)), math.exp(m + med) * (max(B, 0) + 1) - 1


def read_lines(a, now):
    out = []
    if a.db:
        c = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
        q = ("SELECT event_id, book, stat, player_src, line, observed_utc, commence_utc FROM prop_lines WHERE alternate=0 "
             "AND book IN ('prizepicks','underdog') AND commence_utc > ? AND commence_utc <= ? ORDER BY observed_utc")
        latest = {}
        for e, bk, st, pl, ln, ob, co in c.execute(q, (now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                      (now + timedelta(hours=a.hours)).strftime("%Y-%m-%dT%H:%M:%SZ"))):
            latest[(e, bk, st, pl)] = dict(game_id=(e or "").replace("nfl:", ""), book=bk, stat=st, player=pl, line=ln,
                                           commence_utc=co, observed_utc=ob)
        out = list(latest.values())
    if not out and a.lines:
        for ln in csv.DictReader(open(a.lines)):
            try:
                ko = datetime.fromisoformat(ln["commence_utc"].replace("Z", "+00:00"))
            except Exception:
                continue
            if now < ko <= now + timedelta(hours=a.hours):
                out.append(dict(game_id=ln["game_id"], book=ln.get("book", ""), stat=ln["stat"], player=ln["player"],
                                line=float(ln["line"]), commence_utc=ln["commence_utc"], observed_utc=ln.get("observed_utc", "")))
    return out


def score(lines, rows, season, P, inj_out, inj_status, news):
    by_p, agg = build_context(rows, season, P)
    by_k = defaultdict(list)
    for pid, L in by_p.items():
        by_k[L[-1]["k"]].append(pid)
    team_weeks = defaultdict(set)
    for r in rows:
        if r["season"] == season:
            team_weeks[r["team"]].add(r["week"])
    # team usage this season for F5
    usage = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0])); tot = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        if r["season"] == season:
            u = usage[r["team"]][r["pid"]]; u[0] += r["targets"]; u[1] += r["carries"]
            tot[r["team"]][0] += r["targets"]; tot[r["team"]][1] += r["carries"]
    today = defaultdict(set)
    for ln in lines:
        today[ln["game_id"]].add(nk(ln["player"]))
    res = []
    for ln in lines:
        k = nk(ln["player"]); pids = by_k.get(k)
        if not pids:
            continue
        L = max((by_p[p] for p in pids), key=lambda L: (L[-1]["season"], L[-1]["week"]))
        team, pos = L[-1]["team"], L[-1]["pos"]; g = GRP.get((pos, ln["stat"]))
        if not g:
            continue
        col = COL[g]; prev = [x for x in L if x["pos"] == pos]
        B = ewma([x[col] for x in prev], [x["season"] for x in prev], season, P["half_life"])
        if B is None or B < P["minB"][g] * 0.5:
            continue
        teams = ln["game_id"].split("_")[-2:]
        opp = teams[0] if len(teams) == 2 and teams[1] == team else (teams[1] if len(teams) == 2 else "")
        SY, SB, wk = agg.get((opp, g), (0.0, 0.0, set())); n = len(wk)
        F2 = math.log((max(SY, 0) + 1) / (max(SB, 0) + 1)) * n / (n + P["f2_shrink_games"]) if SB > 0 else 0.0
        T = tot[team]; j = 1 if g == "RB_rush" else 0
        F5 = sum(usage[team][o][j] for o in inj_out.get(team, set()) if o in usage[team]) / T[j] if T[j] > 0 else 0.0
        p, proj = p_over(P, g, B, float(ln["line"]), {"F2": F2, "F5": F5})
        side, ps = ("over", p) if p >= 0.5 else ("under", 1 - p)
        st_ = inj_status.get((team, k), "") or news.get(k, "")
        flags = []
        if st_.lower().startswith(("questionable", "doubtful", "out")):
            flags.append(f"injury status {st_}")
        own = {x["week"] for x in L if x["season"] == season}
        recent = sorted(team_weeks[team])[-3:]
        recent = sorted(team_weeks[team])[-3:]
        gone = [w for w in recent if w not in own]
        if gone and recent and recent[-1] in gone:  # missed the team's latest game -> returning now
            flags.append(f"returning himself (missed wk {','.join(map(str, gone))})")
        for t in today[ln["game_id"]]:
            tp = by_k.get(t)
            if t == k or not tp:
                continue
            TL = max((by_p[x] for x in tp), key=lambda L: (L[-1]["season"], L[-1]["week"]))
            if TL[-1]["team"] != team or TL[-1]["pos"] != pos:
                continue
            tw = {x["week"] for x in TL if x["season"] == season}
            miss = [w for w in recent if w not in tw]
            if miss and recent[-1] in miss and len(tw) >= 3:
                flags.append(f"teammate {TL[-1]['name']} returning (missed wk {','.join(map(str, miss))})")
        vals = [x[col] for x in L if x["season"] == season]
        res.append(dict(game_id=ln["game_id"], commence_utc=ln["commence_utc"], team=team, opp=opp, player=ln["player"], pos=pos,
                        stat=ln["stat"], book=ln["book"], line=float(ln["line"]), side=side, p_side=round(ps, 3),
                        projection=round(proj, 1), baseline=round(B, 1), F2_defense=round(F2, 3), F5_teammates_out=round(F5, 3),
                        clears_flex=ps >= BREAKEVEN["flex_5_6"], clears_power2=ps >= BREAKEVEN["power_2"],
                        season_over=f"{sum(v > float(ln['line']) for v in vals)}/{len(vals)}",
                        season_median=round(median(vals), 1) if vals else "", last5=",".join(str(int(v)) for v in vals[-5:]),
                        caution="; ".join(flags)))
    res.sort(key=lambda r: -r["p_side"])
    return res


def news_status(path):
    out = {}
    if path and os.path.exists(path):
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        for k, st in c.execute("SELECT player_key, injury_status FROM player_news ORDER BY observed_utc"):
            out[nk(k)] = st or ""
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("run")
    r.add_argument("--db"); r.add_argument("--lines"); r.add_argument("--stats-dir", default="data_cache/nfl_stats")
    r.add_argument("--season", type=int, default=2026); r.add_argument("--news"); r.add_argument("--out")
    r.add_argument("--params", default=os.path.join(HERE, "params", "ranker_factors.json"))
    r.add_argument("--top", type=int, default=2); r.add_argument("--hours", type=float, default=30)
    r.add_argument("--min-p", type=float, default=0.55)
    a = ap.parse_args(argv)
    if not (a.db or a.lines):
        ap.error("need --db or --lines")
    P = json.load(open(a.params)); now = datetime.now(timezone.utc)
    lines = read_lines(a, now)
    rows = load_stats(a.stats_dir, a.season)
    inj_out, inj_status = injuries_out(a.stats_dir, a.season)
    res = score(lines, rows, a.season, P, inj_out, inj_status, news_status(a.news))
    if a.out:
        with open(a.out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(res[0].keys()) if res else ["game_id"]); w.writeheader(); w.writerows(res)
    picks = defaultdict(list)
    for x in res:
        if x["caution"] or x["p_side"] < a.min_p:
            continue
        if len(picks[x["game_id"]]) < a.top and all(p["player"] != x["player"] for p in picks[x["game_id"]]):
            picks[x["game_id"]].append(x)
    print(json.dumps(dict(lines_in=len(lines), props_scored=len(res), breakevens=BREAKEVEN, picks=picks,
                          caution=[f"{x['player']} {x['stat']} {x['side']} {x['line']} ({x['book']}): {x['caution']}"
                                   for x in res if x["caution"]][:20]), indent=1))


if __name__ == "__main__":
    main()
