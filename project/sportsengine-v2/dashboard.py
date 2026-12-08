"""Static HTML dashboard (v0). Filters and live refresh are NOT implemented."""
import html
from datetime import datetime, timedelta, timezone
from metrics import brier, log_loss, accuracy, calibration


def _stats(rows):
    p, y = [r["p_home"] for r in rows], [r["home_won"] for r in rows]
    if not rows:
        return None
    return dict(n=len(rows), brier=brier(p, y), ll=log_loss(p, y), acc=accuracy(p, y))


def _tbl(head, rows):
    h = "".join(f"<th>{html.escape(str(c))}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{b}</table>"


def _fmt(s):
    return ["-"] * 4 if not s else [s["n"], f"{s['brier']:.4f}", f"{s['ll']:.4f}", f"{s['acc']:.1%}"]


def build_html(conn, path="dashboard.html", now=None):
    now = now or datetime.now(timezone.utc)
    g = conn.execute("SELECT * FROM graded ORDER BY commence_utc").fetchall()
    parts = ["<h1>Prediction dashboard (paper predictions only)</h1>",
             f"<p>Generated {now.isoformat(timespec='seconds')}. Reference: 50/50 Brier = 0.2500, "
             "log loss = 0.6931. Small samples prove nothing.</p>"]
    parts += ["<h2>Overall and rolling</h2>", _tbl(["window", "n", "Brier", "Log loss", "Accuracy"],
        [["all"] + _fmt(_stats(g))] + [[f"last {d}d"] + _fmt(_stats(
            [r for r in g if r["commence_utc"] >= (now - timedelta(days=d)).isoformat(timespec="seconds")]))
            for d in (30, 60, 90)])]
    sports = sorted({r["sport"] for r in g})
    parts += ["<h2>By sport</h2>", _tbl(["sport", "n", "Brier", "Log loss", "Accuracy"],
              [[s] + _fmt(_stats([r for r in g if r["sport"] == s])) for s in sports])]
    models = sorted({r["model_id"] for r in g})
    parts += ["<h2>By model version</h2>", _tbl(["model", "n", "Brier", "Log loss", "Accuracy"],
              [[m] + _fmt(_stats([r for r in g if r["model_id"] == m])) for m in models])]
    cal = calibration([r["p_home"] for r in g], [r["home_won"] for r in g])
    parts += ["<h2>Calibration</h2>", _tbl(["bin", "n", "predicted", "actual"],
              [[f"{c['lo']:.0%}-{c['hi']:.0%}", c["n"], f"{c['predicted']:.1%}", f"{c['actual']:.1%}"] for c in cal])]
    up = conn.execute("SELECT e.sport, e.home, e.away, e.commence_utc, p.model_id, p.p_home FROM predictions p "
                      "JOIN events e USING(event_id) WHERE e.event_id NOT IN (SELECT event_id FROM results) "
                      "ORDER BY e.commence_utc").fetchall()
    parts += ["<h2>Pending predictions</h2>", _tbl(["sport", "home", "away", "start (UTC)", "model", "P(home)"],
              [[r["sport"], r["home"], r["away"], r["commence_utc"], r["model_id"], f"{r['p_home']:.1%}"] for r in up])]
    css = "body{font-family:sans-serif;max-width:900px;margin:1rem auto;padding:0 1rem}" \
          "table{border-collapse:collapse;margin:.5rem 0}td,th{border:1px solid #888;padding:4px 8px}"
    doc = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><style>{css}</style>" + "".join(parts)
    with open(path, "w") as f:
        f.write(doc)
    return path
