"""Learn which kinds of picks win, from graded picks, without chasing small-sample noise.

Every pick is a "lean": the team the model thinks is more likely to win straight up. Each graded lean
is tagged with segments (how confident the model was, favourite or underdog in the market, home or
away, agrees with the market or not, divisional game, part of season). For every segment we compare
the actual hit rate with what the model EXPECTED for those picks (the average win probability it gave).

- A segment that wins more often than expected says the model is underrating that kind of pick;
  one that wins less says it is overrating it.
- A pattern is only TRUSTED when it has at least MIN_N graded picks AND its hit rate differs from the
  expectation by more than chance (95% binomial interval excludes the expectation). Untrusted patterns
  are reported but never change a recommendation.
- Trusted patterns adjust a new pick's win probability by a SHRUNK amount (Bayesian prior worth
  PRIOR_N picks at the model's own expectation), so even a real pattern moves picks only gradually.
- History (2014-2026 walk-forward leans) gives the patterns a starting point; the user's live graded
  picks are added on top every time results are entered.

Caveat worth keeping in mind: hit rate alone is easy to raise by taking big favourites, which pay
little. "Expected" here is the model's own probability, so a segment only shows up as a pattern if it
beats what was already priced into the pick, not merely because favourites win often.
"""
import math

MIN_N = 150
PRIOR_N = 300
Z = 1.96

SEGMENTS = ("confidence", "market_role", "side", "agrees_with_market", "disagreement", "div_game", "season_phase")


def tag(p_lean, lean_is_home, p_mkt_lean=None, div_game=None, week=None, game_type=None):
    """Segment labels for one lean. p_lean: model win prob of the lean team; p_mkt_lean: market's
    (de-vigged) win prob of the lean team, if known."""
    c = p_lean
    t = dict(confidence="50-55%" if c < .55 else "55-60%" if c < .60 else "60-65%" if c < .65 else
             "65-70%" if c < .70 else "70-80%" if c < .80 else "80%+",
             side="home" if lean_is_home else "away")
    if p_mkt_lean is not None:
        t["market_role"] = "favourite" if p_mkt_lean >= .5 else "underdog"
        t["agrees_with_market"] = "yes" if p_mkt_lean >= .5 else "no"
        d = abs(p_lean - p_mkt_lean)
        t["disagreement"] = "<3 pts" if d < .03 else "3-7 pts" if d < .07 else "7+ pts"
    if div_game is not None:
        t["div_game"] = "divisional" if div_game else "non-divisional"
    if game_type and game_type != "REG":
        t["season_phase"] = "playoffs"
    elif week is not None:
        t["season_phase"] = "weeks 1-6" if week <= 6 else "weeks 7-12" if week <= 12 else "weeks 13+"
    return t


def analyze(records, min_n=MIN_N, prior_n=PRIOR_N):
    """records: dicts with p (model prob of lean), hit (0/1), tags (from tag()). Returns
    {segment: {value: stats}} where stats has n, hit_rate, expected, adj, trusted."""
    out = {}
    for seg in SEGMENTS:
        groups = {}
        for r in records:
            v = r["tags"].get(seg)
            if v is not None:
                groups.setdefault(v, []).append(r)
        rows = {}
        for v, g in sorted(groups.items()):
            n = len(g)
            hits = sum(r["hit"] for r in g)
            exp = sum(r["p"] for r in g) / n
            rate = hits / n
            se = math.sqrt(max(exp * (1 - exp), 1e-9) / n)
            trusted = n >= min_n and abs(rate - exp) > Z * se
            shrunk = (hits + prior_n * exp) / (n + prior_n)       # posterior mean hit rate
            rows[v] = dict(n=n, hits=hits, hit_rate=round(rate, 4), expected=round(exp, 4),
                           diff=round(rate - exp, 4), shrunk_rate=round(shrunk, 4),
                           adj=round(shrunk - exp, 4) if trusted else 0.0, trusted=trusted)
        out[seg] = rows
    return out


def adjust(p_lean, tags, patterns):
    """Apply trusted, shrunk pattern adjustments to a new lean's win probability (in logit space,
    averaged over trusted segments so overlapping segments do not stack). Returns (p_adj, reasons)."""
    deltas, reasons = [], []
    for seg, v in tags.items():
        s = patterns.get(seg, {}).get(v)
        if s and s["trusted"] and s["adj"]:
            e = min(max(s["expected"], 1e-3), 1 - 1e-3)
            sh = min(max(s["shrunk_rate"], 1e-3), 1 - 1e-3)
            deltas.append(math.log(sh / (1 - sh)) - math.log(e / (1 - e)))
            reasons.append(f"{seg}={v} ({s['diff']:+.1%} vs expected over {s['n']} picks)")
    if not deltas:
        return p_lean, []
    p = min(max(p_lean, 1e-3), 1 - 1e-3)
    z = math.log(p / (1 - p)) + sum(deltas) / len(deltas)
    return 1 / (1 + math.exp(-z)), reasons


def history_records(conn, stats_dir, test_from=2014):
    """Walk-forward (out-of-sample) leans for past seasons, tagged like live picks."""
    from edge_report import walk_forward_probs
    games, rows, by, v2, blend = walk_forward_probs(conn, stats_dir, test_from)
    recs = []
    for i, p in v2.items():
        g = by[i]
        if g["season"] < test_from:
            continue
        home = p >= 0.5
        pl = p if home else 1 - p
        pm = None if g["mkt"] is None else (g["mkt"] if home else 1 - g["mkt"])
        d = g.get("details") or {}
        recs.append(dict(source="history", p=pl, hit=int((g["home_won"] == 1) == home),
                         tags=tag(pl, home, pm, d.get("div_game"), d.get("week"), None)))
    return recs


def live_records(conn):
    """The user's own graded picks (from picks.py)."""
    import json
    recs = []
    for r in conn.execute("SELECT p.*, r.home_won FROM picks p JOIN results r USING(event_id)"):
        home = r["lean"] == "home"
        pl = r["p_model"] if home else 1 - r["p_model"]
        pm = None if r["p_market"] is None else (r["p_market"] if home else 1 - r["p_market"])
        d = json.loads(r["details"] or "{}")
        recs.append(dict(source="live", p=pl, hit=int((r["home_won"] == 1) == home),
                         tags=tag(pl, home, pm, d.get("div_game"), d.get("week"), d.get("game_type"))))
    return recs


def render(patterns, title):
    lines = [f"== {title} ==  (trusted = at least {MIN_N} picks AND beyond chance; only trusted rows change picks)"]
    for seg, rows in patterns.items():
        if not rows:
            continue
        lines.append(f"-- {seg}")
        for v, s in rows.items():
            mark = "TRUSTED" if s["trusted"] else ("too few picks" if s["n"] < MIN_N else "within chance")
            lines.append(f"   {v:<16} n={s['n']:<5} hit {s['hit_rate']:.1%}  expected {s['expected']:.1%}  "
                         f"diff {s['diff']:+.1%}  {mark}")
    return "\n".join(lines)
