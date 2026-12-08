import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db  # noqa: E402
import nba  # noqa: E402

H = ",".join(nba.REQUIRED) + "\n"


def row(gid, start, h, a, hs, as_, done="true", st="2", season=2020):
    return f"{gid},{start},{season},{st},{h},{a},H{h},A{a},{hs},{as_},{done},false\n"


class NBA(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.addCleanup(self.c.close)

    def test_import_filters_and_results(self):
        rows = "".join(row(f"g{i}", f"2020-01-{(i % 28) + 1:02d}T00:00Z", str(i % 2 + 1), str(2 - i % 2), 100 + i, 90)
                       for i in range(24))
        rows += row("allstar", "2020-02-16T00:00Z", "31", "32", 150, 140)          # exhibition teams
        rows += row("pre", "2019-10-01T00:00Z", "1", "2", 99, 98, st="1")          # preseason
        rows += row("future", "2020-03-01T00:00Z", "1", "2", "", "", done="false")
        r = nba.import_nba(self.c, H + rows)
        self.assertEqual(r["results_added"], 24)
        self.assertEqual(r["reject_reasons"].get("exhibition_team"), 1)
        self.assertEqual(r["reject_reasons"].get("not_regular_or_playoff"), 1)
        self.assertEqual(len(nba.load_nba(self.c)), 24)

    def test_future_results_do_not_leak(self):
        rows = "".join(row(f"g{i}", f"2020-01-{i // 2 + 1:02d}T00:00Z", str(i % 4 + 1), str((i + 1) % 4 + 1), 100 + i % 7, 99)
                       for i in range(40))
        nba.import_nba(self.c, H + rows)
        g = nba.load_nba(self.c)
        a = {x["id"]: f for x, f, _ in nba.build_features([dict(x) for x in g])}
        cut = g[20]["date"]
        g2 = [dict(x, home_score=x["away_score"] - 5) if x["date"] > cut else dict(x) for x in g]
        b = {x["id"]: f for x, f, _ in nba.build_features(g2)}
        for x in g:
            if x["date"] <= cut:
                self.assertEqual(a[x["id"]], b[x["id"]])


if __name__ == "__main__":
    unittest.main()
