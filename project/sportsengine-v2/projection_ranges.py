"""Damped backup credit, calibrated ranges and P(over) for player projections. Paper-only research.

Why: the old injury step (legacy_injury.apply_injuries) handed 100% of an absent player's projected volume
to the one or two listed teammates in his group. History says teammates gain much less than that: volume
also goes to unlisted backups, to other position groups and to fewer plays overall. Example from
2026-11-26: Kenneth Walker III out, Emmett Johnson's rushing projection went 50.4 -> 136.4.

What this does (on top of the unchanged props.py projections):
  1. P(plays) from the injury status (fitted on 2009-2013, params/nfl_player_value.json).
  2. Only TRANSFER[stat] of the expected lost volume is handed on, shared by baseline projection, and no
     player is raised by more than MAX_BOOST of his own baseline. TRANSFER was measured on 2010-2019 games
     where a regular was absent (see docs/HARDENING_2026-11-26.md); 2020-2025 is reported as a check.
  3. The sd of every listed teammate of an absent player is widened by TEAMMATE_SD_MULT (measured).
  4. Ranges and P(over) come from the empirical distribution of (actual - proj) / sd on 2010-2019
     regulars (yards are skewed and floored at 0, so the normal curve misplaces both ends). The ranges
     props.py prints are 50% ranges (+-0.674 sd): about half of results SHOULD land outside them.

Touchdowns and other unmodelled stats are not handled here; decision_gate refuses them.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
GROUP = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WRTE", "TE": "WRTE"}

# P(plays | status) fallback if params/nfl_player_value.json is missing (values from that file, 2009-2013).
P_PLAYS_DEFAULT = {"out": 0.0144, "doubtful": 0.0491, "questionable": 0.6145, "probable": 0.9471,
                   "available": 1.0, "ir": 0.0, "inactive": 0.0, "suspended": 0.0}

# Share of an absent regular's projected volume that his listed same-group teammates actually gained.
# Fitted on 2010-2019 (dev; least squares through the origin, games where a listed regular did not play):
#   RB rushing 0.297 (n 1,106), RB receiving 0.231 (n 1,086), WR/TE receiving 0.004 (n 2,449), WR/TE receptions 0.030.
# Check on 2020-2025: 0.274, 0.212, 0.019, 0.046. The old code handed on 100%.
# passing_yards: no transfer (a QB change is a different player, not more volume).
TRANSFER = {"RB:rushing_yards": 0.30, "RB:receiving_yards": 0.23, "WRTE:receiving_yards": 0.0,
            "WRTE:receptions": 0.03, "QB:passing_yards": 0.0}
MAX_BOOST = 0.6          # safety cap: no projection is raised by more than 60% of its own baseline
# Teammates of an absent regular are harder to project: their errors were this many times their usual sd
# (2010-2019 RMS of error / sd; 2020-2025: 1.50, 2.37, 1.26, 1.20). Applied to every listed teammate in the group.
TEAMMATE_SD_MULT = {"RB:rushing_yards": 1.47, "RB:receiving_yards": 2.07, "WRTE:receiving_yards": 1.21,
                    "WRTE:receptions": 1.22}

# Quantiles (5%, 10%, ..., 95%) of (actual - proj) / sd for regulars who played, 2010-2019 (dev, n 4,200-13,022).
# Check on 2020-2025: the 10%-90% range held 78.0-80.5% of results (normal curve: 75.5-83.6%).
Z_GRID = [i / 20 for i in range(1, 20)]
Z_QUANTILES = {
    "QB:passing_yards": [-1.465, -1.136, -0.961, -0.8, -0.653, -0.521, -0.397, -0.299, -0.198, -0.094, 0.02, 0.147, 0.278, 0.397, 0.54, 0.704, 0.877, 1.143, 1.516],
    "RB:receiving_yards": [-1.337, -1.108, -0.965, -0.834, -0.737, -0.643, -0.548, -0.455, -0.358, -0.263, -0.152, -0.015, 0.129, 0.332, 0.567, 0.866, 1.243, 1.786, 2.89],
    "RB:rushing_yards": [-1.472, -1.197, -1.022, -0.884, -0.769, -0.655, -0.54, -0.431, -0.322, -0.205, -0.076, 0.065, 0.222, 0.408, 0.614, 0.87, 1.177, 1.626, 2.436],
    "WRTE:receiving_yards": [-1.602, -1.325, -1.138, -0.987, -0.862, -0.73, -0.597, -0.475, -0.35, -0.219, -0.08, 0.058, 0.213, 0.387, 0.578, 0.824, 1.102, 1.507, 2.184],
    "WRTE:receptions": [-1.714, -1.385, -1.174, -1.0, -0.846, -0.714, -0.571, -0.44, -0.312, -0.174, -0.04, 0.1, 0.25, 0.433, 0.619, 0.84, 1.105, 1.5, 2.067],
}
NORMAL_Z = [-1.6449, -1.2816, -1.0364, -0.8416, -0.6745, -0.5244, -0.3853, -0.2533, -0.1257, 0.0,
            0.1257, 0.2533, 0.3853, 0.5244, 0.6745, 0.8416, 1.0364, 1.2816, 1.6449]


def transfer_for(stat, pos=None):
    """TRANSFER for a stat and position; position unknown = the largest value for that stat."""
    if pos in GROUP:
        return TRANSFER.get(f"{GROUP[pos]}:{stat}", 0.0)
    return max([v for k, v in TRANSFER.items() if k.endswith(":" + stat)] or [0.0])


def load_p_plays(path=os.path.join(HERE, "params", "nfl_player_value.json")):
    try:
        with open(path, encoding="utf-8") as f:
            pp = json.load(f)["params"]["p_plays_given_status"]
        return {**P_PLAYS_DEFAULT, **{k: v["p"] for k, v in pp.items()}}
    except (OSError, KeyError, ValueError):
        return dict(P_PLAYS_DEFAULT)


def p_plays(status, table=None):
    """None / '' = not on the report = plays. Unknown wording = treated as questionable."""
    s = (status or "").strip().lower()
    if not s:
        return 1.0
    t = table or load_p_plays()
    return t.get(s, t["questionable"])


def redistribute(rows, status_by_name, transfer=None, max_boost=MAX_BOOST, sd_mult=None, table=None):
    """rows: props.game_props() dicts (team, player, pos, stat, proj, sd, ...). status_by_name: {player name
    (lower case): status}. Returns new dicts with proj_base, proj (conditional on playing, after damped credit), proj_expected, gain,
    injury_boost (gain / proj_base), p_plays and a widened sd. Rows are never dropped."""
    transfer = {**TRANSFER, **(transfer or {})}
    sd_mult = {**TEAMMATE_SD_MULT, **(sd_mult or {})}
    table = table or load_p_plays()
    groups, out = {}, []
    for r in rows:
        d = dict(r, proj_base=r["proj"], gain=0.0, injury_boost=0.0)
        d["status"] = status_by_name.get(r["player"].lower())
        d["p_plays"] = p_plays(d["status"], table)
        groups.setdefault((r["team"], GROUP.get(r.get("pos"), r.get("pos")), r["stat"]), []).append(d)
        out.append(d)
    for (team, grp, stat), mem in groups.items():
        lost = sum((1 - m["p_plays"]) * m["proj_base"] for m in mem)
        healthy = [m for m in mem if m["p_plays"] >= 0.95]
        tot = sum(m["proj_base"] for m in healthy)
        t = transfer.get(f"{grp}:{stat}", 0.0)
        for m in mem:
            if m in healthy and tot > 0 and lost > 0 and t > 0:
                m["gain"] = min(t * lost * m["proj_base"] / tot, max_boost * m["proj_base"])
            # P1 (2026-12-03): proj is CONDITIONAL ON PLAYING. Props are voided when the player does not play and
            # grading drops DNPs, so multiplying by p_plays (old code) cut healthy listed starters ~30% ('available'
            # = 0.69 in the 2009-13 table). Test: cloud_nfl_2026/experiments/dnp_cond/. The expected value
            # including DNP risk is kept as proj_expected; teammate credit still uses (1 - p_plays).
            m["proj"] = round(m["proj_base"] + m["gain"], 1)
            m["proj_expected"] = round(m["p_plays"] * m["proj_base"] + m["gain"], 1)
            if m in healthy and lost > 0:
                m["sd"] = round(m["sd"] * sd_mult.get(f"{grp}:{stat}", 1.0), 1)
                m["teammate_absent"] = True
            m["injury_boost"] = round(m["gain"] / m["proj_base"], 3) if m["proj_base"] > 0 else 0.0
            m["gain"] = round(m["gain"], 1)
    return out


def _q(stat, pos):
    return Z_QUANTILES.get(f"{GROUP.get(pos, pos)}:{stat}") or NORMAL_Z


def interval(proj, sd, stat, pos, level=0.8):
    """Central range from the empirical error distribution. level 0.8 -> 10%-90%, 0.5 -> 25%-75%."""
    q = _q(stat, pos)
    lo_i = Z_GRID.index(round((1 - level) / 2, 2))
    hi_i = Z_GRID.index(round(1 - (1 - level) / 2, 2))
    return round(max(0.0, proj + q[lo_i] * sd), 1), round(max(0.0, proj + q[hi_i] * sd), 1)


def _cdf_z(z, q):
    """CDF of the standardised error at z, linear between the stored quantiles, exponential tails."""
    if z <= q[0]:
        s = max((q[1] - q[0]) / math.log(2), 1e-6)
        return 0.05 * math.exp((z - q[0]) / s)
    if z >= q[-1]:
        s = max((q[-1] - q[-2]) / math.log(2), 1e-6)
        return 1 - 0.05 * math.exp(-(z - q[-1]) / s)
    for i in range(len(q) - 1):
        if q[i] <= z <= q[i + 1]:
            w = 0.0 if q[i + 1] == q[i] else (z - q[i]) / (q[i + 1] - q[i])
            return Z_GRID[i] + w * (Z_GRID[i + 1] - Z_GRID[i])
    return 0.5


def p_over(proj, sd, line, stat, pos):
    """P(actual > line) from the empirical error distribution; receptions get a half-unit continuity step."""
    if sd is None or sd <= 0:
        return None
    x = line + 0.5 if stat == "receptions" and float(line).is_integer() else line
    return round(1 - _cdf_z((x - proj) / sd, _q(stat, pos)), 3)


def enrich(rows, lines=None):
    """Add low80/high80 (and low50/high50) and, where a line is given ({(player lower, stat): line}),
    P(over). Mutates and returns rows."""
    for r in rows:
        r["low80"], r["high80"] = interval(r["proj"], r["sd"], r["stat"], r.get("pos"), 0.8)
        r["low50"], r["high50"] = interval(r["proj"], r["sd"], r["stat"], r.get("pos"), 0.5)
        ln = (lines or {}).get((r["player"].lower(), r["stat"]))
        if ln is not None:
            r["line"], r["p_over"] = ln, p_over(r["proj"], r["sd"], ln, r["stat"], r.get("pos"))
    return rows
