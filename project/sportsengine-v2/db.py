"""SQLite persistence. Immutability is enforced by triggers, not by convention."""
import json
import sqlite3
from datetime import datetime, timezone


def utc(dt=None):
    dt = dt or datetime.now(timezone.utc)
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  event_id TEXT PRIMARY KEY, sport TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL,
  commence_utc TEXT NOT NULL, context TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS models(
  model_id TEXT PRIMARY KEY, sport TEXT NOT NULL, version TEXT NOT NULL, params TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('original','production','experimental','retired')),
  created_utc TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, model_id TEXT NOT NULL, change_utc TEXT NOT NULL,
  from_status TEXT, to_status TEXT, reason TEXT NOT NULL, evidence TEXT);
CREATE TABLE IF NOT EXISTS predictions(
  pred_id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL REFERENCES events(event_id),
  model_id TEXT NOT NULL REFERENCES models(model_id),
  created_utc TEXT NOT NULL, data_asof_utc TEXT NOT NULL,
  p_home REAL NOT NULL CHECK(p_home > 0 AND p_home < 1),
  p_low REAL, p_high REAL, confidence TEXT, evidence TEXT,
  UNIQUE(event_id, model_id));
CREATE TABLE IF NOT EXISTS results(
  event_id TEXT PRIMARY KEY REFERENCES events(event_id),
  home_won INTEGER NOT NULL CHECK(home_won IN (0,1)), recorded_utc TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS pred_no_update BEFORE UPDATE ON predictions
  BEGIN SELECT RAISE(ABORT, 'predictions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS pred_no_delete BEFORE DELETE ON predictions
  BEGIN SELECT RAISE(ABORT, 'predictions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS pred_before_start BEFORE INSERT ON predictions
  WHEN NEW.created_utc >= (SELECT commence_utc FROM events WHERE event_id = NEW.event_id)
  BEGIN SELECT RAISE(ABORT, 'prediction made after event start'); END;
CREATE TRIGGER IF NOT EXISTS pred_no_future_data BEFORE INSERT ON predictions
  WHEN NEW.data_asof_utc > NEW.created_utc
  BEGIN SELECT RAISE(ABORT, 'data timestamp is after prediction time'); END;
CREATE TRIGGER IF NOT EXISTS res_no_update BEFORE UPDATE ON results
  BEGIN SELECT RAISE(ABORT, 'results are immutable'); END;
CREATE TRIGGER IF NOT EXISTS res_no_delete BEFORE DELETE ON results
  BEGIN SELECT RAISE(ABORT, 'results are immutable'); END;
CREATE TABLE IF NOT EXISTS import_batches(
  batch_id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, kind TEXT NOT NULL,
  sha256 TEXT NOT NULL, fetched_utc TEXT NOT NULL, license TEXT NOT NULL,
  rows_read INTEGER, added INTEGER, duplicate INTEGER, rejected INTEGER, conflicts INTEGER,
  UNIQUE(kind, sha256));
CREATE TABLE IF NOT EXISTS rejected_rows(
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL, reason TEXT NOT NULL, detail TEXT);
CREATE TRIGGER IF NOT EXISTS rej_no_update BEFORE UPDATE ON rejected_rows
  BEGIN SELECT RAISE(ABORT, 'audit rows are immutable'); END;
CREATE TRIGGER IF NOT EXISTS rej_no_delete BEFORE DELETE ON rejected_rows
  BEGIN SELECT RAISE(ABORT, 'audit rows are immutable'); END;
CREATE TRIGGER IF NOT EXISTS batch_no_delete BEFORE DELETE ON import_batches
  BEGIN SELECT RAISE(ABORT, 'audit rows are immutable'); END;
CREATE TABLE IF NOT EXISTS market_odds(
  id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL REFERENCES events(event_id),
  batch_id INTEGER NOT NULL, observed_utc TEXT NOT NULL, home_p REAL, home_ml REAL, away_ml REAL,
  spread_line REAL, total_line REAL);
CREATE INDEX IF NOT EXISTS market_odds_event ON market_odds(event_id, observed_utc);
CREATE TRIGGER IF NOT EXISTS odds_no_update BEFORE UPDATE ON market_odds
  BEGIN SELECT RAISE(ABORT, 'odds snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS odds_no_delete BEFORE DELETE ON market_odds
  BEGIN SELECT RAISE(ABORT, 'odds snapshots are immutable'); END;
CREATE TABLE IF NOT EXISTS result_details(
  event_id TEXT PRIMARY KEY REFERENCES results(event_id), home_score REAL, away_score REAL,
  details TEXT NOT NULL DEFAULT '{}');
CREATE TRIGGER IF NOT EXISTS resd_no_update BEFORE UPDATE ON result_details
  BEGIN SELECT RAISE(ABORT, 'results are immutable'); END;
CREATE TRIGGER IF NOT EXISTS resd_no_delete BEFORE DELETE ON result_details
  BEGIN SELECT RAISE(ABORT, 'results are immutable'); END;
CREATE VIEW IF NOT EXISTS graded AS
  SELECT p.pred_id, p.event_id, p.model_id, e.sport, e.commence_utc, p.p_home, r.home_won,
         (p.p_home - r.home_won) * (p.p_home - r.home_won) AS brier
  FROM predictions p JOIN events e USING(event_id) JOIN results r USING(event_id);
-- Injury store (added for the injury system; existing tables above are unchanged). All append-only.
CREATE TABLE IF NOT EXISTS injury_batches(
  batch_id INTEGER PRIMARY KEY AUTOINCREMENT, sport TEXT NOT NULL, source TEXT NOT NULL,
  source_kind TEXT NOT NULL CHECK(source_kind IN ('snapshot','report')),
  slot TEXT, scheduled_utc TEXT, retrieved_utc TEXT NOT NULL,
  outcome TEXT NOT NULL CHECK(outcome IN ('ok','unchanged','partial','failed')),
  content_sha256 TEXT, source_url TEXT, raw_path TEXT, rows_read INTEGER, rows_added INTEGER,
  rows_rejected INTEGER, error TEXT, created_utc TEXT NOT NULL,
  UNIQUE(source, retrieved_utc, content_sha256));
CREATE TABLE IF NOT EXISTS injury_observations(
  obs_id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL REFERENCES injury_batches(batch_id),
  sport TEXT NOT NULL, team TEXT NOT NULL, player_id TEXT NOT NULL, player_name TEXT, position TEXT,
  status TEXT NOT NULL CHECK(status IN ('out','doubtful','questionable','probable','available','unknown')),
  raw_status TEXT, injury_detail TEXT, practice_status TEXT, for_event TEXT, for_week TEXT,
  published_utc TEXT, retrieved_utc TEXT NOT NULL,
  time_quality TEXT NOT NULL CHECK(time_quality IN
    ('verified_publication','inferred_publication','modern_retrieval','unreliable')),
  source TEXT NOT NULL, obs_key TEXT NOT NULL UNIQUE,
  CHECK(time_quality NOT IN ('verified_publication','inferred_publication') OR published_utc IS NOT NULL));
CREATE INDEX IF NOT EXISTS injury_obs_team ON injury_observations(sport, team, batch_id);
CREATE INDEX IF NOT EXISTS injury_obs_scope ON injury_observations(sport, team, for_week, for_event);
CREATE TABLE IF NOT EXISTS injury_coverage(
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL REFERENCES injury_batches(batch_id),
  sport TEXT NOT NULL, team TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL CHECK(state IN ('listed','not_listed','unparsed')),
  list_sha256 TEXT, rows_batch_id INTEGER, UNIQUE(batch_id, team, scope));
CREATE INDEX IF NOT EXISTS injury_cov_team ON injury_coverage(sport, team, batch_id);
CREATE TRIGGER IF NOT EXISTS injb_no_update BEFORE UPDATE ON injury_batches
  BEGIN SELECT RAISE(ABORT, 'injury batches are immutable'); END;
CREATE TRIGGER IF NOT EXISTS injb_no_delete BEFORE DELETE ON injury_batches
  BEGIN SELECT RAISE(ABORT, 'injury batches are immutable'); END;
CREATE TRIGGER IF NOT EXISTS injo_no_update BEFORE UPDATE ON injury_observations
  BEGIN SELECT RAISE(ABORT, 'injury observations are immutable'); END;
CREATE TRIGGER IF NOT EXISTS injo_no_delete BEFORE DELETE ON injury_observations
  BEGIN SELECT RAISE(ABORT, 'injury observations are immutable'); END;
CREATE TRIGGER IF NOT EXISTS injc_no_update BEFORE UPDATE ON injury_coverage
  BEGIN SELECT RAISE(ABORT, 'injury coverage is immutable'); END;
CREATE TRIGGER IF NOT EXISTS injc_no_delete BEFORE DELETE ON injury_coverage
  BEGIN SELECT RAISE(ABORT, 'injury coverage is immutable'); END;
"""


def connect(path="engine.db"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def add_event(conn, event_id, sport, home, away, commence, context=None, commit=True):
    """Duplicate events are ignored (returns False)."""
    cur = conn.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?)",
                       (event_id, sport, home, away, utc(commence), json.dumps(context or {})))
    if commit:
        conn.commit()
    return cur.rowcount == 1


def register_model(conn, model_id, sport, version, params, status, reason, when=None):
    conn.execute("INSERT INTO models VALUES (?,?,?,?,?,?,?)",
                 (model_id, sport, version, json.dumps(params), status, utc(when), reason))
    conn.execute("INSERT INTO model_history(model_id,change_utc,from_status,to_status,reason) "
                 "VALUES (?,?,?,?,?)", (model_id, utc(when), None, status, reason))
    conn.commit()


def add_prediction(conn, event_id, model_id, p_home, data_asof,
                   confidence="unrated", evidence="", p_low=None, p_high=None):
    """created_utc is generated here, from the system UTC clock at the moment of insert (C1). Callers
    cannot supply it; data_asof is the time of the data the forecast used and must not be later."""
    if conn.execute("SELECT 1 FROM predictions WHERE event_id=? AND model_id=?",
                    (event_id, model_id)).fetchone():
        return False                      # duplicate detection
    conn.execute("INSERT INTO predictions(event_id,model_id,created_utc,data_asof_utc,p_home,"
                 "p_low,p_high,confidence,evidence) VALUES (?,?,?,?,?,?,?,?,?)",
                 (event_id, model_id, forecast_time(), utc(data_asof), p_home,
                  p_low, p_high, confidence, evidence))
    conn.commit()
    return True


def forecast_time():
    """C1: the only source of created_utc for predictions and picks: the system UTC clock, now."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_result(conn, event_id, home_won, when=None, commit=True):
    conn.execute("INSERT OR IGNORE INTO results VALUES (?,?,?)", (event_id, int(home_won), utc(when)))
    if commit:
        conn.commit()


def promote_model(conn, candidate_id, incumbent_id, decision):
    """Refuses unless the out-of-sample gate in metrics.promotion_decision said yes."""
    if not decision.get("promote"):
        raise ValueError("promotion refused: " + decision.get("reason", "gate not passed"))
    ev = json.dumps(decision)
    for mid, new in ((incumbent_id, "retired"), (candidate_id, "production")):
        old = conn.execute("SELECT status FROM models WHERE model_id=?", (mid,)).fetchone()["status"]
        conn.execute("UPDATE models SET status=? WHERE model_id=?", (new, mid))
        conn.execute("INSERT INTO model_history(model_id,change_utc,from_status,to_status,reason,evidence) "
                     "VALUES (?,?,?,?,?,?)", (mid, utc(), old, new, "out-of-sample promotion", ev))
    conn.commit()


def closing_odds(conn, event_id):
    """The CLOSING line: the latest snapshot observed at or after kickoff. A snapshot taken before
    kickoff is an early line, never treated as closing. Returns a Row or None."""
    return conn.execute(
        "SELECT o.* FROM market_odds o JOIN events e USING(event_id) WHERE o.event_id=? "
        "AND o.observed_utc >= e.commence_utc ORDER BY o.observed_utc DESC, o.id DESC LIMIT 1",
        (event_id,)).fetchone()
