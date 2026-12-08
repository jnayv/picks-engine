import math
import random


def brier(p, y):
    return sum((a - b) ** 2 for a, b in zip(p, y)) / len(y)


def log_loss(p, y, eps=1e-9):
    return -sum(b * math.log(max(a, eps)) + (1 - b) * math.log(max(1 - a, eps))
                for a, b in zip(p, y)) / len(y)


def accuracy(p, y):
    return sum((a >= 0.5) == bool(b) for a, b in zip(p, y)) / len(y)


def calibration(p, y, edges=(0, .3, .5, .55, .6, .65, .7, .75, .8, 1.0001)):
    rows = []
    for lo, hi in zip(edges, edges[1:]):
        g = [(a, b) for a, b in zip(p, y) if lo <= a < hi]
        if g:
            rows.append(dict(lo=lo, hi=min(hi, 1.0), n=len(g),
                             predicted=sum(a for a, _ in g) / len(g),
                             actual=sum(b for _, b in g) / len(g)))
    return rows


def promotion_decision(p_cand, p_inc, y, min_n=200, n_boot=2000, seed=7):
    """Promote only if candidate's Brier is lower with a 95% paired-bootstrap interval
    entirely below zero on out-of-sample games AND n >= min_n."""
    n = len(y)
    if n < min_n:
        return dict(promote=False, n=n, reason=f"n={n} < {min_n}: too few out-of-sample games")
    d = [(a - b) ** 2 - (c - b) ** 2 for a, c, b in zip(p_cand, p_inc, y)]
    mean = sum(d) / n
    rng = random.Random(seed)
    boots = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    lo, hi = boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]
    ok = hi < 0
    return dict(promote=ok, n=n, mean_brier_diff=mean, ci95=(lo, hi),
                reason="credible improvement" if ok else "improvement not statistically credible")


def paired_brier_ci(p_a, p_b, y, n_boot=2000, seed=7):
    """Mean Brier(a) - Brier(b) with a 95% paired bootstrap interval (negative = a is better).
    Resamples games independently, so it ignores time dependence; treat as indicative."""
    n = len(y)
    d = [(a - t) ** 2 - (b - t) ** 2 for a, b, t in zip(p_a, p_b, y)]
    rng = random.Random(seed)
    boots = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return sum(d) / n, (boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1])


def season_gate(p_cand, p_base, y, seasons, min_season_n=100, min_seasons=3,
                min_win_frac=0.75, n_boot=2000, seed=7):
    """Stricter historical gate: a single good season can never pass. Requires >= min_seasons
    seasons with >= min_season_n games, a lower Brier than the baseline in >= min_win_frac of them,
    AND a pooled 95% interval entirely below zero. Passing means 'eligible for shadow-mode review',
    never 'promoted'."""
    by = {}
    for a, b, t, s in zip(p_cand, p_base, y, seasons):
        by.setdefault(s, []).append((a, b, t))
    qual = {s: v for s, v in by.items() if len(v) >= min_season_n}
    if len(qual) < min_seasons:
        return dict(passed=False, seasons_qualifying=len(qual),
                    reason=f"only {len(qual)} season(s) with n>={min_season_n}; need {min_seasons}")
    wins = sum(brier([a for a, _, _ in v], [t for _, _, t in v]) <
               brier([b for _, b, _ in v], [t for _, _, t in v]) for v in qual.values())
    rows = [r for v in qual.values() for r in v]
    mean, ci = paired_brier_ci([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows], n_boot, seed)
    ok = wins / len(qual) >= min_win_frac and ci[1] < 0
    return dict(passed=ok, seasons_qualifying=len(qual), seasons_won=wins, mean_brier_diff=mean, ci95=ci,
                reason="eligible for shadow-mode review" if ok else "not consistent/credible enough")


def block_bootstrap_ci(p_a, p_b, y, blocks, n_boot=2000, seed=7):
    """Mean Brier(a) - Brier(b) with a 95% interval that resamples whole blocks (e.g. weeks or
    seasons) with replacement, so games that share news or conditions move together. Negative = a
    is better. Added for the injury evaluation; the functions above are unchanged."""
    by = {}
    for a, b, t, k in zip(p_a, p_b, y, blocks):
        by.setdefault(k, []).append((a - t) ** 2 - (b - t) ** 2)
    keys = sorted(by, key=str)
    sums = [(sum(by[k]), len(by[k])) for k in keys]
    n = sum(c for _, c in sums)
    mean = sum(s for s, _ in sums) / n
    rng = random.Random(seed)
    boots = []
    for _ in range(n_boot):
        s = c = 0
        for _ in keys:
            bs, bc = sums[rng.randrange(len(sums))]
            s += bs
            c += bc
        boots.append(s / c)
    boots.sort()
    return mean, (boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot) - 1]), len(keys)
