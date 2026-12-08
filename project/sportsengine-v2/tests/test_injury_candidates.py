"""Stage 8: injury candidates = unchanged control probability + frozen injury adjustment."""
import json
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import injury_candidates as C  # noqa: E402
import player_value as V  # noqa: E402


def rows(seasons, n=150, seed=4, k=7):
    rng, out = random.Random(seed), []
    for s in seasons:
        for i in range(n):
            x = [rng.gauss(0, 1) if j < 2 else float(rng.random() < .2) for j in range(k)]
            p = min(max(rng.random(), .05), .95)
            z = C.logit(p) - 0.3 * x[0]
            out.append(dict(season=s, date=f"{s}-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00", p_control=p, x=x,
                            y=int(rng.random() < 1 / (1 + 2.718281828 ** -z))))
    return out


class Candidates(unittest.TestCase):
    def test_no_injury_information_means_control_probability(self):
        for p in (0.2, 0.5, 0.77):
            self.assertAlmostEqual(C.predict([-0.05] * 7, p, [0.0] * 7), p, places=12)

    def test_fit_recovers_direction_with_control_as_offset(self):
        w = C.fit_nfl(rows(range(2009, 2014)))["w"]
        self.assertLess(w[0], -0.1)

    def test_nfl_fit_refuses_test_seasons(self):
        with self.assertRaises(V.LeakageError):
            C.fit_nfl(rows([2013, 2014]))

    def test_nba_prior_candidate_learns_nothing(self):
        with open(os.path.join(ROOT, "nba_injury_priors.json")) as f:
            pri = json.load(f)
        w = C.nba_prior_weights(pri)
        self.assertEqual(w, [-pri["margin_points_to_logit"] * pri["value_lost_to_margin_points"], 0.0, 0.0])

    def test_nba_fit_uses_only_first_window_and_scores_after_it(self):
        r = rows([2027], n=400, k=3)
        p1 = C.fit_nba_window(r, 300)
        later = [dict(x, y=1 - x["y"]) if i >= 300 else x for i, x in enumerate(sorted(r, key=lambda z: z["date"]))]
        p2 = C.fit_nba_window(later, 300)
        self.assertEqual(p1["w"], p2["w"])
        self.assertFalse(C.scorable_after_window(p1, p1["window_end_utc"]))
        self.assertTrue(C.scorable_after_window(p1, "2099-01-01T00:00:00+00:00"))
        with self.assertRaises(ValueError):
            C.fit_nba_window(r[:100], 300)

    def test_shipped_nfl_candidate_is_dev_only(self):
        p = os.path.join(ROOT, "params", "nfl_injury_candidate.json")
        if not os.path.exists(p):
            self.skipTest("not fitted")
        doc = V.load_params(p, V.NFL_TEST_FROM)
        self.assertEqual(doc["fit_seasons"], list(V.NFL_DEV))
        self.assertEqual(doc["params"]["features"], list(C.NFL_X))


if __name__ == "__main__":
    unittest.main()
