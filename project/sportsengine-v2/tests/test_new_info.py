"""New information sources (usage.py, depth.py, linesshop.py, notes.py): no leakage, frozen shadow rows, append-only notes."""
import csv
import os
import random
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import depth as D  # noqa: E402
import linesshop as L  # noqa: E402
import news as W  # noqa: E402
import notes as N  # noqa: E402
import props  # noqa: E402
import usage as U  # noqa: E402

COLS = ["player_id", "player_display_name", "position", "season", "week", "game_id", "team", "opponent_team",
        "targets", "carries", "attempts", "passing_yards", "rushing_yards", "receiving_yards", "receptions",
        "receiving_air_yards"]


def synth_stats(d, season=2025, weeks=10, seed=3):
    rng = random.Random(seed)
    teams = ["KC", "BUF", "DAL", "PHI"]
    path = os.path.join(d, f"stats_player_week_{season}.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        for wk in range(1, weeks + 1):
            for i in range(0, 4, 2):
                a, h = teams[(i + wk) % 4], teams[(i + wk + 1) % 4]
                gid = f"{season}_{wk:02d}_{a}_{h}"
                for t, o in ((a, h), (h, a)):
                    for j, pos in enumerate(["QB", "RB", "WR", "WR", "TE"]):
                        tg = rng.randint(2, 10) if pos != "QB" else 0
                        w.writerow([f"{t}{j}", f"{t} P{j}", pos, season, wk, gid, t, o, tg,
                                    rng.randint(5, 20) if pos == "RB" else 0, 30 if pos == "QB" else 0,
                                    rng.randint(150, 300) if pos == "QB" else 0,
                                    rng.randint(20, 100) if pos == "RB" else 0, tg * rng.randint(5, 12),
                                    max(0, tg - rng.randint(0, 3)), tg * 8])
    return path


class Usage(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        synth_stats(self.d, 2024)
        synth_stats(self.d, 2025, seed=5)

    def test_fast_opp_factor_matches_props(self):
        pg, allowed, tg = U.load(self.d, None, [2024, 2025])
        f = props.opp_factor
        self.assertGreater(len(allowed), 20)
        for (t, o) in list(allowed)[::3]:
            for st in props.STATS:
                self.assertAlmostEqual(f(allowed, t, o, st), U._ORIG_OPP_FACTOR(allowed, t, o, st), places=12)
        props.opp_factor = U._ORIG_OPP_FACTOR

    def test_features_ignore_the_forecast_game_and_later(self):
        pg, allowed, tg = U.load(self.d, None, [2024, 2025])
        peff = U.pos_eff(pg, 202501)
        pid = "KC2"
        before = 202508
        f1 = U.features(pg[pid], tg, "receiving_yards", "BUF", before, allowed, peff)
        for g in pg[pid]:
            if g["order"] >= before:
                g["receiving_yards"] += 500
                g["targets"] += 30
                g["share_targets"] = 0.99
        f2 = U.features(pg[pid], tg, "receiving_yards", "BUF", before, allowed, peff)
        self.assertEqual(f1, f2)
        props.opp_factor = U._ORIG_OPP_FACTOR

    def test_stack_with_heavy_ridge_is_the_current_projection(self):
        rows = [dict(base=b, u_ew=b * 0.5, u_recent=b * 2, snap_x_base=1.0, ay_x_base=0.0, actual=b + 3)
                for b in range(10, 80)]
        st = U.fit_stack(rows, lam=1e6)
        self.assertAlmostEqual(U.predict(st["w"], dict(base=50, u_ew=1, u_recent=1, snap_x_base=1, ay_x_base=0)),
                               50, delta=3.5)

    def test_candidate_rows_are_frozen(self):
        s = sqlite3.connect(":memory:")
        r = [dict(ref="prop:1", event_id="nfl:x", created="2026-11-29T10:00:00+00:00",
                  commence="2026-11-29T18:00:00+00:00", p=0.6, p_current=0.55, line=0.5, proj=50, feats={})]
        U.write_candidates(s, "nfl_prop_usage", r, {})
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("UPDATE candidate_forecasts SET p_candidate=0.9")
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("DELETE FROM candidate_forecasts")
        new, filled = U.write_candidates(s, "nfl_prop_usage", r, {"prop:1": 1})
        self.assertEqual((new, filled), (0, 1))


class Depth(unittest.TestCase):
    def test_rank_uses_only_earlier_snapshots(self):
        t0 = datetime(2025, 10, 1, 7, tzinfo=timezone.utc)
        snaps = [t0, t0 + timedelta(days=1), t0 + timedelta(days=2)]
        hist = [(t0, "AAA", "WR", 3), (t0 + timedelta(days=1), "AAA", "WR", 2), (t0 + timedelta(days=2), "AAA", "WR", 1)]
        self.assertEqual(D.rank_asof(hist, snaps, t0 + timedelta(days=1, hours=5)), 2)
        self.assertEqual(D.rank_asof(hist, snaps, t0 + timedelta(hours=1)), 3)
        self.assertIsNone(D.rank_asof(hist, snaps, t0 - timedelta(hours=1)))
        self.assertEqual(D.rank_asof([], snaps, t0 + timedelta(hours=1)), 9)
        self.assertIsNone(D.rank_asof(hist, snaps, t0 + timedelta(days=10)))     # stale chart: unknown


def _lines_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE prop_lines(id INTEGER PRIMARY KEY, observed_utc TEXT, commence_utc TEXT, event_id TEXT, "
              "book TEXT, stat TEXT, alternate INTEGER, player_src TEXT, player_key TEXT, line REAL)")
    c.execute("CREATE TABLE prop_results(event_id TEXT, player TEXT, stat TEXT, played INTEGER, actual REAL)")
    c.execute("CREATE TABLE prop_forecasts(event_id TEXT, player TEXT, stat TEXT, sd REAL)")
    return c


class Shop(unittest.TestCase):
    def test_outlier_side_and_leave_one_out(self):
        c = _lines_db()
        for b, ln in (("prizepicks", 86.5), ("underdog", 83.5), ("pick6", 83.5), ("parlayplay", 83.5)):
            c.execute("INSERT INTO prop_lines(observed_utc,commence_utc,event_id,book,stat,alternate,player_src,player_key,line)"
                      " VALUES ('2026-11-29T10:00:00Z','2026-11-29T18:00:00Z','nfl:g','" + b +
                      "','receiving_yards',0,'J J','j j'," + str(ln) + ")")
        out = L.outliers(L.latest_lines(c))
        self.assertEqual([(r["book"], r["side"]) for r in out], [("prizepicks", "under")])
        self.assertEqual(out[0]["consensus"], 83.5)
        self.assertGreater(out[0]["p_side"], 0.5)
        c.execute("INSERT INTO prop_results VALUES ('nfl:g','J J','receiving_yards',1,70)")
        g = L.grade(out, L.actuals(c))
        self.assertEqual(g[0]["side_won"], 1)

    def test_lines_after_kickoff_are_ignored(self):
        c = _lines_db()
        for b, ln, obs in (("a", 50.5, "10"), ("b", 50.5, "10"), ("c", 40.5, "19")):
            c.execute("INSERT INTO prop_lines(observed_utc,commence_utc,event_id,book,stat,alternate,player_src,player_key,line)"
                      f" VALUES ('2026-11-29T{obs}:00:00Z','2026-11-29T18:00:00Z','nfl:g','{b}','rushing_yards',0,'X','x',{ln})")
        self.assertEqual(L.outliers(L.latest_lines(c)), [])


class Notes(unittest.TestCase):
    def test_notes_are_append_only_and_clock_stamped(self):
        n = N.connect(":memory:")
        row = N.add(n, "nfl", "WR1 limited at practice", player="J J", stat="receiving_yards", lean="under", game="g")
        self.assertTrue(row[1].endswith("Z"))
        with self.assertRaises(sqlite3.DatabaseError):
            n.execute("UPDATE notes SET lean='over'")
        with self.assertRaises(sqlite3.DatabaseError):
            n.execute("DELETE FROM notes")
        with self.assertRaises(ValueError):
            N.add(n, "nfl", "x", lean="sideways")

    def test_report_credits_only_pregame_notes(self):
        n = N.connect(":memory:")
        n.executescript("DROP TRIGGER notes_no_update;")
        N.add(n, "nfl", "under call", player="J J", stat="receiving_yards", lean="under", game="g")
        N.add(n, "nfl", "late call", player="J J", stat="receiving_yards", lean="under", game="g")
        n.execute("UPDATE notes SET logged_utc='2026-11-29T12:00:00Z' WHERE note_id=1")
        n.execute("UPDATE notes SET logged_utc='2026-11-29T20:00:00Z' WHERE note_id=2")
        e = _lines_db()
        e.execute("INSERT INTO prop_lines(observed_utc,commence_utc,event_id,book,stat,alternate,player_src,player_key,line)"
                  " VALUES ('2026-11-29T10:00:00Z','2026-11-29T18:00:00Z','nfl:g','pp','receiving_yards',0,'J J','j j',80.5)")
        e.execute("INSERT INTO prop_results VALUES ('nfl:g','J J','receiving_yards',1,60)")
        r = N.report(n, e)
        self.assertEqual((r["graded"], r["won"]), (1, 1))


class News(unittest.TestCase):
    def _p(self, st=None, order=1):
        return {"1": dict(full_name="Ja Doe", team="KC", position="WR", injury_status=st, depth_chart_position="LWR",
                          depth_chart_order=order),
                "2": dict(full_name="Bo Roe", team="KC", position="WR", injury_status=None, depth_chart_order=2),
                "3": dict(full_name="Kicker", team="KC", position="K")}

    def test_only_changes_are_stored_and_rows_are_append_only(self):
        n = W.connect(":memory:")
        t = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
        self.assertEqual(W.snapshot(n, self._p(), t), (2, 2))
        self.assertEqual(W.snapshot(n, self._p(), t + timedelta(hours=1)), (2, 0))
        self.assertEqual(W.snapshot(n, self._p("Out"), t + timedelta(hours=2)), (2, 1))
        with self.assertRaises(sqlite3.DatabaseError):
            n.execute("UPDATE player_news SET injury_status=NULL")
        with self.assertRaises(sqlite3.DatabaseError):
            n.execute("DELETE FROM player_news")

    def test_teammate_out_after_line_but_before_kickoff(self):
        n = W.connect(":memory:")
        t = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)
        W.snapshot(n, self._p(), t)
        W.snapshot(n, self._p("Out"), t + timedelta(hours=6))          # 16:00, kickoff 18:00
        W.snapshot(n, self._p(None), t + timedelta(hours=9))           # after kickoff: must be ignored
        e = sqlite3.connect(":memory:")
        e.execute("CREATE TABLE events(event_id TEXT, commence_utc TEXT)")
        e.execute("CREATE TABLE prop_forecasts(event_id TEXT, player TEXT, stat TEXT, line REAL, created_utc TEXT, sport TEXT)")
        e.execute("CREATE TABLE prop_results(event_id TEXT, player TEXT, stat TEXT, played INTEGER, actual REAL)")
        e.execute("INSERT INTO events VALUES ('nfl:g','2026-11-29T18:00:00+00:00')")
        e.execute("INSERT INTO prop_forecasts VALUES ('nfl:g','Bo Roe','receiving_yards',40.5,'2026-11-29T11:00:00+00:00','nfl')")
        e.execute("INSERT INTO prop_results VALUES ('nfl:g','Bo Roe','receiving_yards',1,70)")
        r = W.report(n, e)
        self.assertEqual(r["signals"]["teammate_out"]["won"], 1)
        self.assertEqual(r["signals"]["teammate_out"]["graded"], 1)


if __name__ == "__main__":
    unittest.main()
