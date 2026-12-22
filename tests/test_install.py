"""install.sh links every skill and removes links it left for skills that were renamed or deleted,
without touching anything else in ~/.claude/skills.

Run: python -I -m unittest discover tests
"""
import os
import shutil
import subprocess
import tempfile
import unittest

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10
    tomllib = None

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASH = shutil.which("bash")


def sh(cmd, env=None):
    return subprocess.run([BASH, "-c", cmd], capture_output=True, text=True, env=env)


@unittest.skipIf(BASH is None, "needs bash")
class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = os.path.join(self.tmp, "repo")
        self.claude = os.path.join(self.tmp, "home", ".claude")
        for d in ("skills/ckore-a", "skills/old-name", "profiles"):
            os.makedirs(os.path.join(self.repo, d))
        with open(os.path.join(self.repo, "skills/ckore-a/SKILL.md"), "w") as f:
            f.write("---\nname: ckore-a\n---\n")
        open(os.path.join(self.repo, "CLAUDE.md"), "w").close()
        shutil.copy(os.path.join(REPO, "install.sh"), self.repo)
        os.makedirs(os.path.join(self.tmp, "elsewhere", "gone"))
        os.makedirs(os.path.join(self.claude, "skills", "own-real-dir"))
        # A stub `claude` first on PATH, so no test ever installs a real plugin on this machine.
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.claude_log = os.path.join(self.tmp, "claude.log")
        with open(os.path.join(self.bin, "claude"), "w", newline="\n") as f:
            f.write('#!/usr/bin/env bash\necho "$*" >> "$CLAUDE_STUB_LOG"\nexit "${CLAUDE_STUB_EXIT:-0}"\n')
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, "home"), CLAUDE_DIR=self.claude,
                        MSYS="winsymlinks:nativestrict", CLAUDE_STUB_LOG=self.claude_log,
                        PATH=self.bin + os.pathsep + os.environ["PATH"])

    def bash_path(self, p):
        return sh(f'cygpath -u "{p}" 2>/dev/null || echo "{p}"').stdout.strip()

    def link(self, target, name):
        r = sh(f'ln -s "{self.bash_path(target)}" "{self.bash_path(os.path.join(self.claude, "skills", name))}"',
               self.env)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_prunes_only_dangling_links_into_this_repo(self):
        self.link(os.path.join(self.repo, "skills", "old-name"), "old-name")
        self.link(os.path.join(self.tmp, "elsewhere", "gone"), "foreign")
        shutil.rmtree(os.path.join(self.repo, "skills", "old-name"))  # the skill was renamed
        shutil.rmtree(os.path.join(self.tmp, "elsewhere", "gone"))  # not ours: keep the link

        r = sh(f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}"', self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        skills = os.path.join(self.claude, "skills")
        self.assertFalse(os.path.lexists(os.path.join(skills, "old-name")), r.stdout)
        self.assertTrue(os.path.lexists(os.path.join(skills, "foreign")))
        self.assertTrue(os.path.isdir(os.path.join(skills, "own-real-dir")))
        self.assertTrue(os.path.exists(os.path.join(skills, "ckore-a", "SKILL.md")))

    def test_prunes_a_renamed_skill_whose_folder_kept_ignored_files(self):
        # git removes the tracked files of a renamed skill but leaves ignored ones such as __pycache__
        os.makedirs(os.path.join(self.repo, "skills", "old-name", "__pycache__"))
        self.link(os.path.join(self.repo, "skills", "old-name"), "old-name")

        r = sh(f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}"', self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

        self.assertFalse(os.path.lexists(os.path.join(self.claude, "skills", "old-name")), r.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-a", "SKILL.md")))


    def install(self, *args):
        r = sh(" ".join([f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}"']
                        + [f'"{self.bash_path(a)}"' if os.sep in a else a for a in args]), self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def make_overlay(self):
        ov = os.path.join(self.tmp, "overlay")
        for d in ("skills/ckore-private", "profiles", "ledger"):
            os.makedirs(os.path.join(ov, d))
        for rel, text in (("skills/ckore-private/SKILL.md", "---\nname: ckore-private\n---\n"),
                          ("profiles/work.md", "# work\n"), ("ledger/LESSONS.md", "# Lessons\n")):
            with open(os.path.join(ov, rel), "w") as f:
                f.write(text)
        return ov

    def test_overlay_links_skills_profiles_and_the_ledger(self):
        ov = self.make_overlay()
        self.install("--overlay", ov)
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-private", "SKILL.md")))
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-a", "SKILL.md")))
        with open(os.path.join(self.claude, "profiles", "work.md")) as f:
            self.assertEqual(f.read(), "# work\n")
        lessons = os.path.join(self.claude, "retro", "LESSONS.md")
        self.assertTrue(os.path.islink(lessons))
        with open(lessons) as f:
            self.assertEqual(f.read(), "# Lessons\n")

    def test_overlay_links_its_agent_definitions(self):
        ov = self.make_overlay()
        os.makedirs(os.path.join(ov, "agents"))
        with open(os.path.join(ov, "agents", "night-hat.md"), "w") as f:
            f.write("---\nname: night-hat\n---\n")
        self.install("--overlay", ov)
        agent = os.path.join(self.claude, "agents", "night-hat.md")
        self.assertTrue(os.path.islink(agent))
        with open(agent) as f:
            self.assertEqual(f.read(), "---\nname: night-hat\n---\n")

    def test_links_the_red_first_guard_hook_and_the_builder_agent(self):
        os.makedirs(os.path.join(self.repo, "hooks"))
        os.makedirs(os.path.join(self.repo, "agents"))
        with open(os.path.join(self.repo, "hooks", "red_first_guard.py"), "w") as f:
            f.write("# guard\n")
        with open(os.path.join(self.repo, "agents", "ckore-builder.md"), "w") as f:
            f.write("---\nname: ckore-builder\n---\n")
        self.install()
        hook = os.path.join(self.claude, "hooks", "red_first_guard.py")
        self.assertTrue(os.path.islink(hook))
        with open(hook) as f:
            self.assertEqual(f.read(), "# guard\n")
        self.assertTrue(os.path.exists(os.path.join(self.claude, "agents", "ckore-builder.md")))

    def test_rerun_without_overlay_keeps_overlay_links(self):
        ov = self.make_overlay()
        self.install("--overlay", ov)
        self.install()
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-private", "SKILL.md")))

    def test_overlay_prunes_its_own_renamed_skill(self):
        ov = self.make_overlay()
        os.makedirs(os.path.join(ov, "skills", "old-private"))
        self.link(os.path.join(ov, "skills", "old-private"), "old-private")
        shutil.rmtree(os.path.join(ov, "skills", "old-private"))
        self.install("--overlay", ov)
        self.assertFalse(os.path.lexists(os.path.join(self.claude, "skills", "old-private")))

    def test_overlay_never_replaces_a_real_ledger(self):
        ov = self.make_overlay()
        os.makedirs(os.path.join(self.claude, "retro"))
        with open(os.path.join(self.claude, "retro", "LESSONS.md"), "w") as f:
            f.write("mine\n")
        out = self.install("--overlay", ov)
        with open(os.path.join(self.claude, "retro", "LESSONS.md")) as f:
            self.assertEqual(f.read(), "mine\n", out)

    def test_relative_overlay_path_works(self):
        self.make_overlay()
        r = sh(f'cd "{self.bash_path(self.tmp)}" && bash repo/install.sh --overlay overlay', self.env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        link = os.path.join(self.claude, "skills", "ckore-private")
        self.assertTrue(os.path.exists(os.path.join(link, "SKILL.md")))
        self.assertTrue(os.path.isabs(os.readlink(link)) or os.readlink(link).startswith("/"))

    def test_missing_overlay_dir_fails(self):
        r = sh(f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}" --overlay '
               f'"{self.bash_path(os.path.join(self.tmp, "nowhere"))}"', self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.claude, "skills", "ckore-a")), r.stdout)

    def test_overlay_without_ledger(self):
        ov = self.make_overlay()
        shutil.rmtree(os.path.join(ov, "ledger"))
        self.install("--overlay", ov)
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-private", "SKILL.md")))
        self.assertFalse(os.path.lexists(os.path.join(self.claude, "retro", "LESSONS.md")))

    def test_identical_real_profile_and_ledger_become_links(self):
        # switch-over: the home copies were moved into the overlay, so the real files hold nothing new
        ov = self.make_overlay()
        os.makedirs(os.path.join(self.claude, "profiles"))
        os.makedirs(os.path.join(self.claude, "retro"))
        for rel, text in (("profiles/work.md", "# work\n"), ("retro/LESSONS.md", "# Lessons\n")):
            with open(os.path.join(self.claude, rel), "w") as f:
                f.write(text)
        self.install("--overlay", ov)
        self.assertTrue(os.path.islink(os.path.join(self.claude, "profiles", "work.md")))
        self.assertTrue(os.path.islink(os.path.join(self.claude, "retro", "LESSONS.md")))

    def test_file_reached_through_a_linked_folder_is_not_deleted(self):
        # ~/.claude/retro links to <overlay>/ledger, so dest and src are the same file: cmp says
        # identical, and removing dest would delete the ledger itself
        ov = self.make_overlay()
        r = sh(f'ln -s "{self.bash_path(os.path.join(ov, "ledger"))}" '
               f'"{self.bash_path(os.path.join(self.claude, "retro"))}"', self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.install("--overlay", ov)
        with open(os.path.join(ov, "ledger", "LESSONS.md")) as f:
            self.assertEqual(f.read(), "# Lessons\n")

    def test_differing_real_profile_is_kept_and_named(self):
        ov = self.make_overlay()
        os.makedirs(os.path.join(self.claude, "profiles"))
        with open(os.path.join(self.claude, "profiles", "work.md"), "w") as f:
            f.write("# newer local edit\n")
        out = self.install("--overlay", ov)
        dest = os.path.join(self.claude, "profiles", "work.md")
        self.assertFalse(os.path.islink(dest))
        with open(dest) as f:
            self.assertEqual(f.read(), "# newer local edit\n")
        self.assertIn("work.md", out)
        self.assertIn("differs", out)

    def test_overlay_path_is_recorded_for_the_leak_check(self):
        ov = self.make_overlay()
        self.install("--overlay", ov)
        with open(os.path.join(self.claude, "claude-workflow-overlay")) as f:
            self.assertEqual(f.read().strip(), self.bash_path(ov))

    def claude_calls(self):
        if not os.path.exists(self.claude_log):
            return []
        with open(self.claude_log) as f:
            return f.read().splitlines()

    def test_installs_the_modern_web_guidance_plugin(self):
        out = self.install()
        self.assertEqual(self.claude_calls(), ["plugin install modern-web-guidance@claude-plugins-official"])
        self.assertIn("plugin  modern-web-guidance", out)

    def test_plugin_already_installed_is_left_alone(self):
        os.makedirs(os.path.join(self.claude, "plugins", "cache", "claude-plugins-official", "modern-web-guidance"))
        out = self.install()
        self.assertEqual(self.claude_calls(), [])
        self.assertIn("plugin  modern-web-guidance (already installed)", out)

    def test_a_failed_plugin_install_prints_a_note_and_the_install_still_succeeds(self):
        self.env["CLAUDE_STUB_EXIT"] = "1"  # no network, or no such marketplace
        out = self.install()  # asserts exit code 0
        self.assertIn("note:", out)
        self.assertIn("claude plugin install modern-web-guidance@claude-plugins-official", out)
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-a", "SKILL.md")))

    # --codex: the same skills for OpenAI Codex

    def codex_repo(self):
        shutil.copytree(os.path.join(REPO, "codex"), os.path.join(self.repo, "codex"))
        for name in ("ckore-retro", "ckore-context-trim", "ckore-nightwatch", "ckore-night-council"):
            os.makedirs(os.path.join(self.repo, "skills", name))
            with open(os.path.join(self.repo, "skills", name, "SKILL.md"), "w") as f:
                f.write(f"---\nname: {name}\n---\n")
        with open(os.path.join(self.repo, "CLAUDE.md"), "w") as f:
            f.write("# Shared rules\n")
        self.env.pop("CODEX_HOME", None)
        self.home = os.path.join(self.tmp, "home")
        self.codex = os.path.join(self.home, ".codex")
        self.codex_skills = os.path.join(self.home, ".agents", "skills")

    def read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    def write(self, text, *parts):
        os.makedirs(os.path.dirname(os.path.join(*parts)), exist_ok=True)
        with open(os.path.join(*parts), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_without_the_codex_flag_nothing_is_written_for_codex(self):
        self.codex_repo()
        self.install()
        self.assertFalse(os.path.exists(self.codex))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".agents")))

    def test_codex_links_the_skills_except_the_claude_only_ones(self):
        self.codex_repo()
        self.install("--codex")
        self.assertEqual(sorted(os.listdir(self.codex_skills)), ["ckore-a", "ckore-codex-setup"])
        self.assertTrue(os.path.islink(os.path.join(self.codex_skills, "ckore-a")))
        self.assertTrue(os.path.exists(os.path.join(self.codex_skills, "ckore-a", "SKILL.md")))
        # Claude still gets all of its own, and not the Codex setup skill
        self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", "ckore-retro", "SKILL.md")))
        self.assertFalse(os.path.lexists(os.path.join(self.claude, "skills", "ckore-codex-setup")))

    def test_codex_links_overlay_skills_and_keeps_them_on_a_rerun(self):
        self.codex_repo()
        self.install("--codex", "--overlay", self.make_overlay())
        self.install("--codex")
        self.assertTrue(os.path.exists(os.path.join(self.codex_skills, "ckore-private", "SKILL.md")))

    def test_codex_agents_md_holds_the_rules_the_table_and_the_first_use_notice(self):
        self.codex_repo()
        self.install("--codex")
        text = self.read(self.codex, "AGENTS.md")
        self.assertIn("# Shared rules", text)
        self.assertIn("the strong model, `gpt-6.3-astra`", text)
        self.assertIn("the worker model, `gpt-6.2-sol`", text)
        self.assertIn("ask me to change the mapping", text)
        self.assertNotRegex(text, r"@(STRONG|WORKER|REPO)@")

    def test_codex_keeps_the_users_own_agents_md_text_and_reruns_are_identical(self):
        self.codex_repo()
        self.write("# Mine\n\nBe brief.\n", self.codex, "AGENTS.md")
        self.install("--codex")
        first = self.read(self.codex, "AGENTS.md")
        self.assertTrue(first.startswith("# Mine\n\nBe brief.\n"), first[:80])
        self.write(first + "\nAfter the block.\n", self.codex, "AGENTS.md")
        self.install("--codex")
        second = self.read(self.codex, "AGENTS.md")
        self.install("--codex")
        self.assertEqual(self.read(self.codex, "AGENTS.md"), second)
        self.assertEqual(second.count("# Shared rules"), 1)
        self.assertIn("After the block.", second)

    def test_codex_leaves_an_agents_md_with_a_broken_block_alone(self):
        self.codex_repo()
        broken = "<!-- claude-workflow:start -->\nhalf\n# Mine, below a lost end marker\n"
        self.write(broken, self.codex, "AGENTS.md")
        out = self.install("--codex")
        self.assertEqual(self.read(self.codex, "AGENTS.md"), broken)
        self.assertIn("skip    codex AGENTS.md", out)

    @unittest.skipIf(tomllib is None, "needs Python 3.11 for tomllib")
    def test_codex_agents_get_their_models_filled_in(self):
        self.codex_repo()
        self.install("--codex")
        models = {}
        for name in ("helper", "ckore-builder", "ckore-reviewer"):
            agent = tomllib.loads(self.read(self.codex, "agents", name + ".toml"))
            self.assertEqual(agent["name"], name)
            self.assertTrue(agent["developer_instructions"].strip())
            models[name] = agent["model"]
        self.assertEqual(models, {"helper": "gpt-6.2-sol", "ckore-builder": "gpt-6.2-sol",
                                  "ckore-reviewer": "gpt-6.3-astra"})

    def test_codex_never_replaces_the_users_own_agent_of_the_same_name(self):
        self.codex_repo()
        self.write('name = "helper"\n', self.codex, "agents", "helper.toml")
        out = self.install("--codex")
        self.assertEqual(self.read(self.codex, "agents", "helper.toml"), 'name = "helper"\n')
        self.assertIn("skip    codex agent helper", out)

    def test_codex_refreshes_agents_installed_under_the_repos_old_name(self):
        self.codex_repo()
        self.write("# Generated by claude-workflow install.sh --codex.\nold = true\n", self.codex, "agents", "helper.toml")
        out = self.install("--codex")
        self.assertNotIn("skip    codex agent helper", out)
        self.assertTrue(self.read(self.codex, "agents", "helper.toml").startswith("# Generated by ckore-workflow "))
        self.assertIn("codex   agent helper", self.install("--codex"))  # and its own new header on a rerun

    def test_codex_a_changed_and_confirmed_mapping_is_applied_and_kept(self):
        self.codex_repo()
        self.install("--codex")
        conf = "strong=my-big-model\r\nworker=my-small-model\r\nconfirmed=yes\r\n"  # saved by a Windows editor
        self.write(conf, self.codex, "ckore-models.conf")
        self.install("--codex")
        with open(os.path.join(self.codex, "ckore-models.conf"), newline="") as f:
            self.assertEqual(f.read(), conf)
        text = self.read(self.codex, "AGENTS.md")
        self.assertIn("the worker model, `my-small-model`", text)
        self.assertNotIn("ask me to change the mapping", text)
        self.assertIn('model = "my-big-model"', self.read(self.codex, "agents", "ckore-reviewer.toml"))

    def test_codex_a_mapping_without_a_usable_model_fails_and_names_the_file(self):
        self.codex_repo()
        self.write("strong=\nworker=ok-model\n", self.codex, "ckore-models.conf")
        r = sh(f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}" --codex', self.env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ckore-models.conf", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.codex, "AGENTS.md")))

    def test_codex_prints_the_models_and_config_lines_and_never_edits_config(self):
        self.codex_repo()
        self.write("# my config\n", self.codex, "config.toml")
        out = self.install("--codex")
        self.assertEqual(self.read(self.codex, "config.toml"), "# my config\n")
        for text in ("gpt-6.3-astra", "gpt-6.2-sol", "$ckore-codex-setup",
                     'project_doc_fallback_filenames = ["CLAUDE.md"]', "writable_roots"):
            self.assertIn(text, out)

    def test_codex_text_around_the_block_keeps_its_place_and_line_endings(self):
        self.codex_repo()
        self.install("--codex")
        path = os.path.join(self.codex, "AGENTS.md")
        block = self.read(path).strip("\n")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(("# Above\n\n" + block + "\n\n# Below\n").replace("\n", "\r\n"))
        with open(path, "rb") as f:
            before = f.read()
        self.install("--codex")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_codex_agents_md_linked_to_claude_md_is_left_alone(self):
        self.codex_repo()
        self.install()
        rules = os.path.join(self.claude, "CLAUDE.md")
        before = self.read(rules)
        os.makedirs(self.codex)
        r = sh(f'ln -s "{self.bash_path(rules)}" "{self.bash_path(os.path.join(self.codex, "AGENTS.md"))}"', self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.install("--codex")
        self.assertEqual(self.read(rules), before)
        self.assertIn("skip    codex AGENTS.md", out)

    def test_codex_a_skills_folder_shared_with_claude_keeps_the_claude_only_skills(self):
        self.codex_repo()
        os.makedirs(os.path.join(self.home, ".agents"))
        r = sh(f'ln -s "{self.bash_path(os.path.join(self.claude, "skills"))}" "{self.bash_path(self.codex_skills)}"',
               self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.install("--codex")
        for name in ("ckore-retro", "ckore-night-council", "ckore-a", "ckore-codex-setup"):
            self.assertTrue(os.path.exists(os.path.join(self.claude, "skills", name, "SKILL.md")), name)

    def test_codex_home_and_a_repo_path_with_an_ampersand_are_written_as_codex_can_open_them(self):
        self.codex_repo()
        moved = os.path.join(self.tmp, "R&D", "repo")
        os.makedirs(os.path.dirname(moved))
        os.rename(self.repo, moved)
        self.repo = moved
        self.env["CODEX_HOME"] = os.path.join(self.tmp, "codex-home")
        self.install("--codex")
        text = self.read(self.env["CODEX_HOME"], "AGENTS.md")
        self.assertIn(moved.replace(os.sep, "/"), text)
        self.assertIn(self.env["CODEX_HOME"].replace(os.sep, "/") + "/ckore-models.conf", text)
        self.assertNotIn("~/.codex", text)
        self.assertFalse(os.path.exists(self.codex))

    def test_unknown_argument_fails(self):
        r = sh(f'bash "{self.bash_path(os.path.join(self.repo, "install.sh"))}" --nope', self.env)
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
