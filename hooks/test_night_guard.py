"""Tests for night_guard.py. Run: python -I hooks/test_night_guard.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "night_guard.py")
NIGHT, DAY = "night-session-1", "day-session-2"


class NightGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "my repo")
        self.worktree = os.path.join(self.repo, ".claude", "worktrees", "wf_1")
        os.makedirs(os.path.join(self.repo, ".claude", "night"))
        os.makedirs(self.worktree)
        self.marker = os.path.join(self.repo, ".claude", "night", "ARMED.json")

    def tearDown(self):
        self.tmp.cleanup()

    def arm(self, session=NIGHT, until=None, **extra):
        data = {"until": time.time() + 3600 if until is None else until, "session": session,
                "protected": ["main"], "deny_cli": ["vercel", "supabase"], "deny_mcp": ["mcp__db1"],
                "deny_write_roots": []}
        data.update(extra)
        with open(self.marker, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def hook(self, tool="Bash", session=NIGHT, cwd=None, transcript=None, agent=False, **inp):
        data = {"tool_name": tool, "tool_input": inp, "cwd": cwd or self.repo, "session_id": session,
                "transcript_path": transcript or f"/t/{session}.jsonl"}
        if agent:
            data["agent_id"] = "a1"
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(data), capture_output=True, text=True, env=env)
        return r.returncode, r.stderr

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", HOOK, *args], capture_output=True, text=True)

    def blocked(self, **kw):
        code, err = self.hook(**kw)
        self.assertEqual(code, 2, f"expected a block: {kw} {err}")
        self.assertIn("night_guard:", err)

    def allowed(self, **kw):
        code, err = self.hook(**kw)
        self.assertEqual(code, 0, f"expected no block: {kw} {err}")

    # ---- scope: who is guarded, and until when

    def test_without_a_marker_nothing_is_guarded(self):
        self.allowed(command="npx vercel deploy --prod")
        self.allowed(command="git reset --hard HEAD~1")

    def test_the_armed_session_is_guarded(self):
        self.arm()
        self.blocked(command="npx vercel deploy --prod")

    def test_another_main_session_is_not_guarded(self):
        self.arm()
        self.allowed(session=DAY, command="npx vercel deploy --prod")

    def test_after_the_deadline_nothing_is_guarded(self):
        self.arm(until=time.time() - 60)
        self.allowed(command="npx vercel deploy --prod")

    def test_a_subagent_of_the_night_is_guarded_in_its_worktree(self):
        self.arm()
        self.blocked(cwd=self.worktree, transcript=f"/t/{NIGHT}/subagents/agent-a1.jsonl", command="supabase db push")

    def test_a_subagent_of_another_session_is_not_guarded(self):
        self.arm()
        self.allowed(session=DAY, transcript=f"/t/{DAY}/subagents/agent-a1.jsonl", command="supabase db push")
        self.allowed(session=DAY, agent=True, command="supabase db push")

    def test_a_subagent_is_guarded_by_its_transcript_when_its_session_id_differs(self):
        self.arm()
        self.blocked(session="child", transcript=f"/t/{NIGHT}/subagents/agent-a1.jsonl", command="supabase db push")

    def test_a_subagent_is_guarded_while_the_marker_is_unclaimed_and_does_not_claim_it(self):
        self.arm(session=None)
        self.blocked(session=DAY, agent=True, command="supabase db push")
        with open(self.marker, encoding="utf-8") as f:
            self.assertIsNone(json.load(f)["session"])

    def test_a_call_without_a_session_id_is_guarded(self):
        self.arm()
        self.blocked(session=None, command="supabase db push")

    def test_the_first_main_call_claims_an_unclaimed_marker(self):
        self.arm(session=None)
        self.allowed(command="git status")
        with open(self.marker, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["session"], NIGHT)
        self.allowed(session=DAY, command="npx vercel deploy")
        self.blocked(command="npx vercel deploy")

    def test_a_marker_that_cannot_be_read_blocks(self):
        with open(self.marker, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.blocked(command="git status")

    def test_the_project_dir_from_the_environment_is_used_when_cwd_is_elsewhere(self):
        self.arm()
        data = {"tool_name": "Bash", "tool_input": {"command": "vercel"}, "cwd": self.tmp.name, "session_id": NIGHT}
        r = subprocess.run([sys.executable, "-I", HOOK], input=json.dumps(data), capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_PROJECT_DIR=self.repo))
        self.assertEqual(r.returncode, 2)

    # ---- what is denied while armed

    def test_ordinary_work_passes(self):
        self.arm()
        for cmd in ("git status", "npm run test:ci", "git push origin night/f1",
                    "gh pr create --base integration/sprint-1 --title x", "git checkout -b night/f2",
                    "git checkout --detach", "git commit -m 'x'", "git restore --staged src/a.ts",
                    "ls .claude/night", "cat .claude/night/STATE.md", "rm .claude/night/logs/merge-1.log"):
            self.allowed(command=cmd)
        self.allowed(tool="Read", file_path=os.path.join(self.repo, "src", "a.ts"))
        self.allowed(tool="mcp__browser__navigate", url="http://localhost")

    def test_destructive_git_is_denied(self):
        self.arm()
        for cmd in ("git reset --hard", "cd x && git clean -fd", "git branch -D night/f1", "git checkout -- src/a.ts",
                    "git commit --no-verify -m x", "git push --force", "git push origin main",
                    "git restore src/a.ts", "git restore --staged --worktree src/a.ts",
                    "git push origin +night/f1", "git -C \"" + self.repo + "\" push origin HEAD:main"):
            self.blocked(command=cmd)

    def test_the_configured_clis_and_connectors_are_denied(self):
        self.arm()
        self.blocked(command="supabase db push")
        self.blocked(tool="PowerShell", command="npx supabase migration up")
        self.blocked(command="npx -y vercel deploy")
        self.blocked(command="pnpm --silent dlx supabase db push")
        self.blocked(tool="mcp__db1__apply_migration", name="x")
        self.allowed(tool="mcp__other__read", name="x")

    def test_merge_selectors_the_guard_cannot_check_are_denied(self):
        self.arm()
        self.blocked(command="gh pr merge night/b")
        self.blocked(command="gh pr merge https://github.com/o/r/pull/7")
        self.blocked(command="gh pr merge 7 --repo o/r")
        self.blocked(command="gh pr merge -R o/r 7")

    def test_prs_go_to_a_night_base_only(self):
        self.arm()
        self.blocked(command="gh pr create --title x")
        self.blocked(command="gh pr create --base main --title x")

    def test_ci_secrets_and_env_files_are_denied(self):
        self.arm()
        self.blocked(command="gh workflow run ci.yml")
        self.blocked(command="gh secret set X")
        self.blocked(command="gh api -X POST repos/o/r/dispatches")
        self.blocked(command="cat .env.local")
        self.blocked(tool="Read", file_path=os.path.join(self.repo, ".env"))
        self.allowed(tool="Read", file_path=os.path.join(self.repo, ".env.example"))
        self.blocked(tool="Write", file_path=os.path.join(self.repo, ".github/workflows/new.yml"), content="x")
        self.blocked(tool="Edit", file_path=os.path.join(self.repo, "vercel.json"), new_string='"crons": []')

    def test_writes_under_a_denied_root_are_denied(self):
        other = os.path.join(self.tmp.name, "sibling")
        self.arm(deny_write_roots=[other])
        self.blocked(tool="Write", file_path=os.path.join(other, "a.ts"), content="x")
        self.allowed(tool="Read", file_path=os.path.join(other, "a.ts"))

    # ---- the guard cannot be loosened from inside the night

    def test_the_marker_and_settings_are_locked_while_armed(self):
        self.arm()
        self.blocked(tool="Write", file_path=self.marker, content="{}")
        self.blocked(tool="Edit", file_path=os.path.join(self.repo, ".claude", "settings.local.json"), new_string="{}")
        self.blocked(command=f'rm "{self.marker}"')
        self.blocked(command="echo {} > .claude/night/ARMED.json")
        self.blocked(command="cp x .claude/settings.local.json")
        for cmd in ("rm -rf .claude/night", "rm -r .claude/night/", f'rm -rf "{self.repo}/.claude"',
                    "mv .claude/night x", "rm .claude/night/*", "rm .claude/night/ARM*"):
            self.blocked(command=cmd)
        self.blocked(tool="PowerShell", command="Remove-Item -Recurse .claude\\night")

    # ---- arming

    def test_arm_writes_an_unclaimed_marker(self):
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", "--deny-cli", "vercel",
                     "--deny-mcp", "mcp__db1", "--protected", "main", "staging")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.marker, encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual((m["session"], m["deny_cli"], m["protected"]), (None, ["vercel"], ["main", "staging"]))
        self.assertGreater(m["until"], time.time())

    def test_arm_takes_a_clock_time_as_the_next_time_it_comes(self):
        r = self.cli("arm", "--project", self.repo, "--until", "09:00")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.marker, encoding="utf-8") as f:
            left = json.load(f)["until"] - time.time()
        self.assertTrue(0 < left <= 24 * 3600 + 60, left)

    def test_arming_again_can_only_tighten(self):
        self.arm(until=time.time() + 7200)
        r = self.cli("arm", "--project", self.repo, "--until", time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + 600)))
        self.assertNotEqual(r.returncode, 0)
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", "--deny-cli", "aws")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.marker, encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual((m["session"], sorted(m["deny_cli"])), (NIGHT, ["aws", "supabase", "vercel"]))

    def test_status_says_armed_or_not(self):
        self.assertIn("not armed", self.cli("status", "--project", self.repo).stdout)
        self.arm()
        self.assertIn("armed until", self.cli("status", "--project", self.repo).stdout)


if __name__ == "__main__":
    unittest.main()
