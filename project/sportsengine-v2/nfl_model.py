"""NFL model v2: margin rating + EPA ratings + starting-QB value + rest, combined by a logistic
regression that is refitted walk-forward (each season is predicted by weights fitted only on
earlier seasons). Research only: produces probabilities, never places or suggests bets.

Leakage rules (same as models.walk_forward)
- Every feature for a game is built from results whose availability time (kickoff + 4h) is at or
  before that game's kickoff.
- The market line is NEVER a model input. It is used only as a comparison in edge_report.py.
- Hyperparameters (DEFAULTS) were chosen on development seasons 2003-2013 only; 2014+ is the
  held-out test period (see edge_report.py / RESULTS.md).

ASSUMPTION: the starting QB listed in nflverse games.csv is treated as known before kickoff. That
is usually true (starters are announced; inactives come out 90 min before kickoff) but late
scratches exist, so the QB feature is slightly optimistic.
"""
import csv
import glob
import heapq
import math
import os

from db import utc
from ingest import canon_team

# Chosen by coordinate descent on log loss over dev seasons 2005-2013 ONLY (scripts/tune_nfl.py).
# Tuning moved dev log loss 0.6179 -> 0.6165: small, i.e. the gains come from features, not tuning.
DEFAULTS = dict(
    k_margin=0.06,          # margin rating step per point of error
    hfa=2.6,                # home-field advantage in points used in margin updates
    regress=0.50,           # between-season regression of ratings toward 0
    epa_alpha=0.15,         # EW weight of the newest game in team EPA ratings
    epa_regress=0.40,       # between-season regression of EPA ratings
    qb_alpha=0.10,          # EW weight of newest game in QB value
    qb_prior_plays=150,     # shrinkage of QB value toward replacement level (in plays)
    qb_replacement=-0.20,   # EPA/play of a replacement-level QB (prior for unknown QBs)
)
FEATURES = ["margin", "epa", "qb", "qb_change", "rest", "home"]


# ---------------------------------------------------------------- player stats
def load_player_stats(stats_dir):
    """Team offensive EPA and QB EPA per game from nflverse stats_player_week_YYYY.csv files.
    Returns (team_game, qb_game): team_game[(game_id, team)] = offensive EPA (passing + rushing; receiving
    EPA duplicates passing so it is excluded); qb_game[(game_id, player_id)] = (epa, plays)."""
    team_game, qb_game = {}, {}
    for path in sorted(glob.glob(os.path.join(stats_dir, "stats_player_week_*.csv"))):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                gid, team = r.get("game_id"), canon_team(r.get("team"))
                if not gid or not team:
                    continue
                pe, re_ = _f(r.get("passing_epa")), _f(r.get("rushing_epa"))
                team_game[(gid, team)] = team_game.get((gid, team), 0.0) + pe + re_
                if r.get("position") == "QB":
                    plays = _f(r.get("attempts")) + _f(r.get("sacks_suffered")) + _f(r.get("carries"))
                    if plays > 0:
                        e, p = qb_game.get((gid, r["player_id"]), (0.0, 0.0))
                        qb_game[(gid, r["player_id"])] = (e + pe + re_, p + plays)
    return team_game, qb_game


def _f(x):
    try:
        v = float(x)
        return 0.0 if math.isnan(v) else v
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- rating state
class NFLState:
    def __init__(self, team_game, qb_game, **p):
        self.p = {**DEFAULTS, **p}
        self.tg, self.qg = team_game, qb_game
        self.m, self.off, self.dfn = {}, {}, {}
        self.qb = {}            # player_id -> [ew_epa_sum, ew_plays]
        self.team_qb = {}       # team -> EW average QB value of its recent starters
        self.n = {}

    def qb_value(self, pid):
        if not pid or pid not in self.qb:
            return self.p["qb_replacement"]
        e, pl = self.qb[pid]
        k = self.p["qb_prior_plays"]
        return (e + k * self.p["qb_replacement"]) / (pl + k)

    def features(self, g):
        d, h, a = g.get("details") or {}, g["home"], g["away"]
        qh, qa = self.qb_value(d.get("home_qb_id")), self.qb_value(d.get("away_qb_id"))
        rest = max(-7.0, min(7.0, (d.get("home_rest") or 7) - (d.get("away_rest") or 7)))
        return dict(
            margin=self.m.get(h, 0.0) - self.m.get(a, 0.0),
            epa=(self.off.get(h, 0.0) - self.dfn.get(h, 0.0)) - (self.off.get(a, 0.0) - self.dfn.get(a, 0.0)),
            qb=qh - qa,
            qb_change=(qh - self.team_qb.get(h, qh)) - (qa - self.team_qb.get(a, qa)),
            rest=rest,
            home=0.0 if g.get("neutral") else 1.0)

    def update(self, g):
        p, d, h, a = self.p, g.get("details") or {}, g["home"], g["away"]
        if g.get("home_score") is not None:
            pred = self.m.get(h, 0.0) - self.m.get(a, 0.0) + (0.0 if g.get("neutral") else p["hfa"])
            err = max(-28.0, min(28.0, (g["home_score"] - g["away_score"]) - pred))   # cap blowouts
            self.m[h] = self.m.get(h, 0.0) + p["k_margin"] * err
            self.m[a] = self.m.get(a, 0.0) - p["k_margin"] * err
        gid = g.get("source_game_id")
        eh, ea = self.tg.get((gid, h)), self.tg.get((gid, a))
        if eh is not None and ea is not None:
            al = p["epa_alpha"]
            for t, o, dd in ((h, eh, ea), (a, ea, eh)):
                self.off[t] = (1 - al) * self.off.get(t, 0.0) + al * o
                self.dfn[t] = (1 - al) * self.dfn.get(t, 0.0) + al * dd
        for side, team in (("home_qb_id", h), ("away_qb_id", a)):
            pid = d.get(side)
            if not pid:
                continue
            if (gid, pid) in self.qg:
                e, pl = self.qg[(gid, pid)]
                s = self.qb.get(pid, [0.0, 0.0])
                decay = 1 - p["qb_alpha"]
                self.qb[pid] = [s[0] * decay + e, s[1] * decay + pl]
            v = self.qb_value(pid)
            self.team_qb[team] = 0.8 * self.team_qb.get(team, v) + 0.2 * v
        for t in (h, a):
            self.n[t] = self.n.get(t, 0) + 1

    def new_season(self):
        g, ge = self.p["regress"], self.p["epa_regress"]
        self.m = {t: v * (1 - g) for t, v in self.m.items()}
        self.off = {t: v * (1 - ge) for t, v in self.off.items()}
        self.dfn = {t: v * (1 - ge) for t, v in self.dfn.items()}


def build_features(games, team_game, qb_game, **params):
    """One chronological pass. Returns [(game, feature_dict, min_prior_games)] with every feature
    computed strictly from results available before that game's kickoff."""
    st = NFLState(team_game, qb_game, **params)
    out, pending, seq, last = [], [], 0, None
    for g in sorted(games, key=lambda x: (utc(x["date"]), x["id"])):
        g.setdefault("source_game_id", g["id"].split(":", 1)[-1])
        t0 = utc(g["date"])
        while pending and pending[0][0] <= t0:
            st.update(heapq.heappop(pending)[2])
        if last is not None and g.get("season") != last:
            st.new_season()
        last = g.get("season")
        out.append((g, st.features(g), min(st.n.get(g["home"], 0), st.n.get(g["away"], 0))))
        if g.get("home_won") is None and g.get("home_score") is None:
            continue                     # unplayed (upcoming) game: predicted, never learned from
        heapq.heappush(pending, (utc(g["avail"]), seq, g))
        seq += 1
    return out


# ---------------------------------------------------------------- logistic regression (stdlib)
def fit_logistic(X, y, l2=1.0, iters=25):
    """Newton-Raphson logistic regression with an L2 penalty (intercept unpenalised). X rows include
    a leading 1.0. Small and deterministic; fine for a handful of features."""
    k = len(X[0])
    w = [0.0] * k
    for _ in range(iters):
        g = [0.0] * k
        H = [[0.0] * k for _ in range(k)]
        for x, t in zip(X, y):
            z = sum(a * b for a, b in zip(w, x))
            pr = 1 / (1 + math.exp(-max(-30, min(30, z))))
            r = pr * (1 - pr)
            for i in range(k):
                g[i] += (pr - t) * x[i]
                xi = x[i] * r
                Hi = H[i]
                for j in range(k):
                    Hi[j] += xi * x[j]
        for i in range(1, k):
            g[i] += l2 * w[i]
            H[i][i] += l2
        step = _solve(H, g)
        w = [a - b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return w


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[piv] = M[piv], M[c]
        if abs(M[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * b for a, b in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] if abs(M[i][i]) > 1e-12 else 0.0 for i in range(n)]


def sigmoid(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def walk_forward_predict(rows, first_season, train_from=2002, features=FEATURES, min_prior=10, l2=1.0):
    """For each season >= first_season, fit weights on seasons [train_from, season-1] and predict
    that season. Returns [(game, p_home, weights)] for scorable games (both teams >= min_prior)."""
    seasons = sorted({g["season"] for g, _, _ in rows if g["season"] >= first_season})
    out = []
    for s in seasons:
        tr = [(f, g["home_won"]) for g, f, n in rows if train_from <= g["season"] < s and n >= min_prior]
        w = fit_logistic([[1.0] + [f[k] for k in features] for f, _ in tr], [t for _, t in tr], l2=l2)
        for g, f, n in rows:
            if g["season"] == s and n >= min_prior:
                out.append((g, sigmoid(w[0] + sum(wi * f[k] for wi, k in zip(w[1:], features))), w))
    return out


def fit_current(rows, train_from=2002, features=FEATURES, min_prior=10, l2=1.0):
    """Weights fitted on EVERY game with a result so far (used to predict upcoming games). This is
    the adaptive step: each new batch of results moves both the ratings and these weights."""
    tr = [(f, g["home_won"]) for g, f, n in rows
          if g.get("home_won") is not None and g["season"] >= train_from and n >= min_prior]
    return fit_logistic([[1.0] + [f[k] for k in features] for f, _ in tr], [t for _, t in tr], l2=l2)


def predict_with(w, f, features=FEATURES):
    return sigmoid(w[0] + sum(wi * f[k] for wi, k in zip(w[1:], features)))
