"""C1: the three existing functions changed for internal forecast timestamps are pinned to their exact
reviewed source, so the control guard's exemption for them is not a blank cheque."""
import ast
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "golden"))
sys.path.insert(0, ROOT)
import control_spec as C  # noqa: E402


class Pinned(unittest.TestCase):
    def test_golden_hashes_untouched_and_current_source_is_the_reviewed_one(self):
        gold = json.load(open(os.path.join(HERE, "golden", "control_hashes.json")))["functions"]
        now = C.function_hashes()
        for key, (old, new) in C.C1_REVIEWED.items():
            for h in (old, new):                        # complete SHA-256 hex digests, compared exactly
                self.assertRegex(h, r"^[0-9a-f]{64}$", key)
            self.assertEqual(gold[key], old, f"{key}: golden hash changed")
            self.assertEqual(now[key], new, f"{key}: source differs from the reviewed C1 version")
            self.assertIn(key, C.EXEMPT)

    def test_exemptions_are_only_the_known_ones(self):
        self.assertEqual(set(C.EXEMPT), {"picks.py:main", "props.py:apply_injuries", *C.C1_REVIEWED})

    def test_no_forecast_insert_takes_a_timestamp_from_its_caller(self):
        """Every INSERT INTO picks/predictions gets created_utc from forecast_time(), and nothing passes
        created= to add_prediction."""
        checked = []
        for path in ("db.py", "picks.py", "nba.py", "engine.py", "injury_live.py"):
            src = open(os.path.join(ROOT, path), encoding="utf-8").read()
            tree = ast.parse(src)
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "add_prediction":
                    self.assertNotIn("created", [k.arg for k in n.keywords], f"{path}: created= passed")
                if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "execute" and n.args \
                        and isinstance(n.args[0], (ast.Constant, ast.BinOp)):
                    sql = ast.unparse(n.args[0])
                    if "INSERT INTO picks" in sql or "INSERT INTO predictions" in sql:
                        vals = n.args[1] if len(n.args) > 1 else None
                        self.assertIsInstance(vals, ast.Tuple, path)
                        cols = sql.split("(", 1)[1].split(")", 1)[0].replace("'", "").replace('"', "").split(",")
                        i = [c.strip() for c in cols].index("created_utc")
                        self.assertEqual(ast.unparse(vals.elts[i]), "forecast_time()", f"{path}: {sql[:60]}")
                        checked.append(path)
        self.assertEqual(sorted(checked), ["db.py", "nba.py", "picks.py"])   # the check is not vacuous


if __name__ == "__main__":
    unittest.main()
