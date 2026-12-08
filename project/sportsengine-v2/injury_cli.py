"""Injury commands (paper research only; nothing here places or sizes bets).

  python3 injury_cli.py collect nba --db engine.db --slot 11am      # one scheduled ESPN snapshot
  python3 injury_cli.py import-snapshot nba FILE --db engine.db      # re-import a saved raw snapshot
  python3 injury_cli.py coverage nba --db engine.db --days 7         # slots and game freshness
  python3 injury_cli.py collect nfl --db engine.db                   # prospective nflverse injury pull
  python3 injury_cli.py import-history nfl FILES... --db engine.db   # nflverse injury files on disk
  python3 injury_cli.py eligibility nfl --db engine.db               # rows per timestamp tier

`collect` is what Windows Task Scheduler runs at 11 AM and 5 PM ET (windows/install_nba_collection.ps1).
Every attempt is recorded, including failures. Exit code 0 = a usable snapshot was stored (ok,
unchanged or partial); 1 = all attempts failed; 2 = another collection was already running.
"""
import argparse
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import db
import injury_ingest as I
import injury_store as S

SLOTS = {"11am": 11, "5pm": 17}             # Eastern wall-clock hours
LOCK_STALE_MIN = 30


def _now():
    return datetime.now(timezone.utc)


def slot_scheduled_utc(slot, when):
    """UTC time of the most recent `slot` at or before `when`. A catch-up run (computer was off or
    asleep) is credited to the slot it missed; a run that starts BEFORE today's slot time is the late
    run of yesterday's slot, never an early run of today's (which would hide a missed day)."""
    d = S.to_et(when).date()
    t = S.et_to_utc(datetime(d.year, d.month, d.day, SLOTS[slot]))
    if t > when:
        d -= timedelta(days=1)
        t = S.et_to_utc(datetime(d.year, d.month, d.day, SLOTS[slot]))
    return t


def fetch_espn(url=I.ESPN_NBA_URL, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "sportsengine-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        return r.read().decode("utf-8", errors="replace")


class Lock:
    """Lock file so two collections never overlap (the scheduler is also set to never start a
    second copy). A lock older than LOCK_STALE_MIN minutes is assumed abandoned."""

    def __init__(self, path):
        self.path, self.held = path, False

    def __enter__(self):
        try:
            if os.path.exists(self.path) and time.time() - os.path.getmtime(self.path) > LOCK_STALE_MIN * 60:
                os.remove(self.path)
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {_now().isoformat()}".encode())
            os.close(fd)
            self.held = True
        except FileExistsError:
            self.held = False
        return self

    def __exit__(self, *exc):
        if self.held:
            try:
                os.remove(self.path)
            except OSError:
                pass


def _stamp(t):
    return S.parse(t).strftime("%Y%m%dT%H%M%SZ")


def store_snapshot(conn, text, retrieved, slot=None, scheduled=None, raw_path=None):
    """Parse and store one ESPN response retrieved at `retrieved`. Unreadable page -> failed batch."""
    try:
        teams, unparsed, sha = I.parse_espn_nba(text)
    except I.PageError as e:
        bid = S.record_failed(conn, "nba", I.SOURCE_ESPN_NBA, retrieved, f"unreadable page: {e}", slot=slot,
                              scheduled_utc=scheduled, raw_path=raw_path, source_url=I.ESPN_NBA_URL)
        return dict(batch_id=bid, outcome="failed", error=str(e))
    r = S.ingest_snapshot(conn, "nba", I.SOURCE_ESPN_NBA, retrieved, I.store_rows(teams), I.NBA_ABBRS, unparsed,
                          content_sha=sha, slot=slot, scheduled_utc=scheduled, raw_path=raw_path,
                          source_url=I.ESPN_NBA_URL)
    r["unparsed"] = unparsed
    return r


def collect(conn, slot, raw_dir, fetch=fetch_espn, attempts=3, wait_s=120, sleep=time.sleep, now=_now, lock_path=None):
    """One scheduled collection. Each attempt is recorded; the raw response (or error) is saved."""
    os.makedirs(raw_dir, exist_ok=True)
    with Lock(lock_path or os.path.join(raw_dir, ".collect.lock")) as lk:
        if not lk.held:
            print("another collection is running; nothing done")
            return 2, None
        scheduled = slot_scheduled_utc(slot, now()) if slot else None
        last = None
        for i in range(attempts):
            t = now()
            base = os.path.join(raw_dir, f"espn_nba_{_stamp(t)}")
            try:
                text = fetch()
            except Exception as e:                            # network, HTTP, timeout: record and retry
                with open(base + ".err.txt", "w", encoding="utf-8") as f:
                    f.write(f"{type(e).__name__}: {e}\n")
                S.record_failed(conn, "nba", I.SOURCE_ESPN_NBA, t, f"{type(e).__name__}: {e}", slot=slot,
                                scheduled_utc=scheduled, raw_path=base + ".err.txt", source_url=I.ESPN_NBA_URL)
                last = dict(outcome="failed", error=str(e))
            else:
                with open(base + ".json", "w", encoding="utf-8") as f:
                    f.write(text)
                last = store_snapshot(conn, text, t, slot, scheduled, base + ".json")
                if last["outcome"] != "failed":
                    return 0, last
            if i < attempts - 1:
                sleep(wait_s)
        return 1, last


def import_snapshot(conn, path, slot=None):
    """Re-import a raw file saved by `collect`. Its retrieval time comes from the file name the
    collector wrote at fetch time; a file without one is refused (no time is guessed)."""
    m = re.search(r"espn_nba_(\d{8}T\d{6}Z)\.json$", os.path.basename(path))
    if not m:
        raise SystemExit("file name has no retrieval stamp (espn_nba_YYYYMMDDTHHMMSSZ.json); not importing")
    t = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return store_snapshot(conn, text, t, slot, slot_scheduled_utc(slot, t) if slot else None, path)


# ------------------------------------------------------------------ NFL (stage 4)
def nfl_season(t):
    t = S.to_et(t)
    return t.year if t.month >= 6 else t.year - 1


def fetch_url(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "sportsengine-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8-sig", errors="replace")


def collect_nfl(conn, raw_dir, fetch=fetch_url, now=_now, season=None):
    """Prospective NFL pull: download this season's nflverse injury file and store it. Rows for
    games that have not started yet are modern_retrieval at the real download time; rows already
    stored with the same content are skipped. Failures are recorded as failed batches."""
    os.makedirs(raw_dir, exist_ok=True)
    t = now()
    season = season or nfl_season(t)
    url = I.NFLVERSE_INJURIES_URL.format(season=season)
    base = os.path.join(raw_dir, f"nflverse_injuries_{season}_{_stamp(t)}")
    try:
        text = fetch(url)
        if "season" not in text[:200]:
            raise RuntimeError("response is not the injuries CSV")
    except Exception as e:
        with open(base + ".err.txt", "w", encoding="utf-8") as f:
            f.write(f"{type(e).__name__}: {e}\n")
        S.record_failed(conn, "nfl", I.SOURCE_NFLVERSE, t, f"{type(e).__name__}: {e}", kind="report",
                        source_url=url, raw_path=base + ".err.txt")
        return 1, dict(outcome="failed", error=str(e))
    with open(base + ".csv", "w", encoding="utf-8") as f:
        f.write(text)
    r = I.import_nfl_injuries(conn, text, t, source_url=url)
    return 0, r


def import_nfl_history(conn, paths):
    """Import nflverse injury files already on disk. The retrieval time is the file's modification
    time, i.e. when it was downloaded; it only decides which games were still in the future then."""
    out = {}
    for p in sorted(paths):
        t = datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc)
        if t > _now():
            raise SystemExit(f"{p}: modification time is in the future; not importing")
        with open(p, encoding="utf-8-sig") as f:
            text = f.read()
        r = I.import_nfl_injuries(conn, text, t, source_url=os.path.basename(p))
        out[os.path.basename(p)] = dict(retrieved=S.iso(t), rows=r["rows"], added=r["added"], rejects=r["rejects"])
    return out


FINAL_REPORT_DAYS_BEFORE = {6: 2, 0: 2, 5: 2, 4: 2}   # ET weekday of kickoff: Sun, Mon, Sat, Fri -> 2 days


def nfl_final_report_utc(kickoff_utc):
    """When to expect the final injury report (game statuses) for a game, for collection timing only:
    4 PM ET on the final practice day - Friday for Sunday games, Saturday for Monday games, Thursday
    for Saturday games, Wednesday for Thursday and Friday games. An assumption, never a timestamp."""
    k = S.to_et(S.parse(kickoff_utc))
    d = (k - timedelta(days=FINAL_REPORT_DAYS_BEFORE.get(k.weekday(), 1))).date()
    return S.et_to_utc(datetime(d.year, d.month, d.day, 16))


def nfl_game_pulls(conn, days_ahead=7, days_back=1, now=None, lead_h=2.0):
    """Per NFL game: was the nflverse report pulled successfully after the final report and before
    T (kickoff - 2 h)? status: ok | before_final_report | failed (only failed attempts) | missed (no
    attempt at all) | pending (final report not due yet). 'unchanged' pulls count as successful
    checks; a missed or failed pull is never shown as unchanged."""
    now = S.parse(now) if now else _now()
    lo, hi = now - timedelta(days=days_back), now + timedelta(days=days_ahead)
    out = []
    for e in conn.execute("SELECT event_id, home, away, commence_utc FROM events WHERE sport='nfl' AND commence_utc>=? "
                          "AND commence_utc<=? ORDER BY commence_utc", (S.iso(lo), S.iso(hi))):
        k = S.parse(e["commence_utc"])
        T, fin = k - timedelta(hours=lead_h), nfl_final_report_utc(e["commence_utc"])
        rows = conn.execute("SELECT retrieved_utc, outcome FROM injury_batches WHERE sport='nfl' AND source_kind='report' "
                            "AND source=? AND retrieved_utc>=? AND retrieved_utc<? ORDER BY retrieved_utc",
                            (I.SOURCE_NFLVERSE, S.iso(k - timedelta(days=7)), S.iso(min(T, now)))).fetchall()
        good = [r[0] for r in rows if r[1] in ("ok", "unchanged", "partial")]
        if good and S.parse(good[-1]) >= fin:
            status = "ok"
        elif now < fin:
            status = "pending"
        elif good:
            status = "before_final_report"
        elif rows:
            status = "failed"
        else:
            status = "missed"
        out.append(dict(event_id=e["event_id"], kickoff_utc=e["commence_utc"], final_report_utc=S.iso(fin), T=S.iso(T),
                        status=status, last_success_utc=good[-1] if good else None,
                        attempts=len(rows), failed=sum(1 for r in rows if r[1] == "failed")))
    return out


def print_nfl_pulls(conn, now=None):
    print("NFL games: injury-report pulls (final report assumed 4 PM ET on the final practice day; T = kickoff - 2 h)")
    print(f"  {'game':<22}{'kickoff (UTC)':<27}{'status':<21}{'pulls':<7}{'failed':<8}last successful pull")
    for g in nfl_game_pulls(conn, now=now):
        print(f"  {g['event_id'].split(':')[1]:<22}{g['kickoff_utc']:<27}{g['status']:<21}{g['attempts']:<7}{g['failed']:<8}"
              f"{g['last_success_utc'] or '-'}")


def print_eligibility(conn, sport):
    e = S.eligibility(conn, sport)
    print(f"{sport.upper()} injury observations by timestamp tier (strict historical evaluation uses verified only)")
    print(f"  {'season':<8}{'rows':>7}{'verified':>10}{'inferred':>16}{'prospective':>13}{'unreliable':>14}")
    tot = {t: 0 for t in S.TIERS}
    for season, v in e.items():
        r, p = v["rows"], v["pct_rows"]
        for t in S.TIERS:
            tot[t] += r[t]
        print(f"  {season:<8}{v['total_rows']:>7}{r['verified_publication']:>10}"
              f"{r['inferred_publication']:>9} ({p['inferred_publication']:>4}%){r['modern_retrieval']:>13}"
              f"{r['unreliable']:>7} ({p['unreliable']:>4}%)")
    n = sum(tot.values())
    if n:
        print(f"  {'all':<8}{n:>7}{tot['verified_publication']:>10}{tot['inferred_publication']:>16}"
              f"{tot['modern_retrieval']:>13}{tot['unreliable']:>14}")
        print(f"  strict-eligible historical rows: {tot['verified_publication']} ({100.0 * tot['verified_publication'] / n:.1f}%)")
    return e


# ------------------------------------------------------------------ coverage report
RANK = {"ok": 3, "unchanged": 3, "partial": 2, "failed": 1}


def slot_status(conn, sport, days, now=None):
    """One row per expected slot over the last `days` Eastern days: ok, unchanged, partial, failed,
    missed (no attempt at all), or pending (not due yet). A missed slot is never 'unchanged'."""
    now = S.parse(now) if now else _now()
    out = []
    today = S.to_et(now).date()
    for k in range(days - 1, -1, -1):
        d = today - timedelta(days=k)
        for slot, hr in SLOTS.items():
            sched = S.et_to_utc(datetime(d.year, d.month, d.day, hr))
            rows = conn.execute("SELECT outcome, retrieved_utc FROM injury_batches WHERE sport=? AND source_kind='snapshot' "
                                "AND slot=? AND scheduled_utc=? ORDER BY retrieved_utc", (sport, slot, S.iso(sched))).fetchall()
            if rows:
                best = max(rows, key=lambda r: (RANK[r[0]], r[1]))
                status, at, tries = best[0], best[1], len(rows)
            else:
                status, at, tries = ("pending" if sched > now else "missed"), None, 0
            out.append(dict(date=str(d), slot=slot, scheduled_utc=S.iso(sched), status=status, retrieved_utc=at,
                            attempts=tries, late_h=round(S.hours(at, sched), 2) if at else None))
    return out


def game_freshness(conn, days_ahead=1, days_back=0, now=None, lead_h=1.0):
    """Freshness of both teams for NBA games in the window, at T = tip-off minus lead_h."""
    import json
    now = S.parse(now) if now else _now()
    lo, hi = now - timedelta(days=days_back), now + timedelta(days=days_ahead)
    out = []
    for e in conn.execute("SELECT event_id, commence_utc, context FROM events WHERE sport='nba' AND commence_utc>=? "
                          "AND commence_utc<=? ORDER BY commence_utc", (S.iso(lo), S.iso(hi))):
        c = json.loads(e["context"])
        T = S.parse(e["commence_utc"]) - timedelta(hours=lead_h)
        row = dict(event_id=e["event_id"], tipoff_utc=e["commence_utc"], T=S.iso(T))
        for side in ("away", "home"):
            f = S.freshness(conn, "nba", c.get(f"{side}_abbr"), T, e["commence_utc"])
            row[side] = dict(team=c.get(f"{side}_abbr"), freshness=f["freshness"], report_age_h=f["report_age_h"],
                             content_age_h=f["content_age_h"], listed=f["coverage_state"])
        out.append(row)
    return out


def health(conn, sport="nba", days=2, now=None):
    """(ok, lines): ok only if EVERY slot that was due in the last `days` Eastern days has a
    successful snapshot (ok / unchanged / partial). Failed and missed slots are listed by name."""
    rows = [r for r in slot_status(conn, sport, days, now) if r["status"] != "pending"]
    bad = [r for r in rows if r["status"] in ("failed", "missed")]
    total = conn.execute("SELECT COUNT(*) FROM injury_batches WHERE sport=? AND source_kind='snapshot'", (sport,)).fetchone()[0]
    good = conn.execute("SELECT MAX(retrieved_utc) FROM injury_batches WHERE sport=? AND source_kind='snapshot' "
                        "AND outcome IN ('ok','unchanged','partial')", (sport,)).fetchone()[0]
    lines = [f"snapshot batches in database: {total}", f"latest successful snapshot: {good or 'NONE'}"]
    lines += [f"{r['date']} {r['slot']}: {r['status']} ({r['attempts']} attempt(s))" for r in rows]
    return (bool(rows) and not bad and total > 0), lines


def print_coverage(conn, days, now=None):
    print("Collection slots (Eastern Time):")
    print(f"  {'date':<11}{'slot':<6}{'status':<11}{'attempts':<9}{'late (h)'}")
    for r in slot_status(conn, "nba", days, now):
        print(f"  {r['date']:<11}{r['slot']:<6}{r['status']:<11}{r['attempts']:<9}{r['late_h'] if r['late_h'] is not None else ''}")
    print("\nGames in the next 24 h (T = tip-off minus 1 h):")
    for g in game_freshness(conn, now=now):
        a, h = g["away"], g["home"]
        fmt = lambda s: f"{s['team']} {s['freshness']}" + (f" age {s['report_age_h']:.1f}h" if s["report_age_h"] is not None else "")  # noqa: E731
        print(f"  {g['tipoff_utc']}  {fmt(a)}  @  {fmt(h)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["collect", "import-snapshot", "import-history", "coverage", "eligibility", "health"])
    ap.add_argument("sport", choices=["nba", "nfl"])
    ap.add_argument("file", nargs="*")
    ap.add_argument("--db", default="engine.db")
    ap.add_argument("--slot", choices=sorted(SLOTS))
    ap.add_argument("--raw-dir", default=os.path.join("data", "nba_snapshots"))
    ap.add_argument("--days", type=int, default=None, help="coverage: days shown (default 7); health: days checked (default 2)")
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--wait", type=int, default=120, help="seconds between attempts")
    a = ap.parse_args(argv)
    conn = db.connect(a.db)
    try:
        return _dispatch(conn, a, ap)
    finally:
        conn.close()


def _dispatch(conn, a, ap):
    if a.sport == "nfl":
        if a.cmd == "collect":
            code, r = collect_nfl(conn, os.path.join(os.path.dirname(a.raw_dir) or ".", "nfl_snapshots"))
            print("collect nfl:", {k: v for k, v in r.items() if k in ("outcome", "rows", "added", "rejects", "error")})
            return code
        if a.cmd == "import-history":
            for k, v in import_nfl_history(conn, a.file).items():
                print(k, v)
            return 0
        if a.cmd == "coverage":
            print_nfl_pulls(conn)
            print()
        if a.cmd in ("eligibility", "coverage"):
            print_eligibility(conn, "nfl")
            for b in conn.execute("SELECT retrieved_utc, outcome, rows_read, rows_added, error FROM injury_batches "
                                  "WHERE sport='nfl' ORDER BY batch_id DESC LIMIT 10"):
                print("  pull", dict(b))
            return 0
        ap.error(f"{a.cmd} is not available for nfl")
    if a.cmd in ("import-history", "eligibility"):
        ap.error(f"{a.cmd} is only for nfl")
    if a.cmd == "health":
        ok, lines = health(conn, "nba", a.days or 2)
        print("\n".join(lines))
        print("HEALTHY: every due slot has a successful snapshot" if ok else
              "NOT HEALTHY: a due slot failed or was missed, or nothing has been collected yet")
        return 0 if ok else 1
    if a.cmd == "collect":
        code, r = collect(conn, a.slot, a.raw_dir, attempts=a.attempts, wait_s=a.wait)
        print("collect:", {k: v for k, v in (r or {}).items() if k in ("outcome", "added", "changed_teams", "unparsed", "error")})
        return code
    if a.cmd == "import-snapshot":
        if len(a.file) != 1:
            ap.error("import-snapshot needs one FILE")
        print(import_snapshot(conn, a.file[0], a.slot))
        return 0
    print_coverage(conn, a.days or 7)
    return 0


if __name__ == "__main__":
    sys.exit(main())
