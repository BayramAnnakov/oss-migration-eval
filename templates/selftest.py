"""selftest.py - offline regression tests for grade.py and build_golden.py's non-network logic.

No API key required (OR_KEY is set to a dummy value - grade.py never calls the network, and the
build_golden.py fixtures below give every case an explicit validated "ref" so its proposal loop
has nothing to do). Copies the sibling scripts into an isolated tmp dir per case (matching real
usage: templates are copied alongside a user's tasks.py and run from that directory - the scripts
resolve `from tasks import ...` against their own directory, not the caller's cwd).

Covers two regressions caught by an upstream audit:
  1. grade.py: a numeric-kind task falling back to a golden_proposed.json reference (no "ref" in
     tasks.py) must actually get graded, not silently skipped (the fallback ref used to be handed
     to the numeric branch as raw text instead of a parsed number).
  2. build_golden.py: growing a task's cases a few at a time must not permanently starve the "val"
     split (the old code sized the 50/30/20 ratio off each new batch alone, not the task's running
     total, so small/incremental batches rounded val down to zero forever).

Usage:  python3 selftest.py   (exit 0 = all pass)
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES = []


def workdir(*scripts):
    d = tempfile.mkdtemp(prefix="oss-migration-eval-selftest-")
    for s in scripts:
        shutil.copy(os.path.join(HERE, s), os.path.join(d, s))
    return d


def run(d, script, env_extra=None):
    env = dict(os.environ, OR_KEY="dummy-not-used")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, script], cwd=d, env=env,
                           capture_output=True, text=True, timeout=30)


def check(name, cond, detail=""):
    status = "ok" if cond else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name)


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True) if os.path.dirname(path) else None
    with open(path, "w") as f:
        f.write(content)


# ---------------------------------------------------------------------------
print("grade.py: numeric golden-fallback reference must be parsed and graded")
d = workdir("grade.py")

write(os.path.join(d, "tasks.py"), '''
FRONTIER = "test-vendor/frontier-model"
MODELS = [FRONTIER, "test-vendor/cheap-model"]
SEEDS = [11, 23, 42]

TASKS = [
    {
        "task": "extract", "kind": "structured", "system": "extract",
        "max_tokens": 100, "temperature": 0.0,
        "cases": [{
            "id": "case1", "input": "irrelevant",
            "ref": {"tier": "Hot", "total": 89}, "validated": True,
            "ref_fields": ["tier"], "tolerance": {"total": 5},
        }],
    },
    {
        "task": "score", "kind": "numeric", "system": "score it",
        "max_tokens": 50, "temperature": 0.0,
        "cases": [{
            "id": "num1", "input": "irrelevant",
            # no "ref": falls back to outputs/golden_proposed.json - the regression path
            "tolerance": 2,
        }],
    },
]
''')

seeds_raw = []
for model, tier_total in [("test-vendor/frontier-model", ("Hot", 89)), ("test-vendor/cheap-model", ("Hot", 90))]:
    for seed in (11, 23, 42):
        seeds_raw.append({"task": "extract", "case": "case1", "model": model, "seed": seed,
                           "content": json.dumps({"tier": tier_total[0], "total": tier_total[1]}), "cost": 0.001})
for model, val in [("test-vendor/frontier-model", "42"), ("test-vendor/cheap-model", "41")]:
    for seed in (11, 23, 42):
        seeds_raw.append({"task": "score", "case": "num1", "model": model, "seed": seed,
                           "content": f"the score is {val}", "cost": 0.001})
write(os.path.join(d, "outputs", "seeds_raw.json"), json.dumps(seeds_raw))
write(os.path.join(d, "outputs", "golden_proposed.json"), json.dumps({
    "score/num1": {"split": "dev", "hard": False, "proposals": ["the score is 42"],
                   "ref_raw": "the score is 42", "human_validated": True},
}))

p = run(d, "grade.py")
check("grade.py exits 0", p.returncode == 0, p.stderr[-2000:])
check("no REFUSING (refs are validated)", "REFUSING" not in p.stdout, p.stdout)
check("numeric case is NOT skipped (the regression)", "SKIP: numeric case has no numeric ref" not in p.stdout, p.stdout)
check("numeric case reports MAE", "MAE=" in p.stdout, p.stdout)
shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
print("\nbuild_golden.py: incremental case growth must not starve the val split")
d = workdir("build_golden.py")


def tasks_py(n):
    cases = ",\n".join(
        f'{{"id": "c{i}", "input": "x", "ref": {i}, "validated": True}}' for i in range(n)
    )
    return f'''
FRONTIER = "test-vendor/frontier-model"
TASKS = [{{
    "task": "t", "kind": "numeric", "system": "s", "max_tokens": 10, "temperature": 0.0,
    "cases": [{cases}],
}}]
'''


write(os.path.join(d, "tasks.py"), tasks_py(3))
p1 = run(d, "build_golden.py")
check("build_golden.py (3 cases) exits 0", p1.returncode == 0, p1.stderr[-2000:])
splits_after_3 = json.load(open(os.path.join(d, "outputs", "splits.json")))

write(os.path.join(d, "tasks.py"), tasks_py(5))     # grow the same task by 2 more cases
p2 = run(d, "build_golden.py")
check("build_golden.py (5 cases, incremental) exits 0", p2.returncode == 0, p2.stderr[-2000:])
splits_after_5 = json.load(open(os.path.join(d, "outputs", "splits.json")))

check("prior 3 splits preserved across the incremental run",
      all(splits_after_5[k] == v for k, v in splits_after_3.items()),
      f"before={splits_after_3} after={splits_after_5}")
counts = {}
for v in splits_after_5.values():
    counts[v] = counts.get(v, 0) + 1
check("val split is non-empty after incremental growth (the regression)",
      counts.get("val", 0) >= 1, f"counts={counts}")
shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
print("\nrun_sweep.py: a fully-covered, correctly-hashed cache must resume with zero network calls")
import hashlib


def prompt_hash(system, inp, max_tokens, temperature):   # must mirror run_sweep.py's prompt_hash()
    payload = json.dumps([system, inp, max_tokens, temperature], sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()[:12]


d = workdir("run_sweep.py")
write(os.path.join(d, "tasks.py"), '''
FRONTIER = "test-vendor/frontier-model"
MODELS = [FRONTIER, "test-vendor/cheap-model"]
SEEDS = [11, 23]
TASKS = [{
    "task": "t", "kind": "numeric", "system": "s", "max_tokens": 10, "temperature": 0.0,
    "cases": [{"id": "c0", "input": "x"}],
}]
''')
ph = prompt_hash("s", "x", 10, 0.0)
cells = [{"task": "t", "case": "c0", "model": m, "seed": s, "prompt_hash": ph, "content": "1", "cost": 0.0}
         for m in ("test-vendor/frontier-model", "test-vendor/cheap-model") for s in (11, 23)]
write(os.path.join(d, "outputs", "seeds_raw.json"), json.dumps(cells))

p = run(d, "run_sweep.py")
check("run_sweep.py exits 0 with a fully-cached fixture (no network needed)", p.returncode == 0, p.stderr[-2000:])
check("resume recognizes all 4 cells as already present", "resuming: 4 cells already present" in p.stdout, p.stdout)
check("0 cells left to run (hash matched, nothing stale/errored)", "0 cells to run" in p.stdout, p.stdout)
shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
print()
if FAILURES:
    print(f"FAILED: {len(FAILURES)} check(s): {FAILURES}")
    sys.exit(1)
print("all selftest checks passed")
