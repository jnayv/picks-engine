import os
import random
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nfl_model as M  # noqa: E402

TEAMS = ["T%d" % i for i in range(8)]


def league(seed=1, seasons=4):
    rng, out, t = random.Random(seed), [], datetime(2010, 9, 1, 17, tzinfo=timezone.utc)
    strength = {x: rng.gauss(0, 5) for x in TEAMS}
    for s in range(2010, 2010 + seasons):
        for wk in range(14):
            order = TEAMS[:]
            rng.shuffle(order)
            for i in range(0, 8, 2):
                h, a = order[i], order[i + 1]
                m = round(strength[h] - strength[a] + 2 + rng.gauss(0, 13))
                m = m or 1
                hs, as_ = (20 + m, 20) if m > 0 else (20, 20 - m)
                d = t + timedelta(days=7 * wk + (0 if i < 4 else 1))
                gid = f"{s}_{wk:02d}_{a}_{h}"
                out.append(dict(id="nfl:" + gid, date=d.isoformat(), avail=(d + timedelta(hours=4)).isoformat(),
                                home=h, away=a, home_won=int(m > 0), season=s, neutral=False,
                                home_score=hs, away_score=as_, mkt=None,
                                details=dict(home_qb_id="Q" + h, away_qb_id="Q" + a, home_rest=7, away_rest=7)))
        t += timedelta(days=365)
    return out


class NFLModelV2(unittest.TestCase):
    def test_future_results_do_not_change_earlier_features(self):
        g = league()
        base = {x["id"]: f for x, f, _ in M.build_features([dict(x) for x in g], {}, {})}
        cut = g[len(g) // 2]["date"]
        flipped = []
        for x in g:
            y = dict(x)
            if y["date"] > cut:
                y["home_score"], y["away_score"] = y["away_score"], y["home_score"]
                y["home_won"] = 1 - y["home_won"]
            flipped.append(y)
        alt = {x["id"]: f for x, f, _ in M.build_features(flipped, {}, {})}
        for x in g:
            if x["date"] <= cut:
                self.assertEqual(base[x["id"]], alt[x["id"]], x["id"])

    def test_simultaneous_games_do_not_see_each_other(self):
        g = league()
        rows = M.build_features([dict(x) for x in g], {}, {})
        same = [r for r in rows if r[0]["date"] == rows[100][0]["date"]]
        self.assertGreater(len(same), 1)
        g2 = [dict(x) for x in g]
        for x in g2:
            if x["id"] == same[0][0]["id"]:
                x["home_score"], x["away_score"] = 99, 0
        rows2 = {x["id"]: f for x, f, _ in M.build_features(g2, {}, {})}
        for x, f, _ in same[1:]:
            self.assertEqual(f, rows2[x["id"]])

    def test_market_is_never_an_input(self):
        g = league()
        a = [f for _, f, _ in M.build_features([dict(x) for x in g], {}, {})]
        b = [f for _, f, _ in M.build_features([dict(x, mkt=0.99) for x in g], {}, {})]
        self.assertEqual(a, b)
        self.assertNotIn("mkt", M.FEATURES)

    def test_weights_fitted_on_earlier_seasons_only(self):
        g = league(seasons=4)
        rows = M.build_features([dict(x) for x in g], {}, {})
        p1 = {x["id"]: p for x, p, _ in M.walk_forward_predict(rows, 2012, train_from=2010)}
        rows2 = [(x, f, n) for x, f, n in rows if x["season"] <= 2012]          # drop the future season
        p2 = {x["id"]: p for x, p, _ in M.walk_forward_predict(rows2, 2012, train_from=2010)}
        for k, v in p2.items():
            self.assertAlmostEqual(p1[k], v, places=12)

    def test_learns_signal(self):
        g = league(seasons=5)
        rows = M.build_features([dict(x) for x in g], {}, {})
        pr = M.walk_forward_predict(rows, 2012, train_from=2010)
        from metrics import brier
        self.assertLess(brier([p for _, p, _ in pr], [x["home_won"] for x, _, _ in pr]), 0.25)


if __name__ == "__main__":
    unittest.main()
