"""Post-import integrity checks. Returns a list of (severity, code, detail); CLI exits non-zero on 'error'."""
import json
import re
from datetime import datetime, timedelta, timezone

from db import utc
from ingest import NFL_TEAMS

PLAYER_RE = re.compile(r"^(atp|wta):\d+$")


def check(conn, sport=None, now=None):
    now = now or datetime.now(timezone.utc)
    lo, hi = utc(datetime(1999, 1, 1, tzinfo=timezone.utc)), utc(now + timedelta(days=400))
    where, args = ("WHERE sport=?", (sport,)) if sport else ("", ())
    issues = []

    def add(sev, code, detail):
        issues.append((sev, code, detail))

    ev = conn.execute(f"SELECT * FROM events {where}", args).fetchall()
    for e in ev:
        if e["home"] == e["away"]:
            add("error", "same_participant", e["event_id"])
        if not lo <= e["commence_utc"] <= hi:
            add("error", "commence_out_of_range", f"{e['event_id']} {e['commence_utc']}")
        try:
            ctx = json.loads(e["context"])
        except ValueError:
            add("error", "bad_context_json", e["event_id"])
            continue
        if "season" not in ctx and e["sport"] in ("nfl", "tennis"):
            add("error", "missing_season", e["event_id"])
        if e["sport"] == "nfl" and (e["home"] not in NFL_TEAMS or e["away"] not in NFL_TEAMS):
            add("error", "non_canonical_team", f"{e['event_id']} {e['home']}/{e['away']}")
        if e["sport"] == "tennis" and not (PLAYER_RE.match(e["home"]) and PLAYER_RE.match(e["away"])):
            add("error", "bad_player_id", f"{e['event_id']} {e['home']}/{e['away']}")
    for r in conn.execute(f"SELECT sport,home,away,commence_utc,COUNT(*) c FROM events {where} "
                          "GROUP BY sport,home,away,commence_utc HAVING c>1", args):
        add("error", "duplicate_matchup", f"{r['sport']} {r['home']} v {r['away']} @ {r['commence_utc']}")
    for r in conn.execute("SELECT r.event_id FROM results r LEFT JOIN events e USING(event_id) WHERE e.event_id IS NULL"):
        add("error", "orphan_result", r["event_id"])
    cond = "WHERE e.sport=? AND r.recorded_utc <= e.commence_utc" if sport else "WHERE r.recorded_utc <= e.commence_utc"
    q = "SELECT e.event_id FROM results r JOIN events e USING(event_id) " + cond
    for r in conn.execute(q, args):
        add("error", "result_not_after_start", r["event_id"])
    for r in conn.execute("SELECT p.pred_id FROM predictions p JOIN events e USING(event_id) "
                          "WHERE p.created_utc >= e.commence_utc"):
        add("error", "prediction_after_start", str(r["pred_id"]))
    return issues
