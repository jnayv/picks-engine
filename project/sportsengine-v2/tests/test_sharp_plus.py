import os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sharp_plus as SP


class SharpPlus(unittest.TestCase):
    def test_fit_finds_useful_model_signal_and_ignores_noise(self):
        random.seed(1); rows = []
        for _ in range(400):
            s = random.gauss(0, 1); p_true = SP.sg(0.5 * s)
            rows.append(dict(p_sharp=0.5, s_model=s, s_flag=0.0, s_tm=0.0, y=int(random.random() < p_true)))
        w = SP.fit(rows)
        self.assertGreater(w[0], 0.25)
        noise = [dict(r, s_model=random.gauss(0, 1)) for r in rows]
        self.assertLessEqual(SP.fit(noise)[0], 0.15)

    def test_logit_roundtrip(self):
        self.assertAlmostEqual(SP.sg(SP.lg(0.7)), 0.7, places=6)
