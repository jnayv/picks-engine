"""Stage 3: ESPN NBA snapshot parsing, scheduled collection, failures, duplicates and the coverage
report (design sections 3 and 9.2). The sample page follows the structure of ESPN's injuries JSON
as read on 2026-11-25; player names here are made up."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import injury_cli as CLI  # noqa: E402
import injury_ingest as I  # noqa: E402
import injury_store as S  # noqa: E402


def entry(pid, name, status, abbr, detail="Strain", ret="2026-12-01"):
    return {"id": "9" + pid, "status": status, "date": "2026-11-24T15:00Z", "shortComment": f"{name} update",
            "athlete": {"displayName": name, "links": [{"href": f"https://www.espn.com/nba/player/_/id/{pid}/x"}],
                        "position": {"abbreviation": "G"}, "team": {"abbreviation": abbr}},
            "type": {"description": status.lower()},
            "details": {"type": "Calf", "detail": detail, "side": "Left", "returnDate": ret,
                        "fantasyStatus": {"abbreviation": "OUT"}}}


def page(**teams):
    names = {v: k for k, v in I.NBA_TEAMS.items()}
    return json.dumps({"timestamp": "2026-11-24T16:00:00Z", "status": "success",
                       "injuries": [{"id": str(i), "displayName": names[abbr], "injuries": rows}
                                    for i, (abbr, rows) in enumerate(teams.items(), 1)]})


PAGE1 = page(BOS=[entry("101", "Al One", "Out", "BOS"), entry("102", "Bo Two", "Day-To-Day", "BOS")],
             NY=[entry("201", "Cy Three", "Questionable", "NY")])
GAME_START = "2026-11-25T00:30:00+00:00"


class Parse(unittest.TestCase):
    def test_parse_maps_status_and_keeps_raw(self):
        teams, unparsed, sha = I.parse_espn_nba(PAGE1)
        self.assertEqual(unparsed, [])
        bos = {o["player_id"]: o for o in teams["BOS"]}
        self.assertEqual(bos["101"]["status"], "out")
        self.assertEqual((bos["102"]["status"], bos["102"]["raw_status"]), ("questionable", "Day-To-Day"))
        self.assertEqual(bos["101"]["injury_detail"], "Left Calf Strain")
        self.assertEqual(bos["101"]["extra"]["return_date"], "2026-12-01")

    def test_unknown_status_is_unknown_not_guessed(self):
        teams, _, _ = I.parse_espn_nba(page(BOS=[entry("101", "Al One", "Mystery", "BOS")]))
        self.assertEqual((teams["BOS"][0]["status"], teams["BOS"][0]["raw_status"]), ("unknown", "Mystery"))

    def test_unreadable_page_raises(self):
        for bad in ("<html>blocked</html>", json.dumps({"status": "error"}), ""):
            with self.assertRaises(I.PageError):
                I.parse_espn_nba(bad)

    def test_broken_team_is_unparsed_rest_still_counts(self):
        doc = json.loads(PAGE1)
        doc["injuries"][1]["injuries"] = "garbled"
        teams, unparsed, _ = I.parse_espn_nba(json.dumps(doc))
        self.assertIn("BOS", teams)
        self.assertEqual(unparsed, ["NY"])

    def test_unidentifiable_team_makes_absent_teams_unparsed(self):
        doc = json.loads(PAGE1)
        doc["injuries"].append({"displayName": "???", "injuries": None})
        teams, unparsed, _ = I.parse_espn_nba(json.dumps(doc))
        self.assertIn("LAL", unparsed)                # can't claim LAL is "not listed" any more
        self.assertNotIn("BOS", unparsed)

    def test_team_codes_match_engine_database(self):
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine.db")
        if not os.path.exists(p):
            self.skipTest("engine.db not present")
        import sqlite3
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        abbrs = set()
        for (ctx,) in c.execute("SELECT context FROM events WHERE sport='nba' AND commence_utc > '2025-10-01'"):
            d = json.loads(ctx)
            abbrs |= {d.get("home_abbr"), d.get("away_abbr")}
        c.close()
        self.assertEqual(sorted(abbrs), I.NBA_ABBRS)


class CollectBase(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.dir = tempfile.mkdtemp()
        self.t = datetime(2026, 11, 24, 16, 0, 5, tzinfo=timezone.utc)      # 11:00 ET slot

    def tearDown(self):
        self.c.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_collect(self, fetch, when=None, slot="11am", attempts=3):
        clock = [when or self.t]

        def now():
            return clock[0]

        def sleep(s):
            clock[0] = clock[0] + timedelta(seconds=s)
        return CLI.collect(self.c, slot, self.dir, fetch=fetch, attempts=attempts, wait_s=120, sleep=sleep, now=now)

    def count(self, sql):
        return self.c.execute(sql).fetchone()[0]


class Collect(CollectBase):
    def test_success_stores_snapshot_and_raw_file(self):
        code, r = self.run_collect(lambda: PAGE1)
        self.assertEqual((code, r["outcome"], r["added"]), (0, "ok", 3))
        raw = [f for f in os.listdir(self.dir) if f.endswith(".json")]
        self.assertEqual(raw, ["espn_nba_20261124T160005Z.json"])
        b = self.c.execute("SELECT * FROM injury_batches").fetchone()
        self.assertEqual((b["slot"], b["scheduled_utc"], b["outcome"]), ("11am", "2026-11-24T16:00:00+00:00", "ok"))
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_coverage WHERE state='not_listed'"), 28)

    def test_every_failed_attempt_recorded_then_exit_1(self):
        def boom():
            raise OSError("connection reset")
        code, r = self.run_collect(boom)
        self.assertEqual(code, 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_batches WHERE outcome='failed'"), 3)
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_observations"), 0)
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_coverage"), 0)
        self.assertEqual(len([f for f in os.listdir(self.dir) if f.endswith(".err.txt")]), 3)

    def test_retry_succeeds_after_failure(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError("slow")
            return PAGE1
        code, r = self.run_collect(flaky)
        self.assertEqual((code, r["outcome"]), (0, "ok"))
        outs = [x[0] for x in self.c.execute("SELECT outcome FROM injury_batches ORDER BY batch_id")]
        self.assertEqual(outs, ["failed", "ok"])

    def test_blocked_page_is_failed_not_empty_list(self):
        code, r = self.run_collect(lambda: "<html>Access denied</html>", attempts=1)
        self.assertEqual((code, r["outcome"]), (1, "failed"))
        a = S.availability(self.c, "nba", "LAL", "2026-11-24T23:30:00Z", GAME_START)
        self.assertEqual(a["state"], "missing")          # NOT "not_listed": the page said nothing

    def test_reimport_of_saved_file_is_noop(self):
        self.run_collect(lambda: PAGE1)
        path = os.path.join(self.dir, "espn_nba_20261124T160005Z.json")
        r = CLI.import_snapshot(self.c, path, "11am")
        self.assertTrue(r["duplicate"])
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_batches"), 1)

    def test_import_refuses_file_without_retrieval_stamp(self):
        p = os.path.join(self.dir, "injuries.json")
        with open(p, "w") as f:
            f.write(PAGE1)
        with self.assertRaises(SystemExit):
            CLI.import_snapshot(self.c, p)

    def test_second_identical_collection_is_unchanged(self):
        self.run_collect(lambda: PAGE1)
        code, r = self.run_collect(lambda: PAGE1, when=datetime(2026, 11, 24, 22, 0, 9, tzinfo=timezone.utc), slot="5pm")
        self.assertEqual((code, r["outcome"], r["added"]), (0, "unchanged", 0))
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_observations"), 3)

    def test_lock_prevents_overlap(self):
        lock = os.path.join(self.dir, ".collect.lock")
        open(lock, "w").close()
        code, _ = self.run_collect(lambda: PAGE1)
        self.assertEqual(code, 2)
        self.assertEqual(self.count("SELECT COUNT(*) FROM injury_batches"), 0)

    def test_catch_up_run_keeps_slot_but_real_time(self):
        late = datetime(2026, 11, 24, 18, 40, 0, tzinfo=timezone.utc)       # computer woke at 1:40 PM ET
        self.run_collect(lambda: PAGE1, when=late)
        b = self.c.execute("SELECT * FROM injury_batches").fetchone()
        self.assertEqual((b["scheduled_utc"], b["retrieved_utc"]), ("2026-11-24T16:00:00+00:00", "2026-11-24T18:40:00+00:00"))


    def test_run_before_todays_slot_is_late_run_of_yesterdays_slot(self):
        early = datetime(2026, 11, 25, 14, 0, 0, tzinfo=timezone.utc)      # woke at 9 AM ET, before 11 AM
        self.run_collect(lambda: PAGE1, when=early)
        b = self.c.execute("SELECT * FROM injury_batches").fetchone()
        self.assertEqual(b["scheduled_utc"], "2026-11-24T16:00:00+00:00")   # yesterday's 11 AM, 22 h late
        rows = CLI.slot_status(self.c, "nba", 2, now=datetime(2026, 11, 25, 15, 0, tzinfo=timezone.utc))
        got = {(r["date"], r["slot"]): r["status"] for r in rows}
        self.assertEqual(got[("2026-11-25", "11am")], "pending")            # today's slot not yet satisfied
        self.assertEqual(got[("2026-11-24", "5pm")], "missed")              # never shown as unchanged


class Health(CollectBase):
    def test_empty_database_is_not_healthy(self):
        ok, lines = CLI.health(self.c, now=datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertIn("latest successful snapshot: NONE", lines)

    def test_missed_or_failed_slot_is_not_healthy_unchanged_is(self):
        for when, slot in ((datetime(2026, 11, 24, 16, 0, 1, tzinfo=timezone.utc), "11am"),
                           (datetime(2026, 11, 24, 22, 0, 1, tzinfo=timezone.utc), "5pm"),
                           (datetime(2026, 11, 25, 16, 0, 1, tzinfo=timezone.utc), "11am")):
            self.run_collect(lambda: PAGE1, when=when, slot=slot)                 # ok, then unchanged x2
        ok, _ = CLI.health(self.c, now=datetime(2026, 11, 25, 20, 0, tzinfo=timezone.utc))
        self.assertTrue(ok)
        ok, lines = CLI.health(self.c, now=datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc))
        self.assertFalse(ok)                                                       # 11/25 5pm missed
        self.assertIn("2026-11-25 5pm: missed (0 attempt(s))", lines)


class Coverage(CollectBase):
    def test_slot_report_ok_unchanged_failed_missed(self):
        day2 = datetime(2026, 11, 25, 16, 0, 1, tzinfo=timezone.utc)
        self.run_collect(lambda: PAGE1)                                                     # 11/24 11am ok
        self.run_collect(lambda: PAGE1, when=datetime(2026, 11, 24, 22, 0, 2, tzinfo=timezone.utc), slot="5pm")  # unchanged

        def boom():
            raise OSError("down")
        self.run_collect(boom, when=day2)                                                    # 11/25 11am failed
        rows = CLI.slot_status(self.c, "nba", 2, now=datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc))
        got = [(r["date"], r["slot"], r["status"]) for r in rows]
        self.assertEqual(got, [("2026-11-24", "11am", "ok"), ("2026-11-24", "5pm", "unchanged"),
                               ("2026-11-25", "11am", "failed"), ("2026-11-25", "5pm", "missed")])

    def test_missed_slot_is_never_unchanged_and_game_goes_stale(self):
        self.run_collect(lambda: PAGE1)                          # 11 AM only; the 5 PM run never happened
        rows = CLI.slot_status(self.c, "nba", 1, now=datetime(2026, 11, 24, 23, 0, tzinfo=timezone.utc))
        self.assertEqual([r["status"] for r in rows], ["ok", "missed"])
        f = S.freshness(self.c, "nba", "BOS", "2026-11-24T23:30:00Z", GAME_START)
        self.assertEqual((f["freshness"], f["report_age_h"]), ("stale", 7.499))

    def test_pending_slot_not_counted_as_missed(self):
        rows = CLI.slot_status(self.c, "nba", 1, now=datetime(2026, 11, 24, 15, 0, tzinfo=timezone.utc))
        self.assertEqual([r["status"] for r in rows], ["pending", "pending"])

    def test_game_freshness_report(self):
        db.add_event(self.c, "nba:1", "nba", "2", "18", GAME_START,
                     context=dict(season=2027, home_abbr="BOS", away_abbr="NY"))
        self.run_collect(lambda: PAGE1, when=datetime(2026, 11, 24, 22, 0, 0, tzinfo=timezone.utc), slot="5pm")
        g = CLI.game_freshness(self.c, now=datetime(2026, 11, 24, 20, 0, tzinfo=timezone.utc))
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["home"]["freshness"], g[0]["home"]["report_age_h"]), ("fresh", 1.5))
        self.assertEqual(g[0]["away"]["listed"], "listed")


if __name__ == "__main__":
    unittest.main()
