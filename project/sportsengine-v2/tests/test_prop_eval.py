"""Stage 10: player-forecast evaluation (separate pipeline from game evaluation)."""
import ast
import csv
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import prop_eval as PE  # noqa: E402
import props as P  # noqa: E402

PP = {"out": 0.0, "doubtful": 0.1, "questionable": 0.5, "probable": 0.9, "available": 0.7}


def imports(path):
    with open(os.path.join(HERE, path)) as fh:
        tree = ast.parse(fh.read())
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            names.add(n.module.split(".")[0])
    return names


def pl(pid, group, status=None, **base):
    drv = {p: d for p, d in PE.DRIVER.items() if p in base and d in base}
    return dict(pid=pid, group=group, status=status, base=dict(base), drivers=drv)


def row(base, cand, act, played, block="b1", status="not listed"):
    return dict(base=base, cand=cand, act=act, played=played, block=block, status=status, teammate_absent=False, sd={})


class Separation(unittest.TestCase):
    def test_pipelines_share_no_scoring_code(self):
        self.assertFalse(imports("prop_eval.py") & {"injury_eval", "injury_candidates", "metrics"})
        for f in ("injury_eval.py", "injury_candidates.py"):
            self.assertNotIn("prop_eval", imports(f))

    def test_layers_and_sports_reported_separately(self):
        self.assertEqual(set(PE.NFL_LAYERS), {"playing_time", "opportunities", "production"})
        self.assertEqual(set(PE.NBA_LAYERS), {"playing_time", "opportunities", "production"})
        for layers in (PE.NFL_LAYERS, PE.NBA_LAYERS):
            keys = [k for v in layers.values() for k in v]
            self.assertEqual(len(keys), len(set(keys)))            # no key scored in two layers
        rows = [row({"targets": 5.0, "receiving_yards": 50.0}, {"targets": 5.0, "receiving_yards": 50.0, "p_plays": 1.0},
                    {"targets": 6.0, "receiving_yards": 40.0}, True)]
        r = PE.score(rows, {"opportunities": ("targets",), "production": ("receiving_yards",)})
        self.assertIn("targets", r["opportunities"])
        self.assertNotIn("receiving_yards", r["opportunities"])
        self.assertIn("receiving_yards", r["production"])


class Adjust(unittest.TestCase):
    def test_no_report_or_not_listed_changes_nothing(self):
        ps = [pl("a", "WRTE", None, targets=8.0, receiving_yards=80.0), pl("b", "WRTE", "unknown", targets=4.0, receiving_yards=30.0)]
        c = PE.adjust(ps, PP, PE.NFL_OPP)
        for p in ps:
            for k, v in p["base"].items():
                self.assertAlmostEqual(c[p["pid"]][k], v)
            self.assertEqual(c[p["pid"]]["p_plays"], 1.0)

    def test_absent_share_redistributed_exactly_once(self):
        ps = [pl("a", "WRTE", "out", targets=8.0), pl("b", "WRTE", None, targets=6.0), pl("c", "WRTE", None, targets=2.0),
              pl("r", "RB", None, carries=15.0)]
        c = PE.adjust(ps, PP, PE.NFL_OPP)
        base_total = 8 + 6 + 2
        cand_total = sum(c[x]["targets"] for x in "abc")
        self.assertAlmostEqual(cand_total, base_total)              # nothing created or lost
        self.assertAlmostEqual(c["a"]["targets"], 0.0)
        self.assertAlmostEqual(c["b"]["targets"], 6 + 8 * 6 / 8)    # pro rata to remaining shares
        self.assertAlmostEqual(c["c"]["targets"], 2 + 8 * 2 / 8)
        self.assertAlmostEqual(c["r"]["carries"], 15.0)             # other group untouched

    def test_partial_absence_conserves_expected_total(self):
        ps = [pl("a", "WRTE", "questionable", targets=8.0), pl("b", "WRTE", None, targets=4.0)]
        c = PE.adjust(ps, PP, PE.NFL_OPP)
        self.assertAlmostEqual(c["a"]["targets"] + c["b"]["targets"], 12.0)
        self.assertAlmostEqual(c["a"]["p_plays"], 0.5)

    def test_several_absences_conserve_total(self):
        ps = [pl("a", "WRTE", "out", targets=8.0), pl("b", "WRTE", "doubtful", targets=5.0),
              pl("c", "WRTE", "probable", targets=3.0), pl("d", "WRTE", None, targets=2.0)]
        c = PE.adjust(ps, PP, PE.NFL_OPP)
        self.assertAlmostEqual(sum(c[x]["targets"] for x in "abcd"), 18.0)

    def test_production_follows_its_opportunity(self):
        ps = [pl("a", "WRTE", "out", targets=8.0, receiving_yards=90.0), pl("b", "WRTE", None, targets=4.0, receiving_yards=40.0)]
        c = PE.adjust(ps, PP, PE.NFL_OPP)
        self.assertAlmostEqual(c["b"]["receiving_yards"], 40.0 * c["b"]["targets"] / 4.0)


class Scoring(unittest.TestCase):
    def test_dnp_counts_as_zero_in_all_view_only(self):
        rows = [row({"targets": 6.0}, {"targets": 0.0, "p_plays": 0.0}, None, False, "w1"),
                row({"targets": 6.0}, {"targets": 6.0, "p_plays": 1.0}, {"targets": 4.0}, True, "w2")]
        r = PE.score(rows, {"opportunities": ("targets",)})["opportunities"]["targets"]
        self.assertEqual(r["all"]["baseline"]["n"], 2)
        self.assertEqual(r["played"]["baseline"]["n"], 1)
        self.assertAlmostEqual(r["all"]["baseline"]["mae"], (6 + 2) / 2)
        self.assertAlmostEqual(r["all"]["candidate"]["mae"], (0 + 2) / 2)
        self.assertAlmostEqual(r["all"]["mae_diff"], -3.0)
        p = PE.score(rows, {"opportunities": ("targets",)})["p_plays"]
        self.assertEqual((p["baseline_brier"], p["candidate_brier"]), (0.5, 0.0))

    def test_identical_rows_for_baseline_and_candidate(self):
        rows = [row({"targets": 6.0}, {"targets": 5.0, "p_plays": .9}, {"targets": 4.0}, True, f"w{i}") for i in range(5)]
        r = PE.score(rows, {"opportunities": ("targets",)})["opportunities"]["targets"]["all"]
        self.assertEqual(r["baseline"]["n"], r["candidate"]["n"])

    def test_block_ci_resamples_blocks(self):
        self.assertEqual(PE.block_ci([1.0, 1.0, 1.0], ["a", "a", "a"]), [1.0, 1.0])
        lo, hi = PE.block_ci([1.0, 1.0, -1.0, -1.0], ["a", "a", "b", "b"])
        self.assertLess(lo, 0)
        self.assertGreater(hi, 0)


class Baseline(unittest.TestCase):
    def test_props_functions_untouched(self):
        sys.path.insert(0, os.path.join(HERE, "tests", "golden"))
        import control_spec as CS
        with open(os.path.join(HERE, "tests", "golden", "control_hashes.json")) as fh:
            spec = json.load(fh)["functions"]
        now = CS.function_hashes()
        for name in ("project", "opp_factor", "load", "candidates", "nba_props"):
            self.assertEqual(now[f"props.py:{name}"], spec[f"props.py:{name}"], name)

    def test_opp_factor_restored_after_run(self):
        self.assertIs(P.opp_factor.__module__, "props")
        self.assertEqual(P.opp_factor.__name__, "opp_factor")

    def _boxes(self, d):
        fields = ["season_type", "team_abbreviation", "game_date_time", "did_not_play", "minutes", "athlete_id",
                  "athlete_display_name"] + list(P.NBA_STATS)
        p = os.path.join(d, "box.csv")
        with open(p, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for g in range(8):
                for i, pid in enumerate(("1", "2", "3", "4", "5")):
                    w.writerow(dict(season_type="2", team_abbreviation="BOS", game_date_time=f"2026-11-{g + 1:02d}T00:30:00Z",
                                    did_not_play="false", minutes=str(30 - i), athlete_id=pid, athlete_display_name=f"P{pid}",
                                    points=str(10 + g + i), rebounds=str(3 + i), assists=str(2 + g % 3)))
        return p

    def test_nba_baseline_asof_equals_props_when_after_last_game(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._boxes(d)
            self.assertEqual(PE.nba_baseline_asof([p], ["BOS"], "2026-12-01T00:00:00Z"), P.nba_props([p], ["BOS"]))

    def test_nba_baseline_asof_excludes_games_at_or_after_cutoff(self):
        with tempfile.TemporaryDirectory() as d:
            p = self._boxes(d)
            early = PE.nba_baseline_asof([p], ["BOS"], "2026-11-06T00:30:00Z")   # game at exactly T excluded
            full = PE.nba_baseline_asof([p], ["BOS"], "2026-12-01T00:00:00Z")
            self.assertNotEqual(early, full)
            self.assertEqual(max(r["games"] for r in early), 5)


if __name__ == "__main__":
    unittest.main()
