#!/usr/bin/env python3
"""Night guard: a fail-closed PreToolUse hook that is installed once and guards only an armed night.

Wire it once in ~/.claude/settings.json (matcher `Bash|PowerShell|Read|Grep|Glob|Write|Edit|mcp__.*`).
It does nothing until a night arms it for one repo:

    python -I night_guard.py arm --project <abs repo> --until <HH:MM | ISO time> \
        [--protected main] [--deny-cli vercel supabase] [--deny-mcp mcp__<server>] [--deny-write-root <abs>]
    python -I night_guard.py status --project <abs repo>

`arm` writes <repo>/.claude/night/ARMED.json. The first main-thread tool call after it claims the
marker for that session. From then until `until`, that session and every subagent are guarded;
other sessions in the repo and their subagents are not, and after `until` nobody is. So nothing has to be installed
before a night or removed after it. Arming again can only tighten (a later deadline, more denies),
and the marker and the settings files are locked while armed. To end a night early, the owner
deletes ARMED.json by hand.

Blocks (exit 2) while armed: the configured CLIs and connector tools; destructive git (force push,
push to a protected branch, reset --hard, clean -f, branch -D, checkout --, restore, --no-verify, commit -n);
gh pr create without a non-protected --base; gh pr merge into a protected branch; gh
workflow/secret/variable/repo edit and mutating gh api; reading .env* files; a new CI workflow;
"crons" in vercel.json; Write/Edit under a denied root (a shell write there is not caught: the
guard can't tell it from a read). Any error while deciding blocks.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_segments import segments  # noqa: E402

MARKER = (".claude", "night", "ARMED.json")
ENV_RE = re.compile(r"(^|[\\/])\.env(\.[\w.-]+)?$")
ENV_OK = {".env.example", ".env.sample"}
LOCKED_RE = re.compile(r"(^|[\\/])(ARMED\.json|\.claude[\\/]settings(\.local)?\.json)$")
NIGHT_DIR_RE = re.compile(r"(^|[\\/])\.claude([\\/]night)?([\\/]?$|[\\/][^\\/]*[*?])")
REMOVERS = {"rm", "rmdir", "mv", "del", "erase", "rd", "ren", "remove-item", "move-item", "rename-item", "ri", "mi", "rni"}
RUNNERS = {"npx", "pnpm", "yarn", "bunx", "pnpx"}
RUNNER_WORDS = {"dlx", "exec", "x"}
LISTS = ("protected", "deny_cli", "deny_mcp", "deny_write_roots")


# ---------------------------------------------------------------- marker

def marker_path(project):
    return os.path.join(project, *MARKER)


def find_marker(cwd):
    """The marker of the project this call belongs to: the session's project dir, else the nearest
    parent of cwd that has one (an agent's worktree lives under <repo>/.claude/worktrees)."""
    starts = [os.environ.get("CLAUDE_PROJECT_DIR"), cwd]
    for start in starts:
        d = os.path.abspath(start) if start else None
        while d:
            p = marker_path(d)
            if os.path.exists(p):
                return p
            parent = os.path.dirname(d)
            d = parent if parent != d else None
    return None


def load(path):
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    if not isinstance(m, dict) or not isinstance(m.get("until"), (int, float)):
        raise ValueError("marker has no deadline")
    return m


def save(path, m):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)
    os.replace(tmp, path)


def is_subagent(data):
    transcript = str(data.get("transcript_path") or "").replace("\\", "/")
    return bool(data.get("agent_id")) or "/subagents/" in transcript


def guarded(data, path, m):
    """True when this call belongs to the armed night: its session id is the armed one, or its
    transcript sits under the armed session (a subagent). A caller with no session id is guarded,
    and so is everyone while the marker is unclaimed."""
    if time.time() >= m["until"]:
        return False
    session = data.get("session_id")
    if not session:
        return True
    armed = m.get("session")
    if not armed:
        if not is_subagent(data):       # only a main thread claims the marker
            m["session"] = session
            save(path, m)
        return True
    return armed == session or armed in str(data.get("transcript_path") or "")


# ---------------------------------------------------------------- checks

def env_file(p):
    base = re.split(r"[\\/]", p)[-1]
    return bool(ENV_RE.search(p)) and base not in ENV_OK


def git_parse(tokens, cwd):
    t, repo = tokens[1:], cwd
    while t and t[0].startswith("-"):
        opt = t.pop(0)
        if opt in ("-C", "-c") and t:
            val = t.pop(0)
            if opt == "-C":
                repo = val if os.path.isabs(val) else os.path.join(repo, val)
    return repo, (t[0] if t else ""), t[1:]


def pr_base(repo, args):
    nums = [a for a in args if re.fullmatch(r"\d+", a)]
    cmd = ["gh", "pr", "view"] + nums[:1] + ["--json", "baseRefName", "-q", ".baseRefName"]
    out = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=20)
    if out.returncode != 0:
        raise RuntimeError("cannot read PR base: " + out.stderr.strip()[:200])
    return out.stdout.strip()


def check_shell(tokens, cwd, m):
    if not tokens:
        return None
    protected = set(m.get("protected") or ["main", "master"])
    head = os.path.basename(tokens[0]).lower().removesuffix(".exe").removesuffix(".cmd")
    rest = tokens[1:]
    if head in RUNNERS:
        while rest and (rest[0].startswith("-") or rest[0] in RUNNER_WORDS):
            rest = rest[1:]
        if rest:
            head, rest = os.path.basename(rest[0]).lower(), rest[1:]
    if head in set(m.get("deny_cli") or []):
        return f"{head} commands are denied tonight"
    if "--no-verify" in tokens:
        return "--no-verify is denied"
    for a in tokens:
        if env_file(a):
            return "reading .env files is denied"
        if LOCKED_RE.search(a) or (head in REMOVERS and NIGHT_DIR_RE.search(a)):
            return "the night marker and settings files are locked while the night is armed"
    if head == "git":
        repo, sub, args = git_parse(tokens, cwd)
        if sub == "push":
            for a in args:
                if a in ("-f", "--force", "--mirror", "--delete", "-d") or a.startswith("--force"):
                    return "force/delete push is denied"
                if a.startswith("+"):
                    return "force refspec is denied"
                if a.split(":")[-1].removeprefix("refs/heads/") in protected:
                    return "push to a protected branch is denied"
            if len([a for a in args if not a.startswith("-")]) < 2:
                br = subprocess.run(["git", "-C", repo, "symbolic-ref", "--short", "-q", "HEAD"],
                                    capture_output=True, text=True, timeout=5).stdout.strip()
                if br in protected:
                    return "bare push while on a protected branch is denied"
        if sub == "reset" and "--hard" in args:
            return "git reset --hard is denied"
        if sub == "clean" and any(a.startswith("-") and "f" in a.lstrip("-") for a in args):
            return "git clean -f is denied"
        if sub == "branch" and ("-D" in args or ("--delete" in args and "--force" in args)):
            return "git branch -D is denied"
        if sub == "checkout" and "--" in args:
            return "git checkout -- is denied"
        if sub == "restore" and (not {"--staged", "-S"} & set(args) or {"--worktree", "-W"} & set(args)):
            return "git restore of working-tree edits is denied"
        if sub == "commit" and "-n" in args:
            return "git commit -n (no-verify) is denied"
    if head == "gh":
        sub = rest[:2]
        if sub[:1] and sub[0] in ("workflow", "secret", "variable"):
            return f"gh {sub[0]} is denied tonight"
        if sub in (["repo", "edit"], ["repo", "delete"]):
            return "gh repo edit/delete is denied"
        if sub[:1] == ["api"]:
            for i, a in enumerate(rest):
                if a in ("-X", "--method") and i + 1 < len(rest) and rest[i + 1].upper() != "GET":
                    return "mutating gh api is denied"
                if (a.startswith("--method=") or (a.startswith("-X") and len(a) > 2)) and not a.upper().endswith("GET"):
                    return "mutating gh api is denied"
                if a in ("-f", "-F", "--field", "--raw-field", "--input"):
                    return "gh api with fields (implicit POST) is denied"
        if sub == ["pr", "create"]:
            base = None
            for i, a in enumerate(rest):
                if a in ("--base", "-B") and i + 1 < len(rest):
                    base = rest[i + 1]
                elif a.startswith("--base="):
                    base = a.split("=", 1)[1]
            if not base or base in protected:
                return "gh pr create needs --base <night base> (never a protected branch)"
        if sub == ["pr", "merge"]:
            margs = rest[2:]
            if any(a in ("-R", "--repo") or a.startswith("--repo=") for a in margs) or any(
                    not a.startswith("-") and not re.fullmatch(r"\d+", a) for a in margs):
                return "gh pr merge takes a PR number in this repo (a branch, URL or --repo can't be checked)"
            if pr_base(cwd, margs) in protected:
                return "merging a PR into a protected branch is denied"
    return None


def under(path, root):
    p, r = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)


def check_file(tool, inp, m):
    path = str(inp.get("file_path") or inp.get("path") or "")
    norm = path.replace("\\", "/")
    if tool in ("Read", "Grep", "Glob") and path and env_file(norm):
        return "reading .env files is denied"
    if tool in ("Write", "Edit") and path:
        if LOCKED_RE.search(norm):
            return "the night marker and settings files are locked while the night is armed"
        if any(under(path, root) for root in m.get("deny_write_roots") or []):
            return "writes under this folder are denied tonight"
        if "/.github/workflows/" in norm and not os.path.exists(path):
            return "adding a CI workflow is denied"
        if norm.endswith("/vercel.json") and '"crons"' in str(inp.get("content") or inp.get("new_string") or ""):
            return "adding a cron to vercel.json is denied"
    return None


def hook():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = None
    cwd = (data or {}).get("cwd") or os.getcwd()
    path = find_marker(cwd)
    if not path:
        return 0            # this hook is wired for every repo: only an armed one may ever block
    if data is None:
        raise ValueError("hook input is not JSON")
    m = load(path)
    if not guarded(data, path, m):
        return 0
    tool = data.get("tool_name", "")
    inp = data.get("tool_input") or {}
    reason = None
    if tool in ("Bash", "PowerShell"):
        command = str(inp.get("command", ""))
        if tool == "PowerShell":
            command = command.replace("\\", "/")
        for seg in segments(command):
            reason = check_shell(seg, cwd, m)
            if reason:
                break
    elif tool.startswith("mcp__"):
        if any(tool.startswith(p) for p in m.get("deny_mcp") or []):
            reason = "this connector is denied tonight"
    else:
        reason = check_file(tool, inp, m)
    if reason:
        print(f"night_guard: {reason}", file=sys.stderr)
        return 2
    return 0


# ---------------------------------------------------------------- arm / status

def parse_until(text):
    if re.fullmatch(r"\d{1,2}:\d{2}", text):
        now = datetime.datetime.now()
        h, mi = (int(x) for x in text.split(":"))
        when = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if when <= now:
            when += datetime.timedelta(days=1)
        return when.timestamp()
    return datetime.datetime.fromisoformat(text).timestamp()


def arm(a):
    path = marker_path(os.path.abspath(a.project))
    new = {"until": parse_until(a.until), "session": None, "protected": a.protected or ["main", "master"],
           "deny_cli": a.deny_cli or [], "deny_mcp": a.deny_mcp or [],
           "deny_write_roots": [os.path.abspath(r) for r in a.deny_write_root or []]}
    if os.path.exists(path):
        old = load(path)
        if time.time() < old["until"]:
            if new["until"] < old["until"]:
                print("night_guard: already armed until later; arming again can only tighten", file=sys.stderr)
                return 1
            new["session"] = old.get("session")
            for key in LISTS:
                new[key] = list(old.get(key) or []) + [x for x in new[key] if x not in (old.get(key) or [])]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    save(path, new)
    print(f"armed until {datetime.datetime.fromtimestamp(new['until']).isoformat(timespec='minutes')}: {path}")
    return 0


def status(a):
    path = marker_path(os.path.abspath(a.project))
    if not os.path.exists(path):
        print("not armed")
        return 0
    m = load(path)
    when = datetime.datetime.fromtimestamp(m["until"]).isoformat(timespec="minutes")
    if time.time() >= m["until"]:
        print(f"not armed (expired {when})")
    else:
        print(f"armed until {when}; session {m.get('session') or 'unclaimed'}; " +
              "; ".join(f"{k} {m.get(k) or []}" for k in LISTS))
    return 0


def cli(argv):
    p = argparse.ArgumentParser(prog="night_guard.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    pa = sub.add_parser("arm")
    pa.add_argument("--project", required=True)
    pa.add_argument("--until", required=True)
    pa.add_argument("--protected", nargs="*")
    pa.add_argument("--deny-cli", nargs="*")
    pa.add_argument("--deny-mcp", nargs="*")
    pa.add_argument("--deny-write-root", nargs="*")
    ps = sub.add_parser("status")
    ps.add_argument("--project", required=True)
    a = p.parse_args(argv)
    return arm(a) if a.cmd == "arm" else status(a)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    try:
        sys.exit(hook())
    except Exception as e:  # fail closed
        print(f"night_guard: blocked, guard error: {e}", file=sys.stderr)
        sys.exit(2)
