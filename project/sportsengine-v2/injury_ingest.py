"""Injury ingestion. Stage 3: ESPN NBA injury snapshots (prospective, tier modern_retrieval).

ESPN's public JSON (site.api.espn.com/.../nba/injuries) lists teams with their injured players:
root.injuries[] -> {id, displayName, injuries[]}; each entry has status ("Out", "Day-To-Day", ...),
date, athlete {displayName, links[], position, team {abbreviation}}, type, details {type, detail,
side, returnDate, fantasyStatus}. Fields are read defensively: anything missing stays missing.

Rules:
- Nothing is invented. An unknown status string is stored as status "unknown" with the raw text.
- A page that can't be read at all is a failed batch (no rows, no coverage).
- A team object that can't be read is "unparsed" (not covered); the rest of the page still counts.
- Teams that are on the league list but absent from a page that read fine are "not_listed".
Stdlib only.
"""
import hashlib
import json
import re

ESPN_NBA_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
SOURCE_ESPN_NBA = "espn_nba"

# ESPN team display name -> ESPN abbreviation (the same codes nba.py stores as home_abbr/away_abbr).
NBA_TEAMS = {
    "Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA",
    "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN",
    "Detroit Pistons": "DET", "Golden State Warriors": "GS", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
    "LA Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA",
    "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NO",
    "New York Knicks": "NY", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL",
    "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR",
    "Sacramento Kings": "SAC", "San Antonio Spurs": "SA", "Toronto Raptors": "TOR", "Utah Jazz": "UTAH",
    "Washington Wizards": "WSH",
}
NBA_ABBRS = sorted(NBA_TEAMS.values())

# Source status text -> store status. Mapping only; the raw text is always kept.
STATUS_MAP = {
    "out": "out", "out for season": "out", "ofs": "out", "suspension": "out", "suspended": "out",
    "inactive": "out", "doubtful": "doubtful", "questionable": "questionable", "day-to-day": "questionable",
    "day to day": "questionable", "gtd": "questionable", "game time decision": "questionable",
    "probable": "probable", "available": "available", "active": "available",
}


def normalise_status(raw):
    return STATUS_MAP.get((raw or "").strip().lower(), "unknown")


class PageError(Exception):
    """The response is not a readable injuries page."""


def _athlete_id(a):
    for link in a.get("links") or []:
        m = re.search(r"/id/(\d+)", str(link.get("href", "")))
        if m:
            return m.group(1)
    if a.get("id"):
        return str(a["id"])
    name = (a.get("displayName") or "").strip().lower()
    return "name:" + re.sub(r"[^a-z0-9]+", "-", name).strip("-") if name else None


def parse_espn_nba(text):
    """-> (teams {abbr: [obs]}, unparsed [abbr or label], content_sha256). Raises PageError if the
    page as a whole is unreadable."""
    try:
        doc = json.loads(text)
    except (ValueError, TypeError) as e:
        raise PageError(f"not JSON: {e}")
    if not isinstance(doc, dict) or not isinstance(doc.get("injuries"), list):
        raise PageError("no injuries list in response")
    teams, unparsed = {}, []
    for t in doc["injuries"]:
        label = t.get("displayName") if isinstance(t, dict) else None
        abbr = NBA_TEAMS.get(label or "")
        try:
            entries = t["injuries"]
            if not isinstance(entries, list):
                raise TypeError("injuries is not a list")
            rows = []
            for e in entries:
                a = e.get("athlete") or {}
                abbr = abbr or (a.get("team") or {}).get("abbreviation")
                pid = _athlete_id(a)
                if not pid:
                    raise ValueError("entry without athlete")
                d = e.get("details") or {}
                raw = e.get("status") or (e.get("type") or {}).get("description")
                detail = " ".join(str(x) for x in (d.get("side"), d.get("type"), d.get("detail")) if x)
                rows.append(dict(player_id=pid, player_name=a.get("displayName"),
                                 position=(a.get("position") or {}).get("abbreviation"),
                                 status=normalise_status(raw), raw_status=raw, injury_detail=detail or None,
                                 practice_status=None,
                                 for_event=None, for_week=None,
                                 extra=dict(espn_date=e.get("date"), return_date=d.get("returnDate"),
                                            fantasy_status=(d.get("fantasyStatus") or {}).get("abbreviation"),
                                            short_comment=e.get("shortComment"))))
            if abbr not in NBA_ABBRS:
                raise ValueError(f"unknown team {label!r}")
            teams.setdefault(abbr, []).extend(rows)
        except (KeyError, TypeError, ValueError, AttributeError):
            unparsed.append(abbr or label or "?")
    known_unparsed = [u for u in unparsed if u in NBA_ABBRS]
    if len(unparsed) > len(known_unparsed):
        # a team we can't even identify: we can't say which teams are "not listed", so nothing is
        known_unparsed = [x for x in NBA_ABBRS if x not in teams]
    sha = hashlib.sha256(json.dumps({k: sorted(json.dumps(r, sort_keys=True) for r in v) for k, v in teams.items()},
                                    sort_keys=True).encode()).hexdigest()
    return teams, sorted(set(known_unparsed)), sha


def store_rows(teams):
    """Drop parser-only fields (kept in the raw file) before writing to the store."""
    return {t: [{k: v for k, v in o.items() if k != "extra" and v is not None} for o in rows]
            for t, rows in teams.items()}


# ====================================================================== NFL (stage 4)
NFLVERSE_INJURIES_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"
SOURCE_NFLVERSE = "nflverse_injuries"
NFL_STATUS = {"out": "out", "doubtful": "doubtful", "questionable": "questionable", "probable": "probable"}


def nfl_kickoffs(conn):
    """{(season, week, team): (event_id, kickoff_utc)} from the engine's NFL schedule (canonical codes)."""
    import json as _json
    out = {}
    for e in conn.execute("SELECT event_id, home, away, commence_utc, context FROM events WHERE sport='nfl'"):
        gid = e["event_id"].split(":", 1)[1]
        parts = gid.split("_")
        try:
            season, week = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            continue
        season = _json.loads(e["context"]).get("season", season)
        for t in (e["home"], e["away"]):
            out[(int(season), week, t)] = (e["event_id"], e["commence_utc"])
    return out


def nfl_rule_publication(kickoff_utc):
    """Assumed publication time of the final report: 4 PM ET on Friday for Sunday games, Thursday for
    Saturday games, otherwise the day before the game. Inferred, never verified."""
    from datetime import datetime as _dt, timedelta as _td
    import injury_store as S
    k_et = S.to_et(kickoff_utc)
    back = {6: 2, 5: 2}.get(k_et.weekday(), 1)          # Sun(6) -> Fri, Sat(5) -> Thu, else day before
    d = (k_et - _td(days=back)).date()
    return S.et_to_utc(_dt(d.year, d.month, d.day, 16))


def parse_nflverse_injuries(text, kickoffs, retrieved_utc):
    """Rows for injury_store.ingest_report, plus rejection counts.

    Time quality per row (design section 1 and 9.1):
      game started before we retrieved the file  -> historical path:
          date_modified >= kickoff                 -> unreliable (excluded everywhere)
          otherwise                                -> inferred_publication at max(rule time, date_modified)
      game starts after retrieval                  -> modern_retrieval at the real retrieval time
    nflverse has no source-stated publication time, so no row is ever verified_publication.
    A player on the practice report with no game designation is stored as 'available' (the NFL
    report convention: no designation means expected to play), raw_status left empty."""
    import csv
    import io
    import injury_store as S
    from ingest import canon_team
    rows, rejects = [], {}
    retrieved = S.parse(retrieved_utc)
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        try:
            season, week = int(r["season"]), int(r["week"])
        except (KeyError, ValueError):
            rejects["bad_season_week"] = rejects.get("bad_season_week", 0) + 1
            continue
        team = canon_team(r.get("team"))
        g = kickoffs.get((season, week, team))
        if g is None:
            rejects["no_matching_game"] = rejects.get("no_matching_game", 0) + 1
            continue
        if not r.get("gsis_id"):
            rejects["no_player_id"] = rejects.get("no_player_id", 0) + 1
            continue
        event_id, kickoff = g
        raw = (r.get("report_status") or "").strip()
        status = NFL_STATUS.get(raw.lower()) if raw else "available"
        if status is None:
            status = "unknown"
        detail = ", ".join(x for x in (r.get("report_primary_injury"), r.get("report_secondary_injury")) if x) or \
            ", ".join(x for x in (r.get("practice_primary_injury"), r.get("practice_secondary_injury")) if x) or None
        o = dict(team=team, player_id=r["gsis_id"], player_name=r.get("full_name"), position=r.get("position"),
                 status=status, raw_status=raw or None, injury_detail=detail,
                 practice_status=r.get("practice_status") or None, for_event=event_id,
                 for_week=f"{season}_{week:02d}")
        k = S.parse(kickoff)
        if k > retrieved:
            o.update(time_quality="modern_retrieval", retrieved_utc=S.iso(retrieved))
        else:
            dm = r.get("date_modified") or ""
            rule = nfl_rule_publication(kickoff)
            if dm and S.parse(dm) >= k:
                o.update(time_quality="unreliable", published_utc=S.iso(dm))
            else:
                pub = max(rule, S.parse(dm)) if dm else rule
                o.update(time_quality="inferred_publication", published_utc=S.iso(pub),
                         inferred_from="date_modified+rule" if dm else "rule")
            if S.parse(o["published_utc"]) >= k and o["time_quality"] != "unreliable":
                o["time_quality"] = "unreliable"          # rule time not before kickoff: cannot use
        rows.append(o)
    return rows, rejects


def drop_unchanged_prospective(conn, rows):
    """For modern_retrieval rows, keep only those whose content differs from the latest stored row
    for the same player and game (so repeated pulls don't duplicate unchanged rows)."""
    keep = []
    for o in rows:
        if o["time_quality"] != "modern_retrieval":
            keep.append(o)
            continue
        last = conn.execute("SELECT status, raw_status, injury_detail, practice_status FROM injury_observations "
                            "WHERE sport='nfl' AND player_id=? AND for_event=? AND time_quality='modern_retrieval' "
                            "ORDER BY retrieved_utc DESC, obs_id DESC LIMIT 1", (o["player_id"], o["for_event"])).fetchone()
        if last is None or tuple(last) != (o["status"], o["raw_status"], o["injury_detail"], o["practice_status"]):
            keep.append(o)
    return keep


def import_nfl_injuries(conn, text, retrieved_utc, source_url=None, season=None):
    import injury_store as S
    rows, rejects = parse_nflverse_injuries(text, nfl_kickoffs(conn), retrieved_utc)
    n_prosp = sum(1 for o in rows if o["time_quality"] == "modern_retrieval")
    rows = drop_unchanged_prospective(conn, rows)
    for o in rows:
        o.pop("inferred_from", None)
    # a successful pull whose upcoming-game rows were all already stored is "unchanged" (it still
    # proves the report was checked at this time); a failed pull is "failed"; no pull at all is "missed"
    unchanged = n_prosp > 0 and not any(o["time_quality"] == "modern_retrieval" for o in rows)
    r = S.ingest_report(conn, "nfl", SOURCE_NFLVERSE, retrieved_utc, rows, rejected=sum(rejects.values()),
                        source_url=source_url, outcome="unchanged" if unchanged else "ok")
    r["rejects"] = rejects
    r["rows"] = len(rows)
    return r
