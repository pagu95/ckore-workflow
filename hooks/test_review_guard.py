"""Tests for which Agent calls review_guard.py blocks. Run: python -I hooks/test_review_guard.py
Its fire log is tested in test_fire_log.py."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review_guard.py")


class ReviewGuard(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)

    def run_raw(self, text):
        env = dict(os.environ, CLAUDE_HOOK_STATE_ROOT=self.root.name)
        return subprocess.run([sys.executable, "-I", HOOK], input=text, capture_output=True, text=True,
                              encoding="utf-8", env=env)

    def code(self, description, agent=None, prompt="Read the diff of the branch.", tool="Agent"):
        inp = {"description": description, "prompt": prompt}
        if agent:
            inp["subagent_type"] = agent
        return self.run_raw(json.dumps({"tool_name": tool, "tool_input": inp})).returncode

    def test_ad_hoc_reviewers_are_blocked(self):
        for agent in (None, "general-purpose", "helper", "night-glove", "my-night-hat"):
            with self.subTest(agent=agent):
                self.assertEqual(self.code("Spec review of PR 12", agent), 2)

    def test_block_names_the_skill(self):
        event = {"tool_name": "Agent", "tool_input": {"description": "Review PR 12", "prompt": "diff"}}
        self.assertIn("ckore-review", self.run_raw(json.dumps(event)).stderr)

    def test_night_hat_passes_whatever_its_description(self):
        for description in ("Spec review of PR 12", "Standards review PR 12", "Review the branch"):
            with self.subTest(description=description):
                self.assertEqual(self.code(description, "night-hat"), 0)

    def test_marker_hat_label_and_fixers_pass(self):
        for description in ("[review-skill] Spec axis", "Hat: review PR 12", "Fix review findings on PR 12"):
            with self.subTest(description=description):
                self.assertEqual(self.code(description, "helper"), 0)

    def test_unrelated_calls_and_bad_input_pass(self):
        self.assertEqual(self.code("Review the design doc", prompt="Read docs/plan.md."), 0)
        self.assertEqual(self.code("Review PR 12", tool="Bash"), 0)
        self.assertEqual(self.run_raw("not json").returncode, 0)


if __name__ == "__main__":
    unittest.main()
