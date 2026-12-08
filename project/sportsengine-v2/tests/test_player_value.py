"""Stage 6: player valuation (design section 2) and the dev/test split for every learned
parameter (correction 4 / section 3)."""
import json
import os
import random
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import player_value as V  # noqa: E402

NBA_P = dict(k_minutes=100, half_life_games=20, role_rate={"G": .35, "F": .35, "C": .42},
             replacement_rate={"G": .25, "F": .27, "C": .35}, k_pm_minutes=2000.0)


def nba_rows(seasons=(2020, 2021), seed=1, n_players=10):
    rng, out = random.Random(seed), []
    t0 = datetime(2019, 10, 20, 0, tzinfo=timezone.utc)
    skill = {f"p{i}": 0.2 + 0.03 * i for i in range(n_players)}
    for s in seasons:
        for day in range(60):
            d = (t0 + timedelta(days=day + 365 * (s - seasons[0]))).isoformat()
            for i, (pid, q) in enumerate(skill.items()):
                team = "AAA" if i < n_players // 2 else "BBB"
                mins = 10 + 3 * (i % 5) + rng.random() * 4
                out.append(dict(season=s, date=d, game_id=f"{s}-{day}", team=team, player_id=pid, name=pid,
                                role="GFC"[i % 3], minutes=mins, dnp=False, gs=mins * (q + rng.gauss(0, .1)),
                                pm=rng.gauss(0, 5), starter=i % 5 < 3))
    out.sort(key=lambda x: (x["date"], x["game_id"], x["team"], x["player_id"]))
    return out


def nfl_rows(seasons=(2010, 2011), seed=2):
    rng, out = random.Random(seed), []
    for s in seasons:
        for w in range(1, 17):
            for team in ("AAA", "BBB"):
                for j, role in enumerate(("QB", "RB", "RB", "WR", "WR", "WR", "WR", "TE")):
                    opp = {"QB": 38, "RB": 12, "WR": 6, "TE": 4}[role] * (1.5 if j in (1, 3) else 1)
                    out.append(dict(season=s, week=w, team=team, player_id=f"{team}{j}", name=f"{team}{j}", role=role,
                                    opp=opp, epa=opp * (0.05 * (j % 3) + rng.gauss(0, .3))))
    out.sort(key=lambda x: (x["season"], x["week"], x["team"], x["player_id"]))
    return out


class Valuation(unittest.TestCase):
    def test_value_ignores_later_games(self):
        rows = nba_rows()
        cut = rows[len(rows) // 2]["date"]
        a = V.NBAValuer(NBA_P, rows).team("AAA", cut)
        later = [dict(r, gs=r["gs"] * 5, minutes=r["minutes"] + 20) if r["date"] >= cut else r for r in rows]
        b = V.NBAValuer(NBA_P, later).team("AAA", cut)
        self.assertEqual(a, b)

    def test_few_games_shrink_toward_role_average(self):
        rows = [dict(season=2020, date="2020-01-01T00:00:00+00:00", game_id="g", team="AAA", player_id="x", name="x",
                     role="G", minutes=30.0, dnp=False, gs=30.0, pm=0.0, starter=True)]       # 1.0 per minute in one game
        v = V.NBAValuer(NBA_P, rows).team("AAA", "2020-01-02T00:00:00+00:00")["x"]
        rate = v["value"] / v["exp_minutes"] + NBA_P["replacement_rate"]["G"]
        self.assertLess(rate, 0.55)                          # pulled most of the way back from 1.0 toward 0.35
        self.assertGreater(v["uncertainty"], 0.7)

    def test_replacement_is_subtracted(self):
        rows = [dict(season=2020, date=f"2020-01-{d:02d}T00:00:00+00:00", game_id=f"g{d}", team="AAA", player_id="x",
                     name="x", role="F", minutes=30.0, dnp=False, gs=30 * .27, pm=0.0, starter=True) for d in range(1, 29)]
        v = V.NBAValuer(NBA_P, rows).team("AAA", "2020-02-01T00:00:00+00:00")["x"]
        avg = V.NBAValuer(NBA_P, [dict(r, gs=30 * .35) for r in rows]).team("AAA", "2020-02-01T00:00:00+00:00")["x"]
        self.assertGreater(avg["value"], 2.0)                # role-average player: clearly above replacement
        self.assertLess(abs(v["value"]), 0.2 * avg["value"])  # replacement-level player: near zero

    def test_unknown_player_gets_replacement_level(self):
        val = V.NBAValuer(NBA_P, []).value("nobody")
        self.assertEqual((val["value"], val["uncertainty"]), (0.0, 1.0))
        nfl = V.NFLValuer(dict(half_life_games=8, k_opp=50, role_epa={}, replacement_epa={}), [], {})
        self.assertEqual(nfl.value("nobody", "WR")["value"], 0.0)

    def test_dnp_lowers_expected_minutes_not_rate(self):
        base = nba_rows(seasons=(2020,))
        pid = "p3"
        miss = [dict(r, dnp=True, minutes=0.0, gs=0.0) if r["player_id"] == pid and r["date"] >= base[-60]["date"] else r
                for r in base]
        t = (datetime.fromisoformat(base[-1]["date"]) + timedelta(days=1)).isoformat()
        a = V.NBAValuer(NBA_P, base).team("AAA", t)[pid]
        b = V.NBAValuer(NBA_P, miss).team("AAA", t)[pid]
        self.assertLess(b["exp_minutes"], a["exp_minutes"])

    def test_nfl_value_uses_only_earlier_weeks(self):
        rows = nfl_rows()
        p = V.fit_nfl(rows, dev=(2010, 2011))
        a, _ = V.NFLValuer(p, rows, {}).team("AAA", 2011, 8, "2011-10-30T17:00:00+00:00")
        later = [dict(r, epa=r["epa"] + 50) if (r["season"], r["week"]) >= (2011, 8) else r for r in rows]
        b, _ = V.NFLValuer(p, later, {}).team("AAA", 2011, 8, "2011-10-30T17:00:00+00:00")
        self.assertEqual(a, b)

    def test_nfl_depth_chart_timing(self):
        depth = {(2015, "AAA"): [(("week", 5), {"ol1": "OL"}), (("dt", "2015-10-12T12:00:00Z"), {"ol2": "OL"})]}
        self.assertIsNone(V.starters_before(depth, 2015, "AAA", 4, "2015-10-04T17:00:00+00:00"))   # week-4 chart -> week 5
        self.assertEqual(V.starters_before(depth, 2015, "AAA", 5, "2015-10-11T17:00:00+00:00"), {"ol1": "OL"})
        self.assertEqual(V.starters_before(depth, 2015, "AAA", 6, "2015-10-18T17:00:00+00:00"), {"ol2": "OL"})

    def test_p_plays_given_status_shrinks_small_samples(self):
        rows = [dict(season=2013, status="questionable", played=True)] * 3
        p = V.p_plays_given_status(rows)["questionable"]["p"]
        self.assertLess(p, 0.6)                              # 3/3 played, pulled toward 0.5


class LeakageLearned(unittest.TestCase):
    """Every learned component refuses test-season data and is unaffected by it."""

    def test_fits_refuse_test_season_rows(self):
        with self.assertRaises(V.LeakageError):
            V.fit_nba(nba_rows(seasons=(2026, 2027)), dev=(2016, 2026))
        with self.assertRaises(V.LeakageError):
            V.fit_nfl(nfl_rows(seasons=(2013, 2014)), dev=(2009, 2013))
        with self.assertRaises(V.LeakageError):
            V.fit_nfl(nfl_rows(seasons=(2012, 2013)), [dict(season=2015, status="out", played=False)], dev=(2009, 2013))

    def test_changing_test_seasons_leaves_parameters_identical(self):
        rows = nfl_rows(seasons=(2012, 2013, 2014, 2015))
        p1 = V.fit_nfl(V.select_dev(rows, (2009, 2013)), dev=(2009, 2013))
        noisy = [dict(r, epa=r["epa"] * -3 + 7) if r["season"] >= 2014 else r for r in rows]
        p2 = V.fit_nfl(V.select_dev(noisy, (2009, 2013)), dev=(2009, 2013))
        self.assertEqual(p1, p2)
        n = nba_rows(seasons=(2026, 2027))
        q1 = V.fit_nba(V.select_dev(n, (2016, 2026)), dev=(2016, 2026), ks=(50, 100), half_lives=(10,))
        n2 = [dict(r, gs=r["gs"] * 9) if r["season"] == 2027 else r for r in n]
        q2 = V.fit_nba(V.select_dev(n2, (2016, 2026)), dev=(2016, 2026), ks=(50, 100), half_lives=(10,))
        self.assertEqual(q1, q2)

    def test_frozen_file_records_range_and_hash_and_refuses_overlap(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "x.json")
            V.save_params(p, "nfl", {"a": 1}, (2009, 2013), 2014, "abc")
            doc = V.load_params(p, 2014)
            self.assertEqual((doc["fit_seasons"], doc["input_sha256"]), ([2009, 2013], "abc"))
            with self.assertRaises(V.LeakageError):
                V.save_params(p, "nfl", {"a": 1}, (2009, 2014), 2014, "abc")
            with self.assertRaises(V.LeakageError):
                V.load_params(p, 2012)                       # a test period that starts inside the fit range
        finally:
            shutil.rmtree(d)

    def test_shipped_parameter_files_are_dev_only(self):
        for name, test_from, dev in (("nfl_player_value.json", V.NFL_TEST_FROM, V.NFL_DEV),
                                     ("nba_player_value.json", V.NBA_TEST_FROM, V.NBA_DEV)):
            p = os.path.join(ROOT, "params", name)
            if not os.path.exists(p):
                self.skipTest(f"{name} not fitted yet")
            doc = V.load_params(p, test_from)
            self.assertEqual(doc["fit_seasons"], list(dev))
            self.assertLess(doc["fit_seasons"][1], test_from)
            self.assertTrue(doc["input_sha256"])


if __name__ == "__main__":
    unittest.main()
