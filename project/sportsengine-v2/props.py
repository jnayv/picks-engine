"""NFL player prop projections (test run). Research only.

For each player: an exponentially weighted average of recent games, scaled by how much the opponent
allows in that stat (shrunk halfway to league average). Spread comes from the player's own game-to-game
variation. With a line you supply, it gives P(over).

What it is NOT: tested against prop lines. No historical prop lines are loaded (see PROPS_PLAN.md),
so there is no measured edge. `backtest` only checks projections against simpler projections.

  python3 props.py games 2026_12_CHI_DET 2026_12_PHI_DAL --stats-dir data_cache/nfl_stats --games-csv FILE
  python3 props.py backtest --stats-dir data_cache/nfl_stats --seasons 2024-2025
"""
import argparse
import csv
import glob
import math
import os

from ingest import canon_team

STATS = {"passing_yards": "QB", "rushing_yards": "RB", "receiving_yards": "WR/TE", "receptions": "WR/TE"}
ALPHA = 0.25          # weight of the newest game
LOOKBACK = 12         # games
OPP_SHRINK = 0.5      # how much of the opponent effect to keep
MIN_GAMES = 4


def _f(x):
    try:
        v = float(x)
        return 0.0 if math.isnan(v) else v
    except (TypeError, ValueError):
        return 0.0


def load(stats_dir, seasons):
    """player games: pid -> list of dict(order, game_id, team, opp, pos, name, stats...) in time order;
    allowed: (team, order) -> stats allowed by that defence in that game, by stat and position group."""
    pg, allowed = {}, {}
    for s in seasons:
        path = os.path.join(stats_dir, f"stats_player_week_{s}.csv")
        if not os.path.exists(path):
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                team, opp = canon_team(r.get("team")), canon_team(r.get("opponent_team"))
                if not team or not opp:
                    continue
                order = int(r["season"]) * 100 + int(r["week"])
                pos = r.get("position") or ""
                row = dict(order=order, game_id=r["game_id"], team=team, opp=opp, pos=pos,
                           name=r.get("player_display_name"), targets=_f(r.get("targets")),
                           carries=_f(r.get("carries")), attempts=_f(r.get("attempts")),
                           **{k: _f(r.get(k)) for k in STATS})
                pg.setdefault(r["player_id"], []).append(row)
                a = allowed.setdefault((opp, order), {})
                for k in STATS:
                    a[k] = a.get(k, 0.0) + row[k]
    for v in pg.values():
        v.sort(key=lambda x: x["order"])
    return pg, allowed


def _ew(vals):
    w, s, tot = 1.0, 0.0, 0.0
    for v in reversed(vals):
        s += w * v
        tot += w
        w *= 1 - ALPHA
    return s / tot if tot else 0.0


def opp_factor(allowed, opp, before, stat):
    mine = [a[stat] for (t, o), a in allowed.items() if t == opp and o < before]
    league = [a[stat] for (t, o), a in allowed.items() if o < before and o >= before - 200]
    if len(mine) < 3 or not league:
        return 1.0
    f = _ew(sorted(mine)[-LOOKBACK:] if False else mine[-LOOKBACK:]) / (sum(league) / len(league))
    return 1 + OPP_SHRINK * (f - 1)


def project(games, stat, opp, before, allowed):
    """Projection for one player from games strictly before `before` (season*100+week)."""
    prior = [g for g in games if g["order"] < before and (stat != "passing_yards" or g["attempts"] >= 10)][-LOOKBACK:]
    if len(prior) < MIN_GAMES:
        return None
    vals = [g[stat] for g in prior]
    mean = _ew(vals)
    sd = math.sqrt(sum((v - sum(vals) / len(vals)) ** 2 for v in vals) / (len(vals) - 1)) if len(vals) > 1 else mean
    proj = mean * opp_factor(allowed, opp, before, stat)
    sd = max(sd, 0.35 * max(proj, 1.0))
    return dict(proj=round(proj, 1), sd=round(sd, 1), n=len(prior), low=round(max(0.0, proj - 0.674 * sd), 1),
                high=round(proj + 0.674 * sd, 1))


def p_over(proj, sd, line):
    """Normal approximation; for receptions (counts) it is rough."""
    return 0.5 * math.erfc((line - proj) / (sd * math.sqrt(2)))


def candidates(pg, team, before):
    """Recent regulars: QB with most attempts, top-2 RBs by carries, top-3 WR/TE by targets (last 3 games)."""
    recent = {}
    for pid, gs in pg.items():
        last = [g for g in gs if g["order"] < before][-3:]
        if last and last[-1]["team"] == team and last[-1]["order"] >= before - 3:
            recent[pid] = last
    def top(pos, key, k):
        xs = [(sum(g[key] for g in v), pid) for pid, v in recent.items() if v[-1]["pos"] in pos]
        return [pid for _, pid in sorted(xs, reverse=True)[:k]]
    return dict(QB=top(("QB",), "attempts", 1), RB=top(("RB", "FB"), "carries", 2), WRTE=top(("WR", "TE"), "targets", 3))


def game_props(pg, allowed, home, away, before, qb_ids=None):
    """qb_ids: {team: player_id} of the listed starting QB (nflverse games.csv); overrides the
    'most recent attempts' guess, which is wrong after a QB change."""
    out = []
    for team, opp in ((away, home), (home, away)):
        c = candidates(pg, team, before)
        if qb_ids and qb_ids.get(team):
            c["QB"] = [qb_ids[team]] if qb_ids[team] in pg else []
        plan = [(pid, "passing_yards") for pid in c["QB"]] + \
               [(pid, s) for pid in c["RB"] for s in ("rushing_yards", "receiving_yards")] + \
               [(pid, s) for pid in c["WRTE"] for s in ("receiving_yards", "receptions")]
        for pid, stat in plan:
            pr = project(pg[pid], stat, opp, before, allowed)
            if pr:
                out.append(dict(team=team, player=pg[pid][-1]["name"], pos=pg[pid][-1]["pos"], stat=stat, **pr))
    return out


def backtest(stats_dir, seasons):
    """Mean absolute error of this projection vs a plain season-to-date average, on regulars."""
    pg, allowed = load(stats_dir, list(range(min(seasons) - 1, max(seasons) + 1)))
    res = {}
    for stat, pos in (("receiving_yards", ("WR", "TE")), ("rushing_yards", ("RB",)), ("passing_yards", ("QB",))):
        e_m, e_n = [], []
        for gs in pg.values():
            for i, g in enumerate(gs):
                if g["order"] // 100 not in seasons or g["pos"] not in pos:
                    continue
                vol = g["targets"] if stat == "receiving_yards" else g["carries"] if stat == "rushing_yards" else g["attempts"]
                if vol < (4 if stat != "passing_yards" else 15):
                    continue                                     # regulars only (uses same-game volume: test filter)
                pr = project(gs, stat, g["opp"], g["order"], allowed)
                same = [x[stat] for x in gs[:i] if x["order"] // 100 == g["order"] // 100]
                if not pr or len(same) < 3:
                    continue
                e_m.append(abs(pr["proj"] - g[stat]))
                e_n.append(abs(sum(same) / len(same) - g[stat]))
        res[stat] = dict(n=len(e_m), mae_model=round(sum(e_m) / len(e_m), 2), mae_season_avg=round(sum(e_n) / len(e_n), 2))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["games", "backtest"])
    ap.add_argument("game_ids", nargs="*")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--games-csv")
    ap.add_argument("--seasons", default="2024-2025")
    a = ap.parse_args()
    if a.cmd == "backtest":
        lo, hi = (int(x) for x in a.seasons.split("-"))
        print(backtest(a.stats_dir, list(range(lo, hi + 1))))
    else:
        rows = {r["game_id"]: r for r in csv.DictReader(open(a.games_csv, encoding="utf-8-sig"))}
        seasons = sorted({int(g[:4]) for g in a.game_ids})
        pg, allowed = load(a.stats_dir, [seasons[0] - 1] + seasons)
        w = csv.writer(open("props_out.csv", "w", newline=""))
        w.writerow(["game_id", "team", "player", "pos", "stat", "proj", "low", "high", "sd", "games"])
        for gid in a.game_ids:
            r = rows[gid]
            before = int(r["season"]) * 100 + int(r["week"])
            for p in game_props(pg, allowed, canon_team(r["home_team"]), canon_team(r["away_team"]), before):
                print(gid, p)
                w.writerow([gid, p["team"], p["player"], p["pos"], p["stat"], p["proj"], p["low"], p["high"], p["sd"], p["n"]])


# ---------------------------------------------------------------- NBA player props (test run)
NBA_STATS = ("points", "rebounds", "assists")


def nba_props(box_paths, team_abbrs, n_players=4, lookback=15, alpha=0.2):
    """Projections of points/rebounds/assists for each team's top-minutes players, from ESPN player
    box scores (sportsdataverse espn_nba_player_boxscores). Only players who played in their team's
    most recent game are listed (a rough stand-in for injury news, which this does not know)."""
    games = {}
    last_team_game = {}
    for path in box_paths:
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("season_type") not in ("2", "3"):
                    continue
                t = r["team_abbreviation"]
                d = r["game_date_time"]
                last_team_game[t] = max(last_team_game.get(t, ""), d)
                if (r.get("did_not_play") or "").lower() == "true" or not r.get("minutes"):
                    continue
                games.setdefault(r["athlete_id"], []).append(dict(d=d, team=t, name=r["athlete_display_name"],
                                                                   min=_f(r["minutes"]), **{k: _f(r[k]) for k in NBA_STATS}))
    out = []
    for t in team_abbrs:
        roster = []
        for pid, gs in games.items():
            gs.sort(key=lambda x: x["d"])
            if gs[-1]["team"] != t or gs[-1]["d"] != last_team_game.get(t):
                continue
            recent = gs[-lookback:]
            if len(recent) < 5:
                continue
            roster.append((sum(x["min"] for x in recent[-5:]) / 5, pid, recent))
        for mins, pid, recent in sorted(roster, reverse=True)[:n_players]:
            row = dict(team=t, player=recent[-1]["name"], minutes=round(mins, 1), games=len(recent))
            for k in NBA_STATS:
                vals = [x[k] for x in recent]
                w, s, tot = 1.0, 0.0, 0.0
                for v in reversed(vals):
                    s, tot, w = s + w * v, tot + w, w * (1 - alpha)
                mean = s / tot
                sd = max(math.sqrt(sum((v - sum(vals) / len(vals)) ** 2 for v in vals) / (len(vals) - 1)), 0.25 * max(mean, 1))
                row[k] = round(mean, 1)
                row[k + "_range"] = f"{max(0, mean - 0.674 * sd):.0f}-{mean + 0.674 * sd:.0f}"
            out.append(row)
    return out
