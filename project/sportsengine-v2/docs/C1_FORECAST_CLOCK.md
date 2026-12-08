# C1: forecast timestamps and protection against backdating

Paper-only research. C1 changes only where the time stamped on a logged prediction or pick comes from,
and adds database checks on it. It changes no model, parameter, historical row, frozen input or golden
file, and no probability or default command-line output.

## 1. The application generates every forecast timestamp itself

- `db.forecast_time()` (new) is the only source of `created_utc` for `predictions` and `picks`: the
  system UTC clock, read at the moment of the INSERT.
- `db.add_prediction` no longer has a `created` argument. Passing one raises `TypeError`.
  `data_asof` stays: it is the time of the data the forecast used, and the database still refuses it if
  it is later than `created_utc`.
- `picks.cmd_make` and `nba.make_picks` write `forecast_time()` into each picks row as it is inserted.
  Before C1 they used the time the command started (about 20 s earlier for `picks.py make`), and
  `make_picks` accepted a `now` from its caller. `now` still decides which games are upcoming; it no
  longer becomes the logged time.
- `engine.predict_upcoming` and `injury_live.log_and_print` pass their `now` only as `data_asof`.

## 2. The database checks every new row (migration `C1_forecast_clock_v2`)

`picks.py make` and `nba.py picks` (without `--dry-run`) run the migration once per database before
logging. A dry run writes nothing, so it does not migrate. By hand:

    py -3 forecast_clock.py status  --db engine.db
    py -3 forecast_clock.py install --db engine.db

| Trigger (on `predictions` and on `picks`) | Refuses an insert when |
|---|---|
| `*_clock_window` | `created_utc` is unreadable, more than 60 s before, or more than 5 s after the database clock |
| `*_dbclock_before_start` | the database clock is already at or after the event start, whatever `created_utc` says |
| `*_clock_record` | (never refuses) writes a `forecast_clock` row: the claimed `created_utc` and `db_utc`, the time SQLite itself recorded |

- The clock row is written by a trigger in the same statement as the insert: if the insert fails or is
  rolled back, the clock row goes with it.
- `forecast_clock` and `schema_migrations` are append-only (update and delete refused).
- Existing triggers are unchanged: predictions and picks still cannot be updated or deleted, cannot be
  made after the start by their own timestamp, and `data_asof` cannot be after `created_utc`.

Why 60 s / 5 s: the timestamp is generated immediately before the insert, so the real gap is a few
milliseconds. `created_utc` is cut to whole seconds, so it can trail the database clock by up to 1 s and
never lead it. The margin only allows for a slow disk.

## 3. Backup before every migration

1. SQLite's online backup copies the whole database to
   `engine.db.pre_C1_forecast_clock_v2_<UTC time>.bak`, next to it.
2. The copy is checked: `integrity_check` = ok and the same row count in every table. If the backup
   cannot be written or does not check out, nothing is migrated. An existing file is never overwritten.
3. All schema changes and the `schema_migrations` row are made in one transaction. Row counts are
   compared before COMMIT, so a mismatch rolls everything back.

4. `py -3 forecast_clock.py verify --db engine.db` checks afterwards that the backup recorded in
   `schema_migrations` exists on this computer, passes `integrity_check`, and that every row it holds is
   still in the database unchanged (rows added since are allowed).

**Release packaging.** The release ZIP is built by `tools/make_release.py` and contains no database,
backup, SQLite side file, downloaded or collected data, or pick sheet; it carries `RELEASE_MANIFEST.txt`
with the SHA-256 of every file. Your own `engine.db` is copied into the new folder and migrated there,
so its backup is made, and recorded, on your PC (runbook section 0).

**Upgrade from v1.** The first C1 version (`C1_forecast_clock_v1`, window 600 s / 60 s) was installed
on the project database earlier on 2026-11-26. `install` recognises it, backs up, and in one
transaction replaces only the two window triggers with the v2 ones. There is no moment without a window
trigger. The v1 log row, the other triggers and every `forecast_clock` row are kept.

## 4. Existing historical records

- Rows inserted before the migration keep their original `created_utc` and are never rewritten. The
  old triggers still protect them.
- They have no `forecast_clock` row; `forecast_clock.py status` counts them as "from before C1".
- Their times came from the system clock but were never checked by the database: treat them as
  recorded, not verified.
- A database opened with `db.connect` alone gets no C1 triggers. Tests and historical replays can
  therefore still load old rows directly. `add_prediction` itself always uses the real clock, everywhere.

## 5. Limitations of relying on the local system clock

- **The database clock is the computer's clock.** SQLite has no independent time source; `'now'` is
  the operating-system clock of the computer doing the insert, which is also what `forecast_time()`
  reads. If that clock is wrong, or set back on purpose, both are wrong together and the check cannot
  notice. Windows normally syncs with time.windows.com; check with `w32tm /query /status`.
- **Anyone who can write the file can remove the protection.** The triggers can be dropped with any
  SQLite tool. They stop the program and mistakes, not the file's owner. The backups and
  `schema_migrations` make a removal detectable by comparison, not impossible.
- **Two databases, two clocks.** Your PC's `engine.db` and the project copy are migrated separately,
  each against its own computer's clock.
- **Code that writes SQL directly can still write a timestamp**, but on a migrated database the
  triggers refuse anything more than 60 s off and anything after the start.
