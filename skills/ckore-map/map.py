"""ckore-map helper: a map issue plus decision tickets on GitHub, worked one ticket per session.

Usage: python map.py <new-map|add|frontier|claim|resolve|section> [--repo OWNER/NAME] ...
Every gh call goes through gh(), so tests can replace it.
"""
import argparse
import json
import re
import subprocess
import sys

SECTIONS = ["Destination", "Notes", "Decisions so far", "Not yet specified", "Out of scope"]
TYPES = ["grill", "prototype", "research", "task"]


# ---- pure logic -------------------------------------------------------------

def map_body(destination, notes=""):
    parts = []
    for name in SECTIONS:
        text = destination if name == "Destination" else notes if name == "Notes" else ""
        parts.append(f"## {name}\n\n{text}".rstrip())
    return "\n\n".join(parts) + "\n"


def ticket_body(question, map_number, blocked_by):
    body = f"## Question\n\n{question.strip()}\n\nPart of #{map_number}"
    if blocked_by:
        body += "\nBlocked by: " + ", ".join(f"#{n}" for n in blocked_by)
    return body + "\n"


def parse_blockers(body):
    match = re.search(r"^Blocked by:\s*(.+)$", body or "", re.MULTILINE)
    return [int(n) for n in re.findall(r"#(\d+)", match.group(1))] if match else []


def _section_span(lines, section):
    """(start, end) line indexes of a section's content, or None if the heading is missing."""
    head = f"## {section}"
    for i, line in enumerate(lines):
        if line.strip() == head:
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
            return i + 1, end
    return None


def add_line(body, section, line):
    lines = body.rstrip("\n").split("\n")
    span = _section_span(lines, section)
    if span is None:
        return "\n".join(lines) + f"\n\n## {section}\n\n{line}\n"
    start, end = span
    content = [x for x in lines[start:end] if x.strip()]
    if line in content:
        return body
    content.append(line)
    block = [""] + content + ([""] if end < len(lines) else [])
    return "\n".join(lines[:start] + block + lines[end:]) + "\n"


def remove_line(body, section, text):
    lines = body.split("\n")
    span = _section_span(lines, section)
    if span is None:
        return body
    start, end = span
    hit = next((i for i in range(start, end) if lines[i].lstrip().startswith("-") and text in lines[i]), None)
    if hit is None:
        return body
    return "\n".join(lines[:hit] + lines[hit + 1:])


def frontier(tickets):
    """Open, unclaimed tickets whose every blocker is a known CLOSED ticket, lowest number first."""
    closed = {x["number"] for x in tickets if x["state"] == "CLOSED"} | {
        n for x in tickets for n in x.get("closed_blockers", [])}
    ready = [x for x in tickets
             if x["state"] == "OPEN" and not x["assigned"] and all(b in closed for b in x["blockers"])]
    return sorted(ready, key=lambda x: x["number"])


# ---- GitHub -----------------------------------------------------------------

def gh(*args, stdin=None):
    r = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"gh {args[0]} failed")
    return r.stdout


NODE_Q = "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issue(number:$n){id}}}"
SUB_M = "mutation($parent:ID!,$child:ID!){addSubIssue(input:{issueId:$parent,subIssueId:$child}){clientMutationId}}"
BLOCK_M = "mutation($issue:ID!,$blocker:ID!){addBlockedBy(input:{issueId:$issue,blockingIssueId:$blocker}){clientMutationId}}"
TICKETS_Q = """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issue(number:$n){
subIssues(first:100){nodes{number title state body assignees{totalCount} labels(first:20){nodes{name}}
blockedBy(first:50){nodes{number state}}}}}}}"""


def graphql(query, **variables):
    args = ["api", "graphql", "-f", f"query={query}"]
    for k, v in variables.items():
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    return json.loads(gh(*args) or "{}")


def node_id(repo, number):
    owner, name = repo.split("/")
    return graphql(NODE_Q, o=owner, r=name, n=number)["data"]["repository"]["issue"]["id"]


def ensure_label(repo, name):
    try:
        gh("label", "create", name, "--repo", repo, "--color", "5319e7", "--force")
    except RuntimeError:
        pass  # no permission to create labels: issue create will say so if it matters


def issue_number(url):
    return int(url.strip().rstrip("/").split("/")[-1])


def read_body(repo, number):
    return json.loads(gh("issue", "view", str(number), "--repo", repo, "--json", "body"))["body"] or ""


def _ticket(n):
    labels = [x["name"] for x in n.get("labels", {}).get("nodes", [])] if isinstance(n.get("labels"), dict) \
        else [x["name"] for x in n.get("labels", [])]
    kind = next((x.split(":", 1)[1] for x in labels if x.startswith("map:")), "grill")
    native = n.get("blockedBy", {}).get("nodes", [])
    assignees = n.get("assignees")
    assigned = assignees.get("totalCount", 0) > 0 if isinstance(assignees, dict) else bool(assignees)
    return {"number": n["number"], "title": n["title"], "state": n["state"].upper(), "assigned": assigned,
            "type": kind, "url": n.get("url", ""),
            "blockers": sorted({b["number"] for b in native} | set(parse_blockers(n.get("body", "")))),
            "closed_blockers": [b["number"] for b in native if b["state"].upper() == "CLOSED"]}


def load_tickets(repo, map_number):
    owner, name = repo.split("/")
    data = graphql(TICKETS_Q, o=owner, r=name, n=map_number)
    native = data["data"]["repository"]["issue"]["subIssues"]["nodes"]
    # tickets whose sub-issue link failed are found only by their "Part of" line
    listed = json.loads(gh("issue", "list", "--repo", repo, "--state", "all", "--limit", "200",
                           "--search", f'"Part of #{map_number}" in:body',
                           "--json", "number,title,state,assignees,labels,body,url") or "[]")
    linked = {n["number"] for n in native}
    return [_ticket(n) for n in native + [x for x in listed if x["number"] not in linked]]


# ---- commands ---------------------------------------------------------------

def cmd_new_map(a):
    for label in ["map"] + [f"map:{t}" for t in TYPES]:
        ensure_label(a.repo, label)
    url = gh("issue", "create", "--repo", a.repo, "--title", a.title, "--label", "map",
             "--body", map_body(a.destination, a.notes or ""))
    print(f"#{issue_number(url)} {url.strip()}")


def cmd_add(a):
    blocked = [int(x) for x in a.blocked_by.split(",") if x.strip()] if a.blocked_by else []
    ensure_label(a.repo, f"map:{a.type}")
    url = gh("issue", "create", "--repo", a.repo, "--title", a.title, "--label", f"map:{a.type}",
             "--body", ticket_body(a.question, a.map, blocked))
    number = issue_number(url)
    try:
        child = node_id(a.repo, number)
        graphql(SUB_M, parent=node_id(a.repo, a.map), child=child)
        for b in blocked:
            graphql(BLOCK_M, issue=child, blocker=node_id(a.repo, b))
    except (RuntimeError, KeyError, TypeError) as e:
        print(f"warning: could not link #{number} natively ({e}); its map and blockers are only in the body",
              file=sys.stderr)
    print(f"#{number} {url.strip()}")


def cmd_frontier(a):
    tickets = load_tickets(a.repo, a.map)
    ready = frontier(tickets)
    for x in ready:
        print(f"#{x['number']} [{x['type']}] {x['title']}")
    if not ready:
        print(f"none takeable ({sum(x['state'] == 'OPEN' for x in tickets)} open)")


def cmd_claim(a):
    gh("issue", "edit", str(a.issue), "--repo", a.repo, "--add-assignee", "@me")
    print(f"claimed #{a.issue}")


def cmd_resolve(a):
    info = json.loads(gh("issue", "view", str(a.issue), "--repo", a.repo, "--json", "title,url"))
    gh("issue", "comment", str(a.issue), "--repo", a.repo, "--body-file", a.answer_file)
    gh("issue", "close", str(a.issue), "--repo", a.repo)
    body = read_body(a.repo, a.map)  # read after closing, right before the write
    line = f"- [{info['title']}]({info['url']}) — {a.gist}"
    gh("issue", "edit", str(a.map), "--repo", a.repo, "--body", add_line(body, "Decisions so far", line))
    print(f"resolved #{a.issue}; map #{a.map} updated")


def cmd_section(a):
    body = read_body(a.repo, a.map)
    new = add_line(body, a.name, a.add) if a.add else remove_line(body, a.name, a.remove)
    if new != body:
        gh("issue", "edit", str(a.map), "--repo", a.repo, "--body", new)
    print("updated" if new != body else "no change")


def main(argv=None):
    p = argparse.ArgumentParser(prog="map.py", description="ckore-map: maps of decision tickets on GitHub")
    p.add_argument("--repo", help="OWNER/NAME (default: the current repo)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("new-map", help="create a map issue")
    s.add_argument("--title", required=True)
    s.add_argument("--destination", required=True)
    s.add_argument("--notes")
    s.set_defaults(fn=cmd_new_map)

    s = sub.add_parser("add", help="add a ticket to a map")
    s.add_argument("--map", type=int, required=True)
    s.add_argument("--type", choices=TYPES, required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--question", required=True)
    s.add_argument("--blocked-by", help="comma-separated issue numbers")
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("frontier", help="list takeable tickets, first one first")
    s.add_argument("--map", type=int, required=True)
    s.set_defaults(fn=cmd_frontier)

    s = sub.add_parser("claim", help="assign a ticket to yourself")
    s.add_argument("--issue", type=int, required=True)
    s.set_defaults(fn=cmd_claim)

    s = sub.add_parser("resolve", help="answer, close and write the decision to the map")
    s.add_argument("--map", type=int, required=True)
    s.add_argument("--issue", type=int, required=True)
    s.add_argument("--answer-file", required=True)
    s.add_argument("--gist", required=True, help="one line for Decisions so far")
    s.set_defaults(fn=cmd_resolve)

    s = sub.add_parser("section", help="add or remove a line in a map section")
    s.add_argument("--map", type=int, required=True)
    s.add_argument("--name", required=True, choices=SECTIONS)
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--add")
    g.add_argument("--remove")
    s.set_defaults(fn=cmd_section)

    for parser in sub.choices.values():  # accept --repo after the command too
        parser.add_argument("--repo", dest="repo_after", help=argparse.SUPPRESS)

    a = p.parse_args(argv)
    a.repo = a.repo_after or a.repo
    if not a.repo:
        a.repo = gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()
    try:
        a.fn(a)
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # python -I ignores PYTHONUTF8, and Windows pipes default to cp1252: a "→" in a title would crash print
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())