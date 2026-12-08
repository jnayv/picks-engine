"""Stage 1 guard: the control models, their behaviour, their CLI output and the existing database
records must not change while the injury system is built. Golden files were written once by
tests/golden/make_golden.py before any injury code existed. See tests/golden/control_spec.py.
"""
import gzip
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "golden"))
import control_spec as C  # noqa: E402

G = os.path.join(HERE, "golden")


def load(name):
    p = os.path.join(G, name)
    if name.endswith(".gz"):
        with gzip.open(p, "rb") as f:
            return json.loads(f.read())
    with open(p) as f:
        return json.load(f)


def diff_floats(a, b, tol=1e-12):
    """Keys whose values differ (missing, extra, or float difference above tol)."""
    bad = sorted(set(a) ^ set(b))
    bad += [k for k in set(a) & set(b) if abs(a[k] - b[k]) > tol]
    return bad


def float_mismatches(a, b, path, rel=1e-12):
    """Paths where two JSON-like values differ: structure, types and non-floats must match exactly;
    floats may differ by at most `rel` relative to the larger magnitude."""
    if isinstance(a, float) and isinstance(b, float):
        return [] if abs(a - b) <= rel * max(abs(a), abs(b), 1e-300) else [f"{path}: {a!r} != {b!r}"]
    if type(a) is not type(b):
        return [f"{path}: type {type(a).__name__} != {type(b).__name__}"]
    if isinstance(a, dict):
        if set(a) != set(b):
            return [f"{path}: keys {sorted(set(a) ^ set(b))}"]
        return [m for k in sorted(a) for m in float_mismatches(a[k], b[k], f"{path}.{k}", rel)]
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}: length {len(a)} != {len(b)}"]
        return [m for i, (x, y) in enumerate(zip(a, b)) for m in float_mismatches(x, y, f"{path}[{i}]", rel)]
    return [] if a == b else [f"{path}: {a!r} != {b!r}"]


def normalize_out_sep(stdout, sep=os.sep):
    """picks.py prints the saved CSV as `Saved out<sep>picks_....csv`, using the OS path separator
    (the golden was written on Linux). On Windows only, turn that one output-folder separator into
    '/'; nothing else in stdout is touched, and on Linux the text is returned unchanged."""
    if sep == "/":
        return stdout
    return stdout.replace("Saved out" + sep, "Saved out/")


def props_csv_from_stdout(stdout):
    """props_out.csv as props.py writes it (header + one row per printed projection), rebuilt from the
    golden stdout lines `<game_id> {dict}`; newlines as the test reads files (universal newlines)."""
    import ast
    import csv
    import io
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(["game_id", "team", "player", "pos", "stat", "proj", "low", "high", "sd", "games"])
    for line in stdout.splitlines():
        gid, d = line.split(" ", 1)
        p = ast.literal_eval(d)
        w.writerow([gid, p["team"], p["player"], p["pos"], p["stat"], p["proj"], p["low"], p["high"], p["sd"], p["n"]])
    return buf.getvalue().replace("\r\n", "\n")


class OutSepNormalization(unittest.TestCase):
    def test_only_the_output_folder_separator_on_windows(self):
        line = "x\\y 1.00/0.00 Saved out\\picks_2026-11-25_1700.csv"
        self.assertEqual(normalize_out_sep(line, "/"), line)                      # Linux: byte-exact
        self.assertEqual(normalize_out_sep(line, "\\"), "x\\y 1.00/0.00 Saved out/picks_2026-11-25_1700.csv")


class FloatMismatch(unittest.TestCase):
    def test_tolerance_is_tight_and_structure_exact(self):
        self.assertEqual(float_mismatches({"x": [0.1, 2]}, {"x": [0.1 * (1 + 1e-15), 2]}, "m"), [])
        self.assertTrue(float_mismatches({"x": 0.1}, {"x": 0.1 * (1 + 1e-9)}, "m"))      # real change caught
        self.assertTrue(float_mismatches({"p": True}, {"p": False}, "m"))                # decisions exact
        self.assertTrue(float_mismatches({"n": 700}, {"n": 700.0}, "m"))                 # types exact
        self.assertTrue(float_mismatches({"a": 1.0}, {"a": 1.0, "b": 2.0}, "m"))         # keys exact


class ControlCode(unittest.TestCase):
    def test_untouched_control_files_match_v2_hashes(self):
        gold = load("control_hashes.json")["files"]
        now = C.file_hashes()
        self.assertEqual(sorted(gold), sorted(C.UNTOUCHED))
        changed = [f for f in gold if gold[f] != now[f]]
        self.assertEqual(changed, [], f"control files changed: {changed}")

    def test_existing_functions_in_shared_files_unchanged(self):
        gold, exempt = load("control_hashes.json")["functions"], C.EXEMPT
        now = C.function_hashes()
        missing = [k for k in gold if k not in now and k not in exempt]
        changed = [k for k in gold if k in now and now[k] != gold[k] and k not in exempt]
        self.assertEqual((missing, changed), ([], []), "existing functions removed or edited")

    def test_existing_schema_unchanged(self):
        gold, now = load("control_hashes.json")["schema"], C.schema_sql()
        changed = [k for k in gold if now.get(k) != gold[k]]
        self.assertEqual(changed, [], f"existing tables/triggers/views changed: {changed}")


class ControlBehaviourSynthetic(unittest.TestCase):
    """Runs anywhere: control outputs on fixed synthetic inputs."""

    @classmethod
    def setUpClass(cls):
        cls.gold, cls.now = load("synthetic.json"), C.synthetic_outputs()

    def test_nfl_v2_identical(self):
        self.assertEqual(self.gold["nfl_features"], self.now["nfl_features"])
        self.assertEqual(diff_floats(self.gold["nfl_v2_walk_forward"], self.now["nfl_v2_walk_forward"]), [])
        for a, b in zip(self.gold["nfl_v2_fit_current"], self.now["nfl_v2_fit_current"]):
            self.assertAlmostEqual(a, b, places=12)

    def test_nba_v1_identical(self):
        self.assertEqual(self.gold["nba_features"], self.now["nba_features"])
        self.assertEqual(diff_floats(self.gold["nba_v1_walk_forward"], self.now["nba_v1_walk_forward"]), [])

    def test_staking_feedback_metrics_identical(self):
        for k in ("staking_simulate", "staking_choose_bet", "feedback_analyze", "feedback_adjust"):
            self.assertEqual(self.gold[k], self.now[k], k)
        # metrics: same structure and every non-float value exactly; floats within relative 1e-12,
        # because float sums differ in the last bits across Python versions (sum() changed in 3.12)
        # and platform math libraries. The same tolerance as the NFL/NBA synthetic checks above.
        self.assertEqual(float_mismatches(self.gold["metrics"], self.now["metrics"], "metrics"), [])


@unittest.skipUnless(C.real_data_available(), "real-data fixture or data folder not present (set SPORTSENGINE_DATA)")
class ControlBehaviourRealData(unittest.TestCase):
    """Frozen real-data fixture: control probabilities and byte-identical CLI output (clock frozen)."""

    @classmethod
    def setUpClass(cls):
        cls.gold = load("real.json.gz")
        now_inputs = {n: C.file_sha(p) for n, p in C.real_inputs_manifest().items()}
        cls.inputs_changed = [n for n in cls.gold["input_hashes"] if cls.gold["input_hashes"][n] != now_inputs.get(n)]
        cls.now = C.real_outputs()

    def test_inputs_are_the_frozen_ones(self):
        self.assertEqual(self.inputs_changed, [], "data files changed, so a difference would not be the code's")

    def test_nfl_v2_probabilities_identical(self):
        self.assertEqual(diff_floats(self.gold["nfl_v2_probs"], self.now["nfl_v2_probs"]), [])
        self.assertEqual(diff_floats(self.gold["nfl_v2_blend"], self.now["nfl_v2_blend"]), [])
        self.assertEqual(self.now["nfl_v2_test_brier"], self.gold["nfl_v2_test_brier"])

    def test_nba_v1_probabilities_identical(self):
        self.assertEqual(diff_floats(self.gold["nba_v1_probs"], self.now["nba_v1_probs"]), [])

    def test_default_cli_output_byte_identical(self):
        for name, g in self.gold["cli"].items():
            n = self.now["cli"][name]
            self.assertEqual(n["code"], 0, f"{name}: {n['stderr_tail']}")
            self.assertEqual(normalize_out_sep(n["stdout"]), g["stdout"], f"{name} stdout changed")
            gfiles = dict(g.get("files") or {})
            if name == "props_games":
                # The golden recorded "" for props_out.csv: a harness artifact (see frozen_run.py), not
                # what props.py writes. Expect instead the CSV rebuilt from the golden stdout rows.
                gfiles["props_out.csv"] = props_csv_from_stdout(g["stdout"])
            self.assertEqual(n.get("files") or {}, gfiles, f"{name} output files changed")


@unittest.skipUnless(os.path.exists(C.live_db_path()), "engine.db not present (set SPORTSENGINE_DB)")
class ExistingRecords(unittest.TestCase):
    def test_every_stage1_row_still_present_and_identical(self):
        gold = load("db_rows.json")["tables"]
        now = C.table_digests(C.live_db_path(), upto=gold)
        bad = [t for t in gold if now.get(t) != gold[t]]
        self.assertEqual(bad, [], f"existing rows changed or removed in: {bad}")

    def test_schema_migration_keeps_every_row(self):
        gold = load("db_rows.json")["tables"]
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "copy.db")
            src = sqlite3.connect(f"file:{C.live_db_path()}?mode=ro", uri=True)
            dst = sqlite3.connect(p)
            src.backup(dst)
            src.close()
            dst.close()
            import db
            import picks
            c = db.connect(p)                        # applies the current schema, incl. any new tables
            c.executescript(picks.PICKS_SCHEMA)
            c.close()
            now = C.table_digests(p, upto=gold)
            self.assertEqual([t for t in gold if now.get(t) != gold[t]], [])
        finally:
            shutil.rmtree(d, ignore_errors=True)


RESULTS_EXEMPT = {"## NBA injury adjustment (2026-11-25, experimental)"}   # relabelled as oracle in stage 5


def results_sections(text):
    out, cur = {}, "_top"
    for ln in text.splitlines():
        if ln.startswith("## "):
            cur = ln.strip()
        out.setdefault(cur, []).append(ln)
    return {k: "\n".join(v).rstrip() for k, v in out.items()}


class ControlResultsDocument(unittest.TestCase):
    def test_results_md_control_sections_unchanged(self):
        with open(os.path.join(G, "RESULTS_stage1.md")) as f:
            gold = results_sections(f.read())
        with open(os.path.join(C.ROOT, "RESULTS.md")) as f:
            now = results_sections(f.read())
        bad = [k for k in gold if k not in RESULTS_EXEMPT and now.get(k) != gold[k]]
        self.assertEqual(bad, [], f"control result sections edited or removed: {bad}")


if __name__ == "__main__":
    unittest.main()
