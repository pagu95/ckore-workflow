#!/usr/bin/env python3
"""Print a session's conversation from its transcript, small enough to write a handoff from.

    python -I extract.py <transcript.jsonl | session-id> [output file]

With an output file it writes UTF-8 there; prefer that to a shell redirect, which Windows
PowerShell 5.1 re-encodes in the console code page.

Used by `/ckore-handoff --from` in a new session, so an idle session's expired cache is never
re-written (L7). Keeps user and assistant text, one line per tool call (name and its
description, file or command), and compaction summaries. Drops tool output, thinking, system
reminders, subagent and meta records. Long messages keep their start and end.
"""
import glob
import json
import os
import re
import sys

CAP = 2_000
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PROJECTS = os.environ.get("CLAUDE_PROJECTS_DIR") or os.path.join(
    os.path.expanduser("~"), ".claude", "projects")


def resolve(arg):
    if os.path.isfile(arg):
        return arg
    hits = glob.glob(os.path.join(PROJECTS, "*", glob.escape(arg) + ".jsonl"))
    return hits[0] if hits else None


def cut(text):
    text = REMINDER.sub("", text).strip()
    if len(text) <= CAP:
        return text
    half = CAP // 2
    return f"{text[:half]}\n  …[{len(text) - CAP} chars cut]…\n{text[-half:]}"


def tool_line(block):
    inp = block.get("input") or {}
    what = (inp.get("description") or inp.get("file_path") or inp.get("path")
            or inp.get("command") or inp.get("pattern") or inp.get("prompt") or "")
    what = " ".join(str(what).split())[:150]
    return f"  [{block.get('name')}: {what}]" if what else f"  [{block.get('name')}]"


def lines_of(d):
    content = (d.get("message") or {}).get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    out = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            t = cut(b.get("text") or "")
            if t:
                out.append(t)
        elif b.get("type") == "tool_use" and not str(b.get("name")).startswith("mcp__ccd_turn__"):
            out.append(tool_line(b))
    return out


def main(argv):
    if len(argv) not in (2, 3):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    path = resolve(argv[1])
    if not path:
        print(f"No transcript found for {argv[1]!r} (a .jsonl path or a session id under {PROJECTS}).",
              file=sys.stderr)
        return 1
    body, first, last, cwd, branch = [], None, None, None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            kind = d.get("type")
            if kind not in ("user", "assistant") or d.get("isSidechain") or d.get("isMeta"):
                continue
            first = first or d.get("timestamp")
            last = d.get("timestamp") or last
            cwd = d.get("cwd") or cwd
            branch = d.get("gitBranch") or branch
            parts = lines_of(d)
            if not parts:
                continue
            who = "SUMMARY" if d.get("isCompactSummary") else kind.upper()
            if parts[0].startswith("  ["):
                body.extend(parts)
            else:
                body.append(f"\n## {who}\n" + "\n".join(parts))
    text = (f"# Transcript {os.path.basename(path)}\n"
            f"cwd: {cwd}  branch (last seen): {branch}\nfrom {first} to {last}\n"
            + "\n".join(body) + "\n")
    if len(argv) == 3:
        os.makedirs(os.path.dirname(os.path.abspath(argv[2])), exist_ok=True)
        with open(argv[2], "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv))
