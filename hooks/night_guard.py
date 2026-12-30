#!/usr/bin/env python3
"""Night guard: a fail-closed PreToolUse hook that is installed once and guards only an armed night.

Wire it once in ~/.claude/settings.json (matcher `Bash|PowerShell|Read|Grep|Glob|Write|Edit|mcp__.*`).
It does nothing until a night arms it for one repo:

    python -I night_guard.py arm --project <abs repo> --until <HH:MM | ISO time> \
        [--protected main] [--deny-cli vercel supabase] [--deny-mcp mcp__<server>] [--deny-write-root <abs>]
    python -I night_guard.py status --project <abs repo>

`arm` writes <repo>/.claude/night/ARMED.json for the session that runs it (CLAUDE_CODE_SESSION_ID, set
in every Claude Code shell; without it `arm` refuses). From then until `until`, that session and every
subagent are guarded; other sessions in the repo and their subagents are not, and after `until` nobody
is. So nothing has to be installed before a night or removed after it. Arming again can only tighten (a
later deadline, more denies), a second session can't arm while the first one's night runs,
and the marker and the settings files are locked while armed. To end a night early, the owner
deletes ARMED.json by hand.

Blocks (exit 2) while armed: the configured CLIs and connector tools; destructive git (force push,
push to a protected branch, reset --hard, clean -f, branch -D, checkout of files or with -f, restore,
switch --discard-changes, --no-verify, commit -n);
gh pr create without a non-protected --base; gh pr merge into a protected branch; gh
workflow/secret/variable/repo edit and mutating gh api; reading .env* files; a new CI workflow;
"crons" in vercel.json; Write/Edit under a denied root (a shell write there is not caught: the
guard can't tell it from a read). Any error while deciding blocks.

Wrappers (env, timeout, xargs, `bash -c "..."`, `then`) are unwrapped first. This is a net for mistakes, not
a sandbox: a script file, an alias, `find -exec` or a "$(...)" inside double quotes still gets through, so
give a night limited credentials and protect the branches on the server too.
"""
import argparse
import datetime
import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shell_segments import _strip_env, segments, windows_path  # noqa: E402

MARKER = (".claude", "night", "ARMED.json")
ENV_RE = re.compile(r"(^|[\\/])\.env(\.[\w.-]+)?$")
ENV_OK = {".env.example", ".env.sample"}
LOCKED_RE = re.compile(r"(^|[\\/])(ARMED\.json|\.claude[\\/]settings(\.local)?\.json)$")
NIGHT_DIR_RE = re.compile(r"(^|[\\/])\.claude([\\/]night)?([\\/]?$|[\\/][^\\/]*[*?])")
REMOVERS = {"rm", "rmdir", "mv", "del", "erase", "rd", "ren", "remove-item", "move-item", "rename-item", "ri", "mi", "rni"}
RUNNERS = {"npx", "pnpm", "yarn", "bunx", "pnpx"}
RUNNER_WORDS = {"dlx", "exec", "x"}
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{"}
# Commands that run the command after them -> their short options that take a separate value.
WRAPPERS = {"env": "uC", "command": "", "builtin": "", "exec": "a", "time": "fo", "nohup": "", "setsid": "",
            "sudo": "ugpCDhT", "timeout": "ks", "nice": "n", "stdbuf": "ioe", "xargs": "nIPLdsaE"}
LONG_VALUES = {"--chdir", "--unset", "--max-args", "--max-procs", "--max-chars", "--delimiter", "--arg-file",
               "--signal", "--kill-after", "--user", "--group", "--adjustment"}
SHELLS = {"bash", "sh", "zsh", "dash"}
POWERSHELLS = {"powershell", "pwsh"}
# Short options of a git subcommand that take a value, so `-mn` is a message and `-nm` is not.
GIT_VALUES = {"commit": "mFCct", "push": "o", "checkout": "bB", "switch": "cC", "branch": "u"}
GIT_ATTACHED = {"commit": "uS"}     # the value is optional and only ever attached: `-uno`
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


def guarded(data, m):
    """True when this call belongs to the armed night: its session id is the armed one, or its
    transcript sits under the armed session (a subagent). A caller with no session id is guarded,
    and so is everyone when the marker names no session."""
    if time.time() >= m["until"]:
        return False
    session = data.get("session_id")
    if not session:
        return True
    armed = m.get("session")
    if not armed:
        return True
    return armed == session or armed in str(data.get("transcript_path") or "")


# ---------------------------------------------------------------- checks

def env_file(p):
    """True for a .env file, or a glob that matches one (`.env*`, `.env{,.local}`)."""
    base = re.split(r"[\\/]", p)[-1]
    if base in ENV_OK or p.startswith("!"):     # `!` excludes files in rg and Grep globs
        return False
    if ENV_RE.search(p) or re.match(r"\.env\.?\{", base):
        return True
    return base.startswith(".e") and any(c in base for c in "*?[") and any(
        fnmatch.fnmatchcase(name, base) for name in (".env", ".env.local", ".env.production"))


def command_name(token):
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", os.path.basename(token).lower())


def unwrap(tokens):
    """The commands a wrapper runs: `env git x` -> [[git, x]], `bash -c "a; b"` -> [[a], [b]].
    None when tokens[0] wraps nothing."""
    head, rest = command_name(tokens[0]), tokens[1:]
    if head in KEYWORDS:
        return [_strip_env(rest)]
    if head in WRAPPERS:
        if head == "command" and rest[:1] and rest[0] in ("-v", "-V"):
            return []                           # a lookup, runs nothing
        while rest and rest[0].startswith("-"):
            opt, rest = rest[0], rest[1:]
            if opt == "--":
                break
            if head == "env" and opt in ("-S", "--split-string") and rest:
                return segments(rest[0])
            if opt in LONG_VALUES or (len(opt) == 2 and opt[1] in WRAPPERS[head]):
                rest = rest[1:]
        return [_strip_env(rest[1:] if head == "timeout" else rest)]
    script = None
    if head in SHELLS:
        i = next((i for i, a in enumerate(rest) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
        if i is not None:
            script = [a for a in rest[i + 1:] if not a.startswith("-")][:1]
    elif head in POWERSHELLS:
        script = next((rest[i + 1:] for i, a in enumerate(rest) if a.lower() in ("-c", "-command")), None)
    elif head == "cmd":
        script = next((rest[i + 1:] for i, a in enumerate(rest) if a.lower() in ("/c", "//c", "/k", "//k")), None)
    elif head == "eval":
        script = rest
    if script is None:
        return None
    return segments(script[0] if len(script) == 1 else shlex.join(script))


def short_flags(args, takes_value, attached=""):
    """(letters of the short options, the other arguments), reading `-nm msg` as n and m."""
    letters, others, i = set(), [], 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            others += args[i:]
            break
        if not re.match(r"-[^-]", a):
            others.append(a)
            continue
        for n, c in enumerate(a[1:], 2):
            letters.add(c)
            if c in attached:
                break
            if c in takes_value:
                i += n == len(a)                # its value is the next argument
                break
    return letters, others


def git_parse(tokens, cwd):
    t, repo = tokens[1:], cwd
    while t and t[0].startswith("-"):
        opt = t.pop(0)
        if opt in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") and t:
            val = t.pop(0)
            if opt == "-C":
                val = windows_path(val)
                repo = val if os.path.isabs(val) else os.path.join(repo, val)
    return repo, (t[0] if t else ""), t[1:]


def is_commit(repo, name):
    """True for a branch or commit; a folder can share a branch's name."""
    return subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q", name + "^{commit}"],
                          capture_output=True, timeout=5).returncode == 0


def gh_parse(rest):
    """`-R a/b pr merge 5` -> [pr, merge, -R, a/b, 5]: the command words first, as the checks expect."""
    words, flags = [], []
    while rest and len(words) < 2 and words[:1] != ["api"]:
        a, rest = rest[0], rest[1:]
        if a in ("-R", "--repo"):
            flags += [a] + rest[:1]
            rest = rest[1:]
        else:
            (flags if a.startswith("-") else words).append(a)
    return words + flags + rest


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
    deny_cli = set(m.get("deny_cli") or [])
    head, rest = command_name(tokens[0]), tokens[1:]
    if head in deny_cli:
        return f"{head} commands are denied tonight"
    if head in RUNNERS or (head == "npm" and rest[:1] and rest[0] in RUNNER_WORDS):
        while rest and (rest[0].startswith("-") or rest[0] in RUNNER_WORDS):
            rest = rest[1:]
        if rest:
            head, rest = re.sub(r"(?<=.)@.*", "", command_name(rest[0])), rest[1:]     # vercel@latest
    if head in ("node", "bun"):
        script = next((a for a in rest if not a.startswith("-")), "").replace("\\", "/")
        pkg = re.search(r"(?:^|/)node_modules/(?:\.bin/)?([^/.]+)", script)
        if pkg and pkg.group(1) in deny_cli:
            head = pkg.group(1)
    if head in deny_cli:
        return f"{head} commands are denied tonight"
    if "--no-verify" in tokens:
        return "--no-verify is denied"
    for a in tokens:
        a = re.sub(r"^\d*[<>]+", "", a)         # `cat <.env`
        if env_file(a):
            return "reading .env files is denied"
        if LOCKED_RE.search(a) or (head in REMOVERS and NIGHT_DIR_RE.search(a)):
            return "the night marker and settings files are locked while the night is armed"
    inner = unwrap(tokens)
    if inner is not None:
        return next((r for r in (check_shell(s, cwd, m) for s in inner) if r), None)
    if head == "git":
        repo, sub, args = git_parse(tokens, cwd)
        short, others = short_flags(args, GIT_VALUES.get(sub, ""), GIT_ATTACHED.get(sub, ""))
        if sub in ("show", "cat-file", "diff", "archive") and any(env_file(a.split(":", 1)[-1]) for a in args):
            return "reading .env files is denied"
        if sub == "push":
            if short & {"f", "d"}:
                return "force/delete push is denied"
            for a in args:
                if a in ("--mirror", "--delete") or a.startswith("--force"):
                    return "force/delete push is denied"
                if a.startswith("+"):
                    return "force refspec is denied"
                if a.split(":")[-1].removeprefix("refs/heads/") in protected:
                    return "push to a protected branch is denied"
            if len([a for a in others if not a.startswith("-")]) < 2:
                br = subprocess.run(["git", "-C", repo, "symbolic-ref", "--short", "-q", "HEAD"],
                                    capture_output=True, text=True, timeout=5).stdout.strip()
                if br in protected:
                    return "bare push while on a protected branch is denied"
        if sub == "reset" and "--hard" in args:
            return "git reset --hard is denied"
        if sub == "clean" and any(a.startswith("-") and "f" in a.lstrip("-") for a in args):
            return "git clean -f is denied"
        if sub == "branch" and ("D" in short or (("d" in short or "--delete" in args) and
                                                 ("f" in short or "--force" in args))):
            return "git branch -D is denied"
        if sub == "checkout" and "--" in args:
            return "git checkout -- is denied"
        if sub in ("checkout", "switch") and ("f" in short or {"--force", "--discard-changes"} & set(args)):
            return f"git {sub} that discards edits is denied"
        if sub == "checkout" and not short & {"b", "B"} and not {"--ours", "--theirs"} & set(args):
            names = [a for prev, a in zip([""] + others, others)
                     if not re.match(r"-|\d*[<>]", a) and not re.fullmatch(r"\d*[<>]+", prev)]
            files = [a for a in names if a.startswith(":") or re.search(r"[*?\[]", a) or
                     os.path.exists(os.path.join(repo, windows_path(a)))]
            if files and not (len(names) == 1 and is_commit(repo, names[0])):
                return "git checkout of files is denied (it discards their edits)"
        if sub == "restore" and (not {"--staged", "-S"} & set(args) or {"--worktree", "-W"} & set(args)):
            return "git restore of working-tree edits is denied"
        if sub == "commit" and "n" in short:
            return "git commit -n (no-verify) is denied"
    if head == "gh":
        rest = gh_parse(rest)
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
                if re.match(r"-[fF]|--(field|raw-field|input)(=|$)", a):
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
            if any(a.startswith(("-R", "--repo")) for a in margs) or any(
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
    globs = str(inp.get("glob") if tool == "Grep" else inp.get("pattern") if tool == "Glob" else "").split()
    parts = [p for g in globs if not g.startswith("!") for p in [g] + re.split(r"[,{}]", g)]
    if tool in ("Read", "Grep", "Glob") and any(env_file(p) for p in [norm] + parts):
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
    if not guarded(data, m):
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
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        print("night_guard: not armed: CLAUDE_CODE_SESSION_ID is not set, so there is no session to guard; "
              "arm from the night session's own shell", file=sys.stderr)
        return 1
    path = marker_path(os.path.abspath(a.project))
    new = {"until": parse_until(a.until), "session": session, "protected": a.protected or ["main", "master"],
           "deny_cli": a.deny_cli or [], "deny_mcp": a.deny_mcp or [],
           "deny_write_roots": [os.path.abspath(r) for r in a.deny_write_root or []]}
    if os.path.exists(path):
        old = load(path)
        if time.time() < old["until"]:
            if old.get("session") != session:
                print(f"night_guard: not armed: {old.get('session') or 'an unnamed session'} is armed here until "
                      f"{datetime.datetime.fromtimestamp(old['until']).isoformat(timespec='minutes')}; this session "
                      "is not guarded. Only the owner ends that night early, by deleting the marker", file=sys.stderr)
                return 1
            if new["until"] < old["until"]:
                print("night_guard: already armed until later; arming again can only tighten", file=sys.stderr)
                return 1
            for key in LISTS:
                new[key] = list(old.get(key) or []) + [x for x in new[key] if x not in (old.get(key) or [])]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    save(path, new)
    print(f"armed until {datetime.datetime.fromtimestamp(new['until']).isoformat(timespec='minutes')} "
          f"for session {session}: {path}")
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
        print(f"armed until {when}; session {m.get('session') or 'none (guards everyone)'}; " +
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
