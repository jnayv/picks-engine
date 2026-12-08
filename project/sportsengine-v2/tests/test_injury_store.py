"""Stage 2: injury store. Immutability, the two timestamp paths, as-of visibility, coverage and
NBA snapshot freshness (design sections 1, 3 and 9.1-9.2)."""
import os
import sqlite3
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import injury_store as S  # noqa: E402

GAME = "2026-11-25T00:30:00+00:00"          # 7:30 PM ET tip-off on Nov 24
T = "2026-11-24T23:30:00+00:00"             # prediction time: tip-off minus 1 h
TEAMS = ["BOS", "NYK", "LAL"]


def obs(pid, status="out", **kw):
    return dict(player_id=pid, player_name=pid.title(), status=status, raw_status=status.title(), **kw)


def hist(pid, published, tier="inferred_publication", team="KC", week="2014_05", status="out"):
    return dict(team=team, player_id=pid, status=status, for_week=week, published_utc=published, time_quality=tier)


class Base(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")

    def tearDown(self):
        self.c.close()

    def snap(self, when, teams, unparsed=(), all_teams=TEAMS, source="espn_nba"):
        return S.ingest_snapshot(self.c, "nba", source, when, teams, all_teams, unparsed)


class Immutability(Base):
    def test_rows_cannot_be_edited_or_deleted(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1")]})
        for t in ("injury_batches", "injury_observations", "injury_coverage"):
            with self.assertRaises(sqlite3.DatabaseError, msg=t):
                self.c.execute(f"UPDATE {t} SET sport='x'")
            with self.assertRaises(sqlite3.DatabaseError, msg=t):
                self.c.execute(f"DELETE FROM {t}")

    def test_status_change_keeps_both_rows(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1", "questionable")]})
        self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1", "out")]})
        rows = self.c.execute("SELECT status FROM injury_observations WHERE player_id='p1' ORDER BY obs_id").fetchall()
        self.assertEqual([r[0] for r in rows], ["questionable", "out"])


class TimestampPaths(Base):
    """Clarification 1: historical rows use source publication times; prospective rows use the real
    retrieval time and only for games after retrieval; retrieval never establishes history."""

    def test_historical_path_uses_published_time(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [hist("A", "2014-10-03T20:00:00Z")])
        a = S.availability(self.c, "nfl", "KC", "2014-10-05T15:00:00Z", "2014-10-05T17:00:00Z", mode="inclusive",
                           scope="week:2014_05")
        self.assertIn("A", a["players"])          # visible from its publication time, not from 2026 retrieval

    def test_historical_row_invisible_before_publication(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [hist("A", "2014-10-03T20:00:00Z")])
        a = S.availability(self.c, "nfl", "KC", "2014-10-03T19:59:00Z", "2014-10-05T17:00:00Z", mode="inclusive",
                           scope="week:2014_05")
        self.assertEqual(a["players"], {})
        self.assertEqual(a["state"], "missing")

    def test_prospective_row_visible_after_retrieval(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1")]})
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertIn("p1", a["players"])
        self.assertEqual(a["state"], "reported")

    def test_prospective_row_invisible_before_retrieval(self):
        self.snap("2026-11-24T23:45:00Z", {"BOS": [obs("p1")]})            # captured after T
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertEqual(a["players"], {})
        self.assertEqual(a["state"], "missing")

    def test_retrieval_never_establishes_historical_availability(self):
        # a list captured today must be invisible to every game that started before the capture,
        # in strict and inclusive mode, even when the prediction time is set later
        self.snap("2026-11-25T20:00:00Z", {"BOS": [obs("p1")]})
        for mode in S.MODES:
            for as_of in ("2026-11-24T23:30:00Z", "2026-11-26T00:00:00Z"):
                a = S.availability(self.c, "nba", "BOS", as_of, GAME, mode=mode)
                self.assertEqual((a["players"], a["state"]), ({}, "missing"), (mode, as_of))
        row = self.c.execute("SELECT * FROM injury_observations").fetchone()
        self.assertFalse(S.visible(row, "2030-01-01T00:00:00Z", "2014-10-05T17:00:00Z", "inclusive"))

    def test_strict_mode_excludes_inferred(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [hist("A", "2014-10-03T20:00:00Z")])
        args = (self.c, "nfl", "KC", "2014-10-05T15:00:00Z", "2014-10-05T17:00:00Z")
        self.assertEqual(S.availability(*args, mode="strict", scope="week:2014_05")["players"], {})
        self.assertIn("A", S.availability(*args, mode="inclusive", scope="week:2014_05")["players"])

    def test_unreliable_never_visible(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [dict(hist("A", "2014-10-03T20:00:00Z"), time_quality="unreliable")])
        for mode in S.MODES:
            a = S.availability(self.c, "nfl", "KC", "2030-01-01T00:00:00Z", "2014-10-05T17:00:00Z", mode=mode)
            self.assertEqual(a["players"], {})

    def test_published_after_kickoff_not_visible(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [hist("A", "2014-10-05T18:00:00Z")])
        a = S.availability(self.c, "nfl", "KC", "2014-10-06T00:00:00Z", "2014-10-05T17:00:00Z", mode="inclusive")
        self.assertEqual(a["players"], {})

    def test_no_path_upgrades_to_verified(self):
        with self.assertRaises(ValueError):          # only sources that state publication times
            S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                            [hist("A", "2014-10-03T20:00:00Z", tier="verified_publication")])
        with self.assertRaises(ValueError):          # historical tiers need a source time
            S.ingest_report(self.c, "nfl", "x", "2026-11-25T20:00:00Z",
                            [dict(hist("A", None), published_utc=None)])
        with self.assertRaises(ValueError):          # a retrieval time cannot be back-dated
            S.ingest_report(self.c, "nfl", "x", "2026-11-25T20:00:00Z",
                            [dict(team="KC", player_id="A", status="out", time_quality="modern_retrieval",
                                  retrieved_utc="2014-10-03T20:00:00Z")])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM injury_observations").fetchone()[0], 0)

    def test_verified_source_allowed(self):
        S.ingest_report(self.c, "nba", "nba_official_pdf", "2026-11-25T20:00:00Z",
                        [dict(team="BOS", player_id="p1", status="out", for_event="nba:1",
                              published_utc="2023-01-05T22:30:00Z", time_quality="verified_publication")])
        a = S.availability(self.c, "nba", "BOS", "2023-01-06T00:00:00Z", "2023-01-06T00:30:00Z",
                           mode="strict", path="report", scope="nba:1")
        self.assertIn("p1", a["players"])

    def test_inferred_shift_for_sensitivity(self):
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [hist("A", "2014-10-03T20:00:00Z")])
        args = (self.c, "nfl", "KC", "2014-10-05T13:00:00Z", "2014-10-05T17:00:00Z")
        self.assertIn("A", S.availability(*args, mode="inclusive")["players"])
        self.assertEqual(S.availability(*args, mode="inclusive", inferred_shift_h=2)["players"], {})

    def test_later_report_invisible_at_earlier_as_of(self):
        S.ingest_report(self.c, "nfl", "src", "2026-11-25T20:00:00Z", [hist("A", "2014-10-02T20:00:00Z", status="questionable")])
        S.ingest_report(self.c, "nfl", "src", "2026-11-25T21:00:00Z", [hist("A", "2014-10-03T20:00:00Z", status="out")])
        g = "2014-10-05T17:00:00Z"
        self.assertEqual(S.availability(self.c, "nfl", "KC", "2014-10-03T00:00:00Z", g, "inclusive")["players"]["A"]["status"],
                         "questionable")
        self.assertEqual(S.availability(self.c, "nfl", "KC", "2014-10-04T00:00:00Z", g, "inclusive")["players"]["A"]["status"],
                         "out")


class CoverageAndFreshness(Base):
    """Clarification 2 and design 9.2: report age, content age, stale, missing vs unchanged."""

    def test_no_report_means_missing_not_healthy(self):
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertEqual((a["state"], a["freshness"], a["players"]), ("missing", "missing", {}))

    def test_reimporting_same_snapshot_adds_nothing(self):
        r1 = self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1")]})
        r2 = self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1")]})
        self.assertTrue(r2["duplicate"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM injury_batches").fetchone()[0], 1)
        self.assertEqual(r1["added"], 1)

    def test_unchanged_snapshot_refreshes_report_age_without_duplicate_rows(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1")]})
        r = self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1")]})
        self.assertEqual((r["outcome"], r["added"]), ("unchanged", 0))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM injury_observations").fetchone()[0], 1)
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertAlmostEqual(a["report_age_h"], 1.5)            # from the 22:00 re-check
        self.assertAlmostEqual(a["content_age_h"], 7.5)           # list last changed at 16:00
        self.assertEqual(a["freshness"], "fresh")
        self.assertIn("p1", a["players"])

    def test_failed_run_is_missing_and_never_refreshes_age(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1")]})        # 11 AM ET ok
        S.record_failed(self.c, "nba", "espn_nba", "2026-11-24T22:00:00Z", "HTTP 503", slot="5pm")
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertAlmostEqual(a["report_age_h"], 7.5)            # still the 16:00 snapshot
        self.assertEqual(a["freshness"], "stale")                 # > 6 h
        self.assertEqual(self.c.execute("SELECT outcome FROM injury_batches ORDER BY batch_id DESC").fetchone()[0], "failed")

    def test_only_failed_runs_is_missing(self):
        S.record_failed(self.c, "nba", "espn_nba", "2026-11-24T16:00:00Z", "timeout")
        S.record_failed(self.c, "nba", "espn_nba", "2026-11-24T22:00:00Z", "timeout")
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertEqual((a["state"], a["freshness"]), ("missing", "missing"))

    def test_stale_after_six_hours(self):
        self.snap("2026-11-24T17:00:00Z", {"BOS": [obs("p1")]})        # 6.5 h before T
        self.assertEqual(S.availability(self.c, "nba", "BOS", T, GAME)["freshness"], "stale")
        self.snap("2026-11-24T18:00:00Z", {"BOS": [obs("p1")]})        # 5.5 h before T
        self.assertEqual(S.availability(self.c, "nba", "BOS", T, GAME)["freshness"], "fresh")

    def test_earlier_day_snapshot_is_missing(self):
        self.snap("2026-11-23T22:00:00Z", {"BOS": [obs("p1")]})        # 5 PM ET the day before
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertEqual(a["freshness"], "missing")
        self.assertAlmostEqual(a["report_age_h"], 25.5)                 # age still recorded

    def test_not_listed_is_distinct_from_healthy(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p1")]})
        a = S.availability(self.c, "nba", "NYK", T, GAME)               # page fine, NYK has no entries
        self.assertEqual((a["state"], a["players"], a["freshness"]), ("not_listed", {}, "fresh"))
        self.assertNotEqual(a["state"], "healthy")

    def test_unparsed_team_is_not_covered(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1")]})
        r = self.snap("2026-11-24T22:00:00Z", {}, unparsed=["BOS"])
        self.assertEqual(r["outcome"], "partial")
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertAlmostEqual(a["report_age_h"], 7.5)                  # falls back to the 16:00 list
        self.assertEqual(a["freshness"], "stale")

    def test_player_removed_from_later_list(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [obs("p1"), obs("p2")]})
        self.snap("2026-11-24T22:00:00Z", {"BOS": [obs("p2")]})
        a = S.availability(self.c, "nba", "BOS", T, GAME)
        self.assertEqual(sorted(a["players"]), ["p2"])
        early = S.availability(self.c, "nba", "BOS", "2026-11-24T17:00:00Z", GAME)
        self.assertEqual(sorted(early["players"]), ["p1", "p2"])


class EasternTime(unittest.TestCase):
    def test_et_matches_zoneinfo(self):
        from zoneinfo import ZoneInfo
        et = ZoneInfo("America/New_York")
        for y in (2009, 2016, 2021, 2026):
            for m in range(1, 13):
                for d in (1, 8, 14, 15):
                    for h in (5, 6, 7, 12, 23):
                        t = datetime(y, m, d, h, tzinfo=timezone.utc)
                        self.assertEqual(S.to_et(t).utcoffset(), t.astimezone(et).utcoffset(), t)

    def test_et_to_utc(self):
        self.assertEqual(S.et_to_utc(datetime(2026, 11, 25, 11)).isoformat(), "2026-11-25T16:00:00+00:00")
        self.assertEqual(S.et_to_utc(datetime(2026, 7, 1, 17)).isoformat(), "2026-07-01T21:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
