"""C1: forecast timestamps generated internally and checked against the database clock; backdating
refused; history untouched; backup before every migration; v1 databases upgraded in place."""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(HERE, "golden"))
import db  # noqa: E402
import forecast_clock as FC  # noqa: E402
import picks  # noqa: E402

PICK_SQL = "INSERT INTO picks(event_id,created_utc,lean,p_model,stake) VALUES (?,?,?,?,0)"
PRED_SQL = "INSERT INTO predictions(event_id,model_id,created_utc,data_asof_utc,p_home) VALUES (?,?,?,?,?)"
OLD = datetime(2015, 11, 15, 18, 0, tzinfo=timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def now():
    return datetime.now(timezone.utc)


def new_db(path=":memory:"):
    c = db.connect(path)
    c.executescript(picks.PICKS_SCHEMA)
    db.register_model(c, "m", "nfl", "1", {}, "experimental", "test", when=OLD)
    return c


def raw_pred(c, eid, created, data_asof="2000-01-01T00:00:00+00:00"):
    """A caller bypassing db.add_prediction and writing its own created_utc."""
    c.execute(PRED_SQL, (eid, "m", created, data_asof, 0.6))


class Protected(unittest.TestCase):
    def setUp(self):
        self.c = new_db()
        self.addCleanup(self.c.close)
        db.add_event(self.c, "future", "nfl", "A", "B", now() + timedelta(days=2))
        db.add_event(self.c, "future2", "nfl", "C", "D", now() + timedelta(days=2))
        self.r = FC.install(self.c)

    def clock_rows(self):
        return self.c.execute("SELECT tbl, row_id, event_id, claimed_utc, db_utc FROM forecast_clock").fetchall()

    def refused(self, fn, text):
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn()
        self.assertIn(text, str(cm.exception))

    # --- install
    def test_install_in_memory_needs_no_backup_and_is_logged(self):
        self.assertEqual(self.r, {"applied": True, "backup": None, "from": None})
        self.assertTrue(FC.installed(self.c))
        self.assertEqual(FC.window_seconds(self.c), (FC.PAST_S, FC.FUTURE_S))
        self.assertEqual(FC.window_seconds(self.c, "picks"), (FC.PAST_S, FC.FUTURE_S))
        m = self.c.execute("SELECT migration_id, backup_path FROM schema_migrations").fetchall()
        self.assertEqual([tuple(x) for x in m], [(FC.MIGRATION_ID, None)])

    def test_install_is_idempotent(self):
        self.assertEqual(FC.install(self.c), {"applied": False, "backup": None, "from": None})
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 1)

    def test_window_is_tight(self):
        self.assertLessEqual(FC.PAST_S, 60)
        self.assertLessEqual(FC.FUTURE_S, 5)

    # --- timestamps generated internally
    def test_add_prediction_generates_created_utc_from_the_clock(self):
        t0 = now()
        self.assertTrue(db.add_prediction(self.c, "future", "m", 0.6, data_asof=t0))
        (tbl, rid, eid, claimed, dbt), = self.clock_rows()
        self.assertEqual((tbl, rid, eid), ("predictions", 1, "future"))
        self.assertEqual(claimed, self.c.execute("SELECT created_utc FROM predictions").fetchone()[0])
        for t in (claimed, dbt):
            self.assertLess(abs((datetime.fromisoformat(t.replace("Z", "+00:00")) - t0).total_seconds()), 5)

    def test_add_prediction_refuses_a_caller_timestamp(self):
        for t in (now(), now() - timedelta(hours=1), iso(now())):
            with self.assertRaises(TypeError):
                db.add_prediction(self.c, "future", "m", 0.6, data_asof=now(), created=t)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)

    def test_old_data_asof_is_allowed_but_created_is_still_now(self):
        # data_asof is when the inputs were read (may be earlier); it never sets created_utc
        self.assertTrue(db.add_prediction(self.c, "future", "m", 0.6, data_asof=now() - timedelta(minutes=30)))
        created = self.c.execute("SELECT created_utc FROM predictions").fetchone()[0]
        self.assertLess(abs((datetime.fromisoformat(created) - now()).total_seconds()), 5)

    def test_forecast_time_is_utc_seconds(self):
        t = db.forecast_time()
        self.assertTrue(t.endswith("+00:00"))
        self.assertLess(abs((datetime.fromisoformat(t) - now()).total_seconds()), 2)

    def test_normal_pick(self):
        self.c.execute(PICK_SQL, ("future", db.forecast_time(), "home", 0.6))
        self.assertEqual([r[0] for r in self.clock_rows()], ["picks"])

    # --- backdated (a caller bypassing the API)
    def test_backdated_prediction_refused(self):
        for back in (timedelta(seconds=FC.PAST_S + 30), timedelta(minutes=10), timedelta(hours=1), timedelta(days=400)):
            self.refused(lambda: raw_pred(self.c, "future", iso(now() - back)), "differs from the database clock")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)
        self.assertEqual(self.clock_rows(), [])

    def test_backdated_pick_refused(self):
        for back in (timedelta(seconds=FC.PAST_S + 30), timedelta(hours=2)):
            self.refused(lambda: self.c.execute(PICK_SQL, ("future", iso(now() - back), "home", 0.6)),
                         "differs from the database clock")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM picks").fetchone()[0], 0)

    def test_small_lag_inside_window_accepted(self):
        raw_pred(self.c, "future", iso(now() - timedelta(seconds=FC.PAST_S - 30)))
        self.assertEqual(len(self.clock_rows()), 1)

    def test_backdating_cannot_sneak_in_after_start(self):
        # the event started 10 s ago; created_utc claims 30 s ago (before start, inside the window):
        # the old trigger compares created_utc only and would allow it; the database clock refuses it
        db.add_event(self.c, "started", "nfl", "E", "F", now() - timedelta(seconds=10))
        t = iso(now() - timedelta(seconds=30))
        self.refused(lambda: raw_pred(self.c, "started", t), "at or after event start by the database clock")
        self.refused(lambda: self.c.execute(PICK_SQL, ("started", t, "home", 0.6)),
                     "at or after event start by the database clock")
        self.refused(lambda: db.add_prediction(self.c, "started", "m", 0.6, data_asof=now() - timedelta(hours=1)),
                     "prediction")

    # --- future-dated
    def test_future_dated_prediction_refused(self):
        for ahead in (timedelta(seconds=FC.FUTURE_S + 10), timedelta(minutes=5), timedelta(hours=3), timedelta(days=1)):
            self.refused(lambda: raw_pred(self.c, "future", iso(now() + ahead)), "differs from the database clock")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0], 0)

    def test_future_dated_pick_refused(self):
        for ahead in (timedelta(seconds=FC.FUTURE_S + 10), timedelta(hours=1)):
            self.refused(lambda: self.c.execute(PICK_SQL, ("future", iso(now() + ahead), "home", 0.6)),
                         "differs from the database clock")

    def test_unreadable_timestamp_refused(self):
        for bad in ("yesterday", "", "2026-13-45T99:00:00Z"):
            self.refused(lambda: raw_pred(self.c, "future", bad), "differs from the database clock")

    # --- audit rows and existing protections
    def test_clock_and_migration_rows_are_immutable(self):
        db.add_prediction(self.c, "future", "m", 0.6, data_asof=now())
        for sql in ("UPDATE forecast_clock SET db_utc='2000-01-01'", "DELETE FROM forecast_clock",
                    "UPDATE schema_migrations SET backup_path='x'", "DELETE FROM schema_migrations"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.c.execute(sql)

    def test_clock_record_is_atomic_with_the_insert(self):
        # a refused insert leaves no clock row; a rolled-back insert takes its clock row with it
        self.c.commit()
        self.c.execute("BEGIN")
        self.c.execute(PRED_SQL, ("future", "m", db.forecast_time(), "2000-01-01T00:00:00+00:00", 0.6))
        self.assertEqual(len(self.clock_rows()), 1)
        self.c.execute("ROLLBACK")
        self.assertEqual((self.clock_rows(), self.c.execute("SELECT COUNT(*) FROM predictions").fetchone()[0]), ([], 0))

    def test_existing_triggers_still_apply(self):
        db.add_prediction(self.c, "future", "m", 0.6, data_asof=now())
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute("UPDATE predictions SET p_home=0.9")
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.execute("DELETE FROM predictions")
        with self.assertRaises(sqlite3.IntegrityError):    # data newer than the prediction
            db.add_prediction(self.c, "future2", "m", 0.6, data_asof=now() + timedelta(minutes=5))


class ExistingRecords(unittest.TestCase):
    """A database with pre-C1 rows (historical timestamps): backed up, migrated, nothing rewritten."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.path = os.path.join(self.d, "engine.db")
        c = new_db(self.path)
        for i in range(3):                       # rows as they were logged before C1 (no triggers then)
            eid = f"nfl:2015_{i}"
            db.add_event(c, eid, "nfl", "A", "B", OLD + timedelta(hours=i + 1))
            c.execute(PRED_SQL, (eid, "m", iso(OLD), iso(OLD), 0.55 + i / 100))
            c.execute(PICK_SQL, (eid, iso(OLD), "home", 0.55))
            db.record_result(c, eid, 1, when=OLD + timedelta(hours=5))
        db.add_event(c, "future", "nfl", "C", "D", now() + timedelta(days=2))
        c.commit()
        self.before = self.dump(c)
        self.c = c
        self.addCleanup(lambda: self.c.close())

    @staticmethod
    def dump(c):
        return {t: [tuple(r) for r in c.execute(f"SELECT rowid, * FROM {t} ORDER BY rowid")]
                for t in ("events", "models", "predictions", "picks", "results")}

    def test_migration_backs_up_first_and_rewrites_nothing(self):
        r = FC.install(self.c, stamp="TEST")
        self.assertTrue(r["applied"])
        self.assertEqual(r["backup"], self.path + f".pre_{FC.MIGRATION_ID}_TEST.bak")
        self.assertEqual(self.dump(self.c), self.before)                      # historical rows identical
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM forecast_clock").fetchone()[0], 0)
        self.assertEqual((FC.legacy_rows(self.c, "predictions"), FC.legacy_rows(self.c, "picks")), (3, 3))
        self.assertEqual(self.c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        b = sqlite3.connect(r["backup"])
        try:                                                                  # the backup is the pre-C1 database
            self.assertEqual(self.dump(b), self.before)
            self.assertNotIn("forecast_clock", {x[0] for x in b.execute("SELECT name FROM sqlite_master")})
        finally:
            b.close()
        self.assertEqual(self.c.execute("SELECT backup_path FROM schema_migrations").fetchone()[0], r["backup"])

    def test_after_migration_new_rows_are_checked_and_old_rows_stay_readable(self):
        FC.install(self.c, stamp="TEST")
        self.assertTrue(db.add_prediction(self.c, "future", "m", 0.6, data_asof=now()))
        self.assertEqual((FC.legacy_rows(self.c, "predictions"),
                          self.c.execute("SELECT COUNT(*) FROM forecast_clock").fetchone()[0]), (3, 1))
        old = self.c.execute("SELECT created_utc FROM predictions WHERE event_id='nfl:2015_0'").fetchone()[0]
        self.assertEqual(old, "2015-11-15T18:00:00+00:00")
        with self.assertRaises(sqlite3.IntegrityError):                       # still immutable
            self.c.execute("UPDATE predictions SET created_utc=? WHERE event_id='nfl:2015_0'", (db.forecast_time(),))

    def test_no_migration_if_backup_cannot_be_written(self):
        open(self.path + f".pre_{FC.MIGRATION_ID}_TEST.bak", "w").close()      # never overwrite a file
        with self.assertRaises(RuntimeError):
            FC.install(self.c, stamp="TEST")
        self.assertFalse(FC.installed(self.c))
        self.assertEqual(self.dump(self.c), self.before)

    def test_cli_hook_dry_run_migrates_nothing(self):
        msgs = []
        self.assertEqual(FC.ensure_for_cli(self.c, dry_run=True, log=msgs.append)["applied"], False)
        self.assertFalse(FC.installed(self.c))
        self.assertEqual(os.listdir(self.d), ["engine.db"])
        r = FC.ensure_for_cli(self.c, dry_run=False, log=msgs.append)
        self.assertTrue(r["applied"] and os.path.exists(r["backup"]))
        self.assertEqual(len(msgs), 1)
        self.assertIn("backup:", msgs[0])


class UpgradeFromV1(unittest.TestCase):
    """The project database got v1 (600 s / 60 s window). install() tightens it in place."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.path = os.path.join(self.d, "engine.db")
        self.c = new_db(self.path)
        self.addCleanup(lambda: self.c.close())
        db.add_event(self.c, "nfl:2015_0", "nfl", "A", "B", OLD + timedelta(hours=1))
        self.c.execute(PRED_SQL, ("nfl:2015_0", "m", iso(OLD), iso(OLD), 0.55))
        db.add_event(self.c, "future", "nfl", "C", "D", now() + timedelta(days=2))
        self.c.commit()
        FC.install_v1(self.c)
        db.add_prediction(self.c, "future", "m", 0.6, data_asof=now())        # a row logged under v1

    def test_v1_window_was_loose(self):
        self.assertEqual(FC.window_seconds(self.c), (FC.V1_PAST_S, FC.V1_FUTURE_S))
        self.assertFalse(FC.installed(self.c))

    def test_upgrade_backs_up_tightens_and_keeps_everything(self):
        before_pred = [tuple(r) for r in self.c.execute("SELECT * FROM predictions ORDER BY pred_id")]
        before_clock = [tuple(r) for r in self.c.execute("SELECT * FROM forecast_clock ORDER BY id")]
        r = FC.install(self.c, stamp="UP")
        self.assertEqual((r["applied"], r["from"]), (True, "v1"))
        self.assertTrue(os.path.exists(r["backup"]))
        b = sqlite3.connect(r["backup"])
        try:                                                                   # backup is the v1 database
            self.assertEqual(b.execute("SELECT migration_id FROM schema_migrations").fetchall(), [(FC.V1_ID,)])
            self.assertEqual(FC.window_seconds(b), (FC.V1_PAST_S, FC.V1_FUTURE_S))
        finally:
            b.close()
        self.assertTrue(FC.installed(self.c))
        self.assertEqual(FC.window_seconds(self.c), (FC.PAST_S, FC.FUTURE_S))
        self.assertEqual(FC.window_seconds(self.c, "picks"), (FC.PAST_S, FC.FUTURE_S))
        self.assertEqual([tuple(r) for r in self.c.execute("SELECT * FROM predictions ORDER BY pred_id")], before_pred)
        self.assertEqual([tuple(r) for r in self.c.execute("SELECT * FROM forecast_clock ORDER BY id")], before_clock)
        ids = [r[0] for r in self.c.execute("SELECT migration_id FROM schema_migrations ORDER BY applied_utc, rowid")]
        self.assertEqual(ids, [FC.V1_ID, FC.MIGRATION_ID])
        self.assertEqual(set(FC.TRIGGER_NAMES) - {r[0] for r in self.c.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}, set())
        # the 5-minute backdating that v1 allowed is now refused
        with self.assertRaises(sqlite3.IntegrityError):
            raw_pred(self.c, "future", iso(now() - timedelta(minutes=5)))
        self.assertEqual(FC.install(self.c)["applied"], False)


class Verify(unittest.TestCase):
    """forecast_clock.py verify: the backup recorded by the migration is on this computer and every row
    that was in it is still in the database."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.path = os.path.join(self.d, "engine.db")
        self.c = new_db(self.path)
        self.addCleanup(lambda: self.c.close())
        db.add_event(self.c, "nfl:2015_0", "nfl", "A", "B", OLD + timedelta(hours=1))
        self.c.execute(PRED_SQL, ("nfl:2015_0", "m", iso(OLD), iso(OLD), 0.55))
        db.add_event(self.c, "future", "nfl", "C", "D", now() + timedelta(days=2))
        self.c.commit()

    def test_not_installed_is_not_verified(self):
        ok, lines = FC.verify(self.c)
        self.assertFalse(ok)

    def test_verified_after_install_and_after_new_rows(self):
        r = FC.install(self.c)
        self.assertEqual(os.path.dirname(r["backup"]), self.d)               # local, next to the database
        ok, lines = FC.verify(self.c)
        self.assertTrue(ok, lines)
        db.add_prediction(self.c, "future", "m", 0.6, data_asof=now())      # rows added later are fine
        self.assertTrue(FC.verify(self.c)[0])

    def test_missing_backup_is_not_verified(self):
        r = FC.install(self.c)
        os.rename(r["backup"], r["backup"] + ".moved")
        ok, lines = FC.verify(self.c)
        self.assertFalse(ok)
        self.assertIn("not found on this computer", "\n".join(lines))

    def test_changed_historical_row_is_not_verified(self):
        FC.install(self.c)
        self.c.executescript("DROP TRIGGER pred_no_update; UPDATE predictions SET p_home=0.9 WHERE pred_id=1;")
        ok, lines = FC.verify(self.c)
        self.assertFalse(ok)
        self.assertIn("predictions", "\n".join(lines))

    def test_upgrade_from_v1_verifies(self):
        FC.install_v1(self.c)
        db.add_prediction(self.c, "future", "m", 0.6, data_asof=now())
        FC.install(self.c)
        self.assertTrue(FC.verify(self.c)[0])


class Unprotected(unittest.TestCase):
    def test_database_without_migration_has_no_c1_trigger(self):
        """db.connect alone adds no C1 trigger: historical rows can still be loaded into a test or replay
        database. add_prediction itself still always uses the real clock."""
        c = new_db()
        self.addCleanup(c.close)
        db.add_event(c, "e", "nfl", "A", "B", OLD + timedelta(hours=1))
        c.execute(PRED_SQL, ("e", "m", iso(OLD), iso(OLD), 0.6))
        self.assertFalse(FC.installed(c))
        with self.assertRaises(sqlite3.IntegrityError):    # but add_prediction cannot log into the past
            db.add_event(c, "e2", "nfl", "A", "B", OLD + timedelta(hours=2))
            db.add_prediction(c, "e2", "m", 0.6, data_asof=OLD)


@unittest.skipUnless(os.path.exists(os.environ.get("SPORTSENGINE_DB", os.path.join(ROOT, "engine.db"))),
                     "engine.db not present")
class RealDatabaseCopy(unittest.TestCase):
    def test_migrating_a_copy_of_the_real_database_keeps_every_row(self):
        import control_spec as C
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "copy.db")
        src = sqlite3.connect(f"file:{C.live_db_path()}?mode=ro", uri=True)
        dst = sqlite3.connect(p)
        src.backup(dst)
        src.close()
        dst.close()
        c = db.connect(p)
        try:
            c.executescript(picks.PICKS_SCHEMA)
            before = C.table_digests(p)                     # after the existing schema, before C1
            FC.install(c)
            self.assertTrue(FC.installed(c))
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        finally:
            c.close()
        after = C.table_digests(p, upto=before)
        self.assertEqual([t for t in before if after.get(t) != before[t]], [])


if __name__ == "__main__":
    unittest.main()
