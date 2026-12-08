"""Walk-forward backtest CLI. Read-only: never writes predictions and never promotes models.
Usage: python3 backtest.py engine.db nfl 2015 [--min-prior 10] [--out report.json]"""
import argparse
import json
import sys
from datetime import datetime, timezone

from db import connect
from evaluation import coverage, evaluate


def backtest(conn, sport, test_from_season, **kw):
    return evaluate(conn, sport, test_from_season, **kw)


def _line(name, s):
    return f"  {name:<28} n={s['n']:<6} Brier {s['brier']:.4f}  logloss {s['log_loss']:.4f}  acc {s['accuracy']:.1%}"


def render(r):
    if "error" in r:
        return f"{r['sport']}: {r['error']}"
    lines = [f"== {r['sport'].upper()} walk-forward, scored seasons {r['test_seasons'][0]}-{r['test_seasons'][-1]} ==",
             f"burn-in games {r['n_train_games']}, scored {r['n_test']}, excluded cold-start {r['excluded_cold_start']}",
             _line("Elo model", r["model"]), _line("50/50", r["baseline_50_50"]),
             _line(f"train home-rate ({r['baseline_train_home_rate']['rate']:.3f})", r["baseline_train_home_rate"])]
    for key, label in (("vs_closing_market", "market"), ("vs_ranking_baseline", "ranking")):
        if key in r:
            v = r[key]
            lines += [f"-- same games vs {label} (n={v['n']}) --", _line("Elo model", v["model"]),
                      _line(label, v.get(label) or v.get("market") or v.get("ranking")),
                      f"  Brier diff (model - {label}) {v['mean_brier_diff']:+.4f}, 95% CI [{v['ci95'][0]:+.4f}, {v['ci95'][1]:+.4f}]"]
    lines.append("-- per season --")
    lines += [f"  {s['season']}: n={s['n']} Brier {s['brier']:.4f} (home-rate {s['brier_home_rate']:.4f}) acc {s['accuracy']:.1%}" for s in r["per_season"]]
    lines.append("-- calibration (bins with n<30 are unreliable) --")
    lines += [f"  {c['lo']:.0%}-{c['hi']:.0%} n={c['n']} predicted {c['predicted']:.1%} actual {c['actual']:.1%}" + ("" if c["reliable"] else "  (n<30)") for c in r["calibration"]]
    g = r["gate_vs_home_rate"]
    lines += [f"-- historical gate vs home-rate: {'PASSED (eligible for shadow review)' if g['passed'] else 'not passed'}: {g['reason']}", r["status"]]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db"); ap.add_argument("sport"); ap.add_argument("test_from", type=int)
    ap.add_argument("--min-prior", type=int, default=10); ap.add_argument("--out")
    a = ap.parse_args()
    conn = connect(a.db)
    res = evaluate(conn, a.sport, a.test_from, min_prior=a.min_prior)
    print(render(res))
    if a.out:
        with open(a.out, "w") as f:
            json.dump(dict(generated_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           result=res, data_coverage=coverage(conn)), f, indent=1, default=str)
        print(f"\nfull report with data provenance written to {a.out}")
    sys.exit(0 if "error" not in res else 1)
