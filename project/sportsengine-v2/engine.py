"""Rebuild models from graded history, predict upcoming events, flag NO PREDICTION."""
import json
from db import add_prediction, utc
from models import EloModel

MIN_GAMES = 10   # per team/player; below this we return NO PREDICTION


def build_model(conn, mrow):
    m = EloModel(mrow["sport"], **json.loads(mrow["params"]))
    rows = conn.execute("SELECT e.*, r.home_won FROM events e JOIN results r USING(event_id) "
                        "WHERE e.sport=? ORDER BY e.commence_utc", (mrow["sport"],)).fetchall()
    last = None
    for r in rows:
        ctx = json.loads(r["context"])
        if last is not None and ctx.get("season") != last:
            m.new_season()
        last = ctx.get("season")
        m.update(r["home"], r["away"], r["home_won"], ctx.get("surface"), ctx.get("neutral", False))
    return m


def predict_upcoming(conn, now=None):
    now = utc(now)
    out = {"predicted": [], "no_prediction": []}
    for mrow in conn.execute("SELECT * FROM models WHERE status != 'retired'").fetchall():
        m = build_model(conn, mrow)
        evs = conn.execute("SELECT * FROM events WHERE sport=? AND commence_utc > ? AND event_id NOT IN "
                           "(SELECT event_id FROM results)", (mrow["sport"], now)).fetchall()
        for e in evs:
            if min(m.n.get(e["home"], 0), m.n.get(e["away"], 0)) < MIN_GAMES:
                out["no_prediction"].append((e["event_id"], mrow["model_id"], "insufficient history"))
                continue
            cx = json.loads(e["context"])
            p = m.predict(e["home"], e["away"], cx.get("surface"), cx.get("neutral", False))
            ev = f"elo {m.rating(e['home']):.0f} vs {m.rating(e['away']):.0f}; no injury/lineup data"
            if add_prediction(conn, e["event_id"], mrow["model_id"], min(max(p, 0.001), 0.999),
                              data_asof=now, evidence=ev):
                out["predicted"].append((e["event_id"], mrow["model_id"], round(p, 4)))
    return out
