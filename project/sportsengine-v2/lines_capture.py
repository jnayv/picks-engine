"""Read-only capture of pregame NFL lines from The Odds API, stored append-only, exported for the advisory run.

  python3 lines_capture.py capture --db engine.db [--hours 30] [--props-regions us_dfs] [--games-regions us]
          snapshots game lines (moneyline, spread, total) and player-prop lines for NFL games kicking off in the
          next --hours. Every row carries observed_utc from this machine's clock, taken when the response
          arrived; rows observed at or after kickoff are refused by the database. Raw responses are archived.
  python3 lines_capture.py export --db engine.db [--hours 48] [--out lines.csv] [--books prizepicks,underdog,...]
          the latest pregame main line per player and stat, in the advisory format (player,stat,line,...)
  python3 lines_capture.py status --db engine.db         credits left, rows stored, latest snapshot per game

The API key is read from the environment variable ODDS_API_KEY and never written to disk or logs.
This module only READS prices. it has no account, sign-in, bet or order code of any kind.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

ADVISORY_ONLY = True
BASE = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl"
SOURCE = "the-odds-api"
# Odds API market key -> stat name used by props.py / hardened_cli.py
PROP_MARKETS = {"player_pass_yds": "passing_yards", "player_rush_yds": "rushing_yards",
                "player_reception_yds": "receiving_yards", "player_receptions": "receptions"}
GAME_MARKETS = ("h2h", "spreads", "totals")
DEFAULT_BOOKS = ("prizepicks", "underdog", "pick6", "draftkings", "fanduel", "betmgm", "williamhill_us")

TEAM_CODES = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL", "Buffalo Bills": "BUF",
    "Carolina Panthers": "CAR", "Chicago Bears": "CHI", "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE",
    "Dallas Cowboys": "DAL", "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX", "Kansas City Chiefs": "KC",
    "Los Angeles Rams": "LA", "Los Angeles Chargers": "LAC", "Las Vegas Raiders": "LV", "Miami Dolphins": "MIA",
    "Minnesota Vikings": "MIN", "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT", "Seattle Seahawks": "SEA",
    "San Francisco 49ers": "SF", "Tampa Bay Buccaneers": "TB", "Tennessee Titans": "TEN",
    "Washington Commanders": "WAS"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS line_batches(
  batch_id INTEGER PRIMARY KEY AUTOINCREMENT, observed_utc TEXT NOT NULL,
  db_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  source TEXT NOT NULL, endpoint TEXT NOT NULL, odds_event_id TEXT, regions TEXT, markets TEXT,
  credits_used INTEGER, credits_remaining INTEGER, n_rows INTEGER NOT NULL, raw_path TEXT, raw_sha256 TEXT);
CREATE TABLE IF NOT EXISTS prop_lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL REFERENCES line_batches(batch_id),
  observed_utc TEXT NOT NULL, commence_utc TEXT NOT NULL, odds_event_id TEXT NOT NULL, event_id TEXT,
  book TEXT NOT NULL, book_update_utc TEXT, market TEXT NOT NULL, stat TEXT NOT NULL, alternate INTEGER NOT NULL,
  player_src TEXT NOT NULL, player_key TEXT NOT NULL, line REAL NOT NULL, over_price REAL, under_price REAL);
CREATE INDEX IF NOT EXISTS prop_lines_event ON prop_lines(event_id, stat, player_key, observed_utc);
CREATE TABLE IF NOT EXISTS game_lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER NOT NULL REFERENCES line_batches(batch_id),
  observed_utc TEXT NOT NULL, commence_utc TEXT NOT NULL, odds_event_id TEXT NOT NULL, event_id TEXT,
  book TEXT NOT NULL, book_update_utc TEXT, home_team TEXT NOT NULL, away_team TEXT NOT NULL,
  home_ml REAL, away_ml REAL, home_spread REAL, home_spread_price REAL, away_spread_price REAL,
  total REAL, over_price REAL, under_price REAL);
CREATE INDEX IF NOT EXISTS game_lines_event ON game_lines(event_id, observed_utc);
"""


def _immutable(table, noun):
    return f"""
CREATE TRIGGER IF NOT EXISTS {table}_no_update BEFORE UPDATE ON {table}
  BEGIN SELECT RAISE(ABORT, '{noun} are append-only'); END;
CREATE TRIGGER IF NOT EXISTS {table}_no_delete BEFORE DELETE ON {table}
  BEGIN SELECT RAISE(ABORT, '{noun} are append-only'); END;
"""


def _pregame(table, noun):
    """Refuse a line observed at or after kickoff, and an observed time far from the database clock."""
    return f"""
CREATE TRIGGER IF NOT EXISTS {table}_pregame BEFORE INSERT ON {table}
  WHEN julianday(NEW.observed_utc) IS NULL OR julianday(NEW.commence_utc) IS NULL
    OR julianday(NEW.observed_utc) >= julianday(NEW.commence_utc)
    OR julianday('now') >= julianday(NEW.commence_utc)
    OR abs(julianday(NEW.observed_utc) - julianday('now')) > 600.0 / 86400
  BEGIN SELECT RAISE(ABORT, '{noun} observed at or after kickoff, or off the database clock'); END;
"""


def ensure(conn):
    conn.executescript(SCHEMA + _immutable("line_batches", "line batches") + _immutable("prop_lines", "prop lines")
                       + _immutable("game_lines", "game lines") + _pregame("prop_lines", "prop line")
                       + _pregame("game_lines", "game line"))


# ------------------------------------------------------------------ names and games
_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b")


def player_key(name):
    """Lowercase, accents and punctuation removed, Jr./III dropped: 'Kenneth Walker III' -> 'kenneth walker'."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.'`\-]", "", s)
    s = _SUFFIX.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def _utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def match_game(games_rows, home_name, away_name, commence_utc):
    """nflverse game_id for an Odds API event: same home/away codes, gameday within a day of kickoff."""
    h, a = TEAM_CODES.get(home_name), TEAM_CODES.get(away_name)
    if not h or not a:
        return None
    k = _utc(commence_utc)
    for r in games_rows:
        if r.get("home_team") == h and r.get("away_team") == a and r.get("gameday"):
            gd = datetime.fromisoformat(r["gameday"]).replace(tzinfo=timezone.utc)
            if abs((gd - k).total_seconds()) <= 36 * 3600:
                return r["game_id"]
    return None


# ------------------------------------------------------------------ HTTP (read-only GET)
class Api:
    def __init__(self, key, opener=None):
        if not key:
            raise SystemExit("ODDS_API_KEY is not set: add it as an environment variable in the cloud environment")
        self.key, self.opener = key, opener or urllib.request.urlopen
        self.remaining = self.used_last = None

    def get(self, path, **params):
        params["apiKey"] = self.key
        url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
        try:
            with self.opener(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=30) as r:
                body = r.read()
                hdr = r.headers
        except urllib.error.HTTPError as e:                 # never echo the URL: it carries the key
            raise RuntimeError(f"Odds API {path}: HTTP {e.code} {e.read()[:200]!r}") from None
        rem, last = hdr.get("x-requests-remaining"), hdr.get("x-requests-last")
        self.remaining = int(float(rem)) if rem not in (None, "") else self.remaining
        self.used_last = int(float(last)) if last not in (None, "") else None
        return body


def _archive(raw_dir, now, name, body):
    d = os.path.join(raw_dir, now.strftime("%Y-%m-%d"))
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{now.strftime('%H%M%S')}_{name}.json.gz")
    with gzip.open(p, "wb") as f:
        f.write(body)
    return p, hashlib.sha256(body).hexdigest()


def _batch(conn, now, endpoint, odds_event_id, regions, markets, api, n, path, sha):
    cur = conn.execute("INSERT INTO line_batches(observed_utc,source,endpoint,odds_event_id,regions,markets,credits_used,"
                       "credits_remaining,n_rows,raw_path,raw_sha256) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (_iso(now), SOURCE, endpoint, odds_event_id, regions, markets, api.used_last, api.remaining,
                        n, path, sha))
    return cur.lastrowid


# ------------------------------------------------------------------ parsing
def parse_game_lines(ev):
    """One row per bookmaker: moneylines, home spread and prices, total and prices."""
    out = []
    home, away = ev["home_team"], ev["away_team"]
    for bk in ev.get("bookmakers", []):
        row = dict(book=bk["key"], book_update_utc=bk.get("last_update"), home_team=home, away_team=away)
        for m in bk.get("markets", []):
            oc = m.get("outcomes", [])
            if m["key"] == "h2h":
                for o in oc:
                    row["home_ml" if o["name"] == home else "away_ml"] = o.get("price")
            elif m["key"] == "spreads":
                for o in oc:
                    if o["name"] == home:
                        row["home_spread"], row["home_spread_price"] = o.get("point"), o.get("price")
                    else:
                        row["away_spread_price"] = o.get("price")
            elif m["key"] == "totals":
                for o in oc:
                    if o["name"].lower() == "over":
                        row["total"], row["over_price"] = o.get("point"), o.get("price")
                    else:
                        row["under_price"] = o.get("price")
        out.append(row)
    return out


def parse_prop_lines(ev):
    """One row per bookmaker, market, player and line (over and under prices joined when both are offered)."""
    acc = {}
    for bk in ev.get("bookmakers", []):
        for m in bk.get("markets", []):
            base = m["key"].removesuffix("_alternate")
            if base not in PROP_MARKETS:
                continue
            for o in m.get("outcomes", []):
                who, pt, side = o.get("description"), o.get("point"), (o.get("name") or "").lower()
                if not who or pt is None or side not in ("over", "under"):
                    continue
                k = (bk["key"], m["key"], who, float(pt))
                r = acc.setdefault(k, dict(book=bk["key"], book_update_utc=m.get("last_update") or bk.get("last_update"),
                                           market=m["key"], stat=PROP_MARKETS[base],
                                           alternate=int(m["key"].endswith("_alternate")), player_src=who,
                                           player_key=player_key(who), line=float(pt)))
                r[f"{side}_price"] = o.get("price")
    return list(acc.values())


# ------------------------------------------------------------------ capture
def capture(conn, api, games_rows, now=None, hours=30, props_regions="us_dfs", games_regions="us",
            min_gap_hours=20, reserve=10, raw_dir="lines_raw", clock=None):
    """Snapshot lines for games kicking off within `hours`. Props for a game are fetched only if none were
    stored for it in the last `min_gap_hours` (the free plan has 500 credits a month). Stops before the
    credit balance would fall under `reserve`. Returns a summary dict."""
    clock = clock or (lambda: datetime.now(timezone.utc))
    ensure(conn)
    start = now or clock()
    summary = dict(events=0, game_rows=0, prop_rows=0, props_skipped_recent=0, unmatched=[], stopped=None)
    body = api.get("/events")                            # free endpoint
    events = [e for e in json.loads(body) if start < _utc(e["commence_time"]) <= start + timedelta(hours=hours)]
    summary["events"] = len(events)
    if not events:
        return summary
    ids = {e["id"]: e for e in events}
    gid = {e["id"]: match_game(games_rows, e["home_team"], e["away_team"], e["commence_time"]) for e in events}
    summary["unmatched"] = [f"{e['away_team']} at {e['home_team']}" for e in events if not gid[e["id"]]]

    # game lines: one call for all events (cost = markets x regions)
    body = api.get("/odds", regions=games_regions, markets=",".join(GAME_MARKETS), oddsFormat="american",
                   dateFormat="iso", eventIds=",".join(ids))
    t = clock()
    data = [e for e in json.loads(body) if e["id"] in ids]
    path, sha = _archive(raw_dir, t, "game_odds", body)
    rows = [(e, r) for e in data for r in parse_game_lines(e)]
    b = _batch(conn, t, "odds", None, games_regions, ",".join(GAME_MARKETS), api, len(rows), path, sha)
    for e, r in rows:
        conn.execute("INSERT INTO game_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,book_update_utc,"
                     "home_team,away_team,home_ml,away_ml,home_spread,home_spread_price,away_spread_price,total,"
                     "over_price,under_price) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     (b, _iso(t), e["commence_time"], e["id"], gid[e["id"]] and "nfl:" + gid[e["id"]], r["book"],
                      r["book_update_utc"], r["home_team"], r["away_team"], r.get("home_ml"), r.get("away_ml"),
                      r.get("home_spread"), r.get("home_spread_price"), r.get("away_spread_price"), r.get("total"),
                      r.get("over_price"), r.get("under_price")))
    conn.commit()
    summary["game_rows"] = len(rows)

    # player props: one call per event (cost = markets x regions each)
    markets = ",".join(PROP_MARKETS)
    cost = len(PROP_MARKETS) * len(props_regions.split(","))
    since = _iso(start - timedelta(hours=min_gap_hours))
    for e in sorted(events, key=lambda x: x["commence_time"]):
        if conn.execute("SELECT 1 FROM prop_lines WHERE odds_event_id=? AND observed_utc>=? LIMIT 1",
                        (e["id"], since)).fetchone():
            summary["props_skipped_recent"] += 1
            continue
        if api.remaining is not None and api.remaining - cost < reserve:
            summary["stopped"] = f"credit reserve reached ({api.remaining} left)"
            break
        body = api.get(f"/events/{e['id']}/odds", regions=props_regions, markets=markets, oddsFormat="american",
                       dateFormat="iso")
        t = clock()
        if t >= _utc(e["commence_time"]):
            continue                                     # kicked off while we waited: keep nothing
        rows = parse_prop_lines(json.loads(body))
        path, sha = _archive(raw_dir, t, f"props_{e['id']}", body)
        b = _batch(conn, t, "event_odds", e["id"], props_regions, markets, api, len(rows), path, sha)
        for r in rows:
            conn.execute("INSERT INTO prop_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,"
                         "book_update_utc,market,stat,alternate,player_src,player_key,line,over_price,under_price) "
                         "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (b, _iso(t), e["commence_time"], e["id"], gid[e["id"]] and "nfl:" + gid[e["id"]], r["book"],
                          r["book_update_utc"], r["market"], r["stat"], r["alternate"], r["player_src"],
                          r["player_key"], r["line"], r.get("over_price"), r.get("under_price")))
        conn.commit()
        summary["prop_rows"] += len(rows)
    summary["credits_remaining"] = api.remaining
    return summary


# ------------------------------------------------------------------ export for the advisory run
def export(conn, now=None, hours=48, books=DEFAULT_BOOKS, names=None):
    """Latest pregame MAIN line per (game, player, stat), from the first book in `books` that has one.
    names: optional {player_key: display name as in the stats file}, so the advisory run matches players.
    Returns rows for lines.csv: player, stat, line, book, observed_utc, game_id, commence_utc, n_books."""
    ensure(conn)
    now = now or datetime.now(timezone.utc)
    rank = {b: i for i, b in enumerate(books)}
    q = ("SELECT p.* FROM prop_lines p JOIN (SELECT event_id, book, stat, player_key, MAX(observed_utc) mo "
         "FROM prop_lines WHERE alternate=0 AND event_id IS NOT NULL GROUP BY event_id, book, stat, player_key) z "
         "ON p.event_id=z.event_id AND p.book=z.book AND p.stat=z.stat AND p.player_key=z.player_key "
         "AND p.observed_utc=z.mo WHERE p.alternate=0 AND p.commence_utc>? AND p.commence_utc<=?")
    by = {}
    for r in conn.execute(q, (_iso(now), _iso(now + timedelta(hours=hours)))):
        if r["book"] in rank:
            by.setdefault((r["event_id"], r["player_key"], r["stat"]), []).append(dict(r))
    out = []
    for rows in by.values():
        r = min(rows, key=lambda x: rank[x["book"]])
        out.append(dict(player=(names or {}).get(r["player_key"], r["player_src"]), stat=r["stat"], line=r["line"],
                        book=r["book"], observed_utc=r["observed_utc"], game_id=r["event_id"].split(":", 1)[1],
                        commence_utc=r["commence_utc"], n_books=len(rows)))
    return sorted(out, key=lambda x: (x["commence_utc"], x["game_id"], x["stat"], x["player"]))


def stats_names(stats_dir, seasons):
    """{player_key: player_display_name} from the nflverse weekly stats files (latest season wins)."""
    names = {}
    for s in seasons:
        p = os.path.join(stats_dir, f"stats_player_week_{s}.csv")
        if os.path.exists(p):
            with open(p, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    n = r.get("player_display_name")
                    if n:
                        names[player_key(n)] = n
    return names


def _games_rows(cache_dir):
    import ingest
    text = ingest.fetch(ingest.NFL_URL, cache_dir)
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["capture", "export", "status"])
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--hours", type=float, default=None)
    ap.add_argument("--props-regions", default="us_dfs")
    ap.add_argument("--games-regions", default="us")
    ap.add_argument("--min-gap-hours", type=float, default=20)
    ap.add_argument("--reserve", type=int, default=10)
    ap.add_argument("--raw-dir", default="lines_raw")
    ap.add_argument("--cache-dir", default="data_cache")
    ap.add_argument("--stats-dir", default="data_cache/nfl_stats")
    ap.add_argument("--books", default=",".join(DEFAULT_BOOKS))
    ap.add_argument("--out", default="lines.csv")
    a = ap.parse_args(argv)
    conn = sqlite3.connect(a.db)
    conn.row_factory = sqlite3.Row
    ensure(conn)
    if a.cmd == "capture":
        api = Api(os.environ.get("ODDS_API_KEY"))
        s = capture(conn, api, _games_rows(a.cache_dir), hours=a.hours or 30, props_regions=a.props_regions,
                    games_regions=a.games_regions, min_gap_hours=a.min_gap_hours, reserve=a.reserve, raw_dir=a.raw_dir)
        print(json.dumps(s))
    elif a.cmd == "export":
        now = datetime.now(timezone.utc)
        names = stats_names(a.stats_dir, [now.year - 1, now.year])
        rows = export(conn, now, a.hours or 48, tuple(a.books.split(",")), names)
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["player", "stat", "line", "book", "observed_utc", "game_id",
                                              "commence_utc", "n_books"])
            w.writeheader()
            w.writerows(rows)
        print(f"{len(rows)} lines for {len({r['game_id'] for r in rows})} game(s) -> {a.out}")
    else:
        n = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("prop_lines", "game_lines", "line_batches")}
        last = conn.execute("SELECT observed_utc, credits_remaining FROM line_batches ORDER BY batch_id DESC LIMIT 1").fetchone()
        per = conn.execute("SELECT event_id, COUNT(*) n, MAX(observed_utc) last FROM prop_lines GROUP BY event_id "
                           "ORDER BY MAX(commence_utc) DESC LIMIT 20").fetchall()
        print(json.dumps(dict(rows=n, last_batch=dict(last) if last else None,
                              recent_games=[dict(r) for r in per]), indent=1))
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
