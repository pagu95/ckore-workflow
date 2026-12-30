"""ckore-retro's model comparison: cost per role, model and effort across sessions.

Run: python -I -m unittest discover tests
"""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "skills/ckore-retro/analyze.py")
spec = importlib.util.spec_from_file_location("analyze", SCRIPT)
analyze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze)

RATE = {"input": 1, "output": 10, "cache_read": 0.1, "cache_write_5m": 1.25, "cache_write_1h": 2}
PRICES = {"models": {"claude-opus-5-5": RATE, "claude-opus-5-6": RATE}}
SINCE = analyze.ts("2026-12-01T00:00:00Z")


def call(rid, model="claude-opus-5-6", day="2026-12-10", out=100_000, effort="medium"):
    """One API call; at the test rates 100,000 output tokens cost 1 USD."""
    return {"type": "assistant", "requestId": rid, "timestamp": f"{day}T10:00:00Z", "effort": effort,
            "message": {"model": model, "usage": {"input_tokens": 0, "output_tokens": out},
                        "content": [{"type": "text", "text": "x"}]}}


def fast(record):
    record["message"]["usage"]["speed"] = "fast"
    return record


def write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(x) for x in lines) + "\n")


def session(root, name, lines, subs=()):
    """A main transcript plus subagents given as (agentType, description, lines)."""
    path = os.path.join(root, "proj", name + ".jsonl")
    write(path, lines)
    for i, (kind, desc, sub_lines) in enumerate(subs):
        base = os.path.join(root, "proj", name, "subagents", f"agent-{name}{i}")
        write(base + ".jsonl", sub_lines)
        with open(base + ".meta.json", "w", encoding="utf-8") as f:
            json.dump({"agentType": kind, "description": desc}, f)
    return path


def rows(paths):
    got, skipped = analyze.model_rows(paths, PRICES, SINCE)
    return {(r["role"], r["model"], r["effort"]): r for r in got}, skipped


class ModelRows(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_one_row_per_role_model_and_effort_with_the_median_cost_of_a_run(self):
        a = session(self.root, "a", [call("1"), call("2")])
        b = session(self.root, "b", [call("3", out=600_000)])
        c = session(self.root, "c", [call("4", model="claude-opus-5-5"), call("5", effort="high")])
        got, _ = rows([a, b, c])
        self.assertEqual(set(got), {("main", "claude-opus-5-6", "medium"), ("main", "claude-opus-5-5", "medium"),
                                    ("main", "claude-opus-5-6", "high")})
        r = got[("main", "claude-opus-5-6", "medium")]
        self.assertEqual((r["runs"], r["calls"], r["total"], r["median"]), (2, 3, 8.0, 4.0))

    def test_review_agents_are_their_own_role_whatever_agent_type_ran_them(self):
        a = session(self.root, "a", [call("1")], [("helper", "[review-skill] Standards", [call("2")]),
                                                  ("helper", "Sweep the hooks", [call("3")])])
        got, _ = rows([a])
        self.assertEqual({k[0] for k in got}, {"main", "review", "helper"})

    def test_a_call_a_fork_copied_from_its_parent_counts_once(self):
        a = session(self.root, "a", [call("1")])
        b = session(self.root, "b", [call("1"), call("2", day="2026-12-11")])
        got, _ = rows([a, b])
        self.assertEqual(got[("main", "claude-opus-5-6", "medium")]["calls"], 2)

    def test_a_fork_that_starts_at_its_parents_timestamp_does_not_take_the_parents_calls(self):
        parent = session(self.root, "parent", [dict(call(str(i)), sessionId="parent") for i in range(4)])
        fork = session(self.root, "fork", [dict(call(str(i)), sessionId="parent") for i in range(4)]
                       + [dict(call("new"), sessionId="fork")])
        got, _ = rows([fork, parent])
        r = got[("main", "claude-opus-5-6", "medium")]
        self.assertEqual((r["runs"], r["median"]), (2, 2.5))

    def test_night_council_reviewers_are_kept_apart_from_its_spec_writers(self):
        a = session(self.root, "a", [call("1")], [("night-hat", "Hat-review slice-1", [call("2")]),
                                                  ("night-hat", "Hat-standards slice-1", [call("3")]),
                                                  ("night-hat", "Hat-spec slice-1", [call("4")])])
        got, _ = rows([a])
        self.assertEqual({k[0]: r["runs"] for k, r in got.items()}, {"main": 1, "night-review": 2, "night-hat": 1})

    def test_a_night_reviewer_counts_as_one_however_a_lead_words_its_label(self):
        reviews = ["Spec review PR 12", "Standards review PR 12", "Hat: Standards PR 12", "Re-review PR 12",
                   "Hat: review PR 12"]
        others = ["Spec Hill weight fight", "Write the spec for the review page", "Hat-spec review-page",
                  "Hat: root-cause the crash"]
        a = session(self.root, "a", [call("main")], [("night-hat", d, [call(d)]) for d in reviews + others])
        got, _ = rows([a])
        self.assertEqual({k[0]: r["runs"] for k, r in got.items()},
                         {"main": 1, "night-review": len(reviews), "night-hat": len(others)})

    def test_fast_mode_calls_get_their_own_row(self):
        a = session(self.root, "a", [call("1"), fast(call("2"))])
        got, _ = analyze.model_rows([a], PRICES, SINCE)
        self.assertEqual({(r["speed"], r["calls"]) for r in got}, {("standard", 1), ("fast", 1)})

    def test_calls_before_the_window_are_left_out_even_in_a_session_that_is_still_active(self):
        a = session(self.root, "a", [call("1", day="2026-11-20"), call("2")])
        got, _ = rows([a])
        self.assertEqual(got[("main", "claude-opus-5-6", "medium")]["calls"], 1)

    def test_an_unpriced_model_has_no_dollars_instead_of_zero(self):
        a = session(self.root, "a", [call("1", model="claude-opus-9")])
        got, _ = rows([a])
        r = got[("main", "claude-opus-9", "medium")]
        self.assertEqual((r["total"], r["median"]), (None, None))

    def test_a_transcript_that_fails_the_schema_check_is_counted_not_priced(self):
        bad = call("1")
        bad["message"]["usage"] = {"tokens": 5}
        a = session(self.root, "a", [bad])
        b = session(self.root, "b", [call("2")])
        got, skipped = rows([a, b])
        self.assertEqual((skipped, got[("main", "claude-opus-5-6", "medium")]["calls"]), (1, 1))


class SmallSample(unittest.TestCase):
    def test_few_runs_or_few_days_are_too_few_to_judge(self):
        self.assertTrue(analyze.too_few(dict(runs=19, days=10)))
        self.assertTrue(analyze.too_few(dict(runs=40, days=2)))
        self.assertFalse(analyze.too_few(dict(runs=20, days=3)))


class CommandLine(unittest.TestCase):
    def run_models(self, *args, lines=()):
        home = tempfile.mkdtemp()
        projects = os.path.join(home, ".claude", "projects")
        os.makedirs(projects)
        if lines:
            session(projects, "s", lines)
        env = dict(os.environ, HOME=home, USERPROFILE=home)
        return subprocess.run([sys.executable, "-I", SCRIPT, "--models", *args], capture_output=True,
                              text=True, encoding="utf-8", env=env, stdin=subprocess.DEVNULL)

    def test_days_must_be_a_number(self):
        r = self.run_models("soon")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--models takes a number of days", r.stderr + r.stdout)

    def test_no_sessions_in_the_window_exits_2(self):
        self.assertEqual(self.run_models("7").returncode, 2)

    def test_when_every_transcript_fails_the_schema_check_it_exits_3_and_says_so(self):
        bad = call("1")
        bad["timestamp"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        bad["message"]["usage"] = {"tokens": 5}
        r = self.run_models("7", lines=[bad])
        self.assertEqual(r.returncode, 3)
        self.assertIn("SCHEMA CHECK FAILED", r.stderr)

    def test_a_fast_row_says_so(self):
        ok = fast(call("1"))
        ok["timestamp"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self.assertIn("| medium, fast |", self.run_models("7", lines=[ok]).stdout)


class ReviewLog(unittest.TestCase):
    def test_the_review_skill_logs_the_model_and_effort_of_each_finding(self):
        with open(os.path.join(REPO, "skills/ckore-review/SKILL.md"), encoding="utf-8") as f:
            line = next(x for x in f if "smells.jsonl" in x)
        self.assertIn('"model": ', line)
        self.assertIn('"effort": ', line)


if __name__ == "__main__":
    unittest.main()
