"""Run every tracked test file in this repo, several at a time. The pre-push hook and CI both call this.

    python -I tests/run_all.py              # everything
    python -I tests/run_all.py --pre-push   # called by .githooks/pre-push, which passes git's list of refs
                                            # on stdin: leaves out the slow file unless its inputs changed

Exits 1 when any file fails, and prints the output of the ones that did.
"""
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Git sets GIT_DIR and friends for a hook. A test that runs `git init` in a temp folder must not inherit
# them, or it would act on this repo.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
SLOW = "tests/test_install.py"  # runs install.sh once or more per test, so it is split up
SLOW_INPUTS = ("install.sh", "codex/", SLOW, "tests/run_all.py")
CODE = ("codex", "hooks", "skills", "tests")  # a new file here can be used by a test before it is committed
TESTS_PER_JOB = 3
JOB_TIMEOUT = 300
WORKERS = max(2, min(8, (os.cpu_count() or 2) // 2))


def git(*args):
    r = subprocess.run(["git", *args], cwd=REPO, env=ENV, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def test_files():
    return [f for f in git("ls-files", "-z").split("\0") if re.search(r"(^|/)test_[^/]*\.(py|mjs)$", f)]


def pushed_refs(stdin):
    """[(local ref, local sha, remote sha)] from git's pre-push lines, without branch deletions."""
    refs = [line.split() for line in stdin.splitlines() if line.strip()]
    return [(ref, sha, remote) for ref, sha, _, remote in refs if set(sha) != {"0"}]


def slow_file_needed(refs):
    """Did a pushed commit change something the slow file tests? Yes when that can't be worked out."""
    try:
        for _, sha, remote in refs:
            base = git("merge-base", "origin/main", sha).strip() if set(remote) == {"0"} else remote
            # --no-renames: a file moved out of codex/ must be listed under its old path too
            changed = git("diff", "--name-only", "--no-renames", "-z", base, sha).split("\0")
            if any(f.startswith(SLOW_INPUTS) for f in changed):
                return True
        return False
    except RuntimeError:
        return True


def warn_when_testing_something_else(refs):
    """The tests read the files in this folder, which may not be what is being pushed."""
    head = git("rev-parse", "HEAD").strip()
    for ref, sha, _ in refs:
        if git("rev-parse", sha + "^{commit}").strip() != head:  # an annotated tag has its own sha
            print(f"warning: {ref.replace('refs/heads/', '')} isn't checked out here; testing this folder instead")
    if (git("status", "--porcelain", "--untracked-files=no").strip()
            or git("ls-files", "--others", "--exclude-standard", "--", *CODE).strip()):
        print("warning: uncommitted changes in this folder are part of what is tested, but not of the push")


def jobs_for(path):
    """[(label, command)] for one test file."""
    if path.endswith(".mjs"):
        return [(path, ["node", "--test", path])]
    folder, name = os.path.split(path)
    command = [sys.executable, "-I", "-m", "unittest", "discover", "-s", folder or ".", "-p", name]
    if path != SLOW:
        return [(path, command)]
    with open(os.path.join(REPO, path), encoding="utf-8") as f:
        names = re.findall(r"^\s+def (test_\w+)\(", f.read(), re.M)
    chunks = [names[i:i + TESTS_PER_JOB] for i in range(0, len(names), TESTS_PER_JOB)]
    return [(f"{path} ({i}/{len(chunks)})", command + [a for n in chunk for a in ("-k", f"*.{n}")])
            for i, chunk in enumerate(chunks, 1)]


def run(job):
    label, command = job
    start = time.time()
    try:
        r = subprocess.run(command, cwd=REPO, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                           timeout=JOB_TIMEOUT)
        ok, out = r.returncode == 0, r.stdout
    except subprocess.TimeoutExpired:
        ok, out = False, f"no result after {JOB_TIMEOUT}s"
    if ok and re.search(r"^Ran 0 tests", out, re.M):  # Python before 3.12 exits 0 for this
        ok = False
    skipped = re.search(r"^OK \(.*?skipped=(\d+)", out, re.M)
    note = f" ({skipped[1]} skipped)" if skipped else ""
    print(f"{'ok  ' if ok else 'FAIL'} {time.time() - start:5.1f}s  {label}{note}", flush=True)
    return label, ok, out


def main(args):
    files = test_files()
    if args == ["--pre-push"]:
        refs = pushed_refs(sys.stdin.read())
        if not refs:
            return 0
        warn_when_testing_something_else(refs)
        if SLOW in files and not slow_file_needed(refs):
            print(f"skip  {SLOW}: the installer didn't change")
            files.remove(SLOW)
    elif args:
        print("usage: run_all.py [--pre-push]", file=sys.stderr)
        return 2
    if shutil.which("node") is None:
        for f in [f for f in files if f.endswith(".mjs")]:
            print(f"skip  {f}: node isn't on PATH")
            files.remove(f)
    # The slow file's jobs go first, so they don't run alone at the end.
    jobs = [j for f in sorted(files, key=lambda f: f != SLOW) for j in jobs_for(f)]
    with ThreadPoolExecutor(WORKERS) as pool:
        failed = [(label, out) for label, ok, out in pool.map(run, jobs) if not ok]
    for label, out in failed:
        print(f"\n--- {label}\n{out.strip()}")
    print(f"\n{len(files)} test files, {len(failed)} failed" + (": " + ", ".join(f[0] for f in failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
