"""Is there a starting-QB source we could use BEFORE kickoff? (Research check; changes nothing.)

For each played regular-season game in 2025 and 2026, compares three things for each team:
- actual: who took QB plays in the game (stats file; the starter is taken as the one with most plays);
- depth chart: QB1 on the last ESPN depth-chart snapshot captured before kickoff (dt column);
- games.csv: the QB named in nflverse games.csv. Shown for reference only. The file carries no capture
  time, so we cannot tell what it said before kickoff; its QB columns may be revised after the game.

Two measures per source: names the QB with most plays (`*_most_plays`), and names a QB who took any QB
plays (`*_took_qb_plays`; also counts a starter hurt or benched during the game).

Run: python3 nfl_starter_source.py   -> experiments/nfl/starter_source/check.json
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nfl_e4 as E  # noqa: E402
import nfl_experiments as X  # noqa: E402
from ingest import canon_team  # noqa: E402

OUT = os.path.join(X.OUT_DIR, "starter_source", "check.json")


def check(games_csv, stats_dir, depth_dir=E.DEPTH_DIR, seasons=(2025, 2026)):
    _, tp, names, _ = E.load_passers(stats_dir)
    depth = E.depth_qb1(depth_dir, seasons)
    rows = []
    with open(games_csv, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                season = int(r["season"])
            except (KeyError, ValueError):
                continue
            if season not in seasons or r.get("game_type") != "REG":
                continue
            ko = E._kickoff(r)
            for side in ("home", "away"):
                team = canon_team(r[f"{side}_team"])
                ps = tp.get((r["game_id"], team))
                if not ps or ko is None:
                    continue
                before = [(dt, q) for dt, q in depth.get(team, []) if E._dt(dt) < ko]
                rows.append(dict(season=season, game=r["game_id"], team=team, actual=ps[0], played=set(ps),
                                 games_csv=r.get(f"{side}_qb_id") or None,
                                 depth=before[-1][1] if before else None,
                                 hours=(ko - E._dt(before[-1][0])).total_seconds() / 3600 if before else None))
    out = {}
    for s in seasons:
        rs = [x for x in rows if x["season"] == s]
        if not rs:
            continue
        hd = [x for x in rs if x["depth"]]
        hrs = sorted(x["hours"] for x in hd)
        out[str(s)] = dict(
            team_games=len(rs), depth_snapshot_before_kickoff=len(hd),
            depth_hours_before_kickoff_median=round(hrs[len(hrs) // 2], 1) if hrs else None,
            depth_most_plays=sum(x["depth"] == x["actual"] for x in hd),
            depth_took_qb_plays=sum(x["depth"] in x["played"] for x in hd),
            games_csv_most_plays=sum(x["games_csv"] == x["actual"] for x in rs),
            games_csv_took_qb_plays=sum(x["games_csv"] in x["played"] for x in rs),
            depth_misses=[dict(game=x["game"], team=x["team"], depth_qb1=names.get(x["depth"], x["depth"]),
                               actual=names.get(x["actual"], x["actual"]))
                          for x in hd if x["depth"] not in x["played"]])
    return out


def main():
    res = check(os.path.join(HERE, "data_cache", "nfl_stats", "games.csv"), X.data_dir())
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(res, f, indent=1)
    for s, v in res.items():
        print(s, {k: v[k] for k in v if k != "depth_misses"})
    print("written", OUT)


if __name__ == "__main__":
    main()
