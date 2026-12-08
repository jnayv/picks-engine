"""Player valuation for the injury candidates (design section 2 and the leakage rules of section 3).

A player's value is his expected contribution minus what a replacement would contribute, from games
before the prediction only. Two kinds of quantities are kept strictly apart:

- LEARNED PARAMETERS (shrinkage k, recency half-life, role averages, replacement levels,
  P(plays | status)) are fitted on DEVELOPMENT seasons only and frozen to a JSON file that records
  the season range and a hash of the input data. Fitting refuses test-season rows; loading refuses a
  file whose range touches the test period.
- PLAYER STATE (a player's recent usage and per-play rates) rolls forward through games before the
  prediction, like Elo. It changes no fitted parameter.

NFL (dev 2009-2013, test 2014+):
  QB/RB/WR/TE: value = expected opportunities x (shrunk EPA per opportunity - replacement level)
  OL/DL/LB/DB: individual stats miss them, so value = starter weight (1 if listed first on the latest
  depth chart published before the game week). Snap counts exist only from 2013 and use other player
  ids, so they are used only for P(plays | status) (2013) and later for prop evaluation.
NBA (dev = every season through 2025-26; the injury test is prospective, 2026-27 games only):
  value = expected minutes x (shrunk Game Score per minute - replacement level); a heavily shrunk
  plus-minus per minute is carried as a separate input for the candidate model to weigh.

Stdlib only.
"""
import csv
import hashlib
import json
import math
import os
from datetime import datetime, timezone

NFL_DEV = (2009, 2013)
NFL_TEST_FROM = 2014
NBA_DEV = (2016, 2026)          # season = end year (2026 = 2025-26)
NBA_TEST_FROM = 2027

NFL_SKILL = ("QB", "RB", "WR", "TE")
NFL_LINE = ("OL", "DL", "LB", "DB")
NFL_ROLE = {"QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "WR": "WR", "TE": "TE",
            "T": "OL", "G": "OL", "C": "OL", "OT": "OL", "OG": "OL", "OL": "OL", "LT": "OL", "LG": "OL", "RG": "OL", "RT": "OL",
            "DE": "DL", "DT": "DL", "NT": "DL", "DL": "DL", "LDE": "DL", "RDE": "DL", "LDT": "DL", "RDT": "DL", "EDGE": "DL",
            "OLB": "LB", "ILB": "LB", "MLB": "LB", "LB": "LB", "WLB": "LB", "SLB": "LB", "RILB": "LB", "LILB": "LB",
            "CB": "DB", "SS": "DB", "FS": "DB", "S": "DB", "DB": "DB", "RCB": "DB", "LCB": "DB", "NB": "DB"}
NFL_TOP = {"QB": 1, "RB": 2, "WR": 3, "TE": 1}          # per team-game; the rest form the replacement pool
NBA_ROLE = {"PG": "G", "SG": "G", "G": "G", "SF": "F", "PF": "F", "F": "F", "C": "C", "FC": "F", "GF": "G"}


class LeakageError(Exception):
    """A fit was handed data from outside its development window."""


# ------------------------------------------------------------------ frozen parameter files
def data_hash(rows, keys):
    h = hashlib.sha256()
    for r in rows:
        h.update(json.dumps([r.get(k) for k in keys], default=str).encode())
    return h.hexdigest()


def save_params(path, sport, params, dev, test_from, input_hash):
    if dev[1] >= test_from:
        raise LeakageError(f"fit range {dev} reaches the test period starting {test_from}")
    doc = dict(sport=sport, fit_seasons=list(dev), test_from=test_from, input_sha256=input_hash,
               created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"), params=params)
    with open(path, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=True)
    return doc


def load_params(path, test_from):
    with open(path) as f:
        doc = json.load(f)
    if doc["fit_seasons"][1] >= test_from or doc.get("test_from") != test_from:
        raise LeakageError(f"{path}: fitted on {doc['fit_seasons']}, which touches test seasons from {test_from}")
    return doc


def select_dev(rows, dev):
    """The only way fitting code takes data from a larger set: development seasons, nothing else."""
    return [r for r in rows if dev[0] <= r["season"] <= dev[1]]


def require_dev(rows, dev, what):
    bad = sorted({r["season"] for r in rows if not dev[0] <= r["season"] <= dev[1]})
    if bad:
        raise LeakageError(f"{what}: refusing rows from seasons {bad} outside development window {dev}")


# ------------------------------------------------------------------ shared rolling state
class Rolling:
    """Exponentially weighted per-player sums (usage, numerator, denominator), updated after each game."""

    def __init__(self, half_life):
        self.decay = 0.5 ** (1.0 / half_life)
        self.s = {}

    def get(self, pid):
        return self.s.get(pid, (0.0, 0.0, 0.0, 0.0, 0))

    def add(self, pid, usage, num, den, extra=0.0):
        u, n, d, x, g = self.get(pid)
        k = self.decay
        self.s[pid] = (u * k + usage, n * k + num, d * k + den, x * k + extra, g + 1)

    def skip(self, pid):
        """A team game the player missed: decay usage (he is not accumulating), keep his rates."""
        u, n, d, x, g = self.get(pid)
        self.s[pid] = (u * self.decay, n, d, x, g)


def shrunk(num, den, prior, k):
    return (num + k * prior) / (den + k), k / (den + k)


# ====================================================================== NBA
def game_score(r):
    f = lambda k: float(r.get(k) or 0)  # noqa: E731
    return (f("points") + 0.4 * f("field_goals_made") - 0.7 * f("field_goals_attempted")
            - 0.4 * (f("free_throws_attempted") - f("free_throws_made")) + 0.7 * f("offensive_rebounds")
            + 0.3 * f("defensive_rebounds") + f("steals") + 0.7 * f("assists") + 0.7 * f("blocks")
            - 0.4 * f("fouls") - f("turnovers"))


def _parse_box_time(t):
    """Box score times come as '2024-06-17T20:30:00.000000-0400' or '2016-06-20T00:00:00Z'."""
    t = t.strip().replace("Z", "+0000")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S%z"):
        try:
            return datetime.strptime(t, fmt).astimezone(timezone.utc)
        except ValueError:
            pass
    raise ValueError(f"unreadable game time {t!r}")


def _fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def load_nba_boxes(paths):
    """Player-game rows (regular season and playoffs) in time order."""
    out = []
    for p in paths:
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r.get("season_type") not in ("2", "3"):
                    continue
                dnp = (r.get("did_not_play") or "").lower() == "true" or not r.get("minutes")
                try:
                    mins = 0.0 if dnp else float(r["minutes"])
                except ValueError:
                    continue
                d = _parse_box_time(r["game_date_time"])
                out.append(dict(season=int(r["season"]), date=d.isoformat(), game_id=r["game_id"],
                                team=r["team_abbreviation"], player_id=r["athlete_id"], name=r["athlete_display_name"],
                                role=NBA_ROLE.get((r.get("athlete_position_abbreviation") or "").upper(), "F"),
                                minutes=mins, dnp=dnp, gs=0.0 if dnp else game_score(r),
                                pm=0.0 if dnp else _fl(r.get("plus_minus")), starter=(r.get("starter") or "").lower() == "true"))
    out.sort(key=lambda x: (x["date"], x["game_id"], x["team"], x["player_id"]))
    return out


def _nba_pass(rows, k, half_life, role_rate, k_pm, record=None):
    """One chronological pass. Returns weighted squared error of predicting each game's per-minute
    Game Score from earlier games. record(r, state_before) is called before each update."""
    st, err, wsum = Rolling(half_life), 0.0, 0.0
    by_game = {}
    for r in rows:
        by_game.setdefault((r["date"], r["game_id"]), []).append(r)
    for key in sorted(by_game):
        grp = by_game[key]
        for r in grp:                                         # predictions use state before this game
            u, n, d, x, g = st.get(r["player_id"])
            if record:
                record(r, (u, n, d, x, g))
            if r["minutes"] >= 10 and d > 0:
                pred, _ = shrunk(n, d, role_rate[r["role"]], k)
                err += r["minutes"] * (r["gs"] / r["minutes"] - pred) ** 2
                wsum += r["minutes"]
        for r in grp:
            if r["dnp"] or r["minutes"] <= 0:
                st.skip(r["player_id"])
            else:
                st.add(r["player_id"], r["minutes"], r["gs"], r["minutes"], r["pm"])
    return err / wsum if wsum else float("inf")


def fit_nba(rows, dev=NBA_DEV, ks=(25, 50, 100, 200, 400, 800), half_lives=(10, 20, 40)):
    """Fit NBA valuation parameters on development seasons only (refuses other rows)."""
    require_dev(rows, dev, "fit_nba")
    played = [r for r in rows if r["minutes"] > 0]
    role_rate = {}
    for role in ("G", "F", "C"):
        rr = [r for r in played if r["role"] == role]
        role_rate[role] = sum(r["gs"] for r in rr) / max(1e-9, sum(r["minutes"] for r in rr))
    # replacement pool: players averaging under 15 minutes in that season
    tot = {}
    for r in played:
        t = tot.setdefault((r["season"], r["player_id"]), [0.0, 0])
        t[0] += r["minutes"]
        t[1] += 1
    repl = {}
    for role in ("G", "F", "C"):
        rr = [r for r in played if r["role"] == role and tot[(r["season"], r["player_id"])][0] / tot[(r["season"], r["player_id"])][1] < 15]
        repl[role] = sum(r["gs"] for r in rr) / max(1e-9, sum(r["minutes"] for r in rr))
    best = None
    for hl in half_lives:
        for k in ks:
            e = _nba_pass(rows, k, hl, role_rate, 0)
            if best is None or e < best[0]:
                best = (e, k, hl)
    pm = [r["pm"] / r["minutes"] for r in played if r["minutes"] >= 10]
    mean_pm = sum(pm) / len(pm)
    var_pm = sum((x - mean_pm) ** 2 for x in pm) / len(pm)
    return dict(k_minutes=best[1], half_life_games=best[2], role_rate=role_rate, replacement_rate=repl,
                k_pm_minutes=2000.0, pm_noise_var=var_pm, dev_mse=best[0],
                note="k_pm fixed large (heavy shrinkage) by design, not tuned")


class NBAValuer:
    """Rolls player state forward through box scores and answers team snapshots before a time."""

    def __init__(self, params, rows):
        self.p = params
        self.rows = rows
        self.st = Rolling(params["half_life_games"])
        self.i = 0
        self.last_team = {}                   # team -> list of (date, set(player ids)) recent games
        self.roster = {}                      # team -> {pid: last date seen}
        self.info = {}

    def advance(self, before_iso):
        """Apply every game that started strictly before `before_iso`."""
        while self.i < len(self.rows) and self.rows[self.i]["date"] < before_iso:
            r = self.rows[self.i]
            self.i += 1
            self.info[r["player_id"]] = (r["name"], r["role"])
            self.roster.setdefault(r["team"], {})[r["player_id"]] = r["date"]
            if r["dnp"] or r["minutes"] <= 0:
                self.st.skip(r["player_id"])
            else:
                self.st.add(r["player_id"], r["minutes"], r["gs"], r["minutes"], r["pm"])

    def value(self, pid):
        p = self.p
        u, n, d, x, g = self.st.get(pid)
        name, role = self.info.get(pid, (None, "F"))
        if d <= 0:
            return dict(player_id=pid, name=name, role=role, exp_minutes=0.0, value=0.0, uncertainty=1.0, pm_rate=0.0, games=g)
        rate, unc = shrunk(n, d, p["role_rate"][role], p["k_minutes"])
        w = 1 - self.st.decay
        exp_min = u * w / (1 - self.st.decay ** max(g, 1))      # EW mean minutes per team game
        pm_rate, _ = shrunk(x, d, 0.0, p["k_pm_minutes"])
        return dict(player_id=pid, name=name, role=role, exp_minutes=round(exp_min, 2),
                    value=round(exp_min * (rate - p["replacement_rate"][role]), 3),
                    uncertainty=round(unc, 4), pm_rate=round(pm_rate, 5), games=g)

    def team(self, team, before_iso, recent_days=30):
        """Values of players seen with `team` in the last `recent_days` before the time."""
        self.advance(before_iso)
        cut = datetime.fromisoformat(before_iso).timestamp() - recent_days * 86400
        return {pid: self.value(pid) for pid, last in self.roster.get(team, {}).items()
                if datetime.fromisoformat(last).timestamp() >= cut}


# ====================================================================== NFL
def load_nfl_stats(stats_dir, seasons):
    """QB/RB/WR/TE weekly rows: opportunities and EPA."""
    from ingest import canon_team
    out = []
    for s in seasons:
        p = os.path.join(stats_dir, f"stats_player_week_{s}.csv")
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                role = NFL_ROLE.get((r.get("position") or "").upper())
                if role not in NFL_SKILL:
                    continue
                f = lambda k: float(r.get(k) or 0)  # noqa: E731
                if role == "QB":
                    opp = f("attempts") + f("sacks_suffered") + f("carries")
                    epa = f("passing_epa") + f("rushing_epa")
                else:
                    opp = f("carries") + f("targets")
                    epa = f("rushing_epa") + f("receiving_epa")
                if opp <= 0:
                    continue
                out.append(dict(season=int(r["season"]), week=int(r["week"]), team=canon_team(r["team"]),
                                player_id=r["player_id"], name=r.get("player_display_name"), role=role,
                                opp=opp, epa=epa))
    out.sort(key=lambda x: (x["season"], x["week"], x["team"], x["player_id"]))
    return out


def load_depth_charts(depth_dir, seasons):
    """{(season, team): [(available_from, {gsis: role})]}, starters only (first on the chart).
    Weekly charts (to 2024) are treated as known from the NEXT week; dated charts (2025+) from their
    timestamp."""
    from ingest import canon_team
    out = {}
    for s in seasons:
        p = os.path.join(depth_dir, f"depth_charts_{s}.csv")
        if not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8") as fh:
            rdr = csv.DictReader(fh)
            if "dt" in rdr.fieldnames:
                snaps = {}
                for r in rdr:
                    if r.get("pos_rank") != "1":
                        continue
                    role = NFL_ROLE.get((r.get("pos_abb") or "").upper())
                    if role is None or not r.get("gsis_id"):
                        continue
                    snaps.setdefault((canon_team(r["team"]), r["dt"]), {})[r["gsis_id"]] = role
                for (t, dt), m in snaps.items():
                    out.setdefault((s, t), []).append((("dt", dt), m))
            else:
                weeks = {}
                for r in rdr:
                    if r.get("depth_team") != "1" or r.get("formation") not in ("Offense", "Defense") \
                            or not (r.get("week") or "").isdigit():
                        continue
                    role = NFL_ROLE.get((r.get("depth_position") or r.get("position") or "").upper())
                    if role is None or not r.get("gsis_id"):
                        continue
                    weeks.setdefault((canon_team(r["club_code"]), int(r["week"])), {})[r["gsis_id"]] = role
                for (t, w), m in weeks.items():
                    out.setdefault((s, t), []).append((("week", w + 1), m))     # usable from the next week
    for v in out.values():
        v.sort(key=lambda x: (x[0][0], x[0][1]))
    return out


def starters_before(depth, season, team, week, kickoff_iso):
    """Latest starter map known before the game: weekly chart from an earlier week, or a dated
    chart with timestamp before kickoff."""
    best = None
    for (kind, when), m in depth.get((season, team), []):
        if kind == "week" and when <= week:
            best = m
        elif kind == "dt" and when.replace("Z", "+00:00") < kickoff_iso:
            best = m
    return best


def _nfl_pass(rows, ks, half_life, role_q, record=None):
    st, err, wsum = Rolling(half_life), 0.0, 0.0
    weeks = {}
    for r in rows:
        weeks.setdefault((r["season"], r["week"]), []).append(r)
    for key in sorted(weeks):
        grp = weeks[key]
        for r in grp:
            u, n, d, x, g = st.get(r["player_id"])
            if record:
                record(r, (u, n, d, x, g))
            if d > 0:
                pred, _ = shrunk(n, d, role_q[r["role"]], ks[r["role"]])
                err += r["opp"] * (r["epa"] / r["opp"] - pred) ** 2
                wsum += r["opp"]
        for r in grp:
            st.add(r["player_id"], r["opp"], r["epa"], r["opp"])
    return err / wsum if wsum else float("inf")


def fit_nfl(rows, injury_play_rows=None, dev=NFL_DEV, ks=(10, 25, 50, 100, 200, 400), half_lives=(4, 8, 16, 32, 64)):
    """Fit NFL valuation parameters on development seasons only (refuses other rows).
    injury_play_rows: [{season, status, played}] for P(plays | status), also dev-only."""
    require_dev(rows, dev, "fit_nfl")
    role_q, repl = {}, {}
    by_tg = {}
    for r in rows:
        by_tg.setdefault((r["season"], r["week"], r["team"], r["role"]), []).append(r)
    pool = {role: [0.0, 0.0] for role in NFL_SKILL}
    for (s, w, t, role), g in by_tg.items():
        for r in sorted(g, key=lambda x: -x["opp"])[NFL_TOP[role]:]:
            pool[role][0] += r["epa"]
            pool[role][1] += r["opp"]
    for role in NFL_SKILL:
        rr = [r for r in rows if r["role"] == role]
        role_q[role] = sum(r["epa"] for r in rr) / sum(r["opp"] for r in rr)
        repl[role] = pool[role][0] / max(1e-9, pool[role][1])
    best = None
    for hl in half_lives:
        for k in ks:
            e = _nfl_pass(rows, {role: k for role in NFL_SKILL}, hl, role_q)
            if best is None or e < best[0]:
                best = (e, k, hl)
    out = dict(k_opp=best[1], half_life_games=best[2], role_epa=role_q, replacement_epa=repl, dev_mse=best[0])
    if injury_play_rows is not None:
        require_dev(injury_play_rows, dev, "fit_nfl P(plays|status)")
        out["p_plays_given_status"] = p_plays_given_status(injury_play_rows)
    return out


def p_plays_given_status(rows, prior_n=20):
    """Share of listed players who played, per status, shrunk toward a neutral 0.5 with prior_n."""
    agg = {}
    for r in rows:
        a = agg.setdefault(r["status"], [0, 0])
        a[0] += int(r["played"])
        a[1] += 1
    return {s: dict(p=round((a[0] + prior_n * 0.5) / (a[1] + prior_n), 4), n=a[1]) for s, a in sorted(agg.items())}


class NFLValuer:
    def __init__(self, params, rows, depth):
        self.p, self.rows, self.depth = params, rows, depth
        self.st = Rolling(params["half_life_games"])
        self.i = 0
        self.team_players = {}
        self.info = {}

    def advance(self, season, week):
        """Apply every stat row from weeks before (season, week)."""
        while self.i < len(self.rows) and (self.rows[self.i]["season"], self.rows[self.i]["week"]) < (season, week):
            r = self.rows[self.i]
            self.i += 1
            self.info[r["player_id"]] = (r["name"], r["role"])
            self.team_players.setdefault(r["team"], {})[r["player_id"]] = (r["season"], r["week"])
            self.st.add(r["player_id"], r["opp"], r["epa"], r["opp"])

    def value(self, pid, role=None):
        p = self.p
        name, role0 = self.info.get(pid, (None, role))
        role = role or role0
        if role in NFL_LINE:
            return dict(player_id=pid, name=name, role=role, exp_opp=None, value=1.0, uncertainty=0.0, games=None)
        u, n, d, x, g = self.st.get(pid)
        if d <= 0 or role not in NFL_SKILL:
            return dict(player_id=pid, name=name, role=role, exp_opp=0.0, value=0.0, uncertainty=1.0, games=g)
        q, unc = shrunk(n, d, p["role_epa"][role], p["k_opp"])
        exp_opp = u * (1 - self.st.decay) / (1 - self.st.decay ** max(g, 1))
        return dict(player_id=pid, name=name, role=role, exp_opp=round(exp_opp, 2),
                    value=round(exp_opp * (q - p["replacement_epa"][role]), 3), uncertainty=round(unc, 4), games=g)

    def team(self, team, season, week, kickoff_iso, recent_weeks=4):
        """Skill players seen with the team in recent weeks plus line/defence starters from the
        latest depth chart known before the game."""
        self.advance(season, week)
        out = {}
        for pid, (s, w) in self.team_players.get(team, {}).items():
            if (season - s) * 18 + (week - w) <= recent_weeks:
                out[pid] = self.value(pid)
        starters = starters_before(self.depth, season, team, week, kickoff_iso) or {}
        for pid, role in starters.items():
            if role in NFL_LINE:
                out[pid] = self.value(pid, role)
            elif pid in out:
                out[pid]["starter"] = True
        return out, bool(starters)


# ------------------------------------------------------------------ P(plays | status) inputs (NFL)
def _norm(name):
    import re
    n = re.sub(r"[^a-z ]", "", (name or "").lower().replace(".", ""))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def nfl_play_rows(conn, snaps_dir, seasons):
    """[{season, status, played}] for injury-listed players, from snap counts (2013+). Only players
    whose name appears somewhere in that season's snap file are used, so a name mismatch is not
    mistaken for 'did not play'."""
    from ingest import canon_team
    out = []
    for s in seasons:
        p = os.path.join(snaps_dir, f"snap_counts_{s}.csv")
        if not os.path.exists(p) or os.path.getsize(p) < 1000:
            continue
        played, known = set(), set()
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                key = (canon_team(r["team"]), _norm(r["player"]))
                known.add(key)
                tot = sum(float(r.get(k) or 0) for k in ("offense_snaps", "defense_snaps", "st_snaps"))
                if tot > 0:
                    played.add((int(r["week"]),) + key)
        for o in conn.execute("SELECT team, player_name, status, for_week FROM injury_observations WHERE sport='nfl' "
                              "AND for_week LIKE ? AND time_quality != 'unreliable'", (f"{s}_%",)):
            key = (o["team"], _norm(o["player_name"]))
            if key not in known:
                continue
            w = int(o["for_week"].split("_")[1])
            out.append(dict(season=s, status=o["status"], played=(w,) + key in played))
    return out


def main(argv=None):
    import argparse
    import db
    ap = argparse.ArgumentParser(description="Fit and freeze player-valuation parameters on development seasons")
    ap.add_argument("cmd", choices=["fit"])
    ap.add_argument("sport", choices=["nfl", "nba"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--inj-dir", default="data_cache/nfl_inj", help="depth charts and snap counts")
    ap.add_argument("--box-dir", default="data_cache/nfl_stats/nba")
    ap.add_argument("--out-dir", default="params")
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    if a.sport == "nfl":
        rows = load_nfl_stats(a.stats_dir, range(NFL_DEV[0], NFL_DEV[1] + 1))
        conn = db.connect(a.db)
        try:
            play = nfl_play_rows(conn, a.inj_dir, range(NFL_DEV[0], NFL_DEV[1] + 1))
        finally:
            conn.close()
        params = fit_nfl(rows, play)
        h = data_hash(rows, ("season", "week", "player_id", "opp", "epa")) + ":" + data_hash(play, ("season", "status", "played"))
        doc = save_params(os.path.join(a.out_dir, "nfl_player_value.json"), "nfl", params, NFL_DEV, NFL_TEST_FROM, h)
    else:
        paths = [os.path.join(a.box_dir, f"player_box_{y}.csv") for y in range(NBA_DEV[0], NBA_DEV[1] + 1)]
        rows = load_nba_boxes(paths)
        params = fit_nba(rows)
        doc = save_params(os.path.join(a.out_dir, "nba_player_value.json"), "nba", params, NBA_DEV, NBA_TEST_FROM,
                          data_hash(rows, ("date", "player_id", "minutes", "gs", "pm")))
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
