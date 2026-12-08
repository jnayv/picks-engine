import os, random, sqlite3, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db, engine, metrics
from models import EloModel, walk_forward
from dashboard import build_html

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def synth(n=3000, teams=30, seed=3):
    rng = random.Random(seed)
    strength = {f"T{i}": rng.gauss(0, 120) for i in range(teams)}
    games = []
    for i in range(n):
        h, a = rng.sample(list(strength), 2)
        p = 1 / (1 + 10 ** (-(strength[h] - strength[a] + 100) / 400))
        games.append(dict(date=T0 + timedelta(hours=i), home=h, away=a,
                          home_won=int(rng.random() < p), true_p=p, season=1))
    return games


class Tests(unittest.TestCase):
    def mem(self):
        c = db.connect(":memory:")
        self.addCleanup(c.close)
        return c

    def test_immutability_and_timing(self):
        # C1: created_utc comes from the clock at insert, so events are placed relative to the real clock
        c = self.mem()
        now = datetime.now(timezone.utc)
        db.add_event(c, "e1", "nba", "A", "B", now + timedelta(days=1))
        db.add_event(c, "e0", "nba", "A", "B", now - timedelta(hours=1))          # already started
        db.register_model(c, "m1", "nba", "1", {}, "production", "test")
        self.assertTrue(db.add_prediction(c, "e1", "m1", 0.6, data_asof=now))
        self.assertFalse(db.add_prediction(c, "e1", "m1", 0.7, data_asof=now))  # duplicate
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("UPDATE predictions SET p_home=0.9"); 
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("DELETE FROM predictions")
        db.register_model(c, "m2", "nba", "2", {}, "experimental", "test")
        with self.assertRaises(sqlite3.IntegrityError):   # after start
            db.add_prediction(c, "e0", "m2", 0.6, data_asof=now - timedelta(hours=2))
        with self.assertRaises(sqlite3.IntegrityError):   # data from the future
            db.add_prediction(c, "e1", "m2", 0.6, data_asof=now + timedelta(hours=5))
        with self.assertRaises(TypeError):                # C1: callers cannot supply created_utc
            db.add_prediction(c, "e1", "m2", 0.6, data_asof=now, created=now)

    def test_walk_forward_has_skill_and_no_leak(self):
        g = synth()
        out = walk_forward(g, EloModel("nba"))
        p, y = [o[1] for o in out], [o[2] for o in out]
        b = metrics.brier(p[1000:], y[1000:])          # after warm-up
        oracle = metrics.brier([x["true_p"] for x in g][1000:], y[1000:])
        self.assertLess(b, 0.245)                      # beats 50/50 (0.25)
        self.assertLess(oracle, b)                     # cannot beat the true generating probability
        rng = random.Random(1)
        shuffled = [dict(x, home_won=rng.randint(0, 1)) for x in g]   # destroy signal
        o2 = walk_forward(shuffled, EloModel("nba"))
        b2 = metrics.brier([o[1] for o in o2][1000:], [o[2] for o in o2][1000:])
        self.assertGreater(b2, 0.248)                  # no skill on noise => no leakage

    def test_promotion_gate(self):
        g = synth(1500)
        y = [x["home_won"] for x in g]
        good = [x["true_p"] for x in g]
        flat = [0.5] * len(y)
        self.assertFalse(metrics.promotion_decision(good[:100], flat[:100], y[:100])["promote"])  # small n
        self.assertTrue(metrics.promotion_decision(good, flat, y)["promote"])
        self.assertFalse(metrics.promotion_decision(good, good, y)["promote"])                    # identical
        c = self.mem()
        db.register_model(c, "a", "nba", "1", {}, "production", "x")
        db.register_model(c, "b", "nba", "2", {}, "experimental", "x")
        with self.assertRaises(ValueError):
            db.promote_model(c, "b", "a", metrics.promotion_decision(good[:50], flat[:50], y[:50]))
        db.promote_model(c, "b", "a", metrics.promotion_decision(good, flat, y))
        self.assertEqual(c.execute("SELECT status FROM models WHERE model_id='b'").fetchone()[0], "production")

    def test_end_to_end(self):
        c = self.mem()
        db.register_model(c, "nba-elo-1", "nba", "1", {}, "production", "baseline")
        for i, g in enumerate(synth(400, teams=8)):
            db.add_event(c, f"g{i}", "nba", g["home"], g["away"], g["date"], {"season": 1})
            db.record_result(c, f"g{i}", g["home_won"], g["date"] + timedelta(hours=3))
        now = datetime.now(timezone.utc)      # C1: predictions are logged at the real clock time
        self.assertLess(T0 + timedelta(hours=400), now)                # all synthetic history is in the past
        db.add_event(c, "up1", "nba", "T0", "T1", now + timedelta(hours=5), {"season": 1})
        db.add_event(c, "up2", "nba", "T0", "NEWTEAM", now + timedelta(hours=5), {"season": 1})
        out = engine.predict_upcoming(c, now)
        self.assertEqual([x[0] for x in out["predicted"]], ["up1"])
        self.assertEqual(out["no_prediction"][0][0], "up2")            # insufficient history
        self.assertEqual(engine.predict_upcoming(c, now)["predicted"], [])  # no duplicates
        db.record_result(c, "up1", 1, now + timedelta(hours=9))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM graded").fetchone()[0], 1)
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        path = os.path.join(td.name, "d.html")
        build_html(c, path, now + timedelta(days=1))
        with open(path) as f:
            self.assertIn("Calibration", f.read())



class IngestTests(unittest.TestCase):
    def mem(self):
        c = db.connect(":memory:")
        self.addCleanup(c.close)
        return c

    NFL = ("game_id,season,game_type,week,gameday,gametime,away_team,away_score,home_team,home_score,location\n"
           "2026_01_KC_BUF,2026,REG,1,2026-09-10,20:20,KC,17,BUF,24,Home\n"
           "2026_02_DEN_NE,2026,REG,2,2026-09-17,13:00,DEN,20,NE,20,Home\n"
           "2026_03_SF_MIN,2026,REG,3,2026-09-24,09:30,SF,10,MIN,13,Neutral\n"
           "2026_04_GB_DET,2026,REG,4,2026-10-01,13:00,GB,NA,DET,NA,Home\n"
           "bad,row\n")

    def test_nfl(self):
        import ingest
        c = self.mem()
        s = ingest.load_nfl(c, self.NFL)
        self.assertEqual((s["added"], s["skipped_ties"], s["skipped_unplayed"], s["rejected"]), (4, 1, 1, 1))
        self.assertEqual(c.execute("SELECT COUNT(*) FROM results").fetchone()[0], 2)   # tie + unplayed: no result
        self.assertEqual(ingest.load_nfl(c, self.NFL)["status"], "already_imported")   # identical file skipped
        ctx = c.execute("SELECT context FROM events WHERE event_id='nfl:2026_03_SF_MIN'").fetchone()[0]
        self.assertIn('"neutral": true', ctx)
        m = EloModel("nfl")
        self.assertAlmostEqual(m.predict("X", "Y", neutral=True), 0.5)                  # no home edge on neutral
        self.assertGreater(m.predict("X", "Y"), 0.5)

    def test_tennis_orientation_not_outcome_biased(self):
        import ingest
        rows = ["tourney_id,tourney_name,surface,tourney_date,match_num,winner_id,winner_name,loser_id,loser_name,round,score"]
        for i in range(400):
            rows.append(f"2026-1,Open,Hard,20260105,{i},{1000 + i % 20},W,{2000 + i % 20},L,R32,6-4 6-4")
        c = self.mem()
        s = ingest.load_tennis(c, "\n".join(rows))
        self.assertEqual(s["added"], 400)
        share = c.execute("SELECT AVG(home_won) FROM results").fetchone()[0]
        self.assertTrue(0.4 < share < 0.6, share)      # winners must not always sit in the home slot

    def test_backtest_runs_and_reports_gates(self):
        import backtest
        c = self.mem()
        for i, g in enumerate(synth(2500, teams=20)):
            season = 2024 + (i // 1000)
            db.add_event(c, f"g{i}", "nba", g["home"], g["away"], g["date"], {"season": season})
            db.record_result(c, f"g{i}", g["home_won"], g["date"] + timedelta(hours=3))
        r = backtest.backtest(c, "nba", 2026)
        self.assertEqual(r["n_test"], 500)
        self.assertLess(r["model"]["brier"], r["baseline_50_50"]["brier"])
        self.assertIn("passed", r["gate_vs_home_rate"])
        self.assertIn("No model was promoted", r["status"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
