"""Skill text that Claude Code rewrites when it loads a skill.

- `$` followed by a digit is an argument placeholder: "~$1-4" renders as "~<first argument>-4" whenever the
  skill is called with arguments (seen 2026-12-15 in ckore-review and ckore-design). Write amounts as "1-4 USD".
- Every injected !`command` ends in `|| true`: a non-zero exit aborts the whole skill. Skills that inject also
  set `shell: bash`, since `|| true` isn't Windows PowerShell 5.1 syntax, and chain nothing else. Fenced
  ```! blocks aren't used, so the checks only need the inline form.

Run: python -I -m unittest discover tests
"""
import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = sorted(glob.glob(os.path.join(REPO, "skills", "*", "*.md")))
INJECT = re.compile(r"(?:^|\s)!`([^`]*)`", re.M)


def body(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    parts = text.split("---", 2)
    return (parts[1], parts[2]) if text.startswith("---") and len(parts) == 3 else ("", text)


class SkillText(unittest.TestCase):
    def test_found_skills(self):
        self.assertGreater(len(SKILLS), 10)

    def test_user_started_skills_say_so_for_codex_too(self):
        # Codex ignores disable-model-invocation; it reads agents/openai.yaml. ckore-nightwatch isn't installed there.
        for path in SKILLS:
            folder = os.path.dirname(path)
            if (os.path.basename(path) != "SKILL.md" or os.path.basename(folder) == "ckore-nightwatch"
                    or "disable-model-invocation: true" not in body(path)[0]):
                continue
            with self.subTest(skill=os.path.basename(folder)):
                policy = os.path.join(folder, "agents", "openai.yaml")
                self.assertTrue(os.path.exists(policy), policy)
                with open(policy, encoding="utf-8") as f:
                    self.assertIn("policy:\n  allow_implicit_invocation: false", f.read())

    def test_no_skill_runs_one_that_only_the_user_can_start(self):
        # The Skill tool refuses a disable-model-invocation skill, so a step that runs one is silently skipped
        # (ckore-blast-radius, found 2026-12-29). Steps that ask the user to type it write `/<name>`.
        user_only = [os.path.basename(os.path.dirname(p)) for p in SKILLS
                     if "disable-model-invocation: true" in body(p)[0]]
        self.assertTrue(user_only)
        call = re.compile(r"(?:^\s*(?:\d+\.|-)\s+|\b(?:[Rr]uns?|[Ii]nvoke|[Ll]oad|to|skill:)\s+)`(%s)`" % "|".join(user_only), re.M)
        self.assertEqual(call.findall("2. `%s`, if\n then run `%s`" % (user_only[0], user_only[0])), [user_only[0]] * 2)
        for path in SKILLS:
            with self.subTest(file=os.path.relpath(path, REPO)):
                self.assertEqual(call.findall(body(path)[1]), [])

    def test_the_skill_rename_did_not_touch_other_names(self):
        # The ckore- prefix rename also hit a database command and a desktop-app plugin (found 2026-12-29).
        for skill, wrong in (("ckore-diagnose", "query plan or `ckore-explain`"),
                             ("ckore-context-trim", "account skills** (e.g. `ckore-design`")):
            with self.subTest(skill=skill), open(os.path.join(REPO, "skills", skill, "SKILL.md"), encoding="utf-8") as f:
                self.assertNotIn(wrong, f.read())

    def test_files_a_skill_reads_on_demand_exist_and_are_pointed_to(self):
        for path in SKILLS:
            for link in re.findall(r"\]\((?!https?:|#)([^)\s]+)\)", body(path)[1]):
                with self.subTest(file=os.path.relpath(path, REPO), link=link):
                    self.assertTrue(os.path.exists(os.path.join(os.path.dirname(path), link)))
        for skill, name in (("ckore-review", "UI-CHECKLIST.md"), ("ckore-review", "UI-AUDIT.md"),
                            ("ckore-design", "references/new-page.md")):
            with self.subTest(skill=skill, name=name):
                self.assertTrue(os.path.exists(os.path.join(REPO, "skills", skill, name)))
                self.assertIn(name, body(os.path.join(REPO, "skills", skill, "SKILL.md"))[1])

    def test_no_dollar_digit(self):
        for path in SKILLS:
            for n, line in enumerate(body(path)[1].splitlines(), 1):
                with self.subTest(file=os.path.relpath(path, REPO), line=n):
                    self.assertIsNone(re.search(r"\$\d", line), line)

    def test_injected_commands_tolerate_failure(self):
        for path in SKILLS:
            front, text = body(path)
            cmds = INJECT.findall(text)
            if not cmds:
                continue
            with self.subTest(file=os.path.relpath(path, REPO)):
                self.assertRegex(front, r"(?m)^shell: bash$")
                for cmd in cmds:
                    self.assertTrue(cmd.rstrip().endswith("|| true"), cmd)
                    # One command per line, so the skill's narrow allowed-tools rule covers all of it
                    # (a `| head` would need a grant that reads any file).
                    head = cmd.rstrip()[: -len("|| true")]
                    for op in ("|", "&&", ";", "$(", "`"):
                        self.assertNotIn(op, head, cmd)

    def test_no_fenced_injection(self):
        # Claude Code also runs ```! blocks; we only use the inline form, which the checks above cover.
        for path in SKILLS:
            with self.subTest(file=os.path.relpath(path, REPO)):
                self.assertNotRegex(body(path)[1], r"(?m)^\s*```!")

    def test_detector_sees_a_real_injection(self):
        self.assertEqual(INJECT.findall("x:\n!`git status || true`\n- a: !`git log`"),
                         ["git status || true", "git log"])


if __name__ == "__main__":
    unittest.main()
