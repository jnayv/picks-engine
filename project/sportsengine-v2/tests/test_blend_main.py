import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import blend_main as BM  # noqa: E402
import calibration_log as CL  # noqa: E402
import db  # noqa: E402
import picks  # noqa: E402


def _grade(c, ref, bm, bb, verified=1, sport="nfl", t="2026-11-01T00:00:00+00:00"):
    for v, b in (("model", bm), ("blend", bb)):
        c.execute("INSERT INTO forecast_grades(kind,variant,ref_id,sport,event_id,created_utc,verified_pregame,p,outcome,"
                  "brier,log_loss,residual,tier,cohort,mistakes,graded_utc) VALUES ('game',?,?,?,?,?,?,0.5,1,?,0.69,0,"
                  "'NO_BET','{}','[]',?)", (v, ref, sport, f"nfl:x{ref}", t, verified, b, t))


class BlendMain(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.c.executescript(picks.PICKS_SCHEMA)
        CL.ensure(self.c)
        self.addCleanup(self.c.close)

    def test_blend_is_main_until_enough_graded(self):
        for i in range(10):
            _grade(self.c, i, 0.20, 0.30)                    # blend worse, but only 10 picks
        st = BM.status(self.c)
        self.assertEqual(st["main"], "blend")
        self.assertEqual(st["n"], 10)
        self.assertEqual(BM.main_prob(0.6, 0.55, st), (0.55, "blend"))

    def test_rolls_back_when_blend_worse_over_last_50(self):
        for i in range(60):
            _grade(self.c, i, 0.20, 0.21)
        st = BM.status(self.c)
        self.assertEqual(st["main"], "model")
        self.assertIn("ROLLED BACK", st["reason"])
        self.assertEqual(BM.main_prob(0.6, 0.55, st)[0], 0.6)

    def test_recovers_and_uses_only_most_recent_verified_nfl(self):
        for i in range(50):                                  # old: blend worse
            _grade(self.c, i, 0.20, 0.30, t="2026-10-01T00:00:00+00:00")
        for i in range(50, 100):                             # recent: blend better
            _grade(self.c, i, 0.25, 0.22, t="2026-11-20T00:00:00+00:00")
        for i in range(100, 160):                            # unverified and NBA rows are ignored
            _grade(self.c, i, 0.10, 0.40, verified=0)
            _grade(self.c, i + 100, 0.10, 0.40, sport="nba", t="2026-11-30T00:00:00+00:00")
        st = BM.status(self.c)
        self.assertEqual(st["main"], "blend")
        self.assertAlmostEqual(st["blend_minus_model_brier"], -0.03)

    def test_no_market_means_model(self):
        st = BM.status(self.c)
        self.assertEqual(BM.main_prob(0.6, None, st)[0], 0.6)

    def test_grade_games_adds_blend_variant_on_lean_side(self):
        soon = datetime.now(timezone.utc) + timedelta(hours=3)
        db.add_event(self.c, "nfl:2026_12_KC_BUF", "nfl", "BUF", "KC", soon.isoformat(), {"season": 2026})
        self.c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_blend,p_market,stake,details) "
                       "VALUES (?,?,?,?,?,?,0,?)", ("nfl:2026_12_KC_BUF", db.forecast_time(), "away", 0.40, 0.45,
                                                    0.46, json.dumps({})))
        self.c.execute("INSERT INTO results VALUES ('nfl:2026_12_KC_BUF', 0, ?)", (db.utc(),))
        self.assertEqual(CL.grade_games(self.c), 2)          # model + blend
        rows = {r["variant"]: r for r in self.c.execute("SELECT * FROM forecast_grades")}
        self.assertAlmostEqual(rows["model"]["p"], 0.60)
        self.assertAlmostEqual(rows["blend"]["p"], 0.55)
        self.assertAlmostEqual(rows["blend"]["brier"], 0.2025)


if __name__ == "__main__":
    unittest.main()
