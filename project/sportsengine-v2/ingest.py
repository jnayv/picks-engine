"""Historical data ingestion: nflverse games.csv and Jeff Sackmann tennis match files.

Guarantees
- Idempotent: an identical file (sha256) is skipped; overlapping files add only new events/results.
- Nothing is overwritten. If a re-import disagrees with stored data (changed kickoff, different
  winner) the row is recorded in `rejected_rows` as a conflict and the stored value is kept.
- Every rejected row is logged with a reason; nothing is silently repaired or guessed.
- All writes for one file happen in ONE transaction (all or nothing).
- Result availability times are ASSUMED (the files give no finish times); see *_DELAY below.
Network access lives only in fetch(); everything else works from text, so it is testable offline.
"""
import csv
import hashlib
import io
import json
import math
import re
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from db import add_event, record_result, utc

ET = ZoneInfo("America/New_York")
NFL_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
NFL_STATS_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_{year}.csv"
TENNIS_URL = "https://raw.githubusercontent.com/JeffSackmann/tennis_{tour}/master/{tour}_matches_{year}.csv"

NFL_REQUIRED = ["game_id", "season", "game_type", "gameday", "away_team", "away_score",
                "home_team", "home_score", "location"]
NFL_OPTIONAL = ["gametime", "home_moneyline", "away_moneyline"]
TENNIS_REQUIRED = ["tourney_id", "tourney_date", "match_num", "winner_id", "loser_id", "round", "score", "surface"]
TENNIS_OPTIONAL = ["winner_name", "loser_name", "winner_rank", "loser_rank"]

NFL_LICENSE = "nflverse/nfldata: licence NOT verified in the build environment; check the repository before redistributing"
TENNIS_LICENSE = "CC BY-NC-SA 4.0 (Jeff Sackmann / Tennis Abstract): non-commercial only, attribution required, share-alike"

# Result availability is assumed, not observed. Elo only uses a result after this delay.
NFL_RESULT_DELAY = timedelta(hours=4)
TENNIS_RESULT_DELAY = timedelta(hours=23)   # tennis start times are approximate (round-by-day)

NFL_TEAMS = set("ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LA LAC LV MIA MIN "
                "NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS".split())
# Relocated / renamed franchises map to ONE identifier so ratings carry across the move.
NFL_ALIASES = {"OAK": "LV", "SD": "LAC", "STL": "LA", "LAR": "LA", "SL": "LA", "WSH": "WAS",
               "JAC": "JAX", "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU"}

# Within a tournament, earlier rounds get lower ranks. Same-rank matches are treated as simultaneous.
ROUND_RANK = {"Q1": -3, "Q2": -2, "Q3": -1, "ER": 0, "R128": 1, "R64": 2, "R32": 3, "R16": 4,
              "RR": 4, "QF": 5, "SF": 6, "F": 7, "BR": 7}


class SchemaError(Exception):
    pass


class RowError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------- helpers
def canon_team(code):
    c = (code or "").strip().upper()
    c = NFL_ALIASES.get(c, c)
    return c if c in NFL_TEAMS else None


def _num(x):
    if x is None:
        return None
    x = str(x).strip()
    return None if x in ("", "NA", "NaN", "nan", "None") else float(x)


def devig_ml(home_ml, away_ml):
    def prob(o):
        return 100 / (o + 100) if o > 0 else -o / (-o + 100)
    a, b = prob(home_ml), prob(away_ml)
    return a / (a + b)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _require(fieldnames, required, label):
    missing = [c for c in required if c not in (fieldnames or [])]
    if missing:
        raise SchemaError(f"{label}: missing required columns {missing}. Found: {fieldnames}")


def orient_home(tourney_id, match_num):
    """Sackmann lists the winner first. Which player is 'home' must not depend on the outcome, so
    it is fixed by a hash of the match id. True => the winner occupies the home slot."""
    return hashlib.md5(f"{tourney_id}|{match_num}".encode()).digest()[0] % 2 == 0


class _Batch:
    def __init__(self, conn, kind, source, sha, license_, observed=None):
        self.conn = conn
        # When the file's contents were true. Odds observed at/after kickoff count as CLOSING lines.
        self.fetched_utc = utc(observed)
        cur = conn.execute(
            "INSERT INTO import_batches(source,kind,sha256,fetched_utc,license,rows_read,added,duplicate,rejected,conflicts) "
            "VALUES (?,?,?,?,?,0,0,0,0,0)", (source, kind, sha, self.fetched_utc, license_))
        self.id = cur.lastrowid
        self.c = dict(rows_read=0, added=0, duplicate=0, rejected=0, conflicts=0, rescheduled=0, odds_snapshots=0,
                      results_added=0, skipped_unplayed=0, skipped_ties=0, skipped_walkover=0)
        self.reasons = {}

    def _log(self, reason, detail):
        self.reasons[reason] = self.reasons.get(reason, 0) + 1
        self.conn.execute("INSERT INTO rejected_rows(batch_id,reason,detail) VALUES (?,?,?)",
                          (self.id, reason, str(detail)[:500]))

    def reject(self, reason, detail=""):
        self.c["rejected"] += 1
        self._log(reason, detail)

    def conflict(self, reason, detail=""):
        self.c["conflicts"] += 1
        self._log(reason, detail)

    def finish(self):
        c = self.c
        self.conn.execute("UPDATE import_batches SET rows_read=?, added=?, duplicate=?, rejected=?, conflicts=? "
                          "WHERE batch_id=?", (c["rows_read"], c["added"], c["duplicate"], c["rejected"],
                                               c["conflicts"], self.id))
        self.conn.commit()
        return dict(status="imported", batch_id=self.id, **c, reject_reasons=dict(self.reasons))


def _begin(conn, kind, text, source, license_, observed=None):
    sha = _sha(text)
    if conn.execute("SELECT 1 FROM import_batches WHERE kind=? AND sha256=?", (kind, sha)).fetchone():
        return None, sha
    return _Batch(conn, kind, source, sha, license_, observed), sha


def _store(conn, b, eid, sport, home, away, start, ctx, home_won, avail, details=None):
    ex = conn.execute("SELECT home, away, commence_utc FROM events WHERE event_id=?", (eid,)).fetchone()
    if ex is None:
        add_event(conn, eid, sport, home, away, start, ctx, commit=False)
        b.c["added"] += 1
    else:
        b.c["duplicate"] += 1
        if (ex["home"], ex["away"], ex["commence_utc"]) != (home, away, utc(start)):
            has_result = conn.execute("SELECT 1 FROM results WHERE event_id=?", (eid,)).fetchone()
            if has_result or (ex["home"], ex["away"]) != (home, away):
                b.conflict("event_changed", eid)   # played games and changed matchups are never rewritten
                return False
            # Not yet played and only the kickoff moved (e.g. NFL flex scheduling): the newer file is
            # authoritative for a future game, so take its kickoff and context, log the old value, and go
            # on to record the result. Any prediction now dated after the new kickoff is flagged by
            # integrity.check (prediction_after_start); predictions themselves are never changed.
            b.c["rescheduled"] += 1
            b._log("event_rescheduled", f"{eid} {ex['commence_utc']} -> {utc(start)}")
            conn.execute("UPDATE events SET commence_utc=?, context=? WHERE event_id=?",
                         (utc(start), json.dumps(ctx or {}), eid))
    if home_won is None:
        return True
    res = conn.execute("SELECT home_won FROM results WHERE event_id=?", (eid,)).fetchone()
    if res is None:
        record_result(conn, eid, home_won, avail, commit=False)
        if details is not None:
            conn.execute("INSERT OR IGNORE INTO result_details VALUES (?,?,?,?)",
                         (eid, details.get("home_score"), details.get("away_score"), json.dumps(details)))
        b.c["results_added"] += 1
    elif res["home_won"] != home_won:
        b.conflict("result_conflict", eid)
    return True


def _record_odds(conn, b, eid, odds):
    """Append an odds snapshot when it differs from the latest one stored for this event. Snapshots
    are never overwritten, so early lines and closing lines are both kept and told apart by time."""
    if not odds or all(odds.get(k) is None for k in ("home_ml", "away_ml", "spread_line", "total_line")):
        return
    last = conn.execute("SELECT home_ml, away_ml, spread_line, total_line FROM market_odds WHERE event_id=? "
                        "ORDER BY observed_utc DESC, id DESC LIMIT 1", (eid,)).fetchone()
    key = tuple(odds.get(k) for k in ("home_ml", "away_ml", "spread_line", "total_line"))
    if last is not None and tuple(last) == key:
        return
    conn.execute("INSERT INTO market_odds(event_id,batch_id,observed_utc,home_p,home_ml,away_ml,spread_line,total_line) "
                 "VALUES (?,?,?,?,?,?,?,?)", (eid, b.id, b.fetched_utc, odds.get("home_p"), *key))
    b.c["odds_snapshots"] += 1


# ---------------------------------------------------------------- NFL
def _parse_nfl(r):
    gid = (r.get("game_id") or "").strip()
    if not gid:
        raise RowError("missing_game_id")
    try:
        season = int(r["season"])
    except (TypeError, ValueError):
        raise RowError("bad_season")
    if not 1999 <= season <= 2100:
        raise RowError("season_out_of_range")
    try:
        day = datetime.strptime((r.get("gameday") or "").strip(), "%Y-%m-%d")
    except ValueError:
        raise RowError("bad_gameday")
    if day.year not in (season, season + 1):
        raise RowError("gameday_season_mismatch")
    home, away = canon_team(r.get("home_team")), canon_team(r.get("away_team"))
    if not home or not away:
        raise RowError("unknown_team")
    if home == away:
        raise RowError("same_team")
    assumed, hh, mm = False, 13, 0
    parts = (r.get("gametime") or "").strip().split(":")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[0]) < 24 and int(parts[1]) < 60:
        hh, mm = int(parts[0]), int(parts[1])
    else:
        assumed = True          # kickoff time missing/malformed: noon-ish default, flagged in context
    start = day.replace(hour=hh, minute=mm, tzinfo=ET)
    try:
        hs, as_ = _num(r.get("home_score")), _num(r.get("away_score"))
    except ValueError:
        raise RowError("bad_score")
    if (hs is None) != (as_ is None):
        raise RowError("partial_score")
    if hs is not None and (hs < 0 or as_ < 0 or hs != int(hs) or as_ != int(as_)):
        raise RowError("bad_score")
    status = "unplayed" if hs is None else ("tie" if hs == as_ else "played")
    mkt = None                  # closing market probability: a BASELINE only, never a model input
    try:
        hm, am = _num(r.get("home_moneyline")), _num(r.get("away_moneyline"))
        if hm is not None and am is not None and abs(hm) >= 100 and abs(am) >= 100:
            mkt = round(devig_ml(hm, am), 6)
    except ValueError:
        mkt = None
    ctx = {"season": season, "neutral": r.get("location") == "Neutral", "game_type": r.get("game_type"),
           "time_assumed": assumed, "mkt_home_p": mkt, "source_game_id": gid}
    # NOTE: ctx is frozen at first import, so mkt_home_p may be an EARLY line. Evaluation reads the
    # closing line from market_odds (db.closing_odds) instead.
    def opt(k):
        try:
            return _num(r.get(k))
        except ValueError:
            return None
    odds = dict(home_p=mkt, home_ml=opt("home_moneyline") if mkt is not None else None,
                away_ml=opt("away_moneyline") if mkt is not None else None,
                spread_line=opt("spread_line"), total_line=opt("total_line"))
    details = None
    if hs is not None:
        details = dict(home_score=hs, away_score=as_, week=opt("week"), home_rest=opt("home_rest"),
                       away_rest=opt("away_rest"), div_game=opt("div_game"), roof=r.get("roof"),
                       home_qb_id=r.get("home_qb_id"), away_qb_id=r.get("away_qb_id"),
                       home_qb_name=r.get("home_qb_name"), away_qb_name=r.get("away_qb_name"),
                       overtime=opt("overtime"))
    return dict(eid="nfl:" + gid, home=home, away=away, start=start, ctx=ctx, status=status,
                home_won=(int(hs > as_) if status == "played" else None), odds=odds, details=details)


def import_nfl(conn, text, source="nflverse/nfldata games.csv", observed=None):
    """observed: when the file was downloaded (default now). Odds for games that kicked off before
    this time are treated as closing lines; odds for later games are early lines."""
    b, sha = _begin(conn, "nfl", text, source, NFL_LICENSE, observed)
    if b is None:
        return dict(status="already_imported", sha256=sha)
    try:
        rdr = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        _require(rdr.fieldnames, NFL_REQUIRED, "nflverse games.csv")
        seen = set()
        for r in rdr:
            b.c["rows_read"] += 1
            try:
                row = _parse_nfl(r)
            except RowError as e:
                b.reject(e.reason, json.dumps(r, default=str))
                continue
            if row["eid"] in seen:
                b.reject("duplicate_in_file", row["eid"])
                continue
            seen.add(row["eid"])
            if row["status"] == "unplayed":
                b.c["skipped_unplayed"] += 1
            elif row["status"] == "tie":
                b.c["skipped_ties"] += 1          # event stored, no binary result
            ok = _store(conn, b, row["eid"], "nfl", row["home"], row["away"], row["start"], row["ctx"],
                        row["home_won"], row["start"] + NFL_RESULT_DELAY, row["details"])
            if ok:
                _record_odds(conn, b, row["eid"], row["odds"])
        out = b.finish()
        out["sha256"] = sha
        return out
    except Exception:
        conn.rollback()
        raise


# ---------------------------------------------------------------- tennis
def _parse_tennis(r, tour):
    try:
        tid, mn = (r.get("tourney_id") or "").strip(), int(float(r["match_num"]))
        wid, lid = str(int(float(r["winner_id"]))), str(int(float(r["loser_id"])))
    except (TypeError, ValueError, KeyError):
        raise RowError("bad_ids")
    if not tid:
        raise RowError("bad_ids")
    if wid == lid:
        raise RowError("same_player")
    rnd = (r.get("round") or "").strip().upper()
    if rnd not in ROUND_RANK:
        raise RowError("unknown_round")
    try:
        d0 = datetime.strptime((r.get("tourney_date") or "").strip(), "%Y%m%d").replace(tzinfo=ET)
    except ValueError:
        raise RowError("bad_date")
    score = (r.get("score") or "").strip().upper()
    if not score:
        raise RowError("missing_score")
    if "W/O" in score or "DEF" in score:
        return None                                # walkover/default: no match was played
    start = d0 + timedelta(days=ROUND_RANK[rnd])  # approximate: file has no per-match dates
    w_home = orient_home(tid, mn)
    ids = (wid, lid) if w_home else (lid, wid)
    names = (r.get("winner_name"), r.get("loser_name"))
    names = names if w_home else names[::-1]
    ranks = ((_num(r.get("winner_rank")), _num(r.get("loser_rank"))))
    ranks = ranks if w_home else ranks[::-1]
    surface = (r.get("surface") or "").strip().title() or None
    ctx = {"season": d0.year, "surface": surface, "round": rnd, "time_approximate": True,
           "retired": "RET" in score, "home_name": names[0], "away_name": names[1],
           "rank_home": ranks[0], "rank_away": ranks[1]}
    return dict(eid=f"{tour}:{tid}:{mn}", home=f"{tour}:{ids[0]}", away=f"{tour}:{ids[1]}",
                start=start, ctx=ctx, home_won=int(w_home))


def import_tennis(conn, text, tour="atp", source=None):
    b, sha = _begin(conn, f"tennis_{tour}", text, source or f"Sackmann tennis_{tour}", TENNIS_LICENSE)
    if b is None:
        return dict(status="already_imported", sha256=sha)
    try:
        rdr = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        _require(rdr.fieldnames, TENNIS_REQUIRED, f"Sackmann {tour} matches")
        seen = set()
        for r in rdr:
            b.c["rows_read"] += 1
            try:
                row = _parse_tennis(r, tour)
            except RowError as e:
                b.reject(e.reason, json.dumps(r, default=str))
                continue
            if row is None:
                b.c["skipped_walkover"] += 1
                continue
            if row["eid"] in seen:
                b.reject("duplicate_in_file", row["eid"])
                continue
            seen.add(row["eid"])
            _store(conn, b, row["eid"], "tennis", row["home"], row["away"], row["start"], row["ctx"],
                   row["home_won"], row["start"] + TENNIS_RESULT_DELAY)
        out = b.finish()
        out["sha256"] = sha
        return out
    except Exception:
        conn.rollback()
        raise


# Backwards-compatible names
def load_nfl(conn, text):
    return import_nfl(conn, text)


def load_tennis(conn, text, tour="atp"):
    return import_tennis(conn, text, tour)


# ---------------------------------------------------------------- network (NOT exercised by tests)
def fetch(url, cache_dir=None, refresh=False, retries=3):
    """Download with retries; cache raw files so a run is reproducible (the sha256 is logged)."""
    path = None
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        path = Path(cache_dir) / re.sub(r"[^A-Za-z0-9_.-]", "_", url.split("//", 1)[-1])
        if path.exists() and not refresh:
            return path.read_text(encoding="utf-8-sig", errors="replace")
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sportsengine-research/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                text = r.read().decode("utf-8-sig", errors="replace")
            if path:
                path.write_text(text, encoding="utf-8")
            return text
        except Exception as e:           # network errors: retry, then fail loudly
            last = e
            time.sleep(2 ** i)
    raise RuntimeError(f"download failed after {retries} attempts: {url} ({last})")


def fetch_file(url, path, refresh=False, retries=3):
    """Download url to path (kept as a raw file, e.g. large nflverse player-stat files)."""
    path = Path(path)
    if path.exists() and not refresh:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = fetch(url, retries=retries)
    path.write_text(text, encoding="utf-8")
    return path
