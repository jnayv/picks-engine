"""Structured forecast grading, mistake logging and calibration tracking. Paper-only research.

What it adds (new, append-only tables; created by ensure(), never touches existing rows):

  prop_forecasts   player projections as they were BEFORE the event: projection, sd, 80% range, optional
                   line and P(over), gate tier and flags. created_utc comes from db.forecast_time() at insert;
                   the database refuses rows whose created_utc is off the database clock (the same 60 s / 5 s
                   window as C1, forecast_clock.PAST_S / FUTURE_S), rows inserted at or after the event start
                   by the database clock, and any update or delete. db_utc records the database's own time.
  prop_results     what each player actually did (played or not). Append-only.
  gate_log         the decision_gate tier and reasons given to each game lean before kickoff. Append-only,
                   same clock rules.
  forecast_grades  one row per graded forecast: probability or projection, outcome, Brier, log loss, residual,
                   market delta, closing-line value, tier, cohort tags and mistake labels. Append-only;
                   grading twice is a no-op.

Forecast-clock rule: a game pick counts as verified pre-event only when it has a forecast_clock row
(C1, recorded by the database at insert) and its created_utc is before kickoff. Older picks are graded but
tagged `legacy_unverified` and are left out of the headline numbers unless asked for.

Grading only measures. Nothing here changes a probability, a projection or a model; the feedback patterns in
feedback.py are graded as their own forecast ("after_patterns") so it becomes visible whether they help.

Closing-line value is measured de-vigged against de-vigged: the market's no-vig probability for the lean side
when the pick was made vs the no-vig closing probability. (picks.py report compares the no-vig close with the
vigged price taken, which reads about 2 points low.) NFL and NBA are always reported separately.
"""
import json
import math
from datetime import datetime, timezone

import forecast_clock as FC
from db import forecast_time, utc

EPS = 1e-6
CONFIDENT = 0.65

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS prop_forecasts(
  prop_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL REFERENCES events(event_id),
  model_id TEXT NOT NULL, created_utc TEXT NOT NULL, data_asof_utc TEXT NOT NULL,
  db_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  sport TEXT NOT NULL, team TEXT, player TEXT NOT NULL, stat TEXT NOT NULL,
  proj REAL, sd REAL, low80 REAL, high80 REAL, line REAL, p_over REAL,
  tier TEXT NOT NULL CHECK(tier IN ('NO_BET','RESEARCH_ONLY','QUALIFIED')), flags TEXT NOT NULL, details TEXT,
  UNIQUE(event_id, model_id, player, stat));
CREATE TRIGGER IF NOT EXISTS prop_forecasts_no_update BEFORE UPDATE ON prop_forecasts
  BEGIN SELECT RAISE(ABORT, 'prop forecasts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS prop_forecasts_no_delete BEFORE DELETE ON prop_forecasts
  BEGIN SELECT RAISE(ABORT, 'prop forecasts are immutable'); END;
CREATE TABLE IF NOT EXISTS prop_results(
  event_id TEXT NOT NULL REFERENCES events(event_id), player TEXT NOT NULL, stat TEXT NOT NULL,
  played INTEGER NOT NULL CHECK(played IN (0,1)), actual REAL, recorded_utc TEXT NOT NULL,
  PRIMARY KEY(event_id, player, stat));
CREATE TRIGGER IF NOT EXISTS prop_results_no_update BEFORE UPDATE ON prop_results
  BEGIN SELECT RAISE(ABORT, 'prop results are append-only'); END;
CREATE TRIGGER IF NOT EXISTS prop_results_no_delete BEFORE DELETE ON prop_results
  BEGIN SELECT RAISE(ABORT, 'prop results are append-only'); END;
CREATE TABLE IF NOT EXISTS gate_log(
  gate_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL REFERENCES events(event_id),
  kind TEXT NOT NULL, created_utc TEXT NOT NULL,
  db_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  tier TEXT NOT NULL CHECK(tier IN ('NO_BET','RESEARCH_ONLY','QUALIFIED')), flags TEXT NOT NULL, reasons TEXT NOT NULL,
  UNIQUE(event_id, kind));
CREATE TRIGGER IF NOT EXISTS gate_log_no_update BEFORE UPDATE ON gate_log
  BEGIN SELECT RAISE(ABORT, 'gate log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS gate_log_no_delete BEFORE DELETE ON gate_log
  BEGIN SELECT RAISE(ABORT, 'gate log is append-only'); END;
CREATE TABLE IF NOT EXISTS forecast_grades(
  grade_id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL CHECK(kind IN ('game','prop')),
  variant TEXT NOT NULL, ref_id INTEGER NOT NULL, sport TEXT NOT NULL, event_id TEXT NOT NULL,
  created_utc TEXT NOT NULL, verified_pregame INTEGER NOT NULL, p REAL, outcome REAL,
  brier REAL, log_loss REAL, residual REAL, z REAL, in_range80 INTEGER,
  p_market REAL, market_delta REAL, clv REAL, tier TEXT, cohort TEXT NOT NULL, mistakes TEXT NOT NULL,
  graded_utc TEXT NOT NULL, UNIQUE(kind, variant, ref_id));
CREATE TRIGGER IF NOT EXISTS forecast_grades_no_update BEFORE UPDATE ON forecast_grades
  BEGIN SELECT RAISE(ABORT, 'grades are append-only'); END;
CREATE TRIGGER IF NOT EXISTS forecast_grades_no_delete BEFORE DELETE ON forecast_grades
  BEGIN SELECT RAISE(ABORT, 'grades are append-only'); END;
"""


def _clock_triggers(table, noun):
    past, fut = FC.PAST_S / 86400.0, FC.FUTURE_S / 86400.0
    return f"""
CREATE TRIGGER IF NOT EXISTS {table}_clock_window BEFORE INSERT ON {table}
  WHEN julianday(NEW.created_utc) IS NULL
    OR julianday(NEW.created_utc) < julianday('now') - {past!r}
    OR julianday(NEW.created_utc) > julianday('now') + {fut!r}
  BEGIN SELECT RAISE(ABORT, '{noun} created_utc differs from the database clock'); END;
CREATE TRIGGER IF NOT EXISTS {table}_before_start BEFORE INSERT ON {table}
  WHEN julianday('now') >= julianday((SELECT commence_utc FROM events WHERE event_id = NEW.event_id))
    OR NEW.created_utc >= (SELECT commence_utc FROM events WHERE event_id = NEW.event_id)
  BEGIN SELECT RAISE(ABORT, '{noun} made at or after event start'); END;
"""


def ensure(conn):
    conn.executescript(SCHEMA + _clock_triggers("prop_forecasts", "prop forecast") + _clock_triggers("gate_log", "gate entry"))


# ------------------------------------------------------------------ logging before the event
def log_gate(conn, event_id, kind, gate):
    """Store a decision_gate result for one game lean (once per event and kind)."""
    cur = conn.execute("INSERT OR IGNORE INTO gate_log(event_id,kind,created_utc,tier,flags,reasons) VALUES (?,?,?,?,?,?)",
                       (event_id, kind, forecast_time(), gate["tier"], json.dumps(gate["flags"]), json.dumps(gate["reasons"])))
    conn.commit()
    return cur.rowcount == 1


def log_props(conn, event_id, sport, model_id, rows, data_asof):
    """rows: dicts with team, player, stat, proj, sd, low80, high80, [line, p_over], tier, flags, [details].
    Rows already logged for (event, model, player, stat) are left as they were. Returns rows added."""
    if utc(data_asof) > forecast_time():
        raise ValueError("data_asof is in the future")
    n = 0
    for r in rows:
        cur = conn.execute(
            "INSERT OR IGNORE INTO prop_forecasts(event_id,model_id,created_utc,data_asof_utc,sport,team,player,stat,"
            "proj,sd,low80,high80,line,p_over,tier,flags,details) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, model_id, forecast_time(), utc(data_asof), sport, r.get("team"), r["player"], r["stat"],
             r.get("proj"), r.get("sd"), r.get("low80"), r.get("high80"), r.get("line"), r.get("p_over"),
             r["tier"], json.dumps(sorted(r.get("flags") or [])), json.dumps(r.get("details") or {})))
        n += cur.rowcount
    conn.commit()
    return n


def record_prop_result(conn, event_id, player, stat, actual, played=True, when=None):
    conn.execute("INSERT OR IGNORE INTO prop_results VALUES (?,?,?,?,?,?)",
                 (event_id, player, stat, int(bool(played)), None if not played else float(actual), utc(when)))
    conn.commit()


# ------------------------------------------------------------------ grading
def _ll(p, y):
    p = min(max(p, EPS), 1 - EPS)
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def game_mistakes(p_lean, hit, p_market_lean, flags):
    m = []
    if not hit:
        m.append("miss")
        if p_lean >= CONFIDENT:
            m.append("confident_miss")
        if p_market_lean is not None and p_market_lean < 0.5:
            m.append("against_market_miss")
        for f in ("thin_lean", "no_edge_vs_market", "large_market_gap", "questionable_cluster", "qb_missing", "qb_unsettled",
                  "injury_report_missing", "feedback_adjusted"):
            if f in flags:
                m.append(f"miss_with_{f}")
    return m


def prop_mistakes(row, played, actual, flags):
    if not played:
        return ["did_not_play"]
    m = []
    if row["low80"] is not None and actual < row["low80"]:
        m.append("below_range")
    if row["high80"] is not None and actual > row["high80"]:
        m.append("above_range")
    if "injury_boosted" in flags and row["proj"] is not None and actual < row["proj"]:
        m.append("backup_overcredit")
    if row["line"] is not None and row["p_over"] is not None:
        if (row["p_over"] >= 0.5) != (actual > row["line"]):
            m.append("wrong_side_of_line")
    return m


def _verified(conn, pick_id):
    try:
        return conn.execute("SELECT 1 FROM forecast_clock WHERE tbl='picks' AND row_id=?", (pick_id,)).fetchone() is not None
    except Exception:                     # database without C1: nothing is verified
        return False


def grade_games(conn, when=None):
    """Grade every pick with a result. Two variants per pick: 'model' (control probability) and
    'after_patterns' (the feedback.py-adjusted number shown on the sheet, when present), and 'blend' (the learned
    market+model blend stored by picks.py, when a market price existed)."""
    from feedback import tag
    from db import closing_odds
    graded_utc = utc(when or datetime.now(timezone.utc))
    n = 0
    rows = conn.execute("SELECT p.*, r.home_won, e.sport, e.commence_utc FROM picks p JOIN results r USING(event_id) "
                        "JOIN events e USING(event_id) ORDER BY e.commence_utc").fetchall()
    for r in rows:
        d = json.loads(r["details"] or "{}")
        home = r["lean"] == "home"
        hit = int((r["home_won"] == 1) == home)
        pl = r["p_model"] if home else 1 - r["p_model"]
        pm = None if r["p_market"] is None else (r["p_market"] if home else 1 - r["p_market"])
        g = conn.execute("SELECT tier, flags FROM gate_log WHERE event_id=? AND kind='winner'", (r["event_id"],)).fetchone()
        flags = json.loads(g["flags"]) if g else []
        c = closing_odds(conn, r["event_id"])
        p_close = None if not c or c["home_p"] is None else (c["home_p"] if home else 1 - c["home_p"])
        verified = _verified(conn, r["pick_id"]) and r["created_utc"] < r["commence_utc"]
        cohort = tag(pl, home, pm, d.get("div_game"), d.get("week"), d.get("game_type"))
        cohort.update(sport=r["sport"], tier=g["tier"] if g else "ungated",
                      clock="verified" if verified else "legacy_unverified")
        variants = [("model", pl)]
        if d.get("p_lean_after_patterns") is not None and d.get("patterns_applied", "none") != "none":
            variants.append(("after_patterns", float(d["p_lean_after_patterns"])))
        if r["p_blend"] is not None:                       # learned market+model blend (main NFL number, blend_main.py)
            variants.append(("blend", r["p_blend"] if home else 1 - r["p_blend"]))
        for variant, p in variants:
            cur = conn.execute(
                "INSERT OR IGNORE INTO forecast_grades(kind,variant,ref_id,sport,event_id,created_utc,verified_pregame,p,outcome,"
                "brier,log_loss,residual,z,in_range80,p_market,market_delta,clv,tier,cohort,mistakes,graded_utc) "
                "VALUES ('game',?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,?,?,?,?,?,?,?)",
                (variant, r["pick_id"], r["sport"], r["event_id"], r["created_utc"], int(verified), p, hit,
                 (p - hit) ** 2, _ll(p, hit), hit - p, pm, None if pm is None else p - pm,
                 None if (pm is None or p_close is None) else p_close - pm, cohort["tier"], json.dumps(cohort),
                 json.dumps(game_mistakes(p, hit, pm, flags)), graded_utc))
            n += cur.rowcount
    conn.commit()
    return n


def grade_props(conn, when=None):
    from statistics import NormalDist
    graded_utc = utc(when or datetime.now(timezone.utc))
    n = 0
    for r in conn.execute("SELECT f.*, x.played, x.actual, e.commence_utc FROM prop_forecasts f "
                          "JOIN prop_results x USING(event_id, player, stat) JOIN events e USING(event_id)").fetchall():
        flags = json.loads(r["flags"])
        played, act = bool(r["played"]), r["actual"]
        verified = r["created_utc"] < r["commence_utc"] and r["db_utc"][:19] < r["commence_utc"][:19]
        cohort = dict(sport=r["sport"], stat=r["stat"], tier=r["tier"],
                      boosted="yes" if "injury_boosted" in flags else "no",
                      clock="verified" if verified else "legacy_unverified")
        p = y = brier = ll = resid = z = inr = None
        if played and r["proj"] is not None:
            resid = act - r["proj"]
            z = resid / r["sd"] if r["sd"] else None
            if r["low80"] is not None and r["high80"] is not None:
                inr = int(r["low80"] <= act <= r["high80"])
            if r["line"] is not None and r["p_over"] is not None and act == r["line"]:
                pass                                                # push (whole-number line hit exactly): no outcome
            elif r["line"] is not None and r["p_over"] is not None:
                p, y = r["p_over"], int(act > r["line"])
                brier, ll = (p - y) ** 2, _ll(p, y)
            elif r["sd"]:
                pit = NormalDist(r["proj"], r["sd"]).cdf(act)       # probability integral transform, for range calibration
                cohort["pit_decile"] = min(9, int(pit * 10))
        cur = conn.execute(
            "INSERT OR IGNORE INTO forecast_grades(kind,variant,ref_id,sport,event_id,created_utc,verified_pregame,p,outcome,"
            "brier,log_loss,residual,z,in_range80,p_market,market_delta,clv,tier,cohort,mistakes,graded_utc) "
            "VALUES ('prop','projection',?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL,?,?,?,?)",
            (r["prop_id"], r["sport"], r["event_id"], r["created_utc"], int(verified), p, y if p is not None else act,
             brier, ll, resid, z, inr, r["tier"], json.dumps(cohort), json.dumps(prop_mistakes(r, played, act, flags)),
             graded_utc))
        n += cur.rowcount
    conn.commit()
    return n


# ------------------------------------------------------------------ reporting
def _summary(rows):
    out = dict(n=len(rows))
    pr = [r for r in rows if r["p"] is not None and r["brier"] is not None]
    if pr:
        out.update(brier=round(sum(r["brier"] for r in pr) / len(pr), 4),
                   log_loss=round(sum(r["log_loss"] for r in pr) / len(pr), 4),
                   mean_p=round(sum(r["p"] for r in pr) / len(pr), 4),
                   hit_rate=round(sum(r["outcome"] for r in pr) / len(pr), 4))
        mk = [r for r in pr if r["p_market"] is not None]
        if mk:
            out["brier_market"] = round(sum((r["p_market"] - r["outcome"]) ** 2 for r in mk) / len(mk), 4)
            out["n_market"] = len(mk)
            out["mean_market_delta"] = round(sum(r["market_delta"] for r in mk) / len(mk), 4)
        cl = [r["clv"] for r in pr if r["clv"] is not None]
        if cl:
            out["clv_mean"] = round(sum(cl) / len(cl), 4)
            out["clv_positive"] = f"{sum(1 for v in cl if v > 0)}/{len(cl)}"
    rs = [r["residual"] for r in rows if r["residual"] is not None and r["p"] is None]
    if rs:
        out["mean_residual"] = round(sum(rs) / len(rs), 2)
        out["mae"] = round(sum(abs(v) for v in rs) / len(rs), 2)
    ir = [r["in_range80"] for r in rows if r["in_range80"] is not None]
    if ir:
        out["in_range80"] = f"{sum(ir)}/{len(ir)} ({sum(ir) / len(ir):.0%}; target 80%)"
    mis = {}
    for r in rows:
        for m in json.loads(r["mistakes"]):
            mis[m] = mis.get(m, 0) + 1
    if mis:
        out["mistakes"] = dict(sorted(mis.items(), key=lambda x: -x[1]))
    return out


def report(conn, include_unverified=False, cohort_keys=("tier", "confidence", "market_role", "stat", "boosted")):
    """Per sport, per kind and variant: headline numbers, then the same split by cohort tag. Cohort rows
    are descriptive only (no adjustment is derived from them) and show n so small groups read as small."""
    q = "SELECT * FROM forecast_grades" + ("" if include_unverified else " WHERE verified_pregame=1")
    rows = conn.execute(q).fetchall()
    out = {}
    for r in rows:
        out.setdefault(r["sport"], {}).setdefault(f"{r['kind']}:{r['variant']}", []).append(r)
    rep = {}
    for sport, kinds in sorted(out.items()):
        rep[sport] = {}
        for k, rs in sorted(kinds.items()):
            cohorts = {}
            for key in cohort_keys:
                groups = {}
                for r in rs:
                    v = json.loads(r["cohort"]).get(key)
                    if v is not None:
                        groups.setdefault(v, []).append(r)
                if len(groups) > 1 or (groups and key == "tier"):
                    cohorts[key] = {v: _summary(g) for v, g in sorted(groups.items())}
            rep[sport][k] = dict(overall=_summary(rs), by_cohort=cohorts)
    excluded = conn.execute("SELECT COUNT(*) FROM forecast_grades WHERE verified_pregame=0").fetchone()[0]
    return dict(include_unverified=include_unverified, unverified_excluded=0 if include_unverified else excluded,
                sports=rep)
