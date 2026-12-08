"""clv: closing-line value for game picks and props, and the budgeted closing capture (no network)."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clv  # noqa: E402
import db as D  # noqa: E402
import lines_capture as L  # noqa: E402
from picks import PICKS_SCHEMA  # noqa: E402

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.isoformat()


def engine(kick):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(D.SCHEMA)
    c.executescript(PICKS_SCHEMA)
    c.execute("CREATE TABLE IF NOT EXISTS prop_forecasts(prop_id INTEGER PRIMARY KEY, event_id TEXT, created_utc TEXT, "
              "sport TEXT, player TEXT, stat TEXT, line REAL, p_over REAL)")
    c.execute("INSERT INTO events(event_id,sport,home,away,commence_utc) VALUES ('nfl:2026_13_DEN_PIT','nfl','PIT','DEN',?)",
              (iso(kick),))
    return c


def batch(c, fetched):
    return c.execute("INSERT INTO import_batches(source,kind,sha256,fetched_utc,license) VALUES ('t','nfl',?,?,'x')",
                     (fetched.isoformat() + str(id(fetched)), iso(fetched))).lastrowid


def odds(c, b, when, home_p, spread):
    c.execute("INSERT INTO market_odds(event_id,batch_id,observed_utc,home_p,spread_line) VALUES "
              "('nfl:2026_13_DEN_PIT',?,?,?,?)", (b, iso(when), home_p, spread))


def pick(c, created, lean):
    c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model) VALUES ('nfl:2026_13_DEN_PIT',?,?,0.5)",
              (iso(created), lean))


class GameCLV(unittest.TestCase):
    def setUp(self):
        self.kick = NOW - timedelta(hours=3)
        self.c = engine(self.kick)
        b = batch(self.c, self.kick - timedelta(days=2))
        odds(self.c, b, self.kick - timedelta(days=2), 0.40, -3.5)          # line when the pick was made

    def test_away_lean_market_moves_toward_us_is_positive(self):
        pick(self.c, self.kick - timedelta(days=1), "away")
        b2 = batch(self.c, self.kick + timedelta(hours=1))
        odds(self.c, b2, self.kick + timedelta(hours=1), 0.35, -4.5)        # away became a bigger favourite
        g = clv.game_clv(self.c)[0]
        self.assertEqual(g["status"], "ok")
        self.assertAlmostEqual(g["clv_prob"], 0.05)
        self.assertEqual(g["clv_pts"], 1.0)

    def test_home_lean_same_move_is_negative(self):
        pick(self.c, self.kick - timedelta(days=1), "home")
        b2 = batch(self.c, self.kick + timedelta(hours=1))
        odds(self.c, b2, self.kick + timedelta(hours=1), 0.35, -4.5)
        g = clv.game_clv(self.c)[0]
        self.assertAlmostEqual(g["clv_prob"], -0.05)
        self.assertEqual(g["clv_pts"], -1.0)

    def test_unchanged_line_after_kickoff_counts_as_close(self):
        pick(self.c, self.kick - timedelta(days=1), "home")
        batch(self.c, self.kick + timedelta(hours=1))                      # fetched after kickoff, no new row
        g = clv.game_clv(self.c)[0]
        self.assertEqual((g["status"], g["clv_prob"], g["clv_pts"]), ("ok", 0.0, 0.0))

    def test_not_closed_until_a_fetch_after_kickoff(self):
        pick(self.c, self.kick - timedelta(days=1), "home")
        self.assertEqual(clv.game_clv(self.c)[0]["status"], "not_closed_yet")

    def test_snapshot_after_pick_never_used_as_pick_time_line(self):
        pick(self.c, self.kick - timedelta(days=3), "home")                  # before any snapshot
        batch(self.c, self.kick + timedelta(hours=1))
        self.assertEqual(clv.game_clv(self.c)[0]["status"], "no_line_at_pick")


class PropCLV(unittest.TestCase):
    def setUp(self):
        self.kick = NOW + timedelta(hours=2)
        self.created = NOW - timedelta(hours=3)
        self.c = engine(self.kick)
        L.ensure(self.c)
        self.cc = sqlite3.connect(":memory:")
        self.cc.row_factory = sqlite3.Row
        L.ensure(self.cc)

    def line(self, conn, book, line, when, player="Bo Nix", stat="passing_yards", alternate=0):
        # bypass the live-clock trigger for synthetic history: insert into a plain copy of the table
        conn.execute("DROP TRIGGER IF EXISTS prop_lines_pregame")
        conn.execute("INSERT INTO prop_lines(batch_id,observed_utc,commence_utc,odds_event_id,event_id,book,market,stat,"
                     "alternate,player_src,player_key,line) VALUES (1,?,?,'ev','nfl:2026_13_DEN_PIT',?,'m',?,?,?,?,?)",
                     (L._iso(when), L._iso(self.kick), book, stat, alternate, player, L.player_key(player), line))

    def forecast(self, line, p_over, player="Bo Nix", stat="passing_yards"):
        self.c.execute("INSERT INTO prop_forecasts(event_id,created_utc,sport,player,stat,line,p_over) VALUES "
                       "('nfl:2026_13_DEN_PIT',?,'nfl',?,?,?,?)", (iso(self.created), player, stat, line, p_over))

    def test_over_and_under_signs_same_book(self):
        self.forecast(203.5, 0.6)
        self.forecast(73.5, 0.3, player="Jonah Coleman", stat="rushing_yards")
        self.line(self.c, "underdog", 205.5, self.created - timedelta(minutes=5))
        self.line(self.c, "prizepicks", 203.5, self.created - timedelta(minutes=5))
        self.line(self.c, "prizepicks", 73.5, self.created - timedelta(minutes=5), "Jonah Coleman", "rushing_yards")
        self.line(self.cc, "prizepicks", 210.5, NOW)                           # over: line rose 7 -> +7
        self.line(self.cc, "underdog", 199.5, NOW)                             # other book ignored
        self.line(self.cc, "prizepicks", 70.5, NOW, "Jonah Coleman", "rushing_yards")  # under: line fell 3 -> +3
        rows = {r["player"]: r for r in clv.prop_clv(self.c, self.cc)}
        self.assertEqual((rows["Bo Nix"]["book"], rows["Bo Nix"]["clv_pts"], rows["Bo Nix"]["status"]),
                         ("prizepicks", 7.0, "ok"))
        self.assertEqual(rows["Jonah Coleman"]["clv_pts"], 3.0)

    def test_hand_typed_line_assumes_book_priority_and_ignores_alternates(self):
        self.forecast(203.5, 0.4)                                                # under, no pick-time capture
        self.line(self.cc, "underdog", 208.5, NOW)
        self.line(self.cc, "prizepicks", 180.5, NOW, alternate=1)
        r = clv.prop_clv(self.c, self.cc)[0]
        self.assertEqual((r["book"], r["clv_pts"], r["status"]), ("underdog", -5.0, "ok_book_assumed"))

    def test_lines_before_pick_or_after_kickoff_are_not_closing(self):
        self.forecast(203.5, 0.6)
        self.line(self.c, "prizepicks", 220.5, self.created - timedelta(minutes=1))
        self.line(self.cc, "prizepicks", 230.5, self.kick + timedelta(minutes=1))
        self.assertEqual(clv.prop_clv(self.c, self.cc)[0]["status"], "no_closing_line")

    def test_summary_counts(self):
        s = clv.summarize([dict(status="ok", clv_prob=0.02, clv_pts=0.0)],
                          [dict(stat="receptions", status="ok", clv_pts=-0.5), dict(stat="receptions", status="no_closing_line", clv_pts=None)])
        self.assertEqual(s["game_picks"]["prob"]["better"], 1)
        self.assertEqual((s["props"]["measured"], s["props"]["no_closing_line"], s["props"]["pts"]["worse"]), (1, 1, 1))


class FakeResp:
    def __init__(self, body, remaining, last):
        self.body = json.dumps(body).encode()
        self.headers = {"x-requests-remaining": str(remaining), "x-requests-last": str(last)}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, events, remaining=300):
        self.events, self.remaining, self.urls = events, remaining, []

    def __call__(self, req, timeout=None):
        u = req.full_url
        self.urls.append(u)
        if "/odds" in u:
            n = len(u.split("markets=")[1].split("&")[0].split("%2C"))
            self.remaining -= n
            ev = next(e for e in self.events if f"/events/{e['id']}/odds" in u)
            return FakeResp(dict(ev, bookmakers=[dict(key="prizepicks", markets=[dict(key="player_pass_yds", outcomes=[
                dict(name="Over", description="Bo Nix", point=207.5)])])]), self.remaining, n)
        return FakeResp(self.events, self.remaining, 0)


class CloseCapture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.kick = NOW + timedelta(minutes=45)
        self.c = engine(self.kick)
        self.c.execute("INSERT INTO events(event_id,sport,home,away,commence_utc) VALUES ('nfl:2026_13_KC_LA','nfl','LA','KC',?)",
                       (iso(self.kick),))
        self.events = [dict(id="ev1", commence_time=L._iso(self.kick), home_team="Pittsburgh Steelers", away_team="Denver Broncos"),
                       dict(id="ev2", commence_time=L._iso(self.kick), home_team="Los Angeles Rams", away_team="Kansas City Chiefs"),
                       dict(id="ev3", commence_time=L._iso(NOW + timedelta(hours=6)), home_team="Seattle Seahawks",
                            away_team="Dallas Cowboys")]
        self.c.execute("INSERT INTO prop_forecasts(event_id,created_utc,sport,player,stat,line,p_over) VALUES "
                       "('nfl:2026_13_DEN_PIT',?,'nfl','Bo Nix','passing_yards',203.5,0.6)", (iso(NOW),))
        self.c.execute("INSERT INTO prop_forecasts(event_id,created_utc,sport,player,stat,line,p_over) VALUES "
                       "('nfl:2026_13_DEN_PIT',?,'nfl','Bo Nix','rushing_yards',20.5,0.6)", (iso(NOW),))
        self.c.execute("INSERT INTO prop_forecasts(event_id,created_utc,sport,player,stat,line,p_over) VALUES "
                       "('nfl:2026_13_KC_LA',?,'nfl','X','receptions',NULL,NULL)", (iso(NOW),))   # no line: not targeted
        self.cc = sqlite3.connect(":memory:")
        self.cc.row_factory = sqlite3.Row

    def run_close(self, opener, **kw):
        api = L.Api("k", opener)
        return clv.capture_close(self.cc, api, clv.close_targets(self.c), clv.games_rows_from_events(self.c),
                                 raw_dir=self.tmp, **kw)

    def test_only_targeted_games_and_logged_markets_are_fetched(self):
        op = FakeOpener(self.events)
        s = self.run_close(op)
        self.assertEqual((s["events_in_window"], s["targeted"], s["captured"], s["credits_used"]), (2, 1, 1, 2))
        odds_urls = [u for u in op.urls if "/odds" in u]
        self.assertEqual(len(odds_urls), 1)
        self.assertIn("player_pass_yds%2Cplayer_rush_yds", odds_urls[0])
        self.assertEqual(self.cc.execute("SELECT line, event_id FROM prop_lines").fetchone()[:], (207.5, "nfl:2026_13_DEN_PIT"))

    def test_second_run_skips_and_reserve_stops(self):
        self.run_close(FakeOpener(self.events))
        s = self.run_close(FakeOpener(self.events))
        self.assertEqual((s["skipped_done"], s["captured"]), (1, 0))
        cc2 = sqlite3.connect(":memory:")
        cc2.row_factory = sqlite3.Row
        self.cc = cc2
        s = self.run_close(FakeOpener(self.events, remaining=151), reserve=150)
        self.assertTrue(s["stopped"])
        self.assertEqual(s["captured"], 0)

    def test_engine_db_never_written_by_cli(self):
        self.c.commit()
        p = os.path.join(self.tmp, "e.db")
        disk = sqlite3.connect(p)
        self.c.backup(disk)
        disk.close()
        with open(p, "rb") as f:
            before = f.read()
        with contextlib.redirect_stdout(io.StringIO()):
            clv.main(["report", "--db", p, "--close-db", os.path.join(self.tmp, "none.db")])
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)


class NoExecution(unittest.TestCase):
    def test_no_bet_or_order_code(self):
        with open(clv.__file__, encoding="utf-8") as f:
            src = f.read().lower()
        self.assertTrue(clv.ADVISORY_ONLY)
        for word in ("place_bet", "place_order", "submit_order", "post(", "requests.post"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main()
