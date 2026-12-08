"""Stage 4: nflverse injury import, timestamp tiers and the eligibility report (design 1, 9.1)."""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import injury_cli as CLI  # noqa: E402
import injury_ingest as I  # noqa: E402
import injury_store as S  # noqa: E402

HDR = ("season,game_type,team,week,gsis_id,position,full_name,first_name,last_name,report_primary_injury,"
       "report_secondary_injury,report_status,practice_primary_injury,practice_secondary_injury,practice_status,"
       "date_modified\n")
SUN = "2015-10-04T17:00:00+00:00"        # Sunday 1 PM ET
RETRIEVED = "2026-11-25T22:00:00+00:00"


def line(team, pid, status, dm="", week=4, season=2015, practice="Limited Participation in Practice"):
    return f"{season},REG,{team},{week},{pid},WR,P {pid},P,{pid},Knee,,{status},Knee,,{practice},{dm}\n"


class NFLImport(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        db.add_event(self.c, "nfl:2015_04_NYJ_MIA", "nfl", "MIA", "NYJ", SUN, context=dict(season=2015))
        db.add_event(self.c, "nfl:2015_04_KC_GB", "nfl", "GB", "KC", "2015-09-29T00:30:00+00:00",
                     context=dict(season=2015))                                  # Monday night
        db.add_event(self.c, "nfl:2026_13_LA_SEA", "nfl", "SEA", "LA", "2026-11-29T21:25:00+00:00",
                     context=dict(season=2026))

    def tearDown(self):
        self.c.close()

    def parse(self, text, retrieved=RETRIEVED):
        return I.parse_nflverse_injuries(HDR + text, I.nfl_kickoffs(self.c), retrieved)

    def test_date_modified_before_kickoff_gives_inferred(self):
        rows, _ = self.parse(line("MIA", "A", "Out", "2015-10-03T15:00:00Z"))
        o = rows[0]
        self.assertEqual(o["time_quality"], "inferred_publication")
        # later of the rule time (Fri 4 PM ET = 20:00 UTC) and date_modified (Sat 15:00 UTC)
        self.assertEqual(o["published_utc"], "2015-10-03T15:00:00+00:00")

    def test_modified_after_kickoff_is_unreliable(self):
        rows, _ = self.parse(line("MIA", "A", "Out", "2015-10-04T18:00:00Z"))
        self.assertEqual(rows[0]["time_quality"], "unreliable")

    def test_no_date_modified_uses_rule_time(self):
        rows, _ = self.parse(line("MIA", "A", "Questionable"))
        self.assertEqual((rows[0]["time_quality"], rows[0]["published_utc"]),
                         ("inferred_publication", "2015-10-02T20:00:00+00:00"))        # Friday 4 PM ET
        rows, _ = self.parse(line("GB", "B", "Out", week=4))                           # Monday game
        self.assertEqual(rows[0]["published_utc"], "2015-09-27T20:00:00+00:00")        # Sunday 4 PM ET

    def test_future_game_is_prospective_at_real_retrieval(self):
        rows, _ = self.parse(line("SEA", "C", "Out", season=2026, week=13))
        self.assertEqual((rows[0]["time_quality"], rows[0]["retrieved_utc"]), ("modern_retrieval", RETRIEVED))

    def test_no_row_is_ever_verified(self):
        text = line("MIA", "A", "Out", "2015-10-03T15:00:00Z") + line("MIA", "B", "") + line("SEA", "C", "Out", season=2026, week=13)
        rows, _ = self.parse(text)
        self.assertNotIn("verified_publication", {o["time_quality"] for o in rows})

    def test_status_mapping(self):
        rows, _ = self.parse(line("MIA", "A", "") + line("MIA", "B", "Note") + line("MIA", "C", "Probable"))
        got = {o["player_id"]: (o["status"], o["raw_status"]) for o in rows}
        self.assertEqual(got, {"A": ("available", None), "B": ("unknown", "Note"), "C": ("probable", "Probable")})

    def test_unmatched_rows_rejected_and_counted(self):
        rows, rej = self.parse(line("BUF", "A", "Out"))
        self.assertEqual((rows, rej), ([], {"no_matching_game": 1}))

    def test_team_alias_matches(self):
        db.add_event(self.c, "nfl:2015_04_STL_ARI", "nfl", "ARI", "LA", SUN, context=dict(season=2015))
        rows, _ = self.parse(line("STL", "A", "Out"))
        self.assertEqual((rows[0]["team"], rows[0]["for_event"]), ("LA", "nfl:2015_04_STL_ARI"))

    def test_reimport_of_history_adds_nothing(self):
        text = HDR + line("MIA", "A", "Out", "2015-10-03T15:00:00Z")
        r1 = I.import_nfl_injuries(self.c, text, RETRIEVED)
        r2 = I.import_nfl_injuries(self.c, text, "2026-11-26T10:00:00+00:00")       # same file, later download
        self.assertEqual((r1["added"], r2["added"]), (1, 0))

    def test_repeated_prospective_pull_only_adds_changes(self):
        q = HDR + line("SEA", "C", "Questionable", season=2026, week=13)
        o = HDR + line("SEA", "C", "Out", season=2026, week=13)
        self.assertEqual(I.import_nfl_injuries(self.c, q, "2026-11-25T22:00:00+00:00")["added"], 1)
        self.assertEqual(I.import_nfl_injuries(self.c, q, "2026-11-26T22:00:00+00:00")["added"], 0)
        self.assertEqual(I.import_nfl_injuries(self.c, o, "2026-11-27T22:00:00+00:00")["added"], 1)
        a = S.availability(self.c, "nfl", "SEA", "2026-11-27T12:00:00Z", "2026-11-29T21:25:00Z", scope="nfl:2026_13_LA_SEA")
        self.assertEqual(a["players"]["C"]["status"], "questionable")       # Friday's 'Out' not yet seen
        a = S.availability(self.c, "nfl", "SEA", "2026-11-29T19:25:00Z", "2026-11-29T21:25:00Z", scope="nfl:2026_13_LA_SEA")
        self.assertEqual(a["players"]["C"]["status"], "out")

    def test_eligibility_counts_and_percentages(self):
        text = HDR + line("MIA", "A", "Out", "2015-10-03T15:00:00Z") + line("MIA", "B", "Out", "2015-10-05T01:00:00Z") \
            + line("SEA", "C", "Out", season=2026, week=13)
        I.import_nfl_injuries(self.c, text, RETRIEVED)
        e = S.eligibility(self.c, "nfl")
        self.assertEqual(e["2015"]["rows"]["inferred_publication"], 1)
        self.assertEqual(e["2015"]["rows"]["unreliable"], 1)
        self.assertEqual(e["2015"]["pct_rows"]["unreliable"], 50.0)
        self.assertEqual(e["2015"]["strict_historical_rows"], 0)
        self.assertEqual(e["2026"]["rows"]["modern_retrieval"], 1)

    def test_strict_historical_nfl_is_empty(self):
        I.import_nfl_injuries(self.c, HDR + line("MIA", "A", "Out", "2015-10-03T15:00:00Z"), RETRIEVED)
        a = S.availability(self.c, "nfl", "MIA", "2015-10-04T15:00:00Z", SUN, mode="strict")
        self.assertEqual(a["state"], "missing")                 # the inferred row is not strict-eligible
        a = S.availability(self.c, "nfl", "MIA", "2015-10-04T15:00:00Z", SUN, mode="inclusive")
        self.assertIn("A", a["players"])


class NFLCollect(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        db.add_event(self.c, "nfl:2026_13_LA_SEA", "nfl", "SEA", "LA", "2026-11-29T21:25:00+00:00",
                     context=dict(season=2026))
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        self.c.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_collect_saves_raw_and_imports(self):
        now = lambda: datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc)  # noqa: E731
        code, r = CLI.collect_nfl(self.c, self.dir, fetch=lambda u: HDR + line("SEA", "C", "Out", season=2026, week=13), now=now)
        self.assertEqual((code, r["added"]), (0, 1))
        self.assertTrue(any(f.endswith(".csv") for f in os.listdir(self.dir)))

    def test_collect_failure_recorded(self):
        def boom(u):
            raise OSError("down")
        code, r = CLI.collect_nfl(self.c, self.dir, fetch=boom)
        self.assertEqual(code, 1)
        self.assertEqual(self.c.execute("SELECT outcome FROM injury_batches").fetchone()[0], "failed")

    def test_unchanged_failed_missed_are_distinct(self):
        text = HDR + line("SEA", "C", "Out", season=2026, week=13)
        at = lambda *a: (lambda: datetime(*a, tzinfo=timezone.utc))  # noqa: E731
        self.assertEqual(CLI.collect_nfl(self.c, self.dir, fetch=lambda u: text, now=at(2026, 11, 27, 22, 0))[1]["outcome"], "ok")
        self.assertEqual(CLI.collect_nfl(self.c, self.dir, fetch=lambda u: text, now=at(2026, 11, 28, 22, 0))[1]["outcome"],
                         "unchanged")

        def boom(u):
            raise OSError("down")
        CLI.collect_nfl(self.c, self.dir, fetch=boom, now=at(2026, 11, 29, 14, 0))
        outcomes = [r[0] for r in self.c.execute("SELECT outcome FROM injury_batches ORDER BY batch_id")]
        self.assertEqual(outcomes, ["ok", "unchanged", "failed"])
        g = CLI.nfl_game_pulls(self.c, now="2026-11-29T20:00:00+00:00")[0]
        self.assertEqual((g["status"], g["attempts"], g["failed"]), ("ok", 3, 1))   # Sat pull is after Fri 4 PM ET
        self.assertEqual(g["last_success_utc"], "2026-11-28T22:00:00+00:00")

    def test_game_status_missed_failed_before_final(self):
        sun = "2026-11-29T20:00:00+00:00"
        self.assertEqual(CLI.nfl_game_pulls(self.c, now=sun)[0]["status"], "missed")          # no attempt at all
        self.assertEqual(CLI.nfl_game_pulls(self.c, now="2026-11-26T12:00:00+00:00")[0]["status"], "pending")

        def boom(u):
            raise OSError("down")
        CLI.collect_nfl(self.c, self.dir, fetch=boom, now=lambda: datetime(2026, 11, 28, 15, 0, tzinfo=timezone.utc))
        self.assertEqual(CLI.nfl_game_pulls(self.c, now=sun)[0]["status"], "failed")
        text = HDR + line("SEA", "C", "Questionable", season=2026, week=13)
        CLI.collect_nfl(self.c, self.dir, fetch=lambda u: text, now=lambda: datetime(2026, 11, 26, 15, 0, tzinfo=timezone.utc))
        self.assertEqual(CLI.nfl_game_pulls(self.c, now=sun)[0]["status"], "before_final_report")  # Thu pull only

    def test_final_report_days(self):
        f = CLI.nfl_final_report_utc
        self.assertEqual(f("2026-11-29T21:25:00+00:00"), S.parse("2026-11-27T21:00:00+00:00"))   # Sun -> Fri 4 PM ET
        self.assertEqual(f("2026-12-01T01:15:00+00:00"), S.parse("2026-11-28T21:00:00+00:00"))   # Mon night -> Sat
        self.assertEqual(f("2026-11-26T21:30:00+00:00"), S.parse("2026-11-25T21:00:00+00:00"))   # Thu -> Wed

    def test_nfl_season(self):
        self.assertEqual(CLI.nfl_season(datetime(2027, 1, 10, tzinfo=timezone.utc)), 2026)
        self.assertEqual(CLI.nfl_season(datetime(2026, 9, 10, tzinfo=timezone.utc)), 2026)


if __name__ == "__main__":
    unittest.main()
