"""Stage 9: game-outcome evaluation rules (design section 4, revisions 3, 6, 7; correction 1)."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import injury_eval as E  # noqa: E402
import metrics as MX  # noqa: E402


def side(vl=0.0, imp=0, missing=0, stale=0, unmatched=0, tiers=None):
    return dict(value_lost=vl, important_out=imp, missing_info=missing, stale=stale, unmatched=unmatched, tiers=tiers or [])


def rows(n=400, seed=3, effect=0.0):
    rng, out = random.Random(seed), []
    for i in range(n):
        p = min(max(rng.random(), .05), .95)
        y = int(rng.random() < p)
        h = side(vl=rng.choice([0, 0, 0.5, 4.0]), imp=rng.choice([0, 0, 1, 2]), missing=int(i % 37 == 0))
        a = side(vl=rng.choice([0, 1.0]), imp=rng.choice([0, 1]))
        pc = min(max(p + (effect if y else -effect), .01), .99)
        out.append(dict(id=f"g{i}", season=2014 + i % 5, week_key=f"{2014 + i % 5}_{i % 17}", y=y, p_control=p,
                        p_candidate=pc, feats=dict(home=h, away=a, diff=dict(value_lost=h["value_lost"] - a["value_lost"]))))
    return out


class Eval(unittest.TestCase):
    def test_both_models_scored_on_identical_games(self):
        r = E.compare(rows(), "inferred")
        self.assertEqual(r["control"]["n"], r["candidate"]["n"])
        with self.assertRaises(ValueError):
            E.compare(rows(10) + rows(10), "inferred")          # duplicate games refused

    def test_block_bootstrap_resamples_whole_blocks(self):
        P, Q, Y = [0.6] * 6, [0.5] * 6, [1, 1, 1, 0, 0, 0]
        mean, ci, nb = MX.block_bootstrap_ci(P, Q, Y, ["a"] * 6)
        self.assertEqual((nb, ci[0], ci[1]), (1, mean, mean))   # one block -> every resample is the same block
        mean2, ci2, nb2 = MX.block_bootstrap_ci(P, Q, Y, ["a", "a", "a", "b", "b", "b"])
        self.assertEqual(nb2, 2)
        self.assertGreater(ci2[1] - ci2[0], 0)

    def test_more_cautious_interval_decides(self):
        r = E.compare(rows(), "inferred")
        uppers = [r["ci95_per_game"][1], r["ci95_block_week"][1], r["ci95_block_season"][1]]
        self.assertEqual(r["cautious_interval"]["ci95"][1], max(uppers))

    def test_breakdown_counts_add_up(self):
        r = E.compare(rows(), "inferred")
        for name, groups in r["breakdowns"].items():
            self.assertEqual(sum(g["n"] for g in groups.values()), r["n"], name)

    def test_oracle_and_inferred_cannot_reach_gate(self):
        for label in ("oracle", "inferred"):
            with self.assertRaises(E.NotPromotable):
                E.gate(rows(), label)
        g = E.gate(rows(effect=0.05), "prospective")
        self.assertIn("passes", g)

    def test_gate_needs_block_interval_below_zero(self):
        g = E.gate(rows(n=600, effect=0.0), "strict")             # no real improvement
        self.assertFalse(g["passes"])

    def test_tuning_and_test_seasons_disjoint(self):
        self.assertTrue(E.check_disjoint([2009, 2013], range(2014, 2027)))
        with self.assertRaises(ValueError):
            E.check_disjoint([2009, 2014], range(2014, 2027))

    def test_empty_strict_reported_not_available(self):
        r = E.compare([], "strict")
        self.assertEqual((r["n"], r["result"]), (0, "not available: no eligible games"))

    def test_strict_eligibility_requires_both_sides(self):
        rr = rows(50)
        el = E.eligible_strict(rr)
        self.assertTrue(all(not r["feats"]["home"]["missing_info"] for r in el))
        self.assertLess(len(el), len(rr))

    def test_importance_cuts_from_dev_only_input(self):
        cuts = E.importance_cuts([r["feats"] for r in rows(300)])
        self.assertEqual(len(cuts), 2)
        self.assertLessEqual(cuts[0], cuts[1])


if __name__ == "__main__":
    unittest.main()
