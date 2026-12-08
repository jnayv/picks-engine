#!/usr/bin/env python3
"""Keep the engine's data (databases, logs, picks feed) between GitHub Actions runs, free: assets of a release
named 'state' in this private repo. Each run restores them into /mnt/project-files, and saves back only what changed.
  python3 ci/state.py pull            restore into /mnt/project-files (then the repo's code is copied on top)
  python3 ci/state.py push            save changed assets; once a day also keep a dated backup (last 7 kept)
  python3 ci/state.py seed DIR        first upload, from an existing project-files folder
STATE_DIR=/some/dir switches from the release to a local folder (used for tests)."""
import gzip, hashlib, io, json, os, shutil, subprocess, sys, tarfile, tempfile, datetime as dt
ROOT = os.environ.get("PROJECT_ROOT", "/mnt/project-files")
BIG = {"nfl_engine.db.gz": "cloud_nfl_2026/engine.db", "nba_engine.db.gz": "cloud_nba_2026/engine.db"}
TREES = ["cloud_nfl_2026", "cloud_nba_2026", "daily_grading", "visual", "site"]
CODE = {"cloud_nfl_2026/run.sh", "cloud_nfl_2026/sharp_pull.sh", "cloud_nba_2026/run_nba.sh"}
SKIP_DIRS = {"experiments", "__pycache__", "concepts", "demo3d", "glassdemo"}
TAG, BTAG = "state", "backups"
LOCAL = os.environ.get("STATE_DIR")

def keep(rel):
    parts = rel.split("/"); name = parts[-1]
    if rel in BIG.values() or rel in CODE or any(p in SKIP_DIRS for p in parts): return False
    if ".bak" in name or name.endswith((".py", ".png", ".lock")) or name.startswith(("index_v", "engine.db")): return False
    if parts[0] == "visual" and name.endswith(".html"): return False      # page comes from the repo
    if parts[0] == "site" and name not in ("config.json", "deployed.sha", "sync.log"): return False
    if parts[0] == "daily_grading" and name.endswith(".sh"): return False
    return True

def small_tar():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as t:
        for top in TREES:
            for d, dirs, files in os.walk(os.path.join(ROOT, top)):
                dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS); 
                for f in sorted(files):
                    p = os.path.join(d, f); rel = os.path.relpath(p, ROOT)
                    if keep(rel):
                        ti = t.gettarinfo(p, rel); ti.uid = ti.gid = 0; ti.uname = ti.gname = ""  # mtimes kept: scripts pick "latest" files with ls -t
                        with open(p, "rb") as fh: t.addfile(ti, fh)
    return buf.getvalue()

def gz_file(path):
    buf = io.BytesIO()
    with open(path, "rb") as f, gzip.GzipFile(fileobj=buf, mode="wb", mtime=0, compresslevel=6) as g: shutil.copyfileobj(f, g)
    return buf.getvalue()

def gh(*a, check=True):
    return subprocess.run(["gh", *a], check=check, capture_output=True, text=True)

SEED = "seed-data"   # a branch holding a fresh copy of the data (used once at hand-over); adopted by the next run, then deleted

def fetch(dest):
    if LOCAL:
        for f in os.listdir(LOCAL) if os.path.isdir(LOCAL) else []: shutil.copy(os.path.join(LOCAL, f), dest)
        return
    if subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", f"{SEED}:{SEED}"], capture_output=True).returncode == 0:
        for a in list(BIG) + ["files.tar.gz"]:
            with open(os.path.join(dest, a), "wb") as f:
                f.write(subprocess.run(["git", "show", f"{SEED}:{a}"], check=True, capture_output=True).stdout)
        open(os.path.join(tempfile.gettempdir(), "state_from_seed"), "w").write("1")
        print("restored from the seed-data branch")
        return
    gh("release", "download", TAG, "--dir", dest, "--clobber")

def upload(paths, tag=TAG):
    if LOCAL:
        os.makedirs(LOCAL, exist_ok=True); [shutil.copy(p, LOCAL) for p in paths]; return
    if gh("release", "view", tag, check=False).returncode != 0:
        gh("release", "create", tag, "--title", tag, "--notes", "Engine data kept between runs. Do not delete.", "--latest=false")
    gh("release", "upload", tag, *paths, "--clobber")

def pull():
    tmp = tempfile.mkdtemp(); fetch(tmp)
    if not os.listdir(tmp): sys.exit("no saved state found")
    for a, rel in BIG.items():
        dst = os.path.join(ROOT, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
        with gzip.open(os.path.join(tmp, a)) as g, open(dst, "wb") as f: shutil.copyfileobj(g, f)
    with tarfile.open(os.path.join(tmp, "files.tar.gz")) as t: t.extractall(ROOT, filter="data")
    sums = {a: hashlib.sha256(open(os.path.join(tmp, a), "rb").read()).hexdigest() for a in os.listdir(tmp) if a.endswith(".gz")}
    json.dump(sums, open(os.path.join(tempfile.gettempdir(), "state_pulled.json"), "w"))
    print(json.dumps({"restored": sorted(sums)}))

def build(out):
    files = {}
    for a, rel in BIG.items(): files[a] = gz_file(os.path.join(ROOT, rel))
    files["files.tar.gz"] = small_tar()
    for a, b in files.items(): open(os.path.join(out, a), "wb").write(b)
    return files

def push(seed=False):
    pulled = os.path.join(tempfile.gettempdir(), "state_pulled.json")
    if not seed and not os.path.exists(pulled):
        sys.exit("data was not restored this run, so nothing is saved (protects the saved data)")
    from_seed = os.path.exists(os.path.join(tempfile.gettempdir(), "state_from_seed"))
    out = tempfile.mkdtemp(); files = build(out)
    before = {} if (seed or from_seed) else json.load(open(pulled))
    changed = [os.path.join(out, a) for a, b in files.items() if seed or before.get(a) != hashlib.sha256(b).hexdigest()]
    if changed: upload(changed)
    if from_seed and not LOCAL:   # seed adopted and saved to the release: drop the branch so later runs use the release
        subprocess.run(["git", "push", "-q", "origin", "--delete", SEED], check=False)
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    if not LOCAL:   # daily dated backup of both databases + files, keep the newest 7 days
        names = json.loads(gh("release", "view", BTAG, "--json", "assets", check=False).stdout or '{"assets":[]}')["assets"]
        names = sorted(x["name"] for x in names)
        if not any(n.startswith(day) for n in names):
            bk = []
            for a in files:
                p = os.path.join(out, f"{day}_{a}"); shutil.copy(os.path.join(out, a), p); bk.append(p)
            upload(bk, BTAG)
            for d in sorted({n[:8] for n in names})[:-6]:
                for n in names:
                    if n.startswith(d): gh("release", "delete-asset", BTAG, n, "--yes", check=False)
    print(json.dumps({"saved": [os.path.basename(p) for p in changed], "sizes_mb": {a: round(len(b) / 1e6, 1) for a, b in files.items()}}))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pull": pull()
    elif cmd == "push": push()
    elif cmd == "seed": ROOT = sys.argv[2] if len(sys.argv) > 2 else ROOT; push(seed=True)
    else: sys.exit(__doc__)
