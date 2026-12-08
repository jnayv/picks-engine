"""As-of injury features per game (design sections 2 and 3, stage 7).

For each game, at ONE prediction time T shared with the control (NFL kickoff minus 2 h, NBA tip-off
minus 1 h), and for each side:
  value_lost[_role]   sum over listed players of max(value, 0) x (1 - P(plays | status))
  starters_out_<unit> NFL: listed depth-chart starters with P(plays) < 0.5, per OL/DL/LB/DB/skill
  same_role_multi     roles with two or more important absences (counted on top of value_lost)
  both_handlers_out   NBA: the two most valuable guards both likely out
  uncertainty         availability spread p(1-p) x value plus valuation uncertainty of absent players
  missing_info        1 if no visible report for the team at T (injuries UNKNOWN, nothing subtracted)
  stale               NBA: the latest list is over 6 h old at T (still used, flagged)
  unknown_status      listed players whose status could not be read (nothing subtracted, flagged)
Features read injuries only through injury_store.availability(); the market is never an input.
"""
from datetime import timedelta

import injury_store as S

LEAD_H = {"nfl": 2.0, "nba": 1.0}
IMPORTANT = {"nfl": 0.5, "nba": 2.0}          # value units above which an absence counts as important
NFL_ROLES = ("QB", "RB", "WR", "TE", "OL", "DL", "LB", "DB")
NFL_UNITS = {"OL": "OL", "DL": "DL", "LB": "LB", "DB": "DB", "QB": "skill", "RB": "skill", "WR": "skill", "TE": "skill"}


def prediction_time(sport, kickoff_utc):
    """The single prediction time used for BOTH the control and the candidate."""
    return S.parse(kickoff_utc) - timedelta(hours=LEAD_H[sport])


def _side(sport, avail, team_values, p_play, has_depth=True):
    roles = NFL_ROLES if sport == "nfl" else ("G", "F", "C")
    f = {"value_lost": 0.0, "uncertainty": 0.0, "same_role_multi": 0, "unknown_status": 0,
         "missing_info": int(avail["state"] == "missing"), "stale": int(avail.get("freshness") == "stale"),
         "listed": len(avail["players"]), "unmatched": 0}
    for r in roles:
        f[f"value_lost_{r}"] = 0.0
    if sport == "nfl":
        for u in ("OL", "DL", "LB", "DB", "skill"):
            f[f"starters_out_{u}"] = 0
        f["no_depth_chart"] = int(not has_depth)
    else:
        f["both_handlers_out"] = 0
    important = {}
    likely_out = set()
    for pid, obs in avail["players"].items():
        st = obs["status"]
        v = team_values.get(pid)
        if v is None:
            f["unmatched"] += 1                       # listed but not in recent roster/valuation: reported, not guessed
            continue
        if st == "unknown":
            f["unknown_status"] += 1
            continue
        p = p_play.get(st, 1.0)
        val = max(v["value"], 0.0)
        lost = val * (1 - p)
        role = v["role"]
        f["value_lost"] += lost
        if f"value_lost_{role}" in f:
            f[f"value_lost_{role}"] += lost
        f["uncertainty"] += p * (1 - p) * val + (1 - p) * v.get("uncertainty", 0.0) * val
        if p < 0.5:
            likely_out.add(pid)
            if val >= IMPORTANT[sport] or v.get("starter") or role in ("OL", "DL", "LB", "DB"):
                important[role] = important.get(role, 0) + 1
            if sport == "nfl" and (role in ("OL", "DL", "LB", "DB") or v.get("starter")):
                f[f"starters_out_{NFL_UNITS[role]}"] += 1
    f["same_role_multi"] = sum(1 for n in important.values() if n >= 2)
    f["important_out"] = sum(important.values())
    if sport == "nba":
        guards = sorted((v for v in team_values.values() if v["role"] == "G"), key=lambda v: -v["value"])[:2]
        f["both_handlers_out"] = int(len(guards) == 2 and all(g["player_id"] in likely_out for g in guards))
    for k in list(f):
        if isinstance(f[k], float):
            f[k] = round(f[k], 4)
    return f


def game_features(conn, sport, game, team_values, p_play, mode="strict", inferred_shift_h=None, has_depth=None):
    """game: dict(id, date, home, away[, season, week]) with home/away in the injury store's team
    codes. team_values: {side: {player_id: value dict}} as of T. Returns dict(T, home, away, diff)."""
    T = prediction_time(sport, game["date"])
    out = dict(event_id=game["id"], T=S.iso(T), mode=mode, inferred_shift_h=inferred_shift_h)
    for side in ("home", "away"):
        a = S.availability(conn, sport, game[side], T, game["date"], mode=mode,
                           scope=game["id"] if sport == "nfl" else None, inferred_shift_h=inferred_shift_h)
        hd = True if has_depth is None else has_depth.get(side, True)
        out[side] = _side(sport, a, team_values.get(side, {}), p_play, hd)
        out[side]["report_age_h"] = a.get("report_age_h")
        out[side]["tiers"] = a.get("tiers")
    out["diff"] = {k: round(out["home"][k] - out["away"][k], 4) for k in out["home"]
                   if isinstance(out["home"][k], (int, float)) and not isinstance(out["home"][k], bool)
                   and k not in ("report_age_h",)}
    return out


# ------------------------------------------------------------------ builders over many games
def nfl_features(conn, games, valuer, p_play, mode="strict", inferred_shift_h=None):
    """games: model dicts from evaluation.load_games('nfl') (time order). valuer: NFLValuer."""
    out = {}
    for g in sorted(games, key=lambda x: x["date"]):
        parts = g["id"].split(":", 1)[1].split("_")
        season, week = int(g.get("season") or parts[0]), int(parts[1])
        tv, hd = {}, {}
        for side in ("home", "away"):
            tv[side], hd[side] = valuer.team(g[side], season, week, g["date"])
        out[g["id"]] = game_features(conn, "nfl", dict(id=g["id"], date=g["date"], home=g["home"], away=g["away"]),
                                     tv, p_play, mode, inferred_shift_h, hd)
    return out


def nba_features(conn, games, valuer, p_play, mode="strict"):
    """games: dicts from nba.load_nba (with home_abbr/away_abbr). valuer: NBAValuer. Player values
    use box scores of games that started before T."""
    out = {}
    for g in sorted(games, key=lambda x: x["date"]):
        T = S.iso(prediction_time("nba", g["date"]))
        tv = {"home": valuer.team(g["home_abbr"], T), "away": valuer.team(g["away_abbr"], T)}
        out[g["id"]] = game_features(conn, "nba", dict(id=g["id"], date=g["date"], home=g["home_abbr"],
                                                       away=g["away_abbr"]), tv, p_play, mode)
    return out
