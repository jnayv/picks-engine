"""Command line for ingestion, integrity checks and coverage.
  python3 ingest_cli.py nfl [--db engine.db] [--from-file games.csv] [--cache-dir data_cache] [--refresh]
  python3 ingest_cli.py tennis --noncommercial [--tour atp|wta] [--years 2000-2025] [--from-dir DIR]
  python3 ingest_cli.py nfl-stats [--years 1999-2026] [--out-dir data_cache/nfl_stats]   (player stats for model v2)
  python3 ingest_cli.py check | coverage
Exit codes: 0 ok, 1 failure (download/schema), 2 integrity errors found."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import ingest
from db import connect
from evaluation import coverage
from integrity import check

CONFIRM = ("Sackmann data is CC BY-NC-SA 4.0: non-commercial use only, credit Jeff Sackmann / Tennis Abstract, "
           "share-alike. Re-run with --noncommercial to confirm your use qualifies.")


def _years(spec):
    if "-" in spec:
        a, b = spec.split("-")
        return list(range(int(a), int(b) + 1))
    return [int(x) for x in spec.split(",")]


def _report_check(conn):
    issues = check(conn)
    for sev, code, detail in issues[:50]:
        print(f"  [{sev}] {code}: {detail}")
    print(f"integrity: {len(issues)} issue(s)" + (" (showing first 50)" if len(issues) > 50 else ""))
    return 2 if any(i[0] == "error" for i in issues) else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("nfl", "tennis", "check", "coverage"):
        p = sub.add_parser(name)
        p.add_argument("--db", default="engine.db")
        if name in ("nfl", "tennis"):
            p.add_argument("--cache-dir", default="data_cache")
            p.add_argument("--refresh", action="store_true")
    sub.choices["nfl"].add_argument("--from-file")
    sub.choices["nfl"].add_argument("--observed", help="UTC time the file was downloaded (default now); "
                                    "odds for games before this time are treated as closing lines")
    ns = sub.add_parser("nfl-stats")
    ns.add_argument("--years", default=f"1999-{datetime.now().year}")
    ns.add_argument("--out-dir", default="data_cache/nfl_stats")
    ns.add_argument("--refresh", action="store_true")
    t = sub.choices["tennis"]
    t.add_argument("--tour", default="atp", choices=["atp", "wta"])
    t.add_argument("--years", default=f"2000-{datetime.now().year}")
    t.add_argument("--from-dir")
    t.add_argument("--noncommercial", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "nfl-stats":
        rc = 0
        for y in _years(a.years):
            try:
                ingest.fetch_file(ingest.NFL_STATS_URL.format(year=y), Path(a.out_dir) / f"stats_player_week_{y}.csv", a.refresh)
                print(y, "ok")
            except RuntimeError as e:
                print(y, "FAILED:", e)
                rc = 1
        return rc
    if a.cmd == "tennis" and not a.noncommercial:
        print(CONFIRM)
        return 1
    conn = connect(a.db)
    rc = 0
    try:
        if a.cmd == "nfl":
            text = Path(a.from_file).read_text(encoding="utf-8-sig", errors="replace") if a.from_file else \
                ingest.fetch(ingest.NFL_URL, a.cache_dir, a.refresh)
            print(json.dumps(ingest.import_nfl(conn, text, observed=a.observed), indent=1))
        elif a.cmd == "tennis":
            for y in _years(a.years):
                try:
                    fn = f"{a.tour}_matches_{y}.csv"
                    text = (Path(a.from_dir) / fn).read_text(encoding="utf-8-sig", errors="replace") if a.from_dir else \
                        ingest.fetch(ingest.TENNIS_URL.format(tour=a.tour, year=y), a.cache_dir, a.refresh)
                    r = ingest.import_tennis(conn, text, a.tour, source=fn)
                    print(y, {k: v for k, v in r.items() if k != "sha256"})
                except (RuntimeError, OSError) as e:
                    print(y, "FAILED:", e)
                    rc = 1
        elif a.cmd == "coverage":
            print(json.dumps(coverage(conn), indent=1, default=str))
            return 0
        rc = max(rc, _report_check(conn))
    except ingest.SchemaError as e:
        print("SCHEMA ERROR (nothing imported):", e)
        return 1
    except RuntimeError as e:
        print("DOWNLOAD FAILED (nothing imported):", e)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
