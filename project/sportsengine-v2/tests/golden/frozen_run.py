"""Run an engine CLI with the clock frozen, so its output can be compared byte for byte.

    python3 tests/golden/frozen_run.py 2026-11-25T17:00:00+00:00 picks.py make --dry-run ...

A shim `datetime` module whose datetime.now()/utcnow()/today() return the frozen time is installed
before the script (or anything it imports) loads. Nothing else is changed.
"""
import importlib
import runpy
import sys

_real = importlib.import_module("datetime")
FROZEN = _real.datetime.fromisoformat(sys.argv[1])


class _FrozenDT(_real.datetime):
    @classmethod
    def now(cls, tz=None):
        t = FROZEN if FROZEN.tzinfo else FROZEN.replace(tzinfo=_real.timezone.utc)
        # naive "local" time = UTC, as on the machine that wrote the golden files, so the output does
        # not depend on the time zone of the computer running the test (e.g. Eastern on Windows)
        return t.astimezone(tz) if tz else t.astimezone(_real.timezone.utc).replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return FROZEN.astimezone(_real.timezone.utc).replace(tzinfo=None)

    @classmethod
    def today(cls):
        return cls.now()


class _FrozenDate(_real.date):
    @classmethod
    def today(cls):
        return _FrozenDT.now().date()


shim = type(sys)("datetime")
shim.__dict__.update({k: getattr(_real, k) for k in dir(_real) if not k.startswith("__")})
shim.datetime, shim.date = _FrozenDT, _FrozenDate
sys.modules["datetime"] = shim

script = sys.argv[2]
sys.argv = sys.argv[2:]
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
# Keep the script's globals alive until normal interpreter exit, as when the script is run directly.
# Dropping them here let the garbage collector discard unflushed buffers of files the script left open
# (props.py's props_out.csv), so the harness saw an empty file that a real run never produces.
_script_globals = runpy.run_path(script, run_name="__main__")
