"""recalib: walk-forward shadow recalibration (no leakage, frozen rows, promotion bar, engine.db read-only)."""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import recalib as R  # noqa: E402

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


def rows(n, p=0.7, y_fn=lambda i: i % 2, start=T0, step_h=24):
    out = []
    for i in range(n):
        k = start + timedelta(hours=step_h * i)
        out.append(dict(ref=f"r{i}", event_id=f"e{i // 3}", created=(k - timedelta(hours=2)).isoformat(),
                        commence=k.isoformat(), p=p, line=0.5, y=y_fn(i)))
    return out


class Fit(unittest.TestCase):
    def test_overconfident_model_is_pulled_toward_half(self):
        a, b = R.fit([(0.8, i % 2) for i in range(200)] + [(0.2, i % 2) for i in range(200)])
        self.assertLess(a, 0.2)
        self.assertAlmostEqual(b, 0.0, places=6)

    def test_calibrated_model_left_alone(self):
        data = [(0.8, int(i % 10 < 8)) for i in range(500)] + [(0.2, int(i % 10 < 2)) for i in range(500)]
        a, b = R.fit(data)
        self.assertAlmostEqual(a, 1.0, delta=0.06)
        self.assertAlmostEqual(b, 0.0, delta=0.06)

    def test_lean_is_corrected(self):
        a, b = R.fit([(0.5, int(i % 10 < 7)) for i in range(400)])
        self.assertGreater(b, 0.7)


class WalkForward(unittest.TestCase):
    def test_warmup_then_fit_uses_only_settled_earlier_rows(self):
        rs = rows(80)
        out = R.shadow_rows(rs, min_n=50)
        self.assertTrue(all(r["warmup"] for r in out[:50]))
        for r in out:
            t = R._ts(r["created"])
            settled = sum(1 for x in rs if R._ts(x["commence"]) + timedelta(hours=R.SETTLE_HOURS) <= t)
            self.assertEqual(r["n_fit"], settled)

    def test_future_outcomes_never_change_past_shadow(self):
        rs = rows(80)
        before = {r["ref"]: r["p_shadow"] for r in R.shadow_rows(rs, min_n=50)}
        flipped = [dict(r, y=1 - r["y"]) if i >= 70 else r for i, r in enumerate(rs)]
        after = {r["ref"]: r["p_shadow"] for r in R.shadow_rows(flipped, min_n=50)}
        for i in range(70):
            self.assertEqual(before[f"r{i}"], after[f"r{i}"])

    def test_same_game_rows_do_not_see_each_other(self):
        k = T0.isoformat()
        rs = [dict(ref=f"x{i}", event_id="g", created=k, commence=k, p=0.6, line=0.5, y=1) for i in range(60)]
        self.assertTrue(all(r["n_fit"] == 0 for r in R.shadow_rows(rs, min_n=1)))


class Store(unittest.TestCase):
    def test_frozen_and_outcome_fill(self):
        s = sqlite3.connect(":memory:")
        r = dict(ref="a", event_id="e", created=T0.isoformat(), commence=(T0 + timedelta(hours=1)).isoformat(),
                 p=0.6, line=0.5, y=None, a=1.0, b=0.0, n_fit=0, warmup=1, p_shadow=0.6)
        self.assertEqual(R.write_shadow(s, "nfl_prop", [r], now=T0), (1, 0))
        self.assertEqual(R.write_shadow(s, "nfl_prop", [dict(r, p_shadow=0.9, y=1)], now=T0), (0, 1))
        row = s.execute("SELECT p_shadow, outcome, prospective FROM shadow_forecasts").fetchone()
        self.assertEqual(row, (0.6, 1, 1))
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("UPDATE shadow_forecasts SET p_shadow=0.1")
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("DELETE FROM shadow_forecasts")
        s.close()


class Promotion(unittest.TestCase):
    def test_small_sample_never_promotes(self):
        g = [dict(event_id=f"e{i}", p_model=0.9, p_shadow=0.5, p_line=0.5, outcome=i % 2, warmup=0, prospective=1)
             for i in range(40)]
        self.assertFalse(R.evaluate(g)["promote"])

    def test_backfilled_rows_do_not_count(self):
        g = [dict(event_id=f"e{i}", p_model=0.5, p_shadow=0.8 if i % 10 < 8 else 0.2, p_line=0.5,
                  outcome=int(i % 10 < 8), warmup=0, prospective=0) for i in range(400)]
        ev = R.evaluate(g)
        self.assertFalse(ev["promote"])
        self.assertEqual(ev["prospective_n"], 0)

    def test_clear_win_with_enough_prospective_rows_promotes(self):
        g = [dict(event_id=f"e{i}", p_model=0.5, p_shadow=0.8 if i % 10 < 8 else 0.2, p_line=0.5,
                  outcome=int(i % 10 < 8), warmup=0, prospective=1) for i in range(400)]
        self.assertTrue(R.evaluate(g)["promote"])


class EndToEnd(unittest.TestCase):
    def test_run_reads_engine_readonly(self):
        d = tempfile.mkdtemp()
        db = os.path.join(d, "engine.db")
        c = sqlite3.connect(db)
        c.executescript("CREATE TABLE events(event_id TEXT, sport TEXT, home TEXT, away TEXT, commence_utc TEXT, context TEXT);"
                        "CREATE TABLE picks(pick_id INTEGER PRIMARY KEY, event_id TEXT, created_utc TEXT, lean TEXT, p_model REAL,"
                        " p_blend REAL, p_market REAL, bet_side TEXT, price REAL, ev REAL, stake REAL, bankroll REAL, details TEXT);"
                        "CREATE TABLE results(event_id TEXT, home_won INTEGER, recorded_utc TEXT);")
        for i in range(5):
            k = (T0 + timedelta(days=i)).isoformat()
            c.execute("INSERT INTO events VALUES (?,?,?,?,?,?)", (f"nba:{i}", "nba", "H", "A", k, None))
            c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model) VALUES (?,?,?,?)", (f"nba:{i}", T0.isoformat(), "home", 0.7))
            c.execute("INSERT INTO results VALUES (?,?,?)", (f"nba:{i}", i % 2, k))
        c.commit(); c.close()
        with open(db, "rb") as f:
            before = f.read()
        sh = os.path.join(d, "s.db")
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            R.main(["run", "--db", db, "--shadow", sh])
        with open(db, "rb") as f:
            self.assertEqual(f.read(), before)
        sc = sqlite3.connect(sh)
        n = sc.execute("SELECT COUNT(*) FROM shadow_forecasts WHERE stream='nba_game'").fetchone()[0]
        sc.close()
        self.assertEqual(n, 5)


if __name__ == "__main__":
    unittest.main()
