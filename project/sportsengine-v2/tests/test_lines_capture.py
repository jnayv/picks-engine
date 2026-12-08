"""lines_capture: read-only line capture, append-only, pregame only, export format (no network: fake responses)."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import lines_capture as L  # noqa: E402

NOW = datetime.now(timezone.utc).replace(microsecond=0)
KICK = L._iso(NOW + timedelta(hours=5))
EV = dict(id="ev1", sport_key="americanfootball_nfl", commence_time=KICK, home_team="Pittsburgh Steelers",
          away_team="Denver Broncos")
GAMES = [dict(game_id="2026_12_DEN_PIT", home_team="PIT", away_team="DEN", gameday=KICK[:10])]
GAME_ODDS = [dict(EV, bookmakers=[dict(key="draftkings", last_update=KICK, markets=[
    dict(key="h2h", outcomes=[dict(name="Pittsburgh Steelers", price=-150), dict(name="Denver Broncos", price=130)]),
    dict(key="spreads", outcomes=[dict(name="Pittsburgh Steelers", price=-110, point=-3.0),
                                  dict(name="Denver Broncos", price=-110, point=3.0)]),
    dict(key="totals", outcomes=[dict(name="Over", price=-105, point=41.5), dict(name="Under", price=-115, point=41.5)])])])]
PROPS = dict(EV, bookmakers=[
    dict(key="underdog", markets=[dict(key="player_pass_yds", outcomes=[
        dict(name="Over", description="Bo Nix", point=205.5, price=-120),
        dict(name="Under", description="Bo Nix", point=205.5, price=-120)])]),
    dict(key="prizepicks", markets=[
        dict(key="player_pass_yds", outcomes=[dict(name="Over", description="Bo Nix", point=203.5)]),
        dict(key="player_receptions", outcomes=[dict(name="Over", description="Marvin Harrison Jr.", point=4.5)]),
        dict(key="player_pass_yds_alternate", outcomes=[dict(name="Over", description="Bo Nix", point=180.5)]),
        dict(key="player_anytime_td", outcomes=[dict(name="Yes", description="Bo Nix")])])])


class FakeResp:
    def __init__(self, body, remaining):
        self.body, self.headers = json.dumps(body).encode(), {"x-requests-remaining": str(remaining), "x-requests-last": "4"}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, remaining=400):
        self.urls, self.remaining = [], remaining

    def __call__(self, req, timeout=None):
        u = req.full_url
        self.urls.append(u)
        if "/events/ev1/odds" in u:
            return FakeResp(PROPS, self.remaining)
        if u.split("?")[0].endswith("/odds"):
            return FakeResp(GAME_ODDS, self.remaining)
        return FakeResp([EV], self.remaining)


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    return c


class Capture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def run_capture(self, conn, opener=None, **kw):
        api = L.Api("k", opener or FakeOpener())
        return api, L.capture(conn, api, GAMES, now=NOW, raw_dir=self.tmp, **kw)

    def test_capture_stores_game_and_prop_lines_with_game_id(self):
        c = db()
        _, s = self.run_capture(c)
        self.assertEqual((s["events"], s["game_rows"], s["unmatched"]), (1, 1, []))
        g = c.execute("SELECT * FROM game_lines").fetchone()
        self.assertEqual((g["event_id"], g["home_ml"], g["home_spread"], g["total"]), ("nfl:2026_12_DEN_PIT", -150, -3.0, 41.5))
        rows = c.execute("SELECT book, stat, player_key, line, alternate, over_price, under_price FROM prop_lines "
                         "ORDER BY book, line").fetchall()
        self.assertEqual(len(rows), 4)                      # anytime TD is not a modelled stat
        ud = [r for r in rows if r["book"] == "underdog"][0]
        self.assertEqual((ud["over_price"], ud["under_price"]), (-120, -120))
        self.assertIn(("prizepicks", "receptions", "marvin harrison", 4.5, 0), [tuple(r)[:5] for r in rows])
        self.assertEqual(len(os.listdir(os.path.join(self.tmp, os.listdir(self.tmp)[0]))), 2)   # raw archived

    def test_api_key_never_stored(self):
        c = db()
        self.run_capture(c)
        dump = "\n".join(c.iterdump())
        self.assertNotIn("apiKey", dump)

    def test_props_not_refetched_within_gap(self):
        c = db()
        op = FakeOpener()
        self.run_capture(c, op)
        _, s = self.run_capture(c, op)
        self.assertEqual(s["props_skipped_recent"], 1)
        self.assertEqual(sum("/events/ev1/odds" in u for u in op.urls), 1)

    def test_credit_reserve_stops_prop_calls(self):
        c = db()
        _, s = self.run_capture(c, FakeOpener(remaining=8), reserve=10)
        self.assertIn("reserve", s["stopped"])
        self.assertEqual(s["prop_rows"], 0)

    def test_append_only_and_pregame_only(self):
        c = db()
        self.run_capture(c)
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("UPDATE prop_lines SET line=1")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("DELETE FROM game_lines")
        b = c.execute("SELECT batch_id FROM line_batches LIMIT 1").fetchone()[0]
        past = L._iso(NOW - timedelta(minutes=1))
        with self.assertRaises(sqlite3.DatabaseError):     # observed after kickoff
            c.execute("INSERT INTO prop_lines(batch_id,observed_utc,commence_utc,odds_event_id,book,market,stat,alternate,"
                      "player_src,player_key,line) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (b, L._iso(NOW), past, "x", "pp", "m", "receptions", 0, "A", "a", 1.5))
        with self.assertRaises(sqlite3.DatabaseError):     # observed time not from the clock (backdated)
            c.execute("INSERT INTO prop_lines(batch_id,observed_utc,commence_utc,odds_event_id,book,market,stat,alternate,"
                      "player_src,player_key,line) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (b, L._iso(NOW - timedelta(hours=3)), KICK, "x", "pp", "m", "receptions", 0, "A", "a", 1.5))

    def test_events_outside_window_ignored(self):
        c = db()
        _, s = self.run_capture(c, hours=2)
        self.assertEqual(s["events"], 0)


class Export(unittest.TestCase):
    def test_export_prefers_book_order_main_lines_and_stats_names(self):
        c = db()
        api = L.Api("k", FakeOpener())
        L.capture(c, api, GAMES, now=NOW, raw_dir=tempfile.mkdtemp())
        rows = L.export(c, NOW, 48, names={"marvin harrison": "Marvin Harrison Jr.", "bo nix": "Bo Nix"})
        got = {(r["player"], r["stat"]): (r["line"], r["book"], r["n_books"]) for r in rows}
        self.assertEqual(got[("Bo Nix", "passing_yards")], (203.5, "prizepicks", 2))   # main line, not the 180.5 alt
        self.assertEqual(got[("Marvin Harrison Jr.", "receptions")], (4.5, "prizepicks", 1))
        self.assertTrue(all(r["game_id"] == "2026_12_DEN_PIT" for r in rows))
        rows = L.export(c, NOW, 48, books=("underdog",))
        self.assertEqual([(r["player"], r["line"]) for r in rows], [("Bo Nix", 205.5)])

    def test_started_games_not_exported(self):
        c = db()
        L.capture(c, L.Api("k", FakeOpener()), GAMES, now=NOW, raw_dir=tempfile.mkdtemp())
        self.assertEqual(L.export(c, NOW + timedelta(hours=6), 48), [])


class Names(unittest.TestCase):
    def test_player_key(self):
        self.assertEqual(L.player_key("Kenneth Walker III"), "kenneth walker")
        self.assertEqual(L.player_key("Ja'Marr Chase"), "jamarr chase")
        self.assertEqual(L.player_key("Amon-Ra St. Brown"), "amonra st brown")
        self.assertEqual(L.player_key("Marvin Harrison Jr."), L.player_key("Marvin Harrison"))

    def test_match_game_by_teams_and_date(self):
        self.assertEqual(L.match_game(GAMES, "Pittsburgh Steelers", "Denver Broncos", KICK), "2026_12_DEN_PIT")
        self.assertIsNone(L.match_game(GAMES, "Denver Broncos", "Pittsburgh Steelers", KICK))
        self.assertEqual(len(L.TEAM_CODES), 32)


class ReadOnly(unittest.TestCase):
    def test_no_execution_code(self):
        self.assertTrue(L.ADVISORY_ONLY)
        with open(L.__file__, encoding="utf-8") as fh:
            src = fh.read().lower()
        for bad in ("place_order", "submit_bet", "urlopen(url, data", "method=\"post\"", "login"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
