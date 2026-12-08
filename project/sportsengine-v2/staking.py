"""Risk-managed stake sizing (fractional Kelly with caps) and a historical staking simulation.
Paper only: nothing here connects to a sportsbook.

Rules (defaults in RISK):
- No bet unless the probability used for staking gives an expected value of at least min_edge at the
  offered price.
- Stake = kelly_fraction x full-Kelly fraction of the bankroll, capped at max_bet per bet.
- All stakes on one slate (an NFL week) together are capped at max_slate; if they exceed it, every
  stake is scaled down in proportion.
- Full Kelly maximises long-run growth ONLY if the probabilities are right. With probabilities that
  are too confident it overbets and loses; that is why the default is a quarter Kelly with caps.
"""
import argparse
import json
import math

RISK = dict(kelly_fraction=0.25, max_bet=0.02, max_slate=0.10, min_edge=0.02)


def decimal_odds(american):
    return 1 + (american / 100 if american > 0 else 100 / -american)


def kelly_fraction(p, dec):
    """Full-Kelly fraction of bankroll for win probability p at decimal odds dec (0 if no edge)."""
    b = dec - 1
    return max(0.0, (p * dec - 1) / b) if b > 0 else 0.0


def choose_bet(p_home, home_ml, away_ml, risk=None):
    """Return dict(side, price, p, ev, full_kelly, frac) for the better side, or None if no bet."""
    r = {**RISK, **(risk or {})}
    best = None
    for side, p, ml in (("home", p_home, home_ml), ("away", 1 - p_home, away_ml)):
        if ml is None:
            continue
        d = decimal_odds(ml)
        ev = p * d - 1
        if ev >= r["min_edge"] and (best is None or ev > best["ev"]):
            fk = kelly_fraction(p, d)
            best = dict(side=side, price=ml, p=round(p, 4), ev=round(ev, 4), full_kelly=round(fk, 4),
                        frac=min(r["max_bet"], r["kelly_fraction"] * fk))
    return best


def size_slate(bets, bankroll, risk=None):
    """bets: list of choose_bet() dicts. Adds 'stake' (currency) respecting the slate cap."""
    r = {**RISK, **(risk or {})}
    tot = sum(b["frac"] for b in bets)
    scale = min(1.0, r["max_slate"] / tot) if tot > 0 else 1.0
    for b in bets:
        b["stake"] = round(bankroll * b["frac"] * scale, 2)
    return bets


def simulate(games_probs, risk=None, bankroll=1000.0):
    """games_probs: list of (slate_key, p_home, home_ml, away_ml, home_won) in time order.
    Bets each slate off the bankroll at the start of that slate. Returns a summary."""
    r = {**RISK, **(risk or {})}
    slates, order = {}, []
    for k, p, hm, am, y in games_probs:
        if k not in slates:
            slates[k] = []
            order.append(k)
        slates[k].append((p, hm, am, y))
    bank, peak, max_dd, n_bets, staked, path = bankroll, bankroll, 0.0, 0, 0.0, []
    for k in order:
        bets = []
        for p, hm, am, y in slates[k]:
            b = choose_bet(p, hm, am, r)
            if b:
                b["won"] = (y == 1) == (b["side"] == "home")
                bets.append(b)
        size_slate(bets, bank, r)
        for b in bets:
            n_bets += 1
            staked += b["stake"]
            bank += b["stake"] * (decimal_odds(b["price"]) - 1) if b["won"] else -b["stake"]
        peak = max(peak, bank)
        max_dd = max(max_dd, 1 - bank / peak if peak > 0 else 1.0)
        path.append(round(bank, 2))
        if bank < 1:
            break
    return dict(start=bankroll, end=round(bank, 2), growth=round(bank / bankroll - 1, 4), bets=n_bets,
                turnover=round(staked, 2), roi_on_turnover=round((bank - bankroll) / staked, 4) if staked else None,
                max_drawdown=round(max_dd, 4), lowest=round(min(path + [bankroll]), 2), slates=len(path))


def backtest_staking(conn, stats_dir, test_from=2014):
    """Historical staking simulation on held-out seasons at CLOSING moneylines, for several policies."""
    from edge_report import walk_forward_probs, closing_prices
    games, rows, by, v2, blend = walk_forward_probs(conn, stats_dir, test_from)
    px = closing_prices(conn)
    seq = []
    for g in sorted(games, key=lambda x: x["date"]):
        i = g["id"]
        o = px.get(i)
        if g["season"] < test_from or i not in v2 or i not in blend or not o or o["home_ml"] is None:
            continue
        key = (g["season"], (g.get("details") or {}).get("week"))
        seq.append((key, v2[i], blend[i][0], o["home_ml"], o["away_ml"], g["home_won"]))
    policies = {
        "full Kelly, model probabilities, no caps": ("model", dict(kelly_fraction=1.0, max_bet=1.0, max_slate=1.0, min_edge=0.0)),
        "quarter Kelly + caps, model probabilities": ("model", {}),
        "quarter Kelly + caps, market-blended probabilities (default)": ("blend", {}),
    }
    out = {}
    for name, (src, risk) in policies.items():
        data = [(k, pm if src == "model" else pb, hm, am, y) for k, pm, pb, hm, am, y in seq]
        out[name] = simulate(data, risk)
    return dict(test_from=test_from, games=len(seq), risk_defaults=RISK, policies=out,
                note="Closing moneylines, start bankroll 1000, one slate = one NFL week. Paper only.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db"); ap.add_argument("stats_dir"); ap.add_argument("--test-from", type=int, default=2014)
    a = ap.parse_args()
    from db import connect
    print(json.dumps(backtest_staking(connect(a.db), a.stats_dir, a.test_from), indent=1))
