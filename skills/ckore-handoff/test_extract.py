"""Tests for extract.py. Run: python -I -m unittest discover -s skills/ckore-handoff -p "test_*.py"
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "extract.py")


def rec(kind, content, **extra):
    d = {"type": kind, "timestamp": extra.pop("ts", "2026-12-17T10:00:00Z"),
         "cwd": "C:/repo", "gitBranch": extra.pop("branch", "main"),
         "message": {"role": kind, "content": content}}
    d.update(extra)
    return d


class Extract(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = dict(os.environ, CLAUDE_PROJECTS_DIR=os.path.join(self.dir, "projects"))

    def write(self, records, name="abc-123.jsonl", folder="p1"):
        d = os.path.join(self.dir, "projects", folder)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, name)
        with open(path, "w", encoding="utf-8") as f:
            for r in records:
                f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
        return path

    def run_it(self, *args):
        p = subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True,
                           encoding="utf-8", env=self.env)
        return p.returncode, p.stdout, p.stderr

    def test_writes_utf8_to_an_output_file(self):
        out_path = os.path.join(self.dir, "out", "transcript.md")
        text = "Βιβλίο café " + "y" * 5_000
        code, out, _ = self.run_it(self.write([rec("user", text)]), out_path)
        self.assertEqual((code, out), (0, ""))
        with open(out_path, encoding="utf-8") as f:
            written = f.read()
        self.assertIn("Βιβλίο café", written)
        self.assertIn("…[", written)

    def test_keeps_the_conversation_and_drops_tool_output_and_thinking(self):
        path = self.write([
            rec("user", "fix the login bug <system-reminder>noise</system-reminder>"),
            rec("assistant", [{"type": "thinking", "thinking": "SECRET-THOUGHT"},
                              {"type": "text", "text": "Looking at auth.py"}]),
            rec("assistant", [{"type": "tool_use", "name": "Bash",
                               "input": {"command": "pytest -q", "description": "Run tests"}}]),
            rec("user", [{"type": "tool_result", "content": "HUGE-TOOL-OUTPUT"}]),
            rec("assistant", [{"type": "tool_use", "name": "Edit",
                               "input": {"file_path": "src/auth.py", "old_string": "OLD-BODY"}}]),
            rec("user", [{"type": "text", "text": "looks good, ship it"}], branch="fix/login",
                ts="2026-12-17T11:30:00Z"),
        ])
        code, out, _ = self.run_it(path)
        self.assertEqual(code, 0)
        for kept in ["fix the login bug", "Looking at auth.py", "Bash: Run tests",
                     "Edit: src/auth.py", "looks good, ship it", "fix/login", "C:/repo",
                     "2026-12-17T10:00", "2026-12-17T11:30"]:
            self.assertIn(kept, out)
        for dropped in ["noise", "SECRET-THOUGHT", "HUGE-TOOL-OUTPUT", "OLD-BODY"]:
            self.assertNotIn(dropped, out)

    def test_skips_subagent_and_meta_records_and_bad_lines(self):
        path = self.write([
            "not json",
            rec("user", "SIDECHAIN-TEXT", isSidechain=True),
            rec("user", "META-TEXT", isMeta=True),
            rec("user", "real question"),
        ])
        _, out, _ = self.run_it(path)
        self.assertIn("real question", out)
        self.assertNotIn("SIDECHAIN-TEXT", out)
        self.assertNotIn("META-TEXT", out)

    def test_keeps_compact_summaries(self):
        path = self.write([rec("user", "SUMMARY-OF-EARLIER-WORK", isCompactSummary=True)])
        _, out, _ = self.run_it(path)
        self.assertIn("SUMMARY-OF-EARLIER-WORK", out)

    def test_cuts_long_messages_but_keeps_their_start_and_end(self):
        text = "START" + "x" * 20_000 + "END"
        _, out, _ = self.run_it(self.write([rec("assistant", [{"type": "text", "text": text}])]))
        self.assertIn("START", out)
        self.assertIn("END", out)
        self.assertLess(len(out), 6_000)

    def test_resolves_a_session_id_to_its_transcript(self):
        self.write([rec("user", "found by id")], name="sess-42.jsonl", folder="other")
        code, out, _ = self.run_it("sess-42")
        self.assertEqual(code, 0)
        self.assertIn("found by id", out)

    def test_missing_transcript_fails_with_a_message(self):
        code, out, err = self.run_it("no-such-session")
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no-such-session", err)


if __name__ == "__main__":
    unittest.main()
