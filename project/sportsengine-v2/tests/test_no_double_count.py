"""Stage 5: the old injury code is retired and cannot be applied twice (design revision 5)."""
import ast
import os
import sys
import unittest
import warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def production_modules():
    """Every .py file in the engine folder except the legacy module itself (tests and legacy/ are
    not production)."""
    return sorted(f for f in os.listdir(ROOT) if f.endswith(".py") and f != "legacy_injury.py")


def imports(path):
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("import_module", "__import__"):
            out |= {a.value.split(".")[0] for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
    return out


class NoDoubleCount(unittest.TestCase):
    def test_no_production_module_imports_legacy(self):
        bad = [f for f in production_modules() if {"legacy_injury", "nba_injury"} & imports(os.path.join(ROOT, f))]
        self.assertEqual(bad, [])

    def test_old_injury_code_is_off_the_active_path(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "nba_injury.py")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "nba_injury_weights.json")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "backtest_nba_injury.py")))
        import props
        self.assertFalse(hasattr(props, "apply_injuries"))

    def test_legacy_module_warns_when_imported(self):
        sys.modules.pop("legacy_injury", None)
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            import legacy_injury  # noqa: F401
        self.assertTrue(any(issubclass(x.category, DeprecationWarning) for x in w))

    def test_old_oracle_result_is_labelled(self):
        with open(os.path.join(ROOT, "RESULTS.md")) as f:
            text = f.read()
        sec = text[text.index("## NBA injury adjustment"):]
        self.assertIn("ORACLE UPPER BOUND", sec[:400])


if __name__ == "__main__":
    unittest.main()
