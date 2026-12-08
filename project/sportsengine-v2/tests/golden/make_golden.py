"""Write the control golden files. Run ONCE, at stage 1, before any injury code exists.

    python3 tests/golden/make_golden.py            # refuses if golden files already exist
    python3 tests/golden/make_golden.py --force    # only with james's explicit say-so

Writes tests/golden/: control_hashes.json, synthetic.json, real.json.gz, db_rows.json, and the
frozen fixture inputs in tests/golden/fixture/.
"""
import gzip
import json
import os
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import control_spec as C  # noqa: E402

OUT = ["control_hashes.json", "synthetic.json", "real.json.gz", "db_rows.json"]


def gz(src, dst):
    with open(src, "rb") as a, gzip.GzipFile(dst, "wb", mtime=0) as b:
        shutil.copyfileobj(a, b)


def main():
    if any(os.path.exists(os.path.join(C.HERE, f)) for f in OUT) and "--force" not in sys.argv:
        sys.exit("golden files exist; refusing to overwrite (the point is that they never move)")
    os.makedirs(C.FIXTURE, exist_ok=True)
    live = C.live_db_path()
    gz(live, os.path.join(C.FIXTURE, "engine.db.gz"))
    gz(os.path.join(C.ROOT, "data_cache", C.GAMES_CACHE_NAME), os.path.join(C.FIXTURE, "games.csv.gz"))
    gz(os.path.join(C.data_dir(), "stats_player_week_2026.csv"), os.path.join(C.FIXTURE, "stats_player_week_2026.csv.gz"))
    meta = dict(created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                frozen_now=C.FROZEN_NOW, cutoff=C.CUTOFF, exempt=C.EXEMPT)
    json.dump(dict(meta=meta, files=C.file_hashes(), functions=C.function_hashes(), schema=C.schema_sql()),
              open(os.path.join(C.HERE, "control_hashes.json"), "w"), indent=1, sort_keys=True)
    json.dump(C.synthetic_outputs(), open(os.path.join(C.HERE, "synthetic.json"), "w"), sort_keys=True)
    real = C.real_outputs()
    for k, v in real["cli"].items():
        if v["code"] != 0:
            sys.exit(f"control CLI {k} failed while making goldens: {v['stderr_tail']}")
    with gzip.GzipFile(os.path.join(C.HERE, "real.json.gz"), "wb", mtime=0) as f:
        f.write(json.dumps(real, sort_keys=True).encode())
    json.dump(dict(db=os.path.basename(live), tables=C.table_digests(live)),
              open(os.path.join(C.HERE, "db_rows.json"), "w"), indent=1, sort_keys=True)
    print("golden written:", OUT, "| nfl test brier", real["nfl_v2_test_brier"], "n", real["nfl_v2_test_n"])


if __name__ == "__main__":
    main()
