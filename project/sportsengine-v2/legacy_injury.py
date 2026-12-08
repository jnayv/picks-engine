"""DEPRECATED (stage 5 of the injury system). Do not use in production code.

The rough injury adjustments used for the 2026-11-25 hand-made sheets, kept only so old outputs can
be reproduced:
- the former nba_injury.py (value of missing rotation players from who actually sat out), and
- props.apply_injuries (cut or drop a player, give the share to teammates).
The new system applies injuries in exactly one way: through injury_store.availability(). A test
(tests/test_no_double_count.py) fails if any production module imports this file.

The old NBA backtest that used this code is an ORACLE (it knew who actually sat out, which is only
known at tip-off). Its result is an upper bound, never evidence for promotion.
"""
import warnings

warnings.warn("legacy_injury is deprecated; use injury_store.availability()", DeprecationWarning, stacklevel=2)

# ---------------------------------------------------------------- former nba_injury.py
# Original module docstring:
# NBA injury adjustment: how much do missing rotation players change a game?
# 
# Player value = exponentially weighted Game Score per minute over his last 15 games, minus a
# replacement level (0.20 per minute, about 7 per 36 minutes). A team's "lost value" for a game is
# sum over its missing rotation players of (value - replacement) x his recent minutes. A rotation player
# is one averaging >= 20 minutes in his last 10 games for the team, with a game in the last 15 days.
# 
# The size of the effect is NOT assumed: `calibrate` fits it on past seasons (who actually sat out, from
# box scores) and `evaluate` tests it on a later season. Long injuries are partly in the team rating
# already; fitting on history with the same definition accounts for that.
# 
# Live use: `lost_value(...)` with the list of players reported Out (Day-To-Day counted as half).

import csv
import math
from datetime import datetime, timedelta

REPLACEMENT = 0.20
ALPHA = 0.2


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def game_score(r):
    return (_f(r["points"]) + 0.4 * _f(r["field_goals_made"]) - 0.7 * _f(r["field_goals_attempted"])
            - 0.4 * (_f(r["free_throws_attempted"]) - _f(r["free_throws_made"])) + 0.7 * _f(r["offensive_rebounds"])
            + 0.3 * _f(r["defensive_rebounds"]) + _f(r["steals"]) + 0.7 * _f(r["assists"]) + 0.7 * _f(r["blocks"])
            - 0.4 * _f(r["fouls"]) - _f(r["turnovers"]))


def load_boxes(paths):
    """Returns (by_player, by_game): by_player[pid] = [ (time, team, game_id, minutes, gmsc, name) ] sorted;
    by_game[game_id] = {team_abbr: set(pids who played)}."""
    by_player, by_game = {}, {}
    for p in paths:
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("season_type") not in ("2", "3"):
                    continue
                t = datetime.fromisoformat(r["game_date_time"].replace("Z", "+00:00"))
                gid, team = r["game_id"], r["team_abbreviation"]
                by_game.setdefault(gid, {}).setdefault(team, set())
                mins = _f(r.get("minutes"))
                if (r.get("did_not_play") or "").lower() == "true" or mins <= 0:
                    continue
                by_game[gid][team].add(r["athlete_id"])
                by_player.setdefault(r["athlete_id"], []).append((t, team, gid, mins, game_score(r), r["athlete_display_name"]))
    for v in by_player.values():
        v.sort(key=lambda x: x[0])
    return by_player, by_game


def player_value(games):
    """EW Game Score per minute and average minutes over the last 15 / 10 games given."""
    g15 = games[-15:]
    w, s, m = 1.0, 0.0, 0.0
    for _, _, _, mins, gs, _ in reversed(g15):
        s += w * gs
        m += w * mins
        w *= 1 - ALPHA
    per_min = s / m if m else 0.0
    mins10 = sum(x[3] for x in games[-10:]) / len(games[-10:])
    return per_min, mins10


_INDEX = {}


def _index(by_player):
    key = id(by_player)
    if key not in _INDEX:
        teams, times = {}, {}
        for pid, gs in by_player.items():
            times[pid] = [x[0] for x in gs]
            for x in gs:
                teams.setdefault(x[1], set()).add(pid)
        _INDEX.clear()
        _INDEX[key] = (teams, times)
    return _INDEX[key]


def rotation(by_player, team, before):
    """{pid: (value_per_min, minutes, name)} for the team's rotation as of time `before`."""
    import bisect
    teams, times = _index(by_player)
    out = {}
    for pid in teams.get(team, ()):
        gs = by_player[pid]
        i = bisect.bisect_left(times[pid], before)
        if i < 3 or gs[i - 1][1] != team or before - gs[i - 1][0] > timedelta(days=15):
            continue
        prior = [x for x in gs[max(0, i - 25):i] if x[1] == team]
        v, mins = player_value(prior)
        if mins >= 20:
            out[pid] = (v, mins, prior[-1][5])
    return out


def lost_value(rot, missing_weights):
    """missing_weights: {pid: weight} (1 = out, 0.5 = day-to-day)."""
    return sum(w * (rot[p][0] - REPLACEMENT) * rot[p][1] for p, w in missing_weights.items() if p in rot)


def historical_feature(by_player, by_game, game_rows):
    """game_rows: [(game_id, time, home_abbr, away_abbr)]. Feature = lost_away - lost_home (points of
    Game Score; positive favours home), using who actually did not play."""
    out = {}
    for gid, t, h, a in game_rows:
        played = by_game.get(gid)
        if not played or h not in played or a not in played:
            continue
        lv = {}
        for team in (h, a):
            rot = rotation(by_player, team, t)
            miss = {p: 1.0 for p in rot if p not in played[team]}
            lv[team] = lost_value(rot, miss)
        out[gid] = lv[a] - lv[h]
    return out


# ---------------------------------------------------------------- live injury list
ESPN_INJURIES_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"


def fetch_espn_injuries(path_out="nba_injuries.csv"):
    """Download ESPN's NBA injury list and save team,player,status. Run this on your own computer: it
    is UNTESTED from the build machine (ESPN is blocked there), so if ESPN changes its format the
    command says so and you can fill nba_injuries.csv by hand instead (same three columns)."""
    import json as _json
    import urllib.request
    req = urllib.request.Request(ESPN_INJURIES_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = _json.loads(r.read().decode("utf-8"))
    rows = []
    for team in data.get("injuries", []):
        for it in team.get("injuries", []):
            ath = it.get("athlete", {})
            abbr = (ath.get("team") or {}).get("abbreviation") or (team.get("abbreviation") or "")
            rows.append((abbr, ath.get("displayName", ""), it.get("status", "")))
    if not rows:
        raise RuntimeError("ESPN injury feed returned no rows or an unexpected format; fill the CSV by hand")
    with open(path_out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "player", "status"])
        w.writerows(rows)
    return len(rows)


def read_injuries(path):
    """team,player,status CSV -> list of dicts. Out = 1.0 missing, Day-To-Day/Questionable = 0.5."""
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def adjust_games(picks_rows, injuries, box_paths, weights, now):
    """picks_rows: dicts with matchup 'AWY @ HOM' and p_home. Returns per game the injury-adjusted
    p_home using weights [w0, w_logit, w_feature] fitted by scripts/backtest (see RESULTS.md)."""
    bp, _ = load_boxes(box_paths)
    names = {}
    for pid, gs in bp.items():
        names.setdefault(gs[-1][5].lower(), pid)
    out = []
    for p in picks_rows:
        a, h = p["matchup"].split(" @ ")
        lv, missing = {}, {}
        for t in (h, a):
            rot = rotation(bp, t, now)
            miss = {}
            for r in injuries:
                pid = names.get(r["player"].lower())
                if r["team"] == t and pid in rot:
                    miss[pid] = 1.0 if r["status"].lower() == "out" else 0.5
            lv[t] = lost_value(rot, miss)
            missing[t] = [rot[k][2] for k in miss]
        ph = min(max(float(p["p_home"]), 1e-3), 1 - 1e-3)
        z = weights[0] + weights[1] * math.log(ph / (1 - ph)) + weights[2] * (lv[a] - lv[h])
        out.append(dict(p, p_home_injury=round(1 / (1 + math.exp(-z)), 3), missing=missing))
    return out


# ---------------------------------------------------------------- former props.apply_injuries
def apply_injuries(projs, status_by_name, stat_keys, group_key="pos"):
    """Remove players reported Out/Doubtful and cut Questionable/Day-To-Day players by 25%; the removed
    share of each stat goes to healthy teammates in the same group, in proportion to their projection.
    projs: list of dicts with team, player, group_key and the stat keys (NFL rows hold one stat each in
    'stat'/'proj'; pass stat_keys=['proj'] and group by (pos, stat)). Returns (new_list, notes)."""
    keep_frac = {"out": 0.0, "doubtful": 0.0, "questionable": 0.75, "day-to-day": 0.75}
    notes, out = [], []
    groups = {}
    for p in projs:
        g = (p["team"], p.get(group_key), p.get("stat"))
        groups.setdefault(g, []).append(dict(p))
    for g, members in groups.items():
        lost = {k: 0.0 for k in stat_keys}
        healthy = []
        for m in members:
            st = (status_by_name.get(m["player"].lower()) or "").lower()
            f = keep_frac.get(st, 1.0)
            if f < 1.0:
                for k in stat_keys:
                    lost[k] += m[k] * (1 - f)
                    m[k] = round(m[k] * f, 1)
                m["injury"] = st
                notes.append(f"{m['player']} ({m['team']}) {st}")
            else:
                healthy.append(m)
            if f > 0:
                out.append(m)
        for k in stat_keys:
            tot = sum(h[k] for h in healthy)
            for h in healthy:
                if tot > 0 and lost[k] > 0:
                    h[k] = round(h[k] + lost[k] * h[k] / tot, 1)
                    h["boosted_by_injury"] = True
    return out, sorted(set(notes))
