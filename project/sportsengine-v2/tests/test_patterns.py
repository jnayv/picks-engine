"""patterns: segment tests (cluster, BH, minimums), shrunk offsets, walk-forward with no leakage, frozen storage."""
import os
import random
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import patterns as P  # noqa: E402
import recalib as RC  # noqa: E402

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


def seg_rows(n_games, per_game, rate_a, rate_b, seed=3):
    rng = random.Random(seed)
    out = []
    for g in range(n_games):
        for j in range(per_game):
            grp = "a" if j % 2 == 0 else "b"
            y = int(rng.random() < (rate_a if grp == "a" else rate_b))
            out.append(dict(event_id=f"g{g}", y=y, q=0.5, pre={"side": grp}))
    return out


class SegmentTests(unittest.TestCase):
    def test_real_pattern_passes(self):
        res = {s["value"]: s for s in P.test_segments(seg_rows(60, 4, 0.75, 0.5))}
        self.assertTrue(res["a"]["pass"])

    def test_noise_does_not_pass(self):
        hits = sum(any(s["pass"] for s in P.test_segments(seg_rows(30, 4, 0.5, 0.5, seed=k))) for k in range(40))
        self.assertLessEqual(hits, 6)          # BH at 10% across 2 segments: rare false passes

    def test_minimum_games_required(self):
        rows = seg_rows(5, 40, 0.95, 0.5)      # many picks but only 5 games
        self.assertFalse(any(s["pass"] for s in P.test_segments(rows)))

    def test_same_game_correlation_widens_variance(self):
        # every pick in a game moves together: 200 picks but effectively 20 independent outcomes
        rng = random.Random(1)
        rows = []
        for g in range(20):
            y = int(rng.random() < 0.65)
            rows += [dict(event_id=f"g{g}", y=y, q=0.5, pre={"side": "a"}) for _ in range(10)]
        s = P.test_segments(rows)[0]
        naive_z = (s["obs"] - s["exp"]) / (0.5 * len(rows) ** 0.5)
        self.assertLess(abs(s["z"]), abs(naive_z))


class Offsets(unittest.TestCase):
    def test_offset_is_shrunk_and_capped(self):
        rows = [dict(y=1, q=0.5) for _ in range(30)] + [dict(y=0, q=0.5) for _ in range(10)]
        d = P._offset(rows, list(range(40)))
        self.assertGreater(d, 0)
        self.assertLessEqual(d, P.MAX_OFFSET)
        self.assertLess(d, RC.logit(0.75))


def stream(n, start=T0):
    rows, tags = [], {}
    rng = random.Random(7)
    for i in range(n):
        k = start + timedelta(hours=12 * (i // 4))
        side = "under" if i % 2 else "over"
        y = int(rng.random() < (0.3 if side == "under" else 0.6))
        ref = f"prop:{i}"
        rows.append(dict(ref=ref, event_id=f"e{i // 4}", created=(k - timedelta(hours=3)).isoformat(),
                         commence=k.isoformat(), p=0.6 if side == "over" else 0.4, line=0.5, y=y))
        tags[ref] = ({"side": side}, {}, {})
    return rows, tags


class WalkForward(unittest.TestCase):
    def test_future_results_never_change_past_patterns(self):
        rows, tags = stream(400)
        before = {r["ref"]: r["p_pattern"] for r in P.pattern_rows(rows, tags)}
        flipped = [dict(r, y=1 - r["y"]) if i >= 300 else r for i, r in enumerate(rows)]
        after = {r["ref"]: r["p_pattern"] for r in P.pattern_rows(flipped, tags)}
        for i in range(300):
            self.assertEqual(before[f"prop:{i}"], after[f"prop:{i}"])

    def test_postgame_tags_never_used(self):
        rows, tags = stream(300)
        tags2 = {k: (v[0], {"miss": "blowout"}, v[2]) for k, v in tags.items()}
        a = [r["p_pattern"] for r in P.pattern_rows(rows, tags)]
        b = [r["p_pattern"] for r in P.pattern_rows(rows, tags2)]
        self.assertEqual(a, b)

    def test_storage_frozen(self):
        rows, tags = stream(60)
        pr = P.pattern_rows(rows, tags)
        s = sqlite3.connect(":memory:")
        P.write_patterns(s, "nfl_prop", pr, now=T0)
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("UPDATE pattern_forecasts SET p_pattern=0.9")
        with self.assertRaises(sqlite3.DatabaseError):
            s.execute("DELETE FROM pattern_forecasts")
        s.close()


if __name__ == "__main__":
    unittest.main()
