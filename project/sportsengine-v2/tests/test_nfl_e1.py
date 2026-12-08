"""E1 candidate: h = infinity is the control bit for bit, weights favour recent seasons, a season is
fitted only on earlier seasons, and the control is untouched."""
import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(HERE, "golden"))
import nfl_e1 as E  # noqa: E402
import nfl_model as M  # noqa: E402
import control_spec as C  # noqa: E402


def synth_rows(seasons=range(2002, 2012), n=60, drift=0.0, seed=3):
    rnd, rows = random.Random(seed), []
    for s in seasons:
        for k in range(n):
            f = {key: rnd.gauss(0, 1) for key in M.FEATURES}
            f["home"] = 1.0
            z = 0.8 * f["margin"] + 0.3 * f["qb"] + (0.4 - drift * (s - 2002))
            rows.append(({"id": f"g{s}_{k}", "season": s, "home_won": int(rnd.random() < M.sigmoid(z))}, f, 20))
    return rows


class Fit(unittest.TestCase):
    def test_infinite_half_life_is_the_control_bit_for_bit(self):
        rows = synth_rows()
        a = M.walk_forward_predict(rows, 2006)
        b = E.walk_forward_predict(rows, 2006, math.inf)
        self.assertEqual([(g["id"], p, w) for g, p, w in a], [(g["id"], p, w) for g, p, w in b])

    def test_weights(self):
        self.assertEqual(E.season_weight(0, 4), 1.0)
        self.assertAlmostEqual(E.season_weight(4, 4), 0.5)
        self.assertAlmostEqual(E.season_weight(8, 4), 0.25)
        self.assertEqual(E.season_weight(30, math.inf), 1.0)

    def test_recency_follows_a_drifting_home_edge(self):
        rows = synth_rows(range(2002, 2016), n=150, drift=0.08)
        ctrl = {g["season"]: w for g, _, w in M.walk_forward_predict(rows, 2015)}
        e1 = {g["season"]: w for g, _, w in E.walk_forward_predict(rows, 2015, 2)}
        # the true home term in 2015 is 0.4 - 0.08 * 13 = -0.64; recency should be closer to it
        hi = 1 + M.FEATURES.index("home")
        self.assertLess(abs((e1[2015][0] + e1[2015][hi]) + 0.64), abs((ctrl[2015][0] + ctrl[2015][hi]) + 0.64))

    def test_season_fitted_only_on_earlier_seasons(self):
        rows = synth_rows()
        a = {g["id"]: p for g, p, _ in E.walk_forward_predict(rows, 2006, 3)}
        flipped = [(dict(g, home_won=1 - g["home_won"]) if g["season"] >= 2009 else g, f, n) for g, f, n in rows]
        b = {g["id"]: p for g, p, _ in E.walk_forward_predict(flipped, 2006, 3)}
        for i in a:
            if int(i[1:5]) <= 2009:
                self.assertEqual(a[i], b[i], i)

    def test_last_season_limit(self):
        out = E.walk_forward_predict(synth_rows(), 2006, 4, last_season=2008)
        self.assertEqual({g["season"] for g, _, _ in out}, {2006, 2007, 2008})


@unittest.skipUnless(C.real_data_available(), "real-data fixture or data folder not present (set SPORTSENGINE_DATA)")
class RealData(unittest.TestCase):
    def test_infinite_half_life_equals_control_and_control_untouched(self):
        import nfl_experiments as X
        with X.open_inputs(stats_dir=C.data_dir()) as ctx:
            ctrl = dict(X.control_predictions(ctx))
            self.assertEqual(E.predictions(ctx, math.inf), ctrl)
            E.predictions(ctx, 4)
            self.assertEqual(X.control_predictions(ctx), ctrl)


if __name__ == "__main__":
    unittest.main()
