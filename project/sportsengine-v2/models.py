"""Sport-specific Elo baselines. These are baselines, not finished sport models."""
import heapq

from db import utc

SPORT_PARAMS = {  # k, home advantage (Elo pts), between-season regression to mean
    "nba": dict(k=20.0, home=100.0, regress=0.25, init=1500.0, surface_weight=0.0),
    "nfl": dict(k=20.0, home=48.0, regress=0.33, init=1500.0, surface_weight=0.0),
    "tennis": dict(k=32.0, home=0.0, regress=0.0, init=1500.0, surface_weight=0.5),
}


class EloModel:
    def __init__(self, sport, **overrides):
        self.sport = sport
        self.p = {**SPORT_PARAMS[sport], **overrides}
        self.r, self.rs, self.n = {}, {}, {}

    def _g(self, d, k):
        return d.get(k, self.p["init"])

    def rating(self, team, surface=None):
        base, w = self._g(self.r, team), self.p["surface_weight"]
        if surface and w:
            return (1 - w) * base + w * self._g(self.rs, (team, surface))
        return base

    def predict(self, home, away, surface=None, neutral=False):
        ha = 0.0 if neutral else self.p["home"]
        d = self.rating(home, surface) - self.rating(away, surface) + ha
        return 1.0 / (1.0 + 10 ** (-d / 400.0))

    def update(self, home, away, home_won, surface=None, neutral=False):
        delta = self.p["k"] * (home_won - self.predict(home, away, surface, neutral))  # uses PRE-game ratings
        self.r[home] = self._g(self.r, home) + delta
        self.r[away] = self._g(self.r, away) - delta
        if surface and self.p["surface_weight"]:
            self.rs[(home, surface)] = self._g(self.rs, (home, surface)) + delta
            self.rs[(away, surface)] = self._g(self.rs, (away, surface)) - delta
        for t in (home, away):
            self.n[t] = self.n.get(t, 0) + 1

    def new_season(self):
        g, init = self.p["regress"], self.p["init"]
        self.r = {t: v + g * (init - v) for t, v in self.r.items()}


def _k(x):
    return utc(x)


def _apply(model, g):
    model.update(g["home"], g["away"], g["home_won"], g.get("surface"), g.get("neutral", False))


def walk_forward(games, model):
    """games: dicts with date, home, away, home_won, optional season/surface/neutral/id and `avail`
    (when the RESULT became knowable). A game is predicted from ratings that contain only results
    with avail <= its start time, so simultaneous games never see each other's outcomes and a game
    cannot learn from one that had not finished. Without `avail`, results apply immediately.
    Returns (date, p_home, home_won, min_prior_games, id) in chronological order."""
    out, last, pending, seq = [], None, [], 0
    order = sorted(games, key=lambda x: (_k(x["date"]), _k(x["avail"]) if x.get("avail") else ""))
    for g in order:
        t0 = _k(g["date"])
        while pending and pending[0][0] <= t0:
            _apply(model, heapq.heappop(pending)[2])
        if last is not None and g.get("season") != last:
            model.new_season()
        last = g.get("season")
        s, nt = g.get("surface"), g.get("neutral", False)
        prior = min(model.n.get(g["home"], 0), model.n.get(g["away"], 0))
        out.append((g["date"], model.predict(g["home"], g["away"], s, nt), g["home_won"], prior, g.get("id")))
        if g.get("avail"):
            heapq.heappush(pending, (_k(g["avail"]), seq, g))
            seq += 1
        else:
            _apply(model, g)
    return out
