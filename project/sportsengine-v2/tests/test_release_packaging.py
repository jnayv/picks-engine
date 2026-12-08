"""C1 release: the ZIP never ships a working database, a backup, or one computer's collected data."""
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_release as R  # noqa: E402


class Packaging(unittest.TestCase):
    def tree(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        files = ["forecast_clock.py", "db.py", "tests/test_control_unchanged.py", "tests/golden/fixture/engine.db.gz",
                 "docs/WINDOWS_RUNBOOK.md", "params/p.json",
                 # machine-specific: must never be packed
                 "engine.db", "engine.db-wal", "engine.db.pre_C1_forecast_clock_v2_20261126T162450Z.bak",
                 "data/nfl_snapshots/x.csv", "data_cache/nfl_stats/s.csv", "picks_out/picks.csv", "props_out.csv",
                 "tests/stall_traceback.txt", "__pycache__/db.cpython-312.pyc", "tests/__pycache__/t.pyc", "old.zip"]
        for f in files:
            p = os.path.join(d, f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(f)
        return d

    def test_only_code_docs_params_and_fixture_are_selected(self):
        self.assertEqual(R.select(self.tree()), ["db.py", "docs/WINDOWS_RUNBOOK.md", "forecast_clock.py", "params/p.json",
                                                 "tests/golden/fixture/engine.db.gz", "tests/test_control_unchanged.py"])

    def test_zip_has_no_database_and_a_manifest(self):
        d = self.tree()
        out = os.path.join(d, "..", os.path.basename(d) + "_release.zip")
        self.addCleanup(lambda: os.path.exists(out) and os.remove(out))
        r = R.build(d, out)
        names = zipfile.ZipFile(out).namelist()
        self.assertEqual(r["files"], len(names))
        self.assertFalse([n for n in names if n.endswith((".db", ".bak", "-wal", "-shm", "-journal"))])
        self.assertIn("sportsengine-v2/RELEASE_MANIFEST.txt", names)
        man = zipfile.ZipFile(out).read("sportsengine-v2/RELEASE_MANIFEST.txt").decode()
        self.assertEqual(len([l for l in man.splitlines() if not l.startswith("#")]), len(names) - 1)
        with self.assertRaises(RuntimeError):                      # never overwrites
            R.build(d, out)

    def test_check_refuses_a_database(self):
        for bad in (["forecast_clock.py", "tests/test_control_unchanged.py", "engine.db"],
                    ["forecast_clock.py", "tests/test_control_unchanged.py", "x.bak"],
                    ["forecast_clock.py", "tests/test_control_unchanged.py", "data/a.csv"]):
            with self.assertRaises(RuntimeError):
                R.check(bad)

    def test_this_engine_folder_would_ship_no_database(self):
        paths = R.select(ROOT)
        R.check(paths)
        self.assertNotIn("engine.db", paths)
        self.assertFalse([p for p in paths if p.endswith(".db")])


if __name__ == "__main__":
    unittest.main()
