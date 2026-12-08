"""Build the release ZIP of the engine: code, docs, params, result files and the frozen test fixture.

    python3 tools/make_release.py <engine folder> <output.zip>

Never packs a working database or anything that belongs to one computer: engine.db (or any .db),
backups (.bak), SQLite side files (-wal, -shm, -journal), downloaded data (data_cache/), collected
snapshots (data/), pick sheets (picks_out/, out/), generated props_out.csv / dashboard.html, the test
watchdog file and __pycache__. The user's own engine.db is kept and migrated locally (see
docs/WINDOWS_RUNBOOK.md, section 0). The archive also holds RELEASE_MANIFEST.txt: the SHA-256 of every
file in it. Paper-only research tooling.
"""
import fnmatch
import hashlib
import os
import sys
import zipfile
from datetime import datetime, timezone

TOP = "sportsengine-v2"
EXCLUDE_DIRS = {"__pycache__", "data_cache", "data", "picks_out", "out", ".git", "advisory_out"}
EXCLUDE_FILES = ["*.db", "*.db-wal", "*.db-shm", "*.db-journal", "*.bak", "*.sqlite", "*.sqlite3", "*.pyc",
                 "props_out.csv", "dashboard.html", "tests/stall_traceback.txt", "*.zip"]


def _excluded(rel):
    name = os.path.basename(rel)
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p) for p in EXCLUDE_FILES)


def select(src):
    """Relative paths (with /) of the files that go into the release, sorted."""
    out = []
    for root, dirs, files in os.walk(src):
        rel_root = os.path.relpath(root, src)
        dirs[:] = sorted(d for d in dirs if not (rel_root == "." and d in EXCLUDE_DIRS) and d != "__pycache__")
        for f in sorted(files):
            rel = os.path.normpath(os.path.join(rel_root, f)).replace(os.sep, "/")
            if not _excluded(rel):
                out.append(rel)
    return sorted(out)


def check(paths):
    """Refuse a file list that still holds a database or a backup (defence in depth)."""
    bad = [p for p in paths if _excluded(p) or p.split("/")[0] in EXCLUDE_DIRS]
    if bad:
        raise RuntimeError(f"release would contain machine-specific files: {bad}")
    if "forecast_clock.py" not in paths or "tests/test_control_unchanged.py" not in paths:
        raise RuntimeError("release is missing core files")


def build(src, dst):
    paths = select(src)
    check(paths)
    if os.path.exists(dst):
        raise RuntimeError(f"not overwriting {dst}")
    manifest = [f"# {TOP} release, built {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
                "# sha256  path"]
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            full = os.path.join(src, p)
            with open(full, "rb") as fh:
                manifest.append(f"{hashlib.sha256(fh.read()).hexdigest()}  {p}")
            z.write(full, f"{TOP}/{p}")
        z.writestr(f"{TOP}/RELEASE_MANIFEST.txt", "\n".join(manifest) + "\n")
    with open(dst, "rb") as fh:
        return {"files": len(paths) + 1, "bytes": os.path.getsize(dst), "sha256": hashlib.sha256(fh.read()).hexdigest()}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(build(sys.argv[1], sys.argv[2]))
