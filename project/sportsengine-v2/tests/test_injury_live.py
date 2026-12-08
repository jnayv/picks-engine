"""Stage 11: opt-in injury candidate beside the unchanged control picks."""
import ast
import contextlib
import io
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import db  # noqa: E402
import injury_live as L  # noqa: E402
import picks  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

NOW = datetime(2026, 11, 25, 17, 0, tzinfo=timezone.utc)


def side(missing=0, stale=0, unknown=0, unmatched=0, age=None):
    return dict(missing_info=missing, stale=stale, unknown_status=unknown, unmatched=unmatched, report_age_h=age)


def item(eid, home="BUF", away="KC", **kw):
    f = dict(T="2026-11-26T23:20:00Z", home=side(**kw.get("h", {})), away=side(**kw.get("a", {})), diff={"value_lost": 0.5})
    return dict(id=eid, label=eid.split(":")[1], home=home, away=away, p_control=0.6, p_candidate=0.55, feats=f)


class Live(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.executescript(picks.PICKS_SCHEMA)
        # C1: created_utc is the real clock at insert, so the events must start after the real now
        kickoff = datetime.now(timezone.utc) + timedelta(days=2)
        for e in ("nfl:2026_12_KC_BUF", "nfl:2026_12_GB_LA"):
            db.add_event(self.c, e, "nfl", "BUF", "KC", kickoff)
        L.ensure_model(self.c, "nfl_v2_inj_c1", "nfl", {"w": [0.1]}, "test")

    def run_(self, items, dry=False):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            L.log_and_print(self.c, "nfl_v2_inj_c1", items, NOW, dry)
        return buf.getvalue()

    def test_logged_under_own_model_id_never_in_picks(self):
        self.run_([item("nfl:2026_12_KC_BUF")])
        rows = self.c.execute("SELECT model_id, p_home, created_utc, data_asof_utc FROM predictions").fetchall()
        self.assertEqual([(r[0], r[1]) for r in rows], [("nfl_v2_inj_c1", 0.55)])
        # C1: created_utc is the real clock, not the NOW passed in; NOW is only the data as-of time
        created = datetime.fromisoformat(rows[0][2])
        self.assertLess(abs((created - datetime.now(timezone.utc)).total_seconds()), 5)
        self.assertEqual(rows[0][3], NOW.isoformat(timespec="seconds"))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM picks").fetchone()[0], 0)

    def test_duplicates_not_relogged_and_dry_run_logs_nothing(self):
        self.run_([item("nfl:2026_12_KC_BUF")], dry=True)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)
        self.run_([item("nfl:2026_12_KC_BUF")])
        out = self.run_([item("nfl:2026_12_KC_BUF")])
        self.assertIn("0 candidate prediction(s) logged", out)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 1)

    def test_missing_and_stale_reports_are_printed(self):
        out = self.run_([item("nfl:2026_12_KC_BUF", h=dict(missing=1)), item("nfl:2026_12_GB_LA", home="LA", away="GB",
                                                                              a=dict(stale=1, age=9.5))])
        self.assertIn("BUF: no injury report visible at T (injuries unknown; no adjustment)", out)
        self.assertIn("GB: latest injury list is stale (9.5 h old at T)", out)
        self.assertIn("Teams with NO injury report at T: BUF", out)

    def test_fresh_reports_say_so(self):
        out = self.run_([item("nfl:2026_12_KC_BUF")])
        self.assertIn("reports fresh", out)
        self.assertIn("Teams with NO injury report at T: none", out)

    def test_default_cli_path_never_touches_injury_code(self):
        """picks.main and nba's CLI only import injury_live behind the opt-in flag."""
        for path, fn in (("picks.py", "main"), ("nba.py", None)):
            with open(os.path.join(HERE, path)) as fh:
                tree = ast.parse(fh.read())
            hits = [n for n in ast.walk(tree) if isinstance(n, ast.Import) and any(a.name == "injury_live" for a in n.names)]
            self.assertTrue(hits, path)
            parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
            for h in hits:
                n, guarded = h, False
                while n in parents:
                    n = parents[n]
                    if isinstance(n, ast.If) and "with_injury_candidate" in ast.unparse(n.test):
                        guarded = True
                self.assertTrue(guarded, path)
        with open(os.path.join(HERE, "picks.py")) as fh:
            self.assertNotIn("import injury", "\n".join(l for l in fh if l.startswith(("import", "from"))))


if __name__ == "__main__":
    unittest.main()
