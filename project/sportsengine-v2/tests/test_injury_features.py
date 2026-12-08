"""Stage 7: as-of injury features (design sections 2, 3; revisions 6 and correction 2)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import injury_features as F  # noqa: E402
import injury_store as S  # noqa: E402

P_NBA = {"out": 0.0, "doubtful": 0.1, "questionable": 0.5, "probable": 0.9, "available": 1.0}
GAME = dict(id="nba:1", date="2026-11-25T00:30:00+00:00", home="BOS", away="NY")
TEAMS = ["BOS", "NY"]


def val(pid, v, role="G", unc=0.1):
    return dict(player_id=pid, role=role, value=v, uncertainty=unc, exp_minutes=30)


VALUES = {"home": {"a": val("a", 8.0), "b": val("b", 4.0), "c": val("c", 1.0, "F")},
          "away": {"x": val("x", 6.0), "y": val("y", 3.0, "F")}}


class Features(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")

    def tearDown(self):
        self.c.close()

    def snap(self, when, teams):
        S.ingest_snapshot(self.c, "nba", "espn_nba", when, teams, TEAMS)

    def feats(self, values=VALUES, game=GAME):
        return F.game_features(self.c, "nba", game, values, P_NBA)

    def test_out_counts_fully_questionable_half(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="out")],
                                           "NY": [dict(player_id="x", status="questionable")]})
        f = self.feats()
        self.assertEqual(f["home"]["value_lost"], 8.0)
        self.assertEqual(f["away"]["value_lost"], 3.0)
        self.assertEqual(f["diff"]["value_lost"], 5.0)

    def test_missing_report_sets_flag_and_subtracts_nothing(self):
        f = self.feats()
        self.assertEqual((f["home"]["missing_info"], f["home"]["value_lost"]), (1, 0.0))

    def test_not_listed_is_not_missing(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="out")]})
        self.assertEqual(self.feats()["away"]["missing_info"], 0)

    def test_stale_flag(self):
        self.snap("2026-11-24T16:00:00Z", {"BOS": [dict(player_id="a", status="out")]})
        f = self.feats()
        self.assertEqual((f["home"]["stale"], f["home"]["value_lost"]), (1, 8.0))

    def test_unknown_status_flagged_not_subtracted(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="unknown", raw_status="Mystery")]})
        f = self.feats()
        self.assertEqual((f["home"]["unknown_status"], f["home"]["value_lost"]), (1, 0.0))

    def test_unmatched_player_reported_not_guessed(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="zzz", status="out")]})
        f = self.feats()
        self.assertEqual((f["home"]["unmatched"], f["home"]["value_lost"]), (1, 0.0))

    def test_two_absences_in_one_role_count_more_than_one(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="out")]})
        one = self.feats()["home"]
        self.snap("2026-11-24T22:30:00Z", {"BOS": [dict(player_id="a", status="out"), dict(player_id="b", status="out")]})
        two = self.feats()["home"]
        self.assertEqual((one["same_role_multi"], two["same_role_multi"]), (0, 1))
        self.assertEqual(two["both_handlers_out"], 1)
        self.assertGreater(two["value_lost"], one["value_lost"])

    def test_later_injury_news_does_not_change_features(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="questionable")]})
        before = self.feats()
        self.snap("2026-11-24T23:50:00Z", {"BOS": [dict(player_id="a", status="out")]})   # after T
        self.assertEqual(self.feats(), before)

    def test_same_prediction_time_as_control(self):
        f = self.feats()
        self.assertEqual(f["T"], "2026-11-24T23:30:00+00:00")
        self.assertEqual(F.prediction_time("nfl", "2026-11-29T18:00:00Z").isoformat(), "2026-11-29T16:00:00+00:00")

    def test_market_is_never_an_input(self):
        self.snap("2026-11-24T22:00:00Z", {"BOS": [dict(player_id="a", status="out")]})
        a = self.feats()
        b = self.feats(game=dict(GAME, mkt=0.9, home_ml=-400))
        self.assertEqual(a, b)
        import inspect
        self.assertNotIn("mkt", inspect.signature(F.game_features).parameters)

    def test_nfl_starters_out_by_unit(self):
        db.add_event(self.c, "nfl:2015_04_NYJ_MIA", "nfl", "MIA", "NYJ", "2015-10-04T17:00:00+00:00", context=dict(season=2015))
        S.ingest_report(self.c, "nfl", "nflverse_injuries", "2026-11-25T20:00:00Z",
                        [dict(team="MIA", player_id=p, status="out", for_event="nfl:2015_04_NYJ_MIA", for_week="2015_04",
                              published_utc="2015-10-02T20:00:00Z", time_quality="inferred_publication") for p in ("t1", "t2")])
        g = dict(id="nfl:2015_04_NYJ_MIA", date="2015-10-04T17:00:00+00:00", home="MIA", away="NYJ")
        tv = {"home": {"t1": val("t1", 1.0, "OL", 0), "t2": val("t2", 1.0, "OL", 0)}, "away": {}}
        p_play = {"out": 0.01, "doubtful": 0.05, "questionable": 0.6, "probable": 0.95, "available": 0.7}
        strict = F.game_features(self.c, "nfl", g, tv, p_play, mode="strict")
        self.assertEqual(strict["home"]["missing_info"], 1)              # inferred rows not strict-eligible
        inc = F.game_features(self.c, "nfl", g, tv, p_play, mode="inclusive")
        self.assertEqual((inc["home"]["starters_out_OL"], inc["home"]["same_role_multi"]), (2, 1))


if __name__ == "__main__":
    unittest.main()
