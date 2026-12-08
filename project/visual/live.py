#!/usr/bin/env python3
"""Live scores + live prop stats for today's picks -> /mnt/project-files/visual/live.json (read by the Picks Engine page).
Source: PropLine free API (scores + per-event player stats; needs PROPLINE_API_KEY env; ~1000 req/day).
usage: python3 live.py            one refresh; prints {"live":n,"pending":n,"requests":n}
Read-only on every engine DB. Never writes picks."""
import json, os, re, sys, urllib.request, datetime as dt
from zoneinfo import ZoneInfo
P = "/mnt/project-files/visual"; API = "https://api.prop-line.com/v1"; ET = ZoneInfo("America/New_York")
K = os.environ.get("PROPLINE_API_KEY")
NFL = {"cardinals":"ARI","falcons":"ATL","ravens":"BAL","bills":"BUF","panthers":"CAR","bears":"CHI","bengals":"CIN","browns":"CLE",
       "cowboys":"DAL","broncos":"DEN","lions":"DET","packers":"GB","texans":"HOU","colts":"IND","jaguars":"JAX","chiefs":"KC",
       "raiders":"LV","chargers":"LAC","rams":"LA","dolphins":"MIA","vikings":"MIN","patriots":"NE","saints":"NO","giants":"NYG",
       "jets":"NYJ","eagles":"PHI","steelers":"PIT","49ers":"SF","seahawks":"SEA","buccaneers":"TB","titans":"TEN","commanders":"WAS"}
NBA_FIX = {"utah":"UTAH","gs":"GS","ny":"NY","sa":"SA","no":"NO","wsh":"WSH"}
STAT = {"rushing yards":"rushing_yards","passing yards":"passing_yards","receiving yards":"receiving_yards","receptions":"receptions",
        "rushing attempts":"rushing_attempts","passing touchdowns":"passing_tds","pass attempts":"passing_attempts","completions":"passing_completions"}
n_req = 0
def get(path):
    global n_req; n_req += 1
    req = urllib.request.Request(API + path, headers={"X-API-Key": K, "User-Agent": "research-client"})
    with urllib.request.urlopen(req, timeout=25) as r: return json.loads(r.read())
def abbr(sport, key, logo):
    if sport == "NFL": return NFL.get(key or "", (key or "?")[:3].upper())
    m = re.search(r"/nba/500/([a-z]+)\.png", logo or ""); a = m.group(1) if m else (key or "?")[:3]
    return NBA_FIX.get(a, a.upper())
def frac(sport, period, clock, status):
    if status == "final": return 1.0
    if not period: return 0.0
    q = {"Q1":1,"Q2":2,"Q3":3,"Q4":4,"OT":5,"HALF":2,"HT":2}.get(str(period).upper(), 0)
    if str(period).upper() in ("HALF","HT"): return .5
    if q == 0: return 0.0
    qlen = 15 if sport == "NFL" else 12
    try: m, s = (clock or "0:00").split(":"); left = int(m) + int(s) / 60
    except Exception: left = qlen / 2
    return min(1.0, ((min(q, 4) - 1) * qlen + (qlen - left)) / (4 * qlen)) if q <= 4 else 1.0

def main():
    if not K: print(json.dumps({"error": "PROPLINE_API_KEY not set"})); return 1
    picks = json.load(open(f"{P}/picks.json"))["picks"]
    today = (dt.datetime.now(ET) - dt.timedelta(hours=5)).strftime("%Y-%m-%d")  # sports day runs to 5 AM ET so late games are not dropped at midnight
    mine = [p for p in picks if p.get("date") == today and p.get("kind") in ("game", "research", "prop")]
    sports = {p["sport"] for p in mine} & {"NBA", "NFL"}
    games, props, failed = [], [], []
    for sp in sorted(sports):
        key = "basketball_nba" if sp == "NBA" else "football_nfl"
        try: sc = get(f"/sports/{key}/scores")
        except Exception as e: print("scores failed", sp, e, file=sys.stderr); failed.append(sp); continue
        if not sc: print("scores empty", sp, file=sys.stderr); failed.append(sp); continue
        for e in sc:
            a, h = abbr(sp, e.get("away_team_key"), e.get("away_team_logo_url")), abbr(sp, e.get("home_team_key"), e.get("home_team_logo_url"))
            mu = f"{a} @ {h}"; rel = [p for p in mine if p["sport"] == sp and p.get("matchup") == mu]
            if not rel: continue
            g = dict(id=e["id"], sport=sp, matchup=mu, away=a, home=h, away_name=e.get("away_team"), home_name=e.get("home_team"),
                     away_score=e.get("away_score"), home_score=e.get("home_score"), status=e.get("status"), period=e.get("period"),
                     clock=e.get("clock"), situation=e.get("situation"), last_play=(e.get("last_play") or {}).get("text"),
                     start=e.get("commence_time"), frac=round(frac(sp, e.get("period"), e.get("clock"), e.get("status")), 3),
                     away_logo=e.get("away_team_logo_url"), home_logo=e.get("home_team_logo_url"), picks=[p["id"] for p in rel])
            games.append(g)
            pr = [p for p in rel if p["kind"] in ("research", "prop")]
            if pr and e.get("status") in ("in_progress", "final"):
                try: st = get(f"/sports/{key}/events/{e['id']}/stats").get("stats", [])
                except Exception as ex: print("stats failed", ex, file=sys.stderr); st = []
                idx = {(s["player_name"].lower(), s["stat_type"]): s["stat_value"] for s in st}
                for p in pr:
                    m = re.match(r"^(.*?)\s(over|under)\s([\d.]+)\s(.*)$", p["pick"], re.I)
                    if not m: continue
                    pl, side, line, stat = m.group(1), m.group(2).lower(), float(m.group(3)), STAT.get(m.group(4).lower(), m.group(4).lower().replace(" ", "_"))
                    cur = idx.get((pl.lower(), stat))
                    props.append(dict(pick=p["id"], player=pl, side=side, line=line, stat=stat, label=m.group(4), current=cur,
                                      game=e["id"], frac=g["frac"], status=e.get("status"), kind=p["kind"]))
    # a failed/empty scores call is never "all final": keep the last good live.json and tell the loop to retry
    if failed:
        print(json.dumps(dict(error="scores failed: " + ",".join(failed), retry=True, requests=n_req))); return 2
    # keep a score history per game (for the live win-probability line)
    try: prev = {g["id"]: g.get("hist", []) for g in json.load(open(f"{P}/live.json")).get("games", [])}
    except Exception: prev = {}
    for g in games:
        h = prev.get(g["id"], [])
        if g["status"] in ("in_progress", "final") and g["away_score"] is not None:
            pt = [g["frac"], g["away_score"], g["home_score"]]
            if not h or h[-1] != pt: h.append(pt)
        g["hist"] = h[-400:]
    out = dict(updated=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), source="PropLine", games=games, props=props)
    tmp = f"{P}/live.json.tmp"; json.dump(out, open(tmp, "w")); os.replace(tmp, f"{P}/live.json")
    live = sum(g["status"] == "in_progress" for g in games); pend = len({(p["sport"], p.get("matchup")) for p in mine if p["sport"] in ("NBA", "NFL")} - {(g["sport"], g["matchup"]) for g in games if g["status"] == "final"})  # games missing from the feed count as not final
    print(json.dumps(dict(live=live, not_final=pend, games=len(games), props=len(props), requests=n_req)))
    return 0
if __name__ == "__main__": sys.exit(main())
