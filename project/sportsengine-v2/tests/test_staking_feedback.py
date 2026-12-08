import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import feedback as F  # noqa: E402
import staking as S  # noqa: E402


class Staking(unittest.TestCase):
    def test_no_bet_without_edge(self):
        self.assertIsNone(S.choose_bet(0.5, -110, -110))          # fair coin at -110 is negative EV
        self.assertIsNone(S.choose_bet(0.52, -110, -110))         # below min_edge

    def test_caps(self):
        b = S.choose_bet(0.80, 150, -180)                         # huge edge on home
        self.assertEqual(b["side"], "home")
        self.assertLessEqual(b["frac"], S.RISK["max_bet"])
        bets = [dict(b) for _ in range(20)]
        S.size_slate(bets, 1000)
        self.assertLessEqual(sum(x["stake"] for x in bets), 1000 * S.RISK["max_slate"] + 0.01)

    def test_kelly_formula(self):
        self.assertAlmostEqual(S.kelly_fraction(0.6, 2.0), 0.2)
        self.assertEqual(S.kelly_fraction(0.4, 2.0), 0.0)


class Feedback(unittest.TestCase):
    def recs(self, n, p, hit_rate, seed=1, **tags):
        rng = random.Random(seed)
        return [dict(p=p, hit=int(rng.random() < hit_rate), tags=F.tag(p, True, p, **tags)) for _ in range(n)]

    def test_small_sample_never_trusted(self):
        r = [dict(p=0.6, hit=1, tags=F.tag(0.6, True, 0.6)) for _ in range(40)]   # 40/40 wins
        pat = F.analyze(r)
        self.assertFalse(pat["confidence"]["60-65%"]["trusted"])
        self.assertEqual(F.adjust(0.6, F.tag(0.6, True, 0.6), pat), (0.6, []))

    def test_calibrated_segment_not_trusted(self):
        pat = F.analyze(self.recs(2000, 0.6, 0.6))
        self.assertFalse(pat["confidence"]["60-65%"]["trusted"])

    def test_real_pattern_trusted_and_shrunk(self):
        pat = F.analyze(self.recs(1000, 0.6, 0.72))
        s = pat["confidence"]["60-65%"]
        self.assertTrue(s["trusted"])
        self.assertLess(s["shrunk_rate"], s["hit_rate"])          # shrunk toward expectation
        p, why = F.adjust(0.6, F.tag(0.6, True, 0.6), pat)
        self.assertGreater(p, 0.6)
        self.assertLess(p, 0.72)
        self.assertTrue(why)


if __name__ == "__main__":
    unittest.main()
