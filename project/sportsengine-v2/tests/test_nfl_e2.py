"""E2-QB candidate: fade 0 is the control bit for bit; the fade happens only at a season boundary and only
touches QB totals; no look-ahead; a game's own stats never reach its pre-game inputs; control untouched."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(HERE, "golden"))
import nfl_e2 as E  # noqa: E402
import nfl_model as M  # noqa: E402
import control_spec as C  # noqa: E402

T0 = datetime(2010, 9, 10, 17, 0, tzinfo=timezone.utc)
TEAMS = ("KC", "BUF", "DEN", "MIA")


def make(seasons=(2010, 2011, 2012), weeks=6):
    games, tg, qg, k = [], {}, {}, 0
    for si, s in enumerate(seasons):
        for wk in range(weeks):
            pairs = [(TEAMS[0], TEAMS[1]), (TEAMS[2], TEAMS[3])] if wk % 2 == 0 else [(TEAMS[0], TEAMS[2]), (TEAMS[1], TEAMS[3])]
            for h, a in pairs:
                t = T0 + timedelta(days=365 * si + 7 * wk, minutes=k)
                gid = f"{s}_{wk + 1:02d}_{a}_{h}"
                hs, as_ = 20 + (k % 7), 17 + (k % 5)
                det = dict(week=wk + 1, home_rest=7, away_rest=7, home_qb_id=f"qb_{h}", away_qb_id=f"qb_{a}")
                games.append(dict(id=f"nfl:{gid}", date=t.isoformat(), avail=(t + timedelta(hours=4)).isoformat(), home=h,
                                  away=a, season=s, neutral=False, home_won=int(hs > as_), home_score=hs, away_score=as_,
                                  details=det))
                for tm, sign in ((h, 1), (a, -1)):
                    tg[(gid, tm)] = 3.0 * sign + 0.1 * k
                    qg[(gid, f"qb_{tm}")] = (0.05 * k * (1 if tm in TEAMS[:2] else -1), 35.0)
                k += 1
    return games, tg, qg


class Candidate(unittest.TestCase):
    def test_fade_zero_is_the_control_bit_for_bit(self):
        g, tg, qg = make()
        self.assertEqual([(x["id"], f, n) for x, f, n in M.build_features([dict(y) for y in g], tg, qg)],
                         [(x["id"], f, n) for x, f, n in E.build_features([dict(y) for y in g], tg, qg, 0.0)])

    def test_first_season_identical_and_fade_applies_at_boundary(self):
        g, tg, qg = make()
        c = {x["id"]: f for x, f, _ in M.build_features([dict(y) for y in g], tg, qg)}
        e = {x["id"]: f for x, f, _ in E.build_features([dict(y) for y in g], tg, qg, 0.5)}
        for x in g:
            if x["season"] == 2010:
                self.assertEqual(c[x["id"]], e[x["id"]])
        first_2011 = [x["id"] for x in g if x["season"] == 2011][0]
        self.assertNotEqual(c[first_2011]["qb"], e[first_2011]["qb"])
        for k in ("margin", "epa", "rest", "home"):
            self.assertEqual(c[first_2011][k], e[first_2011][k])     # only QB inputs change

    def test_fade_scales_totals(self):
        st = E.FadeState({}, {}, 0.25)
        st.qb = {"q": [10.0, 200.0]}
        st.new_season()
        self.assertEqual(st.qb["q"], [7.5, 150.0])

    def test_no_look_ahead_and_own_stats_unused(self):
        g, tg, qg = make()
        base = {x["id"]: f for x, f, _ in E.build_features([dict(y) for y in g], tg, qg, 0.5)}
        last = g[-1]["id"].split(":")[1]
        qg2 = {k: ((v[0] + 50, v[1]) if k[0] == last else v) for k, v in qg.items()}
        tg2 = {k: (v + 50 if k[0] == last else v) for k, v in tg.items()}
        new = {x["id"]: f for x, f, _ in E.build_features([dict(y) for y in g], tg2, qg2, 0.5)}
        self.assertEqual(base, new)                                    # incl. the last game itself

    def test_verdict_and_practical(self):
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [-0.002, -0.0001], "logloss_ci95": [-0.003, 0.0]}),
                         "consistent with an improvement")
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [-0.002, 0.0002], "logloss_ci95": [-0.003, -0.001]}), "inconclusive")
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [0.0001, 0.002], "logloss_ci95": [0.0, 0.003]}),
                         "inconsistent with an improvement")
        self.assertIn("below", E.practical({"brier_diff": -0.0003}))
        self.assertEqual(E.practical({"brier_diff": -0.0012}), "practically meaningful")


@unittest.skipUnless(C.real_data_available(), "real-data fixture or data folder not present (set SPORTSENGINE_DATA)")
class RealData(unittest.TestCase):
    def test_fade_zero_equals_control_and_dev_run_stops_at_2019(self):
        import nfl_experiments as X
        with X.open_inputs(stats_dir=C.data_dir()) as ctx:
            ctrl = dict(X.control_predictions(ctx))
            self.assertEqual(E.predictions(ctx, 0.0), ctrl)
            p = E.predictions(ctx, 0.5, last_season=2019)
            self.assertEqual(max(ctx["by"][i]["season"] for i in p), 2019)
            self.assertEqual(X.control_predictions(ctx), ctrl)


if __name__ == "__main__":
    unittest.main()
