"""What "the control is unchanged" means, computed in one place.

Used by tests/golden/make_golden.py (writes the golden files once, at stage 1, before any injury
code exists) and by tests/test_control_unchanged.py (re-computes and compares on every run).

Four layers:
1. Untouched control modules: SHA-256 of each whole file.
2. Shared files that will gain new code: SHA-256 of each pre-existing top-level function's source,
   plus the SQL of every pre-existing table, index, trigger and view.
3. Behaviour: control outputs on fixed synthetic inputs (fast, runs anywhere) and on a frozen
   real-data fixture (needs the local data folder; skipped with a message when it is absent),
   including byte-for-byte CLI output with the clock frozen.
4. Existing database records: every row present at stage 1 is still present and identical.
"""
import ast
import gzip
import hashlib
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FIXTURE = os.path.join(HERE, "fixture")
sys.path.insert(0, ROOT)

# 1. Never edited by the injury work.
UNTOUCHED = ["nfl_model.py", "models.py", "evaluation.py", "edge_report.py", "staking.py", "feedback.py",
             "backtest.py", "ingest.py", "tune_nfl.py"]
# 2. Gain new code only; their existing functions must stay byte-identical.
SHARED = ["metrics.py", "db.py", "picks.py", "nba.py", "props.py"]
# Existing functions allowed to change, and how they are verified instead.
EXEMPT = {
    "picks.py:main": "CLI entry point gains an opt-in --with-injury-candidate flag; verified by byte-identical "
                     "CLI output without the flag",
    "props.py:apply_injuries": "old injury code, not a control function; moves to legacy_injury.py (stage 5)",
    # C1 (2026-11-26): forecast timestamps are generated at insert by db.forecast_time(), never by the caller.
    # Not exempt from checking: tests/test_c1_reviewed_functions.py pins each to its exact reviewed source
    # hash (C1_REVIEWED below), and the real-data tests verify that probabilities and default CLI output
    # are byte-identical. Only the timestamp source of logged rows changed.
    "db.py:add_prediction": "C1: created_utc generated internally; `created` argument removed; pinned in C1_REVIEWED",
    "picks.py:cmd_make": "C1: picks/predictions rows take created_utc from db.forecast_time() at insert; pinned in C1_REVIEWED",
    "nba.py:make_picks": "C1: picks rows take created_utc from db.forecast_time() at insert; pinned in C1_REVIEWED",
}
# Exact full SHA-256 source hashes: the golden (pre-C1) hash, which control_hashes.json must still hold,
# and the reviewed C1 hash, which the current source must equal. Any further edit fails the pin test.
C1_REVIEWED = {
    "db.py:add_prediction": ("bf6a411caf320d989c928f68b25cea6b2501567e9629f0842b91f7a098b94325",
                             "36a7288f8739c985d27cee7628560dbdcaadb9ede86c079cb87a9bde819bd4ad"),
    "picks.py:cmd_make": ("864f80ada1770a1af9f928ac11892558f386fe9c5cdc5e3064d96c780c1cb095",
                          "f25252c6d1c4f6d2d68bd21378e6e364904d3dbf66ee36ada52f18017b69925b"),
    "nba.py:make_picks": ("eabb30d282fadf927a641d47dac4e27ba38f8129507eba17df50a50098dce8b7",
                          "2e19f7238ff6b5639ac99a593b15d12a1becfbf0bed8118a7f6a5809847361a3"),
}

FROZEN_NOW = "2026-11-25T17:00:00+00:00"
CUTOFF = "2026-11-25T00:00:00+00:00"          # real-data probabilities compared for games before this
GAMES_CACHE_NAME = "raw.githubusercontent.com_nflverse_nfldata_master_data_games.csv"


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_hashes():
    return {f: file_sha(os.path.join(ROOT, f)) for f in UNTOUCHED}


def function_hashes():
    out = {}
    for f in SHARED:
        with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
            src = fh.read()
        for node in ast.parse(src).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                out[f"{f}:{node.name}"] = sha(ast.get_source_segment(src, node))
    return out


def schema_sql():
    import db
    c = db.connect(":memory:")
    try:
        import picks                               # picks/bankroll tables are created by picks.py
        c.executescript(picks.PICKS_SCHEMA)
        return {f"{r[0]}:{r[1]}": r[2] for r in c.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name")}
    finally:
        c.close()


# ------------------------------------------------------------------ 3a. synthetic behaviour
def _nfl_league(seed=1, seasons=4):
    teams = ["T%d" % i for i in range(8)]
    rng, out, t = random.Random(seed), [], datetime(2010, 9, 1, 17, tzinfo=timezone.utc)
    strength = {x: rng.gauss(0, 5) for x in teams}
    for s in range(2010, 2010 + seasons):
        for wk in range(14):
            order = teams[:]
            rng.shuffle(order)
            for i in range(0, 8, 2):
                h, a = order[i], order[i + 1]
                m = round(strength[h] - strength[a] + 2 + rng.gauss(0, 13)) or 1
                hs, as_ = (20 + m, 20) if m > 0 else (20, 20 - m)
                d = t + timedelta(days=7 * wk + (0 if i < 4 else 1))
                out.append(dict(id=f"nfl:{s}_{wk:02d}_{a}_{h}", date=d.isoformat(),
                                avail=(d + timedelta(hours=4)).isoformat(), home=h, away=a, home_won=int(m > 0),
                                season=s, neutral=False, home_score=hs, away_score=as_, mkt=None,
                                details=dict(home_qb_id="Q" + h, away_qb_id="Q" + a, home_rest=7 + wk % 3,
                                             away_rest=7)))
        t += timedelta(days=365)
    return out


def _nba_csv(seed=3):
    import nba
    rng = random.Random(seed)
    lines = [",".join(nba.REQUIRED)]
    t = datetime(2018, 10, 20, 0, tzinfo=timezone.utc)
    strength = {str(i): rng.gauss(0, 4) for i in range(1, 11)}
    gid = 0
    for season in (2019, 2020, 2021):
        for day in range(120):
            teams = list(strength)
            rng.shuffle(teams)
            for i in range(0, 6, 2):
                h, a = teams[i], teams[i + 1]
                m = round(strength[h] - strength[a] + 3 + rng.gauss(0, 12)) or 1
                d = t + timedelta(days=day + (season - 2019) * 365)
                gid += 1
                lines.append(f"g{gid},{d.strftime('%Y-%m-%dT%H:%MZ')},{season},2,{h},{a},H{h},A{a},"
                             f"{100 + max(m, 0)},{100 + max(-m, 0)},true,false")
    return "\n".join(lines) + "\n"


def synthetic_outputs():
    import db
    import feedback as F
    import metrics
    import nba
    import nfl_model as M
    import staking as S
    out = {}
    rows = M.build_features([dict(x) for x in _nfl_league()], {}, {})
    out["nfl_features"] = {x["id"]: [f, n] for x, f, n in rows}
    out["nfl_v2_walk_forward"] = {x["id"]: p for x, p, _ in M.walk_forward_predict(rows, 2012, train_from=2010)}
    out["nfl_v2_fit_current"] = M.fit_current(rows)
    c = db.connect(":memory:")
    try:
        nba.import_nba(c, _nba_csv())
        nrows = nba.build_features([dict(g) for g in nba.load_nba(c)])
    finally:
        c.close()
    out["nba_features"] = {x["id"]: [f, n] for x, f, n in nrows}
    out["nba_v1_walk_forward"] = {x["id"]: p for x, p, _ in nba.walk_forward_predict(nrows, 2020, train_from=2019)}
    rng = random.Random(5)
    seq = []
    for wk in range(60):
        for _ in range(8):
            p = min(max(rng.random(), .05), .95)
            hm = rng.choice([-250, -180, -140, -110, 105, 130, 160, 220])
            am = -hm if abs(hm) > 105 else -115
            seq.append((wk, p, hm, am, int(rng.random() < p)))
    out["staking_simulate"] = S.simulate(seq)
    out["staking_choose_bet"] = [S.choose_bet(p, hm, am) for _, p, hm, am, _ in seq[:40]]
    recs = []
    for i in range(900):
        p = .5 + rng.random() * .4
        recs.append(dict(p=p, hit=int(rng.random() < p - .03 * (i % 3 == 0)),
                         tags=F.tag(p, i % 2 == 0, p - .02 * (i % 5), i % 4 == 0, 1 + i % 18, "REG")))
    pat = F.analyze(recs)
    out["feedback_analyze"] = pat
    out["feedback_adjust"] = [F.adjust(r["p"], r["tags"], pat) for r in recs[:50]]
    P = [min(max(rng.random(), .02), .98) for _ in range(700)]
    Q = [min(max(p + rng.gauss(0, .05), .02), .98) for p in P]
    Y = [int(rng.random() < p) for p in P]
    sea = [2010 + i % 5 for i in range(700)]
    out["metrics"] = dict(brier=metrics.brier(P, Y), log_loss=metrics.log_loss(P, Y), accuracy=metrics.accuracy(P, Y),
                          calibration=metrics.calibration(P, Y), promotion=metrics.promotion_decision(P, Q, Y),
                          paired=metrics.paired_brier_ci(P, Q, Y), season_gate=metrics.season_gate(P, Q, Y, sea))
    return json.loads(json.dumps(out, default=str))


# ------------------------------------------------------------------ 3b. real-data behaviour
def data_dir():
    return os.environ.get("SPORTSENGINE_DATA", os.path.join(ROOT, "data_cache", "nfl_stats"))


def real_inputs_manifest():
    """Input files the real-data golden reads straight from the data folder (not copied into the
    fixture because they are large and final): NFL weekly stats 1999-2025."""
    d = data_dir()
    return {f"stats_player_week_{y}.csv": os.path.join(d, f"stats_player_week_{y}.csv") for y in range(1999, 2026)}


def real_data_available():
    return all(os.path.exists(p) for p in real_inputs_manifest().values()) and os.path.exists(
        os.path.join(FIXTURE, "engine.db.gz"))


def _gunzip(src, dst):
    with gzip.open(src, "rb") as a, open(dst, "wb") as b:
        shutil.copyfileobj(a, b)


def build_workdir():
    """Temp folder holding the frozen fixture: engine.db, games cache, stats dir (2026 from the
    fixture, 1999-2025 linked from the data folder)."""
    w = tempfile.mkdtemp(prefix="control_golden_")
    os.makedirs(os.path.join(w, "stats"))
    os.makedirs(os.path.join(w, "cache"))
    _gunzip(os.path.join(FIXTURE, "engine.db.gz"), os.path.join(w, "engine.db"))
    _gunzip(os.path.join(FIXTURE, "games.csv.gz"), os.path.join(w, "cache", GAMES_CACHE_NAME))
    _gunzip(os.path.join(FIXTURE, "stats_player_week_2026.csv.gz"), os.path.join(w, "stats", "stats_player_week_2026.csv"))
    for name, path in real_inputs_manifest().items():
        dst = os.path.join(w, "stats", name)
        try:
            os.symlink(os.path.abspath(path), dst)
        except (OSError, NotImplementedError):     # Windows without Developer Mode cannot symlink
            shutil.copyfile(path, dst)
    return w


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def run_cli(w, args):
    cmd = [sys.executable, os.path.join(HERE, "frozen_run.py"), FROZEN_NOW, os.path.join(ROOT, args[0])] + args[1:]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")   # same bytes on Windows and Linux
    r = subprocess.run(cmd, cwd=w, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=600, env=env)
    return dict(code=r.returncode, stdout=r.stdout, stderr_tail=r.stderr[-2000:])


def cli_specs(w):
    db_, st, ca = os.path.join(w, "engine.db"), os.path.join(w, "stats"), os.path.join(w, "cache")
    return {
        "picks_make": ["picks.py", "make", "--dry-run", "--db", db_, "--stats-dir", st, "--cache-dir", ca,
                       "--out-dir", "out", "--days", "7"],
        "picks_report": ["picks.py", "report", "--db", db_, "--stats-dir", st],
        "nba_picks": ["nba.py", "picks", "--dry-run", "--days", "1", "--db", db_],
        "nba_eval": ["nba.py", "eval", "--db", db_],
        "props_games": ["props.py", "games", "2026_12_GB_LA", "--games-csv", os.path.join(ca, GAMES_CACHE_NAME),
                        "--stats-dir", st],
    }


def real_outputs():
    import db
    import edge_report as E
    import nba
    w = build_workdir()
    try:
        out = {"input_hashes": {n: file_sha(p) for n, p in real_inputs_manifest().items()}}
        c = db.connect(os.path.join(w, "engine.db"))
        try:
            games, rows, by, v2, blend = E.walk_forward_probs(c, os.path.join(w, "stats"))
            ng = nba.load_nba(c)
        finally:
            c.close()
        out["nfl_v2_probs"] = {i: p for i, p in v2.items() if by[i]["date"] < CUTOFF}
        out["nfl_v2_blend"] = {i: v[0] for i, v in blend.items() if by[i]["date"] < CUTOFF}
        test = [i for i in v2 if by[i]["season"] >= 2014 and by[i]["mkt"] is not None and by[i]["date"] < CUTOFF]
        from metrics import brier
        out["nfl_v2_test_brier"] = round(brier([v2[i] for i in test], [by[i]["home_won"] for i in test]), 4)
        out["nfl_v2_test_n"] = len(test)
        nr = nba.build_features([dict(g) for g in ng])
        out["nba_v1_probs"] = {g["id"]: p for g, p, _ in nba.walk_forward_predict(nr, 2006) if g["date"] < CUTOFF}
        out["cli"] = {}
        for name, args in cli_specs(w).items():
            r = run_cli(w, args)
            if name == "picks_make":
                outdir = os.path.join(w, "out")
                r["files"] = {f: _read(os.path.join(outdir, f)) for f in sorted(os.listdir(outdir))} \
                    if os.path.isdir(outdir) else {}
            if name == "props_games":
                r["files"] = {"props_out.csv": _read(os.path.join(w, "props_out.csv"))}
            out["cli"][name] = r
        return out
    finally:
        shutil.rmtree(w, ignore_errors=True)


# ------------------------------------------------------------------ 4. existing records
def live_db_path():
    return os.environ.get("SPORTSENGINE_DB", os.path.join(ROOT, "engine.db"))


def table_digests(path, upto=None):
    """{table: {max_rowid, rows, sha256}} over rows with rowid <= upto[table] (all rows if None)."""
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return _digests(c, upto)
    finally:
        c.close()


def _digests(c, upto):
    out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        lim = None if upto is None else upto.get(t, {}).get("max_rowid")
        if upto is not None and t not in upto:
            continue
        q = f'SELECT rowid, * FROM "{t}"' + ("" if lim is None else f" WHERE rowid <= {int(lim)}") + " ORDER BY rowid"
        h, n, mx = hashlib.sha256(), 0, 0
        for r in c.execute(q):
            h.update(json.dumps(list(r), default=str).encode())
            n += 1
            mx = r[0]
        out[t] = dict(max_rowid=mx if lim is None else lim, rows=n, sha256=h.hexdigest())
    return out
