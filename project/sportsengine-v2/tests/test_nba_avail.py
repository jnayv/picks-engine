import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import nba_avail as A


class Avail(unittest.TestCase):
    PRM = dict(min_exp_minutes=12, weights={"out": 1.0, "dtd": 0.5})

    def test_norm_handles_accents_and_suffixes(self):
        self.assertEqual(A.norm("Kristaps Porziņģis"), A.norm("Kristaps Porzingis"))
        self.assertEqual(A.norm("Jaren Jackson Jr."), "jaren jackson")

    def test_missing_weights_and_rotation_cut(self):
        tv = {"a": dict(name="Star Guy", exp_minutes=34, value=10.0), "b": dict(name="Bench Guy", exp_minutes=8, value=2.0),
              "c": dict(name="Wing Guy", exp_minutes=25, value=4.0)}
        tot, who = A.missing(tv, {"star guy": "out", "bench guy": "out", "wing guy": "dtd"}, self.PRM)
        self.assertAlmostEqual(tot, 12.0)
        self.assertEqual(len(who), 2)

    def test_adjust_direction(self):
        self.assertGreater(A.adjust(0.6, 10, 0.035), 0.6)      # away missing more -> home up
        self.assertLess(A.adjust(0.6, -10, 0.035), 0.6)
        self.assertAlmostEqual(A.adjust(0.6, 0, 0.035), 0.6)
