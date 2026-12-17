"""List the features in a ckore-prove feature map that a change touches.

    python featuremap.py <map dir> [changed paths...] [--base <ref>]

A map folder holds README.md (one line per feature), one <feature>.md per feature and drivers/ with the
kept specs. Each feature file has `## Code` path globs (`**` crosses folders, `*` doesn't), Given/When/Then
lines under `## Scenarios` and a path under `## Driver`. Prints one line per feature whose globs match a
changed path; with no paths, every feature. `--base <ref>` adds the paths changed since the merge base with
<ref>, committed or not. Read-only. A missing map folder prints nothing.
"""
import os
import re
import subprocess
import sys

BULLET = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")


def sections(text):
    out, name = {}, None
    for line in text.splitlines():
        if line.startswith("## "):
            name = line[3:].strip().lower()
            out[name] = []
        elif name is not None:
            out[name].append(line)
    return out


def items(lines):
    """Non-empty lines without bullets; text in backticks wins over the rest of the line."""
    found = []
    for line in lines:
        line = BULLET.sub("", line).strip()
        if not line:
            continue
        ticks = re.findall(r"`([^`]+)`", line)
        found.extend(ticks or [line])
    return found


def read_feature(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    title = re.search(r"^# (.+)$", text, re.M)
    sec = sections(text)
    driver = [d for d in items(sec.get("driver", [])) if re.search(r"\.(?:spec\.)?[jt]s$", d)]
    return {
        "name": title.group(1).strip() if title else os.path.splitext(os.path.basename(path))[0],
        "file": os.path.basename(path),
        "code": items(sec.get("code", [])),
        "scenarios": sum(1 for l in sec.get("scenarios", []) if BULLET.sub("", l).strip().startswith("Given")),
        "driver": driver[0] if driver else None,
    }


def glob_re(glob):
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def norm(path):
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def touches(feature, paths):
    pats = [glob_re(norm(g)) for g in feature["code"]]
    return any(p.match(norm(path)) for p in pats for path in paths)


class GitError(Exception):
    pass


def changed_since(ref):
    """Repo-root paths changed since the merge base with ref: committed, staged, unstaged and untracked."""
    def git(*args):
        res = subprocess.run(["git", *args], capture_output=True, stdin=subprocess.DEVNULL)
        if res.returncode:
            raise GitError(f"git {' '.join(args)}: {res.stderr.decode('utf-8', 'replace').strip()}")
        return res.stdout.decode("utf-8", "replace")
    top = git("rev-parse", "--show-toplevel").strip()
    base = git("-C", top, "merge-base", ref, "HEAD").strip()
    names = git("-C", top, "diff", "-z", "--name-only", base)
    names += git("-C", top, "ls-files", "-z", "--others", "--exclude-standard")
    return [n for n in names.split("\0") if n]


def features(map_dir):
    if not os.path.isdir(map_dir):
        return []
    return [read_feature(os.path.join(map_dir, n)) for n in sorted(os.listdir(map_dir))
            if n.endswith(".md") and n.lower() != "readme.md"]


def describe(feat, map_dir):
    if not feat["driver"]:
        driver = "no driver"
    elif os.path.isfile(os.path.join(map_dir, feat["driver"])):
        driver = "driver " + feat["driver"]
    else:
        driver = "driver missing: " + feat["driver"]
    n = feat["scenarios"]
    return f"{feat['name']} — {feat['file']} — {n} scenario{'' if n == 1 else 's'} — {driver}"


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    map_dir, rest, paths = argv[0], argv[1:], []
    if not os.path.isdir(map_dir):
        return 0
    while rest:
        arg = rest.pop(0)
        if arg == "--base":
            if not rest:
                print("featuremap: --base needs a ref, e.g. --base origin/main", file=sys.stderr)
                return 2
            try:
                paths += changed_since(rest.pop(0))
            except GitError as err:
                print(f"featuremap: {err}", file=sys.stderr)
                return 2
        else:
            paths.append(arg)
    filtering = len(argv) > 1
    for feat in features(map_dir):
        if not filtering or touches(feat, paths):
            print(describe(feat, map_dir))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
