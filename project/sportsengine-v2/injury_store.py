"""Injury store: append-only injury observations, timestamp tiers, as-of availability and freshness.

Every injury fact is one immutable row. Nothing is overwritten; a status change is a new row.

Two timestamp paths (design section 9.1):
- Historical path, tiers `verified_publication` and `inferred_publication`: the row is known from
  `published_utc`, the source's own time. Strict mode accepts only verified rows.
- Prospective path, tier `modern_retrieval`: the row is known from `retrieved_utc`, the moment we
  captured it, and only for games that START AFTER that capture. A retrieval time is never used to
  show that something was public before it was retrieved.
- `unreliable` rows are never visible.

Two source kinds:
- `snapshot` (ESPN NBA list, manual lists): each batch is the whole current list. A team's list at
  time T is the list in the latest successful batch that covered it. Players absent from that list
  are "not listed", which is NOT the same as confirmed healthy.
- `report` (nflverse weekly reports): rows belong to a game or week; the latest visible row per
  player wins.

No report never means healthy: availability() returns the team state "missing" and the caller must
treat injuries as unknown.

Stdlib only. Eastern Time is computed here with the US DST rule so this works on Windows without
the tzdata package.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

STATUSES = ("out", "doubtful", "questionable", "probable", "available", "unknown")
TIERS = ("verified_publication", "inferred_publication", "modern_retrieval", "unreliable")
# Only sources that themselves state a publication time may produce verified rows.
VERIFIED_SOURCES = {"nba_official_pdf"}
STALE_HOURS = 6.0               # fixed in the design before any data; not tuned
MODES = ("strict", "inclusive")


# ------------------------------------------------------------------ time helpers
def parse(t):
    if t is None:
        return None
    if not isinstance(t, datetime):
        t = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def iso(t):
    return parse(t).astimezone(timezone.utc).isoformat(timespec="seconds")


def _nth_sunday(year, month, n):
    d = datetime(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def et_offset(t):
    """UTC offset of US Eastern Time at UTC instant t (EDT from 2nd Sunday of March 2:00 local to
    1st Sunday of November 2:00 local, rule in force since 2007)."""
    t = parse(t)
    y = t.year
    start = _nth_sunday(y, 3, 2).replace(hour=7, tzinfo=timezone.utc)     # 2:00 EST = 07:00 UTC
    end = _nth_sunday(y, 11, 1).replace(hour=6, tzinfo=timezone.utc)      # 2:00 EDT = 06:00 UTC
    return timedelta(hours=-4) if start <= t < end else timedelta(hours=-5)


def to_et(t):
    t = parse(t)
    off = et_offset(t)
    return t.astimezone(timezone(off))


def et_to_utc(local_naive):
    """A naive Eastern wall-clock datetime to UTC (for scheduling 11 AM / 5 PM ET)."""
    for off in (-4, -5):
        cand = (local_naive - timedelta(hours=off)).replace(tzinfo=timezone.utc)
        if et_offset(cand) == timedelta(hours=off):
            return cand
    return (local_naive + timedelta(hours=5)).replace(tzinfo=timezone.utc)


def hours(a, b):
    return (parse(a) - parse(b)).total_seconds() / 3600.0


# ------------------------------------------------------------------ visibility rules
def known_at(row, inferred_shift_h=None, game_start=None):
    """When a row became knowable, or None if it never counts.
    inferred_shift_h: sensitivity analysis only; inferred rows are treated as known no earlier than
    game_start minus that many hours."""
    q = row["time_quality"]
    if q == "modern_retrieval":
        return parse(row["retrieved_utc"])
    if q in ("verified_publication", "inferred_publication"):
        t = parse(row["published_utc"])
        if q == "inferred_publication" and inferred_shift_h is not None and game_start is not None:
            t = max(t, parse(game_start) - timedelta(hours=inferred_shift_h))
        return t
    return None


def visible(row, as_of, game_start, mode="strict", inferred_shift_h=None):
    """May a prediction made at `as_of` for a game starting at `game_start` use this row?"""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    q = row["time_quality"]
    if q == "unreliable":
        return False
    if q == "inferred_publication" and mode == "strict":
        return False
    t = known_at(row, inferred_shift_h, game_start)
    if t is None:
        return False
    as_of, game_start = parse(as_of), parse(game_start)
    if q == "modern_retrieval":
        # prospective path: captured before the prediction AND before the game started
        return t <= as_of and t < game_start
    return t <= as_of and t < game_start


# ------------------------------------------------------------------ writing
def _now():
    return datetime.now(timezone.utc)


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _check_obs(o, source, batch_retrieved):
    if o.get("status") not in STATUSES:
        raise ValueError(f"bad status {o.get('status')!r}")
    q = o.get("time_quality")
    if q not in TIERS:
        raise ValueError(f"bad time_quality {q!r}")
    if q == "verified_publication" and source not in VERIFIED_SOURCES:
        raise ValueError(f"source {source!r} cannot produce verified_publication rows")
    if q in ("verified_publication", "inferred_publication") and not o.get("published_utc"):
        raise ValueError(f"{q} needs published_utc")
    if q == "modern_retrieval" and iso(o.get("retrieved_utc", batch_retrieved)) != iso(batch_retrieved):
        raise ValueError("modern_retrieval rows must carry their batch's real retrieval time")


def _batch(conn, sport, source, kind, retrieved, outcome, sha=None, **kw):
    cur = conn.execute(
        "INSERT INTO injury_batches(sport,source,source_kind,slot,scheduled_utc,retrieved_utc,outcome,content_sha256,"
        "source_url,raw_path,rows_read,rows_added,rows_rejected,error,created_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sport, source, kind, kw.get("slot"), kw.get("scheduled_utc") and iso(kw["scheduled_utc"]), iso(retrieved),
         outcome, sha, kw.get("source_url"), kw.get("raw_path"), kw.get("rows_read"), kw.get("rows_added"),
         kw.get("rows_rejected"), kw.get("error"), iso(_now())))
    return cur.lastrowid


def _duplicate(conn, source, retrieved, sha):
    return conn.execute("SELECT batch_id FROM injury_batches WHERE source=? AND retrieved_utc=? AND content_sha256=?",
                        (source, iso(retrieved), sha)).fetchone()


def _insert_obs(conn, batch_id, sport, source, retrieved, o):
    row = dict(team=o["team"], player_id=str(o["player_id"]), player_name=o.get("player_name"),
               position=o.get("position"), status=o["status"], raw_status=o.get("raw_status"),
               injury_detail=o.get("injury_detail"), practice_status=o.get("practice_status"),
               for_event=o.get("for_event"), for_week=o.get("for_week"),
               published_utc=o.get("published_utc") and iso(o["published_utc"]),
               retrieved_utc=iso(o.get("retrieved_utc", retrieved)), time_quality=o["time_quality"])
    # historical rows are the same fact whenever the file is re-read; prospective rows are tied to
    # the moment we captured them
    ident = row if row["time_quality"] == "modern_retrieval" else {k: v for k, v in row.items() if k != "retrieved_utc"}
    key = _sha([sport, source, ident])
    cur = conn.execute(
        "INSERT OR IGNORE INTO injury_observations(batch_id,sport,team,player_id,player_name,position,status,raw_status,"
        "injury_detail,practice_status,for_event,for_week,published_utc,retrieved_utc,time_quality,source,obs_key) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (batch_id, sport, row["team"], row["player_id"], row["player_name"], row["position"], row["status"],
         row["raw_status"], row["injury_detail"], row["practice_status"], row["for_event"], row["for_week"],
         row["published_utc"], row["retrieved_utc"], row["time_quality"], source, key))
    return cur.rowcount


def record_failed(conn, sport, source, retrieved, error, kind="snapshot", **kw):
    """A collection attempt that got nothing usable. Adds no observations and no coverage, so it can
    never refresh a team's report age."""
    bid = _batch(conn, sport, source, kind, retrieved, "failed", None, error=str(error)[:500], **kw)
    conn.commit()
    return bid


def ingest_snapshot(conn, sport, source, retrieved, teams, all_teams, unparsed=(), content_sha=None, **kw):
    """One full-list snapshot captured at `retrieved` (tier modern_retrieval).
    teams: {team: [obs dicts with player_id, status, ...]} for teams that appear on the list.
    all_teams: every team the page should cover; those parsed fine but absent get "not_listed".
    unparsed: teams whose section could not be read; they get "unparsed" (not covered).
    Returns dict(batch_id, outcome, added, changed_teams, duplicate)."""
    teams = {t: list(v) for t, v in teams.items()}
    content_sha = content_sha or _sha({t: sorted(_sha(o) for o in v) for t, v in teams.items()})
    if _duplicate(conn, source, retrieved, content_sha):
        return dict(batch_id=None, outcome="duplicate", added=0, changed_teams=[], duplicate=True)
    for v in teams.values():
        for o in v:
            o.setdefault("time_quality", "modern_retrieval")
            o["retrieved_utc"] = iso(retrieved)
            _check_obs(o, source, retrieved)
    unparsed = set(unparsed)
    prev = {}
    for t in all_teams:
        r = conn.execute(
            "SELECT c.list_sha256, c.rows_batch_id, c.state FROM injury_coverage c JOIN injury_batches b USING(batch_id) "
            "WHERE c.sport=? AND c.team=? AND b.source=? AND c.state IN ('listed','not_listed') AND b.retrieved_utc < ? "
            "ORDER BY b.retrieved_utc DESC, c.batch_id DESC LIMIT 1", (sport, t, source, iso(retrieved))).fetchone()
        prev[t] = r
    plan, changed = {}, []
    for t in all_teams:
        if t in unparsed:
            plan[t] = ("unparsed", None, None)
            continue
        lst = sorted(_sha({k: o.get(k) for k in ("player_id", "status", "raw_status", "injury_detail")})
                     for o in teams.get(t, []))
        lsha = _sha(lst)
        state = "listed" if teams.get(t) else "not_listed"
        p = prev[t]
        if p is not None and p[0] == lsha:
            plan[t] = (state, lsha, p[1])            # unchanged: list rows live in the earlier batch
        else:
            plan[t] = (state, lsha, "self")
            changed.append(t)
    outcome = "partial" if unparsed else ("unchanged" if not changed else "ok")
    n_rows = sum(len(v) for v in teams.values())
    bid = _batch(conn, sport, source, "snapshot", retrieved, outcome, content_sha, rows_read=n_rows, **kw)
    added = 0
    for t, (state, lsha, rb) in plan.items():
        rows_batch = bid if rb == "self" else rb
        if rb == "self":
            for o in teams.get(t, []):
                added += _insert_obs(conn, bid, sport, source, retrieved, dict(o, team=t))
        conn.execute("INSERT INTO injury_coverage(batch_id,sport,team,scope,state,list_sha256,rows_batch_id) "
                     "VALUES (?,?,?,?,?,?,?)", (bid, sport, t, "", state, lsha, rows_batch))
    conn.commit()
    return dict(batch_id=bid, outcome=outcome, added=added, changed_teams=changed, duplicate=False)


def ingest_report(conn, sport, source, retrieved, rows, content_sha=None, rejected=0, **kw):
    """Report-style rows (each with team, player_id, status, for_week/for_event, time_quality and,
    for the historical tiers, published_utc). Coverage is recorded per team and scope."""
    content_sha = content_sha or _sha(sorted(_sha(r) for r in rows))
    if _duplicate(conn, source, retrieved, content_sha):
        return dict(batch_id=None, outcome="duplicate", added=0, duplicate=True)
    for o in rows:
        _check_obs(o, source, retrieved)
    outcome = kw.pop("outcome", "ok")                 # "unchanged": pull succeeded, nothing new to store
    bid = _batch(conn, sport, source, "report", retrieved, outcome, content_sha, rows_read=len(rows) + rejected,
                 rows_rejected=rejected, **kw)
    added, scopes = 0, set()
    for o in rows:
        added += _insert_obs(conn, bid, sport, source, retrieved, o)
        scopes.add((o["team"], _scope(o)))
    for team, sc in sorted(scopes):
        conn.execute("INSERT INTO injury_coverage(batch_id,sport,team,scope,state,list_sha256,rows_batch_id) "
                     "VALUES (?,?,?,?,?,?,?)", (bid, sport, team, sc, "listed", None, bid))
    conn.commit()
    return dict(batch_id=bid, outcome=outcome, added=added, duplicate=False)


def _scope(o):
    return o.get("for_event") or (f"week:{o['for_week']}" if o.get("for_week") else "")


# ------------------------------------------------------------------ reading
PATH_BY_SPORT = {"nba": "snapshot", "nfl": "report"}


def availability(conn, sport, team, as_of, game_start, mode="strict", scope=None, path=None, inferred_shift_h=None):
    """Each player's status for `team` as a prediction at `as_of` for a game at `game_start` may see it.

    Returns dict(team, state, players, freshness...):
      state "reported"    a report/list covering the team is visible; `players` holds its rows
            "not_listed"  a snapshot read the page fine and the team had no entries (not confirmed healthy)
            "missing"     nothing visible: injuries are UNKNOWN, never healthy
    """
    path = path or PATH_BY_SPORT.get(sport, "report")
    if path == "snapshot":
        return _availability_snapshot(conn, sport, team, as_of, game_start, mode)
    return _availability_report(conn, sport, team, as_of, game_start, mode, scope, inferred_shift_h)


def _availability_snapshot(conn, sport, team, as_of, game_start, mode):
    f = freshness(conn, sport, team, as_of, game_start)
    out = dict(team=team, path="snapshot", players={}, **f)
    if f["covering_batch"] is None:
        out["state"] = "missing"
        return out
    rows = conn.execute("SELECT * FROM injury_observations WHERE batch_id=? AND team=? AND sport=?",
                        (f["rows_batch"], team, sport)).fetchall()
    for r in rows:
        if visible(r, as_of, game_start, mode):
            out["players"][r["player_id"]] = dict(r)
    out["state"] = "reported" if f["coverage_state"] == "listed" else "not_listed"
    return out


def _availability_report(conn, sport, team, as_of, game_start, mode, scope, inferred_shift_h):
    q = "SELECT * FROM injury_observations WHERE sport=? AND team=?"
    args = [sport, team]
    if scope:
        if scope.startswith("week:"):
            q += " AND for_week=?"
            args.append(scope[5:])
        else:
            q += " AND for_event=?"
            args.append(scope)
    best = {}
    for r in conn.execute(q + " ORDER BY obs_id", args):
        if not visible(r, as_of, game_start, mode, inferred_shift_h):
            continue
        t = known_at(r, inferred_shift_h, game_start)
        cur = best.get(r["player_id"])
        if cur is None or (t, r["obs_id"]) > (cur[0], cur[1]["obs_id"]):
            best[r["player_id"]] = (t, dict(r))
    players = {k: v[1] for k, v in best.items()}
    tiers = sorted({v["time_quality"] for v in players.values()})
    return dict(team=team, path="report", state="reported" if players else "missing", players=players,
                tiers=tiers, report_age_h=None, content_age_h=None,
                freshness="n/a" if players else "missing", covering_batch=None, rows_batch=None,
                coverage_state="listed" if players else None)


def freshness(conn, sport, team, T, game_start, stale_hours=STALE_HOURS):
    """Snapshot freshness for one team at prediction time T (design section 9.2).
    report_age_h:  T minus the latest successful snapshot that covered the team (ok/unchanged/partial
                   batches where the team was parsed). Failed batches and unparsed teams never count.
    content_age_h: T minus when that team's list last changed.
    freshness:     fresh   covering snapshot taken on game day (ET) and <= stale_hours old
                   stale   covering snapshot on game day but older than stale_hours
                   missing no covering snapshot on game day (an earlier day's list is not enough)"""
    T, gs = parse(T), parse(game_start)
    cutoff = min(T, gs - timedelta(seconds=1))
    r = conn.execute(
        "SELECT c.batch_id, c.state, c.rows_batch_id, b.retrieved_utc FROM injury_coverage c "
        "JOIN injury_batches b USING(batch_id) WHERE c.sport=? AND c.team=? AND b.source_kind='snapshot' "
        "AND b.outcome IN ('ok','unchanged','partial') AND c.state IN ('listed','not_listed') AND b.retrieved_utc <= ? "
        "ORDER BY b.retrieved_utc DESC, c.batch_id DESC LIMIT 1", (sport, team, iso(cutoff))).fetchone()
    if r is None:
        return dict(covering_batch=None, rows_batch=None, coverage_state=None, report_age_h=None,
                    content_age_h=None, freshness="missing", last_snapshot_utc=None)
    changed_at = conn.execute("SELECT retrieved_utc FROM injury_batches WHERE batch_id=?", (r["rows_batch_id"],)).fetchone()[0]
    age = hours(T, r["retrieved_utc"])
    same_day = to_et(r["retrieved_utc"]).date() == to_et(gs).date()
    state = "missing" if not same_day else ("fresh" if age <= stale_hours else "stale")
    return dict(covering_batch=r["batch_id"], rows_batch=r["rows_batch_id"], coverage_state=r["state"],
                report_age_h=round(age, 3), content_age_h=round(hours(T, changed_at), 3), freshness=state,
                last_snapshot_utc=r["retrieved_utc"])


# ------------------------------------------------------------------ eligibility report
def eligibility(conn, sport):
    """Rows and team-games per season by time_quality tier, with percentages (design section 1).
    strict_historical = rows/team-games usable in strict historical evaluation (verified only).
    prospective = modern_retrieval rows (usable only for games after capture)."""
    out = {}
    for r in conn.execute(
            "SELECT substr(COALESCE(for_week, for_event, ''), 1, 4) AS season, time_quality, COUNT(*) AS n, "
            "COUNT(DISTINCT team || '|' || COALESCE(for_event, for_week)) AS g FROM injury_observations "
            "WHERE sport=? GROUP BY 1, 2", (sport,)):
        s = out.setdefault(r["season"], dict(rows={t: 0 for t in TIERS}, team_games={t: 0 for t in TIERS}))
        s["rows"][r["time_quality"]] = r["n"]
        s["team_games"][r["time_quality"]] = r["g"]
    for s in out.values():
        tot = sum(s["rows"].values())
        s["total_rows"] = tot
        s["pct_rows"] = {t: round(100.0 * n / tot, 1) if tot else 0.0 for t, n in s["rows"].items()}
        s["strict_historical_rows"] = s["rows"]["verified_publication"]
        s["strict_historical_pct"] = s["pct_rows"]["verified_publication"]
    return dict(sorted(out.items()))
