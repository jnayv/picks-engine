"""Confidence and data-completeness gate for picks and props. Paper-only research; places nothing.

Every signal (a game lean or a player projection) gets exactly one tier, with the reasons written out:

  NO_BET         The inputs are incomplete or unsettled, or the market is not modelled at all. The number
                 should not be acted on. Examples: starting QB not projected, a cluster of questionable
                 players on one team, the player's own status unsettled, touchdown markets.
  RESEARCH_ONLY  The inputs are complete, but nothing shows the signal is better than the market price.
                 Track it and grade it; do not treat it as an edge. Today EVERY complete signal lands here:
                 the control model has trailed the closing market since 2019, and no prop forecast has
                 ever been graded against prop lines.
  QUALIFIED      Complete inputs AND a statistically credible track record for that kind of signal (see
                 `track_record`). Reachable only through evidence, never by setting a flag by hand.

Unmodelled markets are refused: `gate_prop` returns NO_BET with no number for them (TDs, first scorer,
longest reception, ...). The gate never edits a probability or projection; it only labels them.

New code path. The frozen control (picks.py, props.py, nfl_model.py, feedback.py, staking.py) is unchanged
and does not import this module.
"""
NO_BET, RESEARCH_ONLY, QUALIFIED = "NO_BET", "RESEARCH_ONLY", "QUALIFIED"
TIERS = (NO_BET, RESEARCH_ONLY, QUALIFIED)

# What the engine actually projects. Anything else is refused.
MODELLED = {
    "nfl": {"winner", "passing_yards", "rushing_yards", "receiving_yards", "receptions"},
    "nba": {"winner", "points", "rebounds", "assists"},
}
THRESHOLDS = dict(
    questionable_cluster=3,     # this many questionable/doubtful players on one team = injury picture unsettled
    min_history=10,             # games of model history per team (picks.py low_history uses the same 10)
    min_model_market_gap=0.03,
    large_market_gap=0.10,      # model this far above the market: more likely model error (2014-2026 blend ~95% market)  # lean probability minus market probability below this = no edge vs market
    thin_lean=0.08,             # lean probability under 0.5 + this = coin-flip territory
    max_injury_boost=0.25,      # a projection raised by more than 25% from teammates' absences is fragile
    min_prop_games=4,           # props.MIN_GAMES
)
UNSETTLED = {"questionable", "doubtful", "game-time decision", "gtd", "day-to-day", "unknown"}
OUT = {"out", "ir", "inactive", "suspended", "pup", "nfi"}
# Props whose value depends on the team's starting QB.
QB_DEPENDENT = {"passing_yards", "receiving_yards", "receptions"}


def market_modelled(sport, market):
    """True only for markets the engine projects (exact whitelist). Anything else, including every
    touchdown, scorer, combo or alternate market, is refused."""
    return (market or "").strip().lower() in MODELLED.get((sport or "").lower(), set())


def _norm_status(s):
    return (s or "").strip().lower()


def _result(tier, reasons, flags, **extra):
    return dict(tier=tier, reasons=reasons, flags=sorted(set(flags)), **extra)


def _tier(no_bet, research, validated):
    if no_bet:
        return NO_BET
    if research or not validated:
        return RESEARCH_ONLY
    return QUALIFIED


def gate_game(sig, validated=False, th=None):
    """sig: dict with
         sport, market ('winner'), p_lean (model win prob of the lean side, 0.5-1),
         p_market_lean (de-vigged market prob of the same side, optional),
         qb_known {team: bool} (NFL: starting QB named AND projected), injury_report {team: bool} (report seen),
         unsettled {team: count of questionable/doubtful players}, unsettled_key {team: [positions]},
         low_history (bool), patterns_applied (bool: feedback.adjust moved the number).
       validated: result of track_record(...)['qualified'] for this kind of signal.
    """
    t = {**THRESHOLDS, **(th or {})}
    sport = (sig.get("sport") or "").lower()
    no_bet, research, flags = [], [], []
    if not market_modelled(sport, sig.get("market", "winner")):
        no_bet.append(f"market '{sig.get('market')}' is not modelled")
        flags.append("unmodelled_market")
        return _result(NO_BET, no_bet, flags)
    p = sig.get("p_lean")
    if p is None:
        return _result(NO_BET, ["no model probability"], ["no_probability"])
    for team, known in (sig.get("qb_known") or {}).items():
        if sport == "nfl" and not known:
            no_bet.append(f"{team}: starting QB not named or not projected")
            flags.append("qb_missing")
    for team, seen in (sig.get("injury_report") or {}).items():
        if not seen:
            no_bet.append(f"{team}: no injury report seen (availability unknown)")
            flags.append("injury_report_missing")
    for team, n in (sig.get("unsettled") or {}).items():
        if n >= t["questionable_cluster"]:
            no_bet.append(f"{team}: {n} questionable/doubtful players (cluster of {t['questionable_cluster']}+)")
            flags.append("questionable_cluster")
    for team, pos in (sig.get("unsettled_key") or {}).items():
        if any(x.upper() == "QB" for x in pos):
            no_bet.append(f"{team}: QB questionable")
            flags.append("qb_unsettled")
    if sig.get("low_history"):
        no_bet.append(f"fewer than {t['min_history']} games of model history")
        flags.append("low_history")
    if p < 0.5 + t["thin_lean"]:
        research.append(f"thin lean ({p:.0%}): close to a coin flip")
        flags.append("thin_lean")
    pm = sig.get("p_market_lean")
    if pm is None:
        research.append("no market price to compare against")
        flags.append("no_market")
    elif p - pm < t["min_model_market_gap"]:
        research.append(f"model {p:.0%} vs market {pm:.0%}: gap {p - pm:+.1%} is below "
                        f"{t['min_model_market_gap']:.0%}, so no edge over the price")
        flags.append("no_edge_vs_market")
    elif p - pm >= t["large_market_gap"]:
        research.append(f"model {p:.0%} vs market {pm:.0%}: a {p - pm:.0%} gap is more often model error than edge "
                        "(the 2014-2026 model/market blend puts ~95% of its weight on the market)")
        flags.append("large_market_gap")
    if sig.get("patterns_applied"):
        flags.append("feedback_adjusted")          # tracked; feedback adjustments are not yet graded as their own forecast
    if not validated:
        research.append("no credible track record vs the market for this kind of pick")
        flags.append("unvalidated")
    return _result(_tier(no_bet, research, validated), no_bet + research, flags)


def gate_prop(sig, validated=False, th=None):
    """sig: dict with
         sport, stat, proj (None if not projected), games (n behind the projection),
         status (player's own injury status or None), team_unsettled (count on his team),
         team_qb_known (bool, NFL), injury_boost (fractional increase from teammates' absences, e.g. 0.4),
         has_line (bool, a line was supplied).
       Unmodelled stats return NO_BET with proj removed."""
    t = {**THRESHOLDS, **(th or {})}
    sport, stat = (sig.get("sport") or "").lower(), (sig.get("stat") or "").lower()
    if not market_modelled(sport, stat):
        return _result(NO_BET, [f"'{sig.get('stat')}' is not modelled: no projection is given"],
                       ["unmodelled_market"], proj=None)
    no_bet, research, flags = [], [], []
    if sig.get("proj") is None:
        no_bet.append("player not projected (too little history or not a recent regular)")
        flags.append("not_projected")
    elif (sig.get("games") or 0) < t["min_prop_games"]:
        no_bet.append(f"projection rests on {sig.get('games')} games")
        flags.append("thin_history")
    st = _norm_status(sig.get("status"))
    if st in OUT:
        no_bet.append(f"player listed {st}")
        flags.append("player_out")
    elif st in UNSETTLED:
        no_bet.append(f"player's own status unsettled ({st})")
        flags.append("player_unsettled")
    if (sig.get("team_unsettled") or 0) >= t["questionable_cluster"]:
        no_bet.append(f"{sig['team_unsettled']} questionable/doubtful teammates: usage picture unsettled")
        flags.append("questionable_cluster")
    if sport == "nfl" and stat in QB_DEPENDENT and sig.get("team_qb_known") is False:
        no_bet.append("team's starting QB not projected; passing and receiving numbers depend on him")
        flags.append("qb_missing")
    boost = sig.get("injury_boost") or 0.0
    if boost > t["max_injury_boost"]:
        research.append(f"projection raised {boost:.0%} by teammates' absences (backup credit is uncertain)")
        flags.append("injury_boosted")
    if not sig.get("has_line"):
        flags.append("no_line")
    if not validated:
        research.append("no graded record against prop lines: no measured edge")
        flags.append("unvalidated")
    return _result(_tier(no_bet, research, validated), no_bet + research, flags)


def track_record(p_model, p_market, outcomes, min_n=200):
    """Evidence check for QUALIFIED. A kind of signal qualifies only when, on at least `min_n` graded
    forecasts made before the event, the model's Brier score beats the market's with a 95% paired
    bootstrap interval entirely below zero (metrics.promotion_decision, unchanged)."""
    from metrics import promotion_decision
    rows = [(a, b, y) for a, b, y in zip(p_model, p_market, outcomes) if a is not None and b is not None]
    if len(rows) < min_n:
        return dict(qualified=False, n=len(rows), reason=f"{len(rows)} graded forecasts with a market price; need {min_n}")
    d = promotion_decision([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], min_n=min_n)
    return dict(qualified=bool(d["promote"]), n=len(rows), reason=d["reason"], ci95=d.get("ci95"))
