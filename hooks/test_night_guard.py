"""Tests for night_guard.py. Run: python -I hooks/test_night_guard.py"""
import json
import os
import re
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

    def cli(self, *args, session=NIGHT):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return subprocess.run([sys.executable, "-I", HOOK, *args], capture_output=True, text=True, env=env)

    def read_marker(self):
        with open(self.marker, encoding="utf-8") as f:
            return json.load(f)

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

    def test_a_call_without_a_session_id_is_guarded(self):
        self.arm()
        self.blocked(session=None, command="supabase db push")

    def test_a_marker_without_a_session_guards_everyone_and_nobody_claims_it(self):
        self.arm(session=None)
        self.allowed(session=DAY, command="git status")
        self.blocked(session=DAY, command="npx vercel deploy")
        self.blocked(command="npx vercel deploy")
        self.assertIsNone(self.read_marker()["session"])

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

    def test_a_wrapped_command_is_checked_like_a_bare_one(self):
        self.arm()
        for cmd in ('bash -c "git push --force origin x"', "sh -c 'cd x && git reset --hard'",
                    'bash -o pipefail -lc "git reset --hard"', 'eval "git reset --hard"',
                    "env git reset --hard", "env -u A B=1 git reset --hard", "command git reset --hard",
                    "time git reset --hard", "timeout -k 5 60 git reset --hard", "xargs -n 1 git reset --hard",
                    "sudo -u me env git reset --hard", 'bash -ce "git reset --hard"',
                    'bash -c -e "git reset --hard"', "env --chdir sub git reset --hard",
                    'env -S "git reset --hard"', "xargs --max-args 1 git reset --hard", "if true; then git reset --hard; fi",
                    "for f in a; do git reset --hard; done", "! git reset --hard", "{ git reset --hard; }"):
            self.blocked(command=cmd)
        self.blocked(tool="PowerShell", command='powershell -NoProfile -Command "git reset --hard"')
        self.blocked(tool="PowerShell", command='cmd /c "git reset --hard"')
        for cmd in ('bash -c "git status"', "bash scripts/run.sh", "env", "time npm test", "command -v vercel",
                    "timeout 60 npm test", "if true; then git status; fi", "ls | xargs -n 1 echo"):
            self.allowed(command=cmd)

    def test_destructive_git_is_denied_in_its_other_spellings(self):
        self.arm()
        os.makedirs(os.path.join(self.repo, "src"))
        with open(os.path.join(self.repo, "src", "a.ts"), "w", encoding="utf-8") as f:
            f.write("x")
        for cmd in ("git checkout .", "git checkout -f", "git checkout -qf night/f1", "git checkout src/a.ts",
                    "git checkout HEAD src/a.ts", "git switch --discard-changes x", "git switch -f x",
                    "git branch -Df x", "git branch -d -f x", "git push -uf origin x", "git push -fu origin x",
                    "git commit -nm x", "git commit -anm x", "git checkout :/", "git checkout '*.ts'",
                    "git --git-dir .git reset --hard"):
            self.blocked(command=cmd)
        for cmd in ("git commit -m -n", "git commit -am note", "git commit -uno -m x", "git commit -Snnn -m x",
                    "git commit -mfinal", "git checkout night/f1",
                    "git checkout -b src", "git checkout --theirs src/a.ts", "git switch night/f1", "git switch -c night/f2", "git branch -d x",
                    "git push -u origin night/f1", "git push -o ci.skip origin night/f1"):
            self.allowed(command=cmd)

    def test_a_branch_that_shares_a_folder_name_can_be_checked_out(self):
        self.arm()
        os.makedirs(os.path.join(self.repo, "map"))
        self.blocked(command="git checkout map")
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q",
                                      "--allow-empty", "--no-verify", "-m", "x"], ["branch", "map"]):
            subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True)
        for cmd in ("git checkout map", "git checkout --detach map", "git checkout --quiet map",
                    "git checkout map 2>/dev/null", "git checkout map > /dev/null"):
            self.allowed(command=cmd)
        self.blocked(command="git checkout HEAD map")

    def test_denied_clis_are_found_behind_a_version_or_a_runner(self):
        self.arm()
        for cmd in ("npx vercel@latest deploy", "npx supabase@2 db push", "npm exec -- vercel deploy",
                    "node node_modules/vercel/dist/index.js --prod", "node ./node_modules/.bin/vercel --prod"):
            self.blocked(command=cmd)
        for cmd in ("npx prettier@3 --check .", "npm run test:ci", "node node_modules/vite/bin/vite.js build",
                    "node scripts/vercel-notes.js"):
            self.allowed(command=cmd)

    @unittest.skipUnless(os.name == "nt", "Git Bash paths exist on Windows only")
    def test_git_dash_C_takes_a_git_bash_path(self):
        self.arm()
        os.makedirs(os.path.join(self.repo, "src"))
        repo = self.repo.replace("\\", "/")
        self.blocked(cwd=self.worktree, command=f'git -C "/{repo[0].lower()}{repo[2:]}" checkout src')

    def test_a_denied_runner_stays_denied(self):
        self.arm(deny_cli=["npm", "npx"])
        self.blocked(command="npm exec create-foo")
        self.blocked(command="npx create-foo")

    def test_gh_is_checked_with_leading_and_attached_flags(self):
        self.arm()
        for cmd in ("gh -R a/b pr merge 5", "gh pr -R a/b merge 5", "gh -Ra/b pr merge 5", "gh --repo a/b pr create --title x",
                    "gh -R a/b secret set X", "gh api repos/o/r --input=body.json", "gh api repos/o/r -fname=v",
                    "gh api repos/o/r --field=name=v"):
            self.blocked(command=cmd)
        for cmd in ("gh -R a/b pr view 5", "gh api repos/o/r/pulls --jq .[0].number", "gh pr list --repo a/b"):
            self.allowed(command=cmd)

    def test_env_files_are_denied_by_glob_redirect_and_revision(self):
        self.arm()
        for cmd in ("cat .env*", "cat app/.env.*", "cat <.env", "cat .env{,.local}", "cat .env.{local,production}", "git show HEAD:.env",
                    "git show HEAD:app/.env.local"):
            self.blocked(command=cmd)
        for cmd in ("cat .env.example", "cat <.env.example", "git show HEAD:.env.example", "ls .eslintrc*",
                    "rg -g '!.env*' KEY", "git show HEAD:src/a.ts", "ls *"):
            self.allowed(command=cmd)
        self.blocked(tool="Grep", pattern="KEY", glob=".env*")
        self.blocked(tool="Grep", pattern="KEY", path=self.repo, glob="*.ts,.env.local")
        for glob in ("**/.env", "**/{.env,.env.local}", ".env.{local,production}"):
            self.blocked(tool="Glob", pattern=glob)
            self.blocked(tool="Grep", pattern="KEY", glob=glob)
        self.allowed(tool="Grep", pattern="KEY", glob="!{.env,.env.local}")
        self.allowed(tool="Grep", pattern="KEY", glob="*.ts")
        self.allowed(tool="Grep", pattern=".env", glob="!.env*")
        self.allowed(tool="Glob", pattern="**/.env.example")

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

    def test_the_batch_merge_command_passes_and_its_base_is_still_checked(self):
        # The command batch.js gives its Merge agents; `gh` is stubbed, so only the parsing and the base check run.
        batch = os.path.join(os.path.dirname(HOOK), "..", "skills", "ckore-night-council", "batch.js")
        with open(batch, encoding="utf-8") as f:
            found = re.search(r"gh pr merge \$\{st\.pr\} \$\{MERGE_FLAGS\} [^`\\]+", f.read())
        self.assertTrue(found, "batch.js still has a merge command")
        command = found.group(0).replace("${st.pr}", "7").replace("${MERGE_FLAGS}", "--squash")
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import night_guard as g; from shell_segments import segments; "
                "g.pr_base = lambda *a: sys.argv[3]; "
                "print([g.check_shell(s, '.', {'protected': ['main']}) for s in segments(sys.argv[2])])")
        for base, want in (("dev", "[None]"), ("main", "['merging a PR into a protected branch is denied']")):
            r = subprocess.run([sys.executable, "-B", "-c", code, os.path.dirname(HOOK), command, base],
                               capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), want, command + r.stderr)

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

    def test_arm_writes_a_marker_for_the_session_that_armed_it(self):
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", "--deny-cli", "vercel",
                     "--deny-mcp", "mcp__db1", "--protected", "main", "staging")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = self.read_marker()
        self.assertEqual((m["session"], m["deny_cli"], m["protected"]), (NIGHT, ["vercel"], ["main", "staging"]))
        self.assertGreater(m["until"], time.time())

    def test_another_session_calling_first_after_arming_is_not_guarded(self):
        self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", "--deny-cli", "vercel")
        self.allowed(session=DAY, command="npx vercel deploy")
        self.blocked(command="npx vercel deploy")

    def test_arm_refuses_when_it_cannot_tell_its_session(self):
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", session=None)
        self.assertEqual(r.returncode, 1)
        self.assertIn("CLAUDE_CODE_SESSION_ID", r.stderr)
        self.assertFalse(os.path.exists(self.marker))

    def test_arm_refuses_while_another_session_is_armed(self):
        self.arm(session=DAY)
        before = self.read_marker()
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00", "--deny-cli", "aws")
        self.assertEqual(r.returncode, 1)
        self.assertIn(DAY, r.stderr)
        self.assertEqual(self.read_marker(), before)

    def test_arm_refuses_while_a_marker_without_a_session_is_live(self):
        self.arm(session=None)
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00")
        self.assertEqual((r.returncode, self.read_marker()["session"]), (1, None))

    def test_arm_replaces_an_expired_marker_of_another_session(self):
        self.arm(session=DAY, until=time.time() - 60)
        r = self.cli("arm", "--project", self.repo, "--until", "2999-01-01T09:00:00")
        self.assertEqual((r.returncode, self.read_marker()["session"]), (0, NIGHT))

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
        m = self.read_marker()
        self.assertEqual((m["session"], sorted(m["deny_cli"])), (NIGHT, ["aws", "supabase", "vercel"]))

    def test_status_says_armed_or_not(self):
        self.assertIn("not armed", self.cli("status", "--project", self.repo).stdout)
        self.arm()
        self.assertIn("armed until", self.cli("status", "--project", self.repo).stdout)


if __name__ == "__main__":
    unittest.main()
