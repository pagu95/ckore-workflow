import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import map as m  # noqa: E402

HEADINGS = ["## Destination", "## Notes", "## Decisions so far", "## Not yet specified", "## Out of scope"]


def t(number, state="OPEN", assigned=False, blockers=(), type_="grill", title=None):
    return {"number": number, "title": title or f"T{number}", "state": state,
            "assigned": assigned, "type": type_, "blockers": list(blockers)}


class Bodies(unittest.TestCase):
    def test_map_body_has_sections_in_order(self):
        body = m.map_body("A spec for X")
        positions = [body.index(h) for h in HEADINGS]
        self.assertEqual(positions, sorted(positions))
        dest = body.split("## Destination")[1].split("## Notes")[0]
        self.assertIn("A spec for X", dest)

    def test_ticket_body_lines(self):
        body = m.ticket_body("Which DB?", 7, [3, 5])
        self.assertTrue(body.startswith("## Question\n"))
        self.assertIn("Which DB?", body)
        self.assertTrue(body.rstrip().endswith("Part of #7\nBlocked by: #3, #5"))
        self.assertNotIn("Blocked by", m.ticket_body("Which DB?", 7, []))
        self.assertTrue(m.ticket_body("Which DB?", 7, []).rstrip().endswith("Part of #7"))

    def test_parse_blockers(self):
        self.assertEqual(m.parse_blockers("x\nBlocked by: #3, #5\n"), [3, 5])
        self.assertEqual(m.parse_blockers("no line here"), [])

    def test_add_line_under_section_once(self):
        body = m.map_body("D")
        line = "- [T](u) — gist"
        once = m.add_line(body, "Decisions so far", line)
        dec = once.split("## Decisions so far")[1].split("## Not yet specified")[0]
        self.assertIn(line, dec)
        twice = m.add_line(once, "Decisions so far", line)
        self.assertEqual(twice.count(line), 1)

    def test_add_line_unknown_section_appended(self):
        body = m.add_line(m.map_body("D"), "Risks", "- fire")
        self.assertTrue(body.rstrip().endswith("## Risks\n\n- fire"))

    def test_remove_line(self):
        body = m.add_line(m.map_body("D"), "Not yet specified", "- storage shape")
        gone = m.remove_line(body, "Not yet specified", "storage")
        self.assertNotIn("storage shape", gone)
        self.assertEqual(m.remove_line(body, "Not yet specified", "nothing"), body)


class Frontier(unittest.TestCase):
    def test_frontier(self):
        tickets = [t(3, blockers=[2]), t(1, state="CLOSED"), t(2, blockers=[1]),
                   t(4, assigned=True), t(5, blockers=[99])]
        self.assertEqual([x["number"] for x in m.frontier(tickets)], [2])


class FakeGh:
    """Records gh calls; answers by the first matching rule."""

    def __init__(self, rules):
        self.rules = rules
        self.calls = []

    def __call__(self, *args, stdin=None):
        self.calls.append(args)
        joined = " ".join(args)
        for needle, answer in self.rules:
            if needle in joined:
                if isinstance(answer, Exception):
                    raise answer
                return answer(args) if callable(answer) else answer
        return ""


def run_cli(argv):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = m.main(argv)
    return code, out.getvalue(), err.getvalue()


def node(number):
    return json.dumps({"data": {"repository": {"issue": {"id": f"ID{number}"}}}})


def node_answer(args):
    number = next(a for a in args if a.startswith("n=")).split("=")[1]
    return node(number)


class Cli(unittest.TestCase):
    def setUp(self):
        self._gh = m.gh

    def tearDown(self):
        m.gh = self._gh

    def test_add_links_sub_issue_and_blocker(self):
        fake = FakeGh([
            ("issue create", "https://github.com/o/r/issues/12\n"),
            ("query($o", node_answer),
            ("addSubIssue", "{}"),
            ("addBlockedBy", "{}"),
        ])
        m.gh = fake
        code, out, _ = run_cli(["add", "--repo", "o/r", "--map", "7", "--type", "research",
                                "--title", "Find icons", "--question", "Where?", "--blocked-by", "3"])
        self.assertEqual(code, 0)
        self.assertIn("#12", out)
        joined = [" ".join(c) for c in fake.calls]
        sub = next(c for c in joined if "addSubIssue" in c)
        self.assertIn("parent=ID7", sub)
        self.assertIn("child=ID12", sub)
        blk = next(c for c in joined if "addBlockedBy" in c)
        self.assertIn("issue=ID12", blk)
        self.assertIn("blocker=ID3", blk)

    def test_add_survives_graphql_failure(self):
        fake = FakeGh([
            ("issue create", "https://github.com/o/r/issues/12\n"),
            ("query($o", node_answer),
            ("addSubIssue", RuntimeError("feature disabled")),
        ])
        m.gh = fake
        code, out, err = run_cli(["add", "--repo", "o/r", "--map", "7", "--type", "grill",
                                  "--title", "T", "--question", "Q", "--blocked-by", "3"])
        self.assertEqual(code, 0)
        self.assertIn("#12", out)
        self.assertIn("only in the body", err)

    def test_resolve_rereads_map_after_close(self):
        body = m.map_body("D")
        written = {}

        def edit(args):
            written["body"] = args[args.index("--body") + 1]
            return ""

        fake = FakeGh([
            ("issue view 9", json.dumps({"title": "Pick DB", "url": "https://github.com/o/r/issues/9"})),
            ("issue view 7", json.dumps({"body": body})),
            ("issue edit 7", edit),
        ])
        m.gh = fake
        answer = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_answer.tmp")
        with open(answer, "w", encoding="utf-8") as f:
            f.write("Postgres, because rows")
        try:
            code, _, _ = run_cli(["resolve", "--repo", "o/r", "--map", "7", "--issue", "9",
                                  "--answer-file", answer, "--gist", "Postgres"])
        finally:
            os.remove(answer)
        self.assertEqual(code, 0)
        joined = [" ".join(c) for c in fake.calls]
        close_at = next(i for i, c in enumerate(joined) if "issue close 9" in c)
        read_at = max(i for i, c in enumerate(joined) if "issue view 7" in c)
        self.assertGreater(read_at, close_at)
        dec = written["body"].split("## Decisions so far")[1].split("## Not yet specified")[0]
        self.assertIn("[Pick DB](https://github.com/o/r/issues/9) — Postgres", dec)

    def subissues(self, nodes):
        return json.dumps({"data": {"repository": {"issue": {"subIssues": {"nodes": nodes}}}}})

    def sub(self, number, title, state="OPEN", assignees=0, label="map:grill", body="", blocked=()):
        return {"number": number, "title": title, "state": state, "body": body,
                "assignees": {"totalCount": assignees},
                "labels": {"nodes": [{"name": label}]},
                "blockedBy": {"nodes": [{"number": n, "state": s} for n, s in blocked]}}

    def test_frontier_prints_takeable(self):
        nodes = [self.sub(1, "Done", state="CLOSED"),
                 self.sub(2, "Find icon source", label="map:research", blocked=[(1, "CLOSED")]),
                 self.sub(3, "Later", body="Blocked by: #2")]
        m.gh = FakeGh([("subIssues", self.subissues(nodes))])
        code, out, _ = run_cli(["frontier", "--repo", "o/r", "--map", "7"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "#2 [research] Find icon source")

    def test_load_tickets_native_closed_blocker_in_body_line(self):
        nodes = [self.sub(4, "Ext", body="Blocked by: #50", blocked=[(50, "CLOSED")])]
        m.gh = FakeGh([("subIssues", self.subissues(nodes))])
        tickets = m.load_tickets("o/r", 7)
        self.assertEqual([x["number"] for x in m.frontier(tickets)], [4])

    def test_load_tickets_adds_body_only_tickets_to_native_ones(self):
        nodes = [self.sub(1, "Linked")]
        listed = [{"number": 1, "title": "Linked", "state": "OPEN", "assignees": [], "url": "u1",
                   "labels": [{"name": "map:grill"}], "body": "Part of #7"},
                  {"number": 2, "title": "Unlinked", "state": "OPEN", "assignees": [], "url": "u2",
                   "labels": [{"name": "map:task"}], "body": "Part of #7"}]
        m.gh = FakeGh([("subIssues", self.subissues(nodes)), ("issue list", json.dumps(listed))])
        tickets = m.load_tickets("o/r", 7)
        self.assertEqual(sorted(x["number"] for x in tickets), [1, 2])


if __name__ == "__main__":
    unittest.main()
