"""Advisory evaluation of picks and props for PrizePicks / Underdog slips and Kalshi contracts.

ADVISORY ONLY (james, 2026-11-26). This module outputs candidate plays, probabilities, edge versus the venue's
break-even or fees, data-completeness flags and a verdict for a person to review. It has no bet, order or
slip placement, no venue API and no network code, and none is planned: there is no execution path, gated or not.

Every evaluated play gets two separate labels:
  verdict     CLEARS_THRESHOLD  EV above the venue's break-even / fees by at least the safety margin
              WEAK_LEAN         priced, but EV below the margin or negative (includes a projection sitting on the line)
              MISSING_DATA      a leg or the contract's inputs are NO_BET in decision_gate (QB missing, status
                                unsettled, questionable cluster, not projected, ...)
              NOT_MODELLED      the market is not modelled (TDs, scorers, combos, ...); no number is given
              ILLIQUID          Kalshi only: spread too wide, book too thin or too much slippage for the size
  confidence  RESEARCH_ONLY     inputs complete but no credible graded track record for this kind of signal
              QUALIFIED         inputs QUALIFIED and the calibration track record and closing-line evidence pass
  A CLEARS_THRESHOLD play with RESEARCH_ONLY confidence means "the math clears the platform's bar if the model is
  right", not "the model has been shown to be right". Today every play is RESEARCH_ONLY at best.

PrizePicks / Underdog (fixed-payout pick'em), priced separately from Kalshi:
  Each leg becomes P(win / lose / void): void = DNP (injury status; 1% late-scratch floor) or a push on a whole-
  number line. The slip is priced with the venue payout table, including reverting to a smaller slip when legs
  are voided and a refund below two live legs. Same-game legs are correlated (Gaussian copula, priors in RHO).
  Output: payout distribution, EV, sd, P(lose entry), break-even leg probability. PAYOUTS are defaults to check
  against the app on the day (pass payouts= when they differ).

Kalshi (binary contracts), priced separately:
  Model probability vs the price actually paid: order book walked for the size (slippage), plus the taker or
  maker fee (FEES formulas, check them), NO priced off the YES bids; wide spreads and thin books flagged.

staking.py is a frozen control file; its Kelly helper is reused for an informational reference fraction only.
picks.py / props.py / prop_eval.py control functions are unchanged.
"""
import itertools
import math
import random
from statistics import NormalDist

import decision_gate as G
import projection_ranges as PR
import staking as S

ADVISORY_ONLY = True                     # there is no execution code in this repository
ND = NormalDist()

CLEARS, WEAK, MISSING, NOT_MODELLED, ILLIQUID = "CLEARS_THRESHOLD", "WEAK_LEAN", "MISSING_DATA", "NOT_MODELLED", "ILLIQUID"
VERDICTS = (CLEARS, WEAK, MISSING, NOT_MODELLED, ILLIQUID)


# ------------------------------------------------------------------ pick'em payout tables (verify in the app)
PAYOUTS = {
    "prizepicks": {
        "power": {2: 3.0, 3: 5.0, 4: 10.0, 5: 20.0, 6: 37.5},
        "flex": {3: {3: 2.25, 2: 1.25}, 4: {4: 5.0, 3: 1.5}, 5: {5: 10.0, 4: 2.0, 3: 0.4},
                 6: {6: 25.0, 5: 2.0, 4: 0.4}},
    },
    "underdog": {
        "power": {2: 3.0, 3: 6.0, 4: 10.0, 5: 20.0},
        "flex": {3: {3: 3.0, 2: 1.0}, 4: {4: 6.0, 3: 1.5}, 5: {5: 10.0, 4: 2.5}},
    },
}
PAYOUT_NOTE = "default multipliers; check the app on the day and pass payouts= when they differ"
LATE_SCRATCH = 0.01        # P(no-show) for a player not on the injury report

# Prior latent correlations between legs (performance, not DNP). Overridable per slip.
RHO = dict(same_player=0.60, qb_and_own_receiver=0.35, same_team_same_group=-0.10, same_team_other=0.05,
           same_game_opponents=0.08, different_games=0.0)
QB_STATS = {"passing_yards"}
REC_STATS = {"receiving_yards", "receptions"}


def payout(venue, kind, n_live, n_win, payouts=None):
    """Multiplier of the entry for a slip with n_live non-voided legs, n_win of them won."""
    t = (payouts or PAYOUTS)[venue]
    if n_live < 2:
        return 1.0                                       # voided down to one leg or none: entry refunded
    if kind == "flex" and n_live in t["flex"]:
        return t["flex"][n_live].get(n_win, 0.0)
    pw = t["power"]
    if n_live not in pw:
        n_live = max(k for k in pw if k <= n_live)
    return pw[n_live] if n_win == n_live else 0.0


def leg_probs(leg):
    """leg: dict(sport, stat, side 'over'/'under', line, proj, sd, pos, status, [p_side]).
    Returns dict(win, lose, void, p_side, p_dnp, p_push). p_side overrides the model's P(over/under)."""
    p_play = PR.p_plays(leg.get("status")) if leg.get("status") else 1 - LATE_SCRATCH
    p_dnp = 1 - p_play
    line, side = float(leg["line"]), leg.get("side", "over")
    if leg.get("p_side") is not None:
        ps, push = float(leg["p_side"]), 0.0
    else:
        p_over = PR.p_over(leg["proj"], leg["sd"], line, leg["stat"], leg.get("pos"))
        push = 0.0
        if line.is_integer():                            # whole-number line: exact hit is a push (leg voided)
            q = PR._q(leg["stat"], leg.get("pos"))
            hi = 1 - PR._cdf_z((line + 0.5 - leg["proj"]) / leg["sd"], q)
            lo = 1 - PR._cdf_z((line - 0.5 - leg["proj"]) / leg["sd"], q)
            push = max(0.0, lo - hi)
            p_over = hi
        ps = p_over if side == "over" else 1 - p_over - push
    win = p_play * ps
    void = p_dnp + p_play * push
    return dict(win=win, lose=max(0.0, 1 - win - void), void=void, p_side=ps, p_dnp=p_dnp, p_push=p_play * push)


def leg_rho(a, b, rho=None):
    r = {**RHO, **(rho or {})}
    if a.get("game") != b.get("game") or not a.get("game"):
        return r["different_games"]
    if a.get("player") == b.get("player"):
        return r["same_player"]
    if a.get("team") != b.get("team"):
        return r["same_game_opponents"]
    sa, sb = a["stat"], b["stat"]
    if (sa in QB_STATS and sb in REC_STATS) or (sb in QB_STATS and sa in REC_STATS):
        return r["qb_and_own_receiver"]
    if PR.GROUP.get(a.get("pos")) == PR.GROUP.get(b.get("pos")) and sa == sb:
        return r["same_team_same_group"]
    return r["same_team_other"]


def _cholesky(m):
    n = len(m)
    L = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = m[i][j] - sum(L[i][k] * L[j][k] for k in range(j))
            if i == j:
                if s <= 1e-12:
                    return None
                L[i][j] = math.sqrt(s)
            else:
                L[i][j] = s / L[j][j]
    return L


def _corr_matrix(legs, rho=None, matrix=None):
    n = len(legs)
    m = matrix or [[1.0 if i == j else leg_rho(legs[i], legs[j], rho) for j in range(n)] for i in range(n)]
    for shrink in (1.0, 0.75, 0.5, 0.25, 0.0):         # keep it a valid correlation matrix
        mm = [[m[i][j] * (shrink if i != j else 1.0) for j in range(n)] for i in range(n)]
        L = _cholesky(mm)
        if L:
            return mm, L
    raise ValueError("could not build a correlation matrix")


def slip_distribution(legs, venue, kind, payouts=None, rho=None, matrix=None, n_sims=40000, seed=11):
    """Distribution of the slip multiplier. Exact enumeration when all correlations are zero, otherwise a
    seeded Monte Carlo with a Gaussian copula on performance (DNP draws independent)."""
    probs = [leg_probs(l) for l in legs]
    mm, L = _corr_matrix(legs, rho, matrix)
    dist = {}
    independent = all(abs(mm[i][j]) < 1e-12 for i in range(len(legs)) for j in range(len(legs)) if i != j)
    if independent:
        for combo in itertools.product(("win", "lose", "void"), repeat=len(legs)):
            p = 1.0
            for o, pr in zip(combo, probs):
                p *= pr[o]
            if p == 0:
                continue
            x = payout(venue, kind, sum(o != "void" for o in combo), combo.count("win"), payouts)
            dist[x] = dist.get(x, 0.0) + p
        return dict(sorted(dist.items())), probs, mm, "exact"
    rng = random.Random(seed)
    n = len(legs)
    for _ in range(n_sims):
        e = [rng.gauss(0, 1) for _ in range(n)]
        z = [sum(L[i][k] * e[k] for k in range(i + 1)) for i in range(n)]
        live = win = 0
        for i, pr in enumerate(probs):
            if rng.random() < pr["p_dnp"]:
                continue
            u = ND.cdf(z[i])                              # high latent = high stat
            p_play = 1 - pr["p_dnp"]
            p_push = pr["p_push"] / p_play if p_play else 0.0
            p_over = pr["p_side"] if legs[i].get("side", "over") == "over" else 1 - pr["p_side"] - p_push
            if 1 - p_over - p_push <= u < 1 - p_over:
                continue                                  # push: voided
            live += 1
            hit_over = u >= 1 - p_over
            win += int(hit_over if legs[i].get("side", "over") == "over" else (u < 1 - p_over - p_push))
        x = payout(venue, kind, live, win, payouts)
        dist[x] = dist.get(x, 0.0) + 1.0 / n_sims
    return dict(sorted(dist.items())), probs, mm, f"monte carlo {n_sims} (seed {seed})"


def growth_fraction(dist, cap):
    """Fraction of bankroll maximising expected log growth for a multi-outcome entry, searched up to cap."""
    best_f, best_g = 0.0, 0.0
    steps = 200
    for i in range(1, steps + 1):
        f = cap * i / steps
        g = sum(p * math.log(max(1 + f * (x - 1), 1e-12)) for x, p in dist.items())
        if g > best_g:
            best_f, best_g = f, g
    return best_f


def break_even_leg(venue, kind, n, payouts=None):
    """Per-leg win probability at which an n-leg slip of independent, never-voided legs breaks even."""
    lo, hi = 0.0, 1.0
    for _ in range(60):
        p = (lo + hi) / 2
        ev = sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) * payout(venue, kind, n, k, payouts) for k in range(n + 1))
        lo, hi = (p, hi) if ev < 1 else (lo, p)
    return round((lo + hi) / 2, 4)


def leg_board(legs, venue, kind="power", n=None, payouts=None, margin=0.02):
    """Per leg, before building a slip: model P(side) vs the per-leg break-even of an n-leg slip on this venue.
    label: CLEARS_THRESHOLD (P beats break-even by margin), WEAK_LEAN, MISSING_DATA or NOT_MODELLED."""
    n = n or max(2, len(legs))
    be = break_even_leg(venue, kind, n, payouts)
    out = []
    for l in legs:
        row = dict(player=l.get("player"), stat=l.get("stat"), side=l.get("side", "over"), line=l.get("line"),
                   proj=l.get("proj"), break_even=be, slip=f"{venue} {n}-pick {kind}")
        if not G.market_modelled(l.get("sport"), l.get("stat")):
            row.update(label=NOT_MODELLED, why="market not modelled")
        elif (l.get("gate") or {}).get("tier") == G.NO_BET:
            row.update(label=MISSING, why="; ".join(l["gate"]["reasons"][:2]))
        else:
            p = leg_probs(l)
            row.update(p_side=round(p["p_side"], 4), p_void=round(p["void"], 4), edge_vs_break_even=round(p["p_side"] - be, 4),
                       label=CLEARS if p["p_side"] >= be + margin else WEAK,
                       why=f"P({row['side']}) {p['p_side']:.1%} vs break-even {be:.1%}")
        out.append(row)
    return out


def evaluate_slip(legs, venue, kind="power", payouts=None, rho=None, matrix=None, evidence=None,
                  risk=None, min_ev=0.05, n_sims=40000):
    """legs: dicts with sport, game, team, player, pos, stat, side, line, proj, sd, status, gate (decision_gate
    result for the projection). Returns the slip's price, risk, verdict and confidence. evidence: see confidence()."""
    venue = venue.lower()
    if venue not in (payouts or PAYOUTS):
        raise ValueError(f"unknown pick'em venue {venue!r}")
    r = {**S.RISK, **(risk or {})}
    unmod = [f"{l.get('player')} {l.get('stat')}: market not modelled" for l in legs
             if not G.market_modelled(l.get("sport"), l.get("stat"))]
    if unmod:
        return dict(venue=venue, kind=kind, verdict=NOT_MODELLED, confidence=G.NO_BET, why=unmod)
    missing = [f"{l.get('player')} {l.get('stat')}: {'; '.join(l['gate']['reasons'][:2])}" for l in legs
               if (l.get("gate") or {}).get("tier") == G.NO_BET]
    if missing:
        return dict(venue=venue, kind=kind, verdict=MISSING, confidence=G.NO_BET, why=missing)
    dist, probs, mm, method = slip_distribution(legs, venue, kind, payouts, rho, matrix, n_sims)
    ev = sum(x * p for x, p in dist.items()) - 1
    var = sum(p * (x - 1 - ev) ** 2 for x, p in dist.items())
    p_loss = sum(p for x, p in dist.items() if x < 1)
    f = r["kelly_fraction"] * growth_fraction(dist, cap=1.0)
    stake_frac = min(r["max_bet"], f)
    out = dict(venue=venue, kind=kind, legs=len(legs), method=method, payout_table=PAYOUT_NOTE if payouts is None else "supplied",
               leg_probs=[{k: round(v, 4) for k, v in p.items()} for p in probs],
               break_even_leg=break_even_leg(venue, kind, len(legs), payouts),
               legs_vs_break_even=leg_board(legs, venue, kind, len(legs), payouts),
               payout_distribution={round(x, 3): round(p, 4) for x, p in dist.items()},
               ev_per_unit=round(ev, 4), sd_per_unit=round(math.sqrt(var), 4), p_lose_entry=round(p_loss, 4),
               max_correlation=round(max([abs(mm[i][j]) for i in range(len(legs)) for j in range(len(legs)) if i != j] or [0]), 2),
               reference_stake_frac=round(stake_frac, 4) if ev > 0 else 0.0)
    gates = [(l.get("gate") or {}).get("tier") for l in legs]
    return _decide(out, ev, min_ev, all(t == G.QUALIFIED for t in gates), evidence,
                   f"slip EV {ev:+.3f} per unit; break-even leg {out['break_even_leg']:.1%}")


# ------------------------------------------------------------------ Kalshi
FEES = dict(taker_rate=0.07, maker_rate=0.0175)
KALSHI_LIMITS = dict(max_spread=0.04, min_depth_contracts=50, max_slippage=0.02)


def kalshi_fee(price, contracts, maker=False, fees=None):
    """Fee in dollars for `contracts` at `price` (0-1): round_up_to_cent(rate x C x P x (1 - P))."""
    f = {**FEES, **(fees or {})}
    rate = f["maker_rate"] if maker else f["taker_rate"]
    return math.ceil(round(rate * contracts * price * (1 - price) * 100, 6)) / 100


def walk_book(levels, contracts):
    """levels: [(price 0-1, size)] best first. Returns (filled, avg_price, worst_price)."""
    filled, cost, worst = 0, 0.0, None
    for price, size in levels:
        take = min(size, contracts - filled)
        if take <= 0:
            break
        filled += take
        cost += take * price
        worst = price
    return filled, (cost / filled if filled else None), worst


def evaluate_kalshi(p_yes, book, contracts, side=None, maker_price=None, fees=None, limits=None, evidence=None,
                    risk=None, min_ev=0.02, gate=None):
    """p_yes: model probability of YES. book: dict(yes_bids=[(p, size)...], yes_asks=[(p, size)...]) best first.
    Taker: buys YES from yes_asks, or NO at 1 - yes_bid. Maker: posts at maker_price (EV shown if filled;
    fills against you are more likely when you are wrong, so maker EV is an upper bound)."""
    lim = {**KALSHI_LIMITS, **(limits or {})}
    r = {**S.RISK, **(risk or {})}
    if gate and "unmodelled_market" in gate.get("flags", []):
        return dict(venue="kalshi", verdict=NOT_MODELLED, confidence=G.NO_BET, why=gate["reasons"])
    if gate and gate.get("tier") == G.NO_BET:
        return dict(venue="kalshi", verdict=MISSING, confidence=G.NO_BET, why=gate["reasons"])
    bids, asks = book.get("yes_bids") or [], book.get("yes_asks") or []
    blockers = []
    if not bids or not asks:
        return dict(venue="kalshi", verdict=ILLIQUID, confidence=G.NO_BET, why=["one side of the book is empty"])
    spread = asks[0][0] - bids[0][0]
    mid = (asks[0][0] + bids[0][0]) / 2
    if spread > lim["max_spread"]:
        blockers.append(f"spread {spread:.2f} > {lim['max_spread']:.2f}")
    options = []
    for s in ([side] if side else ("yes", "no")):
        p_win = p_yes if s == "yes" else 1 - p_yes
        levels = asks if s == "yes" else [(round(1 - p, 4), n) for p, n in bids]
        if maker_price is not None:
            filled, avg, worst = contracts, maker_price, maker_price
            fee = kalshi_fee(maker_price, contracts, True, fees)
        else:
            filled, avg, worst = walk_book(levels, contracts)
            fee = kalshi_fee(avg, filled, False, fees) if filled else 0.0
        if not filled:
            continue
        cost_per = avg + fee / filled
        ev_c = p_win - cost_per
        options.append(dict(side=s, p_win=round(p_win, 4), contracts_filled=filled, avg_price=round(avg, 4),
                            worst_price=worst, slippage=round(avg - levels[0][0], 4) if maker_price is None else 0.0,
                            fee_total=fee, fee_per_contract=round(fee / filled, 4), cost_per_contract=round(cost_per, 4),
                            ev_per_contract=round(ev_c, 4), ev_per_dollar=round(ev_c / cost_per, 4),
                            depth_ok=filled >= min(contracts, lim["min_depth_contracts"]) and filled == contracts,
                            kelly_full=round(max(0.0, (p_win - cost_per) / (1 - cost_per)), 4) if cost_per < 1 else 0.0))
    if not options:
        return dict(venue="kalshi", verdict=ILLIQUID, confidence=G.NO_BET, why=["no fill possible"])
    best = max(options, key=lambda o: o["ev_per_dollar"])
    if not best["depth_ok"]:
        blockers.append(f"book too thin: {best['contracts_filled']} of {contracts} contracts fillable")
    if best["slippage"] > lim["max_slippage"]:
        blockers.append(f"slippage {best['slippage']:.3f} > {lim['max_slippage']:.3f}")
    stake_frac = min(r["max_bet"], r["kelly_fraction"] * best["kelly_full"])
    out = dict(venue="kalshi", mode="maker (EV if filled; adverse selection not modelled)" if maker_price is not None else "taker",
               spread=round(spread, 4), mid=round(mid, 4), model_minus_mid=round(p_yes - mid, 4), options=options,
               best=best, reference_stake_frac=round(stake_frac, 4) if best["ev_per_contract"] > 0 else 0.0)
    if blockers:
        out.update(verdict=ILLIQUID, confidence=G.NO_BET, why=blockers)
        return out
    return _decide(out, best["ev_per_dollar"], min_ev, bool(gate and gate.get("tier") == G.QUALIFIED), evidence,
                   f"{best['side'].upper()} at {best['cost_per_contract']:.3f} all-in (price {best['avg_price']:.3f} + fee "
                   f"{best['fee_per_contract']:.3f}) vs model {best['p_win']:.3f}")


# ------------------------------------------------------------------ evidence and the final label
def confidence(evidence, inputs_qualified):
    """QUALIFIED only when the inputs are QUALIFIED AND evidence shows a credible record for this kind of signal:
    calibration = track_record() result (beats the market's Brier, 95% interval), clv = clv_evidence() with
    n >= clv_min_n (default 100) and a 95% interval above zero. Returns (label, unmet reasons)."""
    ev = evidence or {}
    unmet = []
    if not inputs_qualified:
        unmet.append("inputs complete but not validated for this signal type")
    cal = ev.get("calibration") or {}
    if not cal.get("qualified"):
        unmet.append("no credible calibration track record vs the market (" + str(cal.get("reason", "no graded forecasts")) + ")")
    clv = ev.get("clv") or {}
    if (clv.get("n") or 0) < ev.get("clv_min_n", 100) or not clv.get("ci95") or clv["ci95"][0] <= 0:
        unmet.append(f"closing-line value not credibly positive (n={clv.get('n', 0)})")
    return (G.QUALIFIED if not unmet else G.RESEARCH_ONLY), unmet


def clv_evidence(values, n_boot=2000, seed=7):
    """Bootstrap 95% interval for mean CLV values (e.g. calibration_log forecast_grades.clv)."""
    v = [x for x in values if x is not None]
    if not v:
        return dict(n=0, mean=None, ci95=None)
    rng = random.Random(seed)
    boots = sorted(sum(v[rng.randrange(len(v))] for _ in v) / len(v) for _ in range(n_boot))
    return dict(n=len(v), mean=sum(v) / len(v), ci95=(boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]))


def _decide(out, ev, min_ev, inputs_qualified, evidence, summary):
    conf, unmet = confidence(evidence, inputs_qualified)
    if ev < min_ev:
        why = [f"{summary}: below the {min_ev:.2f} safety margin" + (" (negative EV)" if ev <= 0 else "")]
        out.update(verdict=WEAK, confidence=conf, why=why + unmet)
    else:
        out.update(verdict=CLEARS, confidence=conf, why=[f"{summary}: clears the margin"] + unmet)
    return out


def evidence_from_db(conn, sport, kind="game", variant="model"):
    """Readiness evidence from calibration_log.forecast_grades: verified pre-event forecasts only, one sport."""
    rows = conn.execute("SELECT p, p_market, outcome, clv FROM forecast_grades WHERE verified_pregame=1 AND sport=? "
                        "AND kind=? AND variant=?", (sport, kind, variant)).fetchall()
    cal = G.track_record([r["p"] for r in rows], [r["p_market"] for r in rows], [r["outcome"] for r in rows])
    return dict(calibration=cal, clv=clv_evidence([r["clv"] for r in rows]))
