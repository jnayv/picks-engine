import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import nba  # noqa: E402
import nba_daily as D  # noqa: E402

H = ",".join(nba.REQUIRED) + "\n"
ABBR = {"1": "BOS", "2": "NY", "3": "LAL", "4": "GS"}
NAME = {"BOS": "Boston Celtics", "NY": "New York Knicks", "LAL": "Los Angeles Lakers", "GS": "Golden State Warriors"}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def row(gid, start, h, a, hs, as_, done="true"):
    return f"{gid},{start},2027,2,{h},{a},{ABBR[h]},{ABBR[a]},{hs},{as_},{done},false\n"


class Resp:
    def __init__(self, body, rem):
        self.body, self.headers = body, {"x-requests-remaining": str(rem), "x-requests-last": "1"}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, events, remaining=400):
        self.events, self.remaining, self.paths = events, remaining, []

    def __call__(self, req, timeout=None):
        path = req.full_url.split("basketball_nba", 1)[1].split("?")[0]
        self.paths.append(path)
        if path == "/odds":
            self.remaining -= 1
        return Resp(json.dumps(self.events).encode(), self.remaining)


class NBADaily(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.c = db.connect(":memory:")
        self.addCleanup(self.c.close)
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        past = "".join(row(f"p{i}", iso(now - timedelta(days=60 - i)), str(i % 4 + 1), str((i + 1) % 4 + 1),
                           110 if i % 4 == 0 else 100, 101) for i in range(48))
        self.t1, self.t2 = now + timedelta(hours=3), now + timedelta(hours=30)
        self.late = now - timedelta(hours=40)
        fut = (row("f1", iso(self.t1), "1", "2", "", "", "false") + row("f2", iso(self.t2), "3", "4", "", "", "false")
               + row("late", iso(self.late), "1", "3", "", "", "false"))
        nba.import_nba(self.c, H + past + fut)
        self.ev = [dict(id="o1", commence_time=iso(self.t1), home_team=NAME["BOS"], away_team=NAME["NY"],
                        bookmakers=[dict(key=b, last_update=iso(now), markets=[dict(key="h2h", outcomes=[
                            dict(name=NAME["BOS"], price=hp), dict(name=NAME["NY"], price=ap)])]) for b, hp, ap in
                            (("draftkings", -400, 310), ("fanduel", -380, 300), ("betmgm", -420, 320))])]

    def test_tier_rules(self):
        self.assertEqual(D.tier(0.7, 0.78), ("TOP", True))
        self.assertEqual(D.tier(0.3, 0.25), ("TOP", False))
        self.assertEqual(D.tier(0.6, 0.62), ("AGREE", True))
        self.assertEqual(D.tier(0.6, 0.45), ("SPLIT", True))
        self.assertEqual(D.tier(0.85, None), ("TOP_MODEL", True))
        self.assertEqual(D.tier(0.7, None), ("MODEL", True))

    def test_novig(self):
        self.assertAlmostEqual(D._implied(-200), 2 / 3)
        self.assertAlmostEqual(D._implied(200), 1 / 3)

    def test_capture_window_and_make(self):
        games = D._upcoming(self.c, datetime.now(timezone.utc), 14)
        self.assertEqual([g["id"] for g in games], ["nba:f1"])          # second game outside the window
        op = Opener(self.ev)
        s = D.capture(self.c, D.Api("k", opener=op), games, reserve=150, raw_dir=self.tmp)
        self.assertEqual(s["rows"], 3)
        self.assertEqual(op.paths, ["/events", "/odds"])
        pm, n = D.market_home_p(self.c, "nba:f1", datetime.now(timezone.utc).isoformat())
        self.assertEqual(n, 3)
        self.assertGreater(pm, 0.75)
        rows = D.make(self.c, games)
        self.assertEqual(len(rows), 1)
        p = self.c.execute("SELECT * FROM picks").fetchone()
        self.assertAlmostEqual(p["p_market"], pm)
        self.assertEqual(json.loads(p["details"])["advisory_only"], True)
        # second capture inside the gap spends nothing
        s2 = D.capture(self.c, D.Api("k", opener=op), games, reserve=150, raw_dir=self.tmp)
        self.assertIn("last", s2["skipped"])
        self.assertEqual(op.paths, ["/events", "/odds"])

    def _spend(self, n):
        for _ in range(n):
            self.c.execute("INSERT INTO line_batches(observed_utc,source,endpoint,credits_used,n_rows) VALUES (?,?,?,1,0)",
                           (D.L._iso(datetime.now(timezone.utc)), "test", "nba_odds"))

    def test_nfl_floor_blocks_paid_call(self):
        games = D._upcoming(self.c, datetime.now(timezone.utc), 14)
        op = Opener(self.ev, remaining=150)
        s = D.capture(self.c, D.Api("k", opener=op), games, raw_dir=self.tmp)
        self.assertIn("floor", s["skipped"])
        self.assertNotIn("/odds", op.paths)

    def test_budget_day_is_eastern(self):
        """Early-game day: last night's close + morning run must not block the evening picks; tonight's close is skipped."""
        L = D.L; L.ensure(self.c)
        def spend(iso):
            self.c.execute("INSERT INTO line_batches(observed_utc,source,endpoint,credits_used,n_rows) VALUES (?,'test','nba_odds',1,0)", (iso,))
        ok = lambda *a: D.budget_ok(self.c, 400, now=datetime(*a, tzinfo=timezone.utc), reserve=664)[0]
        spend(L._iso(datetime(2027, 1, 9, 0, 14, tzinfo=timezone.utc)))         # Jan 8, 7:14 PM ET close
        spend(L._iso(datetime(2027, 1, 9, 14, 23, tzinfo=timezone.utc)))        # Jan 9, 9:23 AM ET morning run
        self.assertTrue(ok(2027, 1, 9, 23, 9))                                  # Jan 9, 6:09 PM ET evening picks
        spend(L._iso(datetime(2027, 1, 9, 23, 9, tzinfo=timezone.utc)))
        self.assertFalse(ok(2027, 1, 10, 0, 14))                                # Jan 9, 7:14 PM ET close: skipped
        self.assertTrue(ok(2027, 1, 10, 14, 23))                                # next morning is a new day

    def test_nfl_reserve_and_nba_budget(self):
        start = datetime(2026, 11, 28, tzinfo=timezone.utc)                  # ~4.1 weeks to the 12-27 reset
        self.assertEqual(D.nfl_reserve(start, cycle_day=27), 664)
        self.assertEqual(D.nfl_reserve(datetime(2026, 12, 26, tzinfo=timezone.utc), cycle_day=27), 150 + 18)
        self.assertEqual(D.nfl_reserve(datetime(2026, 12, 31, tzinfo=timezone.utc), cycle_day=27), 629)   # rolls over the year
        self.assertEqual(D.cycle_start(datetime(2027, 1, 5, tzinfo=timezone.utc), cycle_day=27), datetime(2026, 12, 27, tzinfo=timezone.utc))
        self.assertEqual(D.cycle_start(datetime(2027, 1, 5, tzinfo=timezone.utc)), datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(D.nfl_reserve(datetime(2026, 12, 25, tzinfo=timezone.utc)), 150 + 124)
        games = D._upcoming(self.c, datetime.now(timezone.utc), 14)
        op = Opener(self.ev, remaining=405)                                  # under NFL's reserve: own budget pays
        s = D.capture(self.c, D.Api("k", opener=op), games, reserve=664, raw_dir=self.tmp)
        self.assertEqual(s["budget"], "NBA budget")
        self.assertIn("/odds", op.paths)
        self._spend(1)                                                       # 2 credits used today
        self.assertFalse(D.budget_ok(self.c, 404, reserve=664)[0])
        self.assertIn("NFL", D.budget_ok(self.c, 404, reserve=664)[1])
        self.assertEqual(D.budget_ok(self.c, 404, reserve=300), (True, "NFL surplus"))
        self.assertFalse(D.budget_ok(self.c, 150, reserve=0)[0])            # floor beats everything

    def test_monthly_cap(self):
        self.c.executescript(D.L.SCHEMA)
        old = datetime.now(timezone.utc) - timedelta(days=1)
        if old < D.cycle_start():
            self.skipTest("cycle just reset")
        for _ in range(60):
            self.c.execute("INSERT INTO line_batches(observed_utc,source,endpoint,credits_used,n_rows) VALUES (?,?,?,1,0)",
                           (D.L._iso(old), "test", "nba_odds"))
        self.assertFalse(D.budget_ok(self.c, 400, reserve=664)[0])

    def test_no_games_no_calls(self):
        op = Opener(self.ev)
        s = D.capture(self.c, D.Api("k", opener=op), [], raw_dir=self.tmp)
        self.assertEqual(op.paths, [])
        self.assertEqual(s["skipped"], "no games in window")

    def test_pick_after_tip_refused_and_immutable(self):
        D.make(self.c, D._upcoming(self.c, datetime.now(timezone.utc), 40))
        with self.assertRaises(sqlite3.DatabaseError):
            self.c.execute("UPDATE picks SET p_model=0.5")
        with self.assertRaises(sqlite3.DatabaseError):
            self.c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,stake) VALUES ('nba:p1',?,?,0.5,0)",
                           (datetime.now(timezone.utc).isoformat(), "home"))

    def test_market_snapshot_not_from_future(self):
        games = D._upcoming(self.c, datetime.now(timezone.utc), 14)
        D.capture(self.c, D.Api("k", opener=Opener(self.ev)), games, reserve=150, raw_dir=self.tmp)
        before = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.assertEqual(D.market_home_p(self.c, "nba:f1", before), (None, 0))

    def test_clv_pick_vs_close(self):
        games = D._upcoming(self.c, datetime.now(timezone.utc), 14)
        D.capture(self.c, D.Api("k", opener=Opener(self.ev)), games, reserve=150, raw_dir=self.tmp)
        D.make(self.c, games)
        out, rows = D.clv(self.c)
        self.assertEqual(out["with_pick_price"], 0)              # only one snapshot: close == pick, no CLV
        # a later pregame snapshot where BOS shortened: market moved toward our BOS pick
        later = datetime.now(timezone.utc) + timedelta(seconds=120)
        b = self.c.execute("INSERT INTO line_batches(observed_utc,source,endpoint,n_rows) VALUES (?,?,?,1)",
                           (D.L._iso(later), "test", "nba_odds")).lastrowid
        self.c.execute("INSERT INTO game_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,home_team,"
                       "away_team,home_ml,away_ml) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (b, D.L._iso(later), D.L._iso(self.t1), "o1", "nba:f1", "draftkings", "B", "N", -600, 450))
        self.assertEqual(len(D.close_targets(self.c, minutes=240)), 1)
        self.assertEqual(D.close_targets(self.c, minutes=60), [])
        out, rows = D.clv(self.c)
        self.assertEqual(out["with_pick_price"], 1)
        r = rows[0]
        home = r["side"] == "BOS"
        self.assertGreater(r["clv_prob"] if home else -r["clv_prob"], 0)
        self.assertGreater(r["close_min_before_tip"], 100)

    def test_close_respects_nfl_reserve(self):
        D.make(self.c, D._upcoming(self.c, datetime.now(timezone.utc), 14))
        D.L.ensure(self.c)
        self._spend(2)                                                       # today's NBA budget already used
        op = Opener(self.ev, remaining=300)
        s = D.capture_close(self.c, D.Api("k", opener=op), minutes=240, raw_dir=self.tmp,
                            reserve=664)
        self.assertIn("NFL", s["skipped"] or "")
        self.assertNotIn("/odds", op.paths)

    def test_scores_fallback_only_when_stale(self):
        D.L.ensure(self.c)
        start = self.late
        self.assertEqual(D.missing_results(self.c), ["nba:late"])
        scores = [dict(id="s1", commence_time=iso(start), completed=True, home_team=NAME["BOS"], away_team=NAME["LAL"],
                       scores=[dict(name=NAME["BOS"], score="101"), dict(name=NAME["LAL"], score="99")])]

        class Op(Opener):
            def __call__(op, req, timeout=None):
                path = req.full_url.split("basketball_nba", 1)[1].split("?")[0]
                op.paths.append(path)
                if path == "/scores":
                    op.remaining -= 2
                r = Resp(json.dumps(scores if path == "/scores" else []).encode(), op.remaining)
                r.headers["x-requests-last"] = "2" if path == "/scores" else "0"
                return r
        op = Op([], remaining=151)                                           # would dip under the NFL floor
        self.assertIn("floor", D.fetch_scores(self.c, D.Api("k", opener=op), raw_dir=self.tmp)["skipped"])
        op = Op([], remaining=400)
        s = D.fetch_scores(self.c, D.Api("k", opener=op), raw_dir=self.tmp)
        self.assertEqual(s["added"], 1)
        r = self.c.execute("SELECT * FROM results WHERE event_id='nba:late'").fetchone()
        self.assertEqual(r["home_won"], 1)
        self.assertEqual(D.L._utc(r["recorded_utc"]), start + timedelta(hours=3))   # same availability rule as free import
        self.assertEqual(D.fetch_scores(self.c, D.Api("k", opener=op), raw_dir=self.tmp)["skipped"], "no stale games")
        self.assertEqual(D.nba_spent(self.c, D.cycle_start(), endpoints=("nba_scores",)), 2)

    def test_report_grades(self):
        D.make(self.c, D._upcoming(self.c, datetime.now(timezone.utc), 40))
        db.record_result(self.c, "nba:f1", 1)
        r = D.report(self.c)
        self.assertEqual(r["graded"], 1)
        self.assertIn("brier_model", r)


if __name__ == "__main__":
    unittest.main()


class Calibration(unittest.TestCase):
    def test_calibrate_shrinks_and_is_monotone(self):
        import nba_daily as D
        self.assertLess(D.calibrate(0.85), 0.85)
        self.assertGreater(D.calibrate(0.85), 0.80)
        self.assertLess(D.calibrate(0.5), 0.5)                         # B < 0: home edge trimmed slightly
        self.assertLess(D.calibrate(0.3), D.calibrate(0.31))
