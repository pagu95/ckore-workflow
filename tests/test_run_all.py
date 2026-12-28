"""tests/run_all.py runs every tracked test file, for the pre-push hook and for CI. Each test here drives it
in a throwaway repo with its own small test files.

Run: python -I -m unittest discover tests
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSING = "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
FAILING = "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self):\n        self.fail('broken on purpose')\n"


class RunAllCase(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = os.path.join(self.tmp, "repo")
        # The hook itself runs with GIT_DIR and friends set; these repos must not inherit them.
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.write("tests/run_all.py", self.read_real("tests", "run_all.py"))
        self.write("tests/test_good.py", PASSING)

    def read_real(self, *parts):
        with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
            return f.read()

    def git(self, *args, check=True):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                            "-c", "commit.gpgsign=false", *args],
                           cwd=self.repo, env=self.env, capture_output=True, text=True)
        if check:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def write(self, rel, text):
        path = os.path.join(self.repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        self.git("add", rel)

    def commit(self, message="work"):
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def run_all(self, *args, stdin="", env=None):
        r = subprocess.run([sys.executable, "-I", os.path.join("tests", "run_all.py"), *args],
                           cwd=self.repo, env=env or self.env, input=stdin, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class RunsEveryTestFile(RunAllCase):
    def test_passes_when_every_file_passes(self):
        code, out = self.run_all()
        self.assertEqual(code, 0, out)

    def test_a_failing_file_in_any_folder_fails_the_run_and_shows_why(self):
        self.write("skills/thing/test_deep.py", FAILING)
        code, out = self.run_all()
        self.assertEqual(code, 1, out)
        self.assertIn("skills/thing/test_deep.py", out)
        self.assertIn("broken on purpose", out)

    def test_a_file_that_runs_no_tests_fails(self):
        self.write("tests/test_empty.py", "import unittest\n")
        code, out = self.run_all()
        self.assertEqual(code, 1, out)
        self.assertIn("tests/test_empty.py", out)

    @unittest.skipIf(shutil.which("node") is None, "needs node")
    def test_a_failing_node_test_fails_the_run(self):
        self.write("skills/thing/test_x.mjs",
                   "import test from 'node:test';\ntest('x', () => { throw new Error('node broke') });\n")
        code, out = self.run_all()
        self.assertEqual(code, 1, out)
        self.assertIn("node broke", out)

    def test_skipped_tests_are_counted_on_the_line(self):
        self.write("tests/test_skips.py", "import unittest\nclass T(unittest.TestCase):\n"
                   "    def test_x(self):\n        self.skipTest('no overlay')\n")
        code, out = self.run_all()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"tests/test_skips\.py \(1 skipped\)")
        self.assertRegex(out, r"(?m)tests/test_good\.py$")

    def test_a_split_file_still_runs_every_one_of_its_tests(self):
        names = [f"test_{i}" for i in range(9)] + ["test_last"]
        body = "".join(f"    def {n}(self):\n        open({n!r}, 'w').close()\n" for n in names)
        self.write("tests/test_install.py", "import unittest\nclass T(unittest.TestCase):\n" + body)
        code, out = self.run_all()
        self.assertEqual(code, 0, out)
        self.assertEqual([n for n in names if not os.path.exists(os.path.join(self.repo, n))], [])

    def test_tests_do_not_see_the_git_dir_a_hook_sets(self):
        # Otherwise a test's `git init` or `git commit` in a temp folder would hit the real repo.
        self.write("tests/test_env.py", "import os, unittest\nclass T(unittest.TestCase):\n"
                   "    def test_env(self):\n        self.assertNotIn('GIT_DIR', os.environ)\n")
        code, out = self.run_all(env=dict(self.env, GIT_DIR=os.path.join(self.repo, ".git")))
        self.assertEqual(code, 0, out)


class PrePush(RunAllCase):
    """A real `git push` to a bare repo, through .githooks/pre-push. The failing test_install.py shows
    whether the slow file ran."""

    def setUp(self):
        super().setUp()
        self.write(".githooks/pre-push", self.read_real(".githooks", "pre-push"))
        self.git("update-index", "--chmod=+x", ".githooks/pre-push")
        os.chmod(os.path.join(self.repo, ".githooks", "pre-push"), 0o755)
        self.write("tests/test_install.py", FAILING)
        self.write("install.sh", "echo 1\n")
        self.commit("base")
        remote = os.path.join(self.tmp, "remote.git")
        self.git("init", "-q", "--bare", remote)
        self.git("remote", "add", "origin", remote)
        self.git("push", "-q", "origin", "main")  # before the hook is on
        self.git("config", "core.hooksPath", ".githooks")
        self.git("switch", "-q", "-c", "work")

    def push(self, *args):
        r = self.git("push", "origin", *(args or ("work",)), check=False)
        return r.returncode, r.stdout + r.stderr

    def on_remote(self, branch="work"):
        return self.git("ls-remote", "origin", "refs/heads/" + branch).stdout.split("\t")[0]

    def test_a_push_that_leaves_the_installer_alone_skips_its_slow_tests(self):
        self.write("README.md", "hi\n")
        sha = self.commit()
        code, out = self.push()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.on_remote(), sha)
        self.assertIn("tests/test_good.py", out)
        self.assertIn("skip  tests/test_install.py", out)

    def test_a_failing_test_stops_the_push(self):
        self.write("tests/test_bad.py", FAILING)
        self.commit()
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertIn("broken on purpose", out)
        self.assertEqual(self.on_remote(), "")

    def test_an_installer_change_runs_the_slow_tests(self):
        self.write("install.sh", "echo 2\n")
        self.commit()
        self.write("README.md", "hi\n")  # the installer change is in an earlier commit of the same push
        self.commit()
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertIn("tests/test_install.py", out)

    def test_moving_an_installer_file_away_runs_the_slow_tests(self):
        self.write("codex/TOOLS.md", "a table\n" * 20)
        self.commit()
        self.git("push", "-q", "--no-verify", "origin", "work")
        os.makedirs(os.path.join(self.repo, "skills"))
        self.git("mv", "codex/TOOLS.md", "skills/TOOLS.md")
        self.commit()
        code, out = self.push()
        self.assertNotEqual(code, 0, out)
        self.assertIn("tests/test_install.py", out)

    def test_an_annotated_tag_of_what_is_checked_out_gets_no_warning(self):
        self.commit_readme()
        self.git("tag", "-a", "v1", "-m", "v1")
        code, out = self.push("v1")
        self.assertEqual(code, 0, out)
        self.assertNotIn("warning", out)

    def test_an_untracked_file_beside_the_code_gets_a_warning(self):
        sha = self.commit_readme()
        refs = f"refs/heads/work {sha} refs/heads/work {sha}\n"
        self.write("notes/idea.md", "x")
        self.git("rm", "-q", "--cached", "notes/idea.md")
        self.assertNotIn("warning", self.run_all("--pre-push", stdin=refs)[1])
        self.write("tests/helper.py", "x = 1\n")
        self.git("rm", "-q", "--cached", "tests/helper.py")
        self.assertIn("warning: uncommitted", self.run_all("--pre-push", stdin=refs)[1])

    def test_a_second_push_looks_only_at_what_is_new(self):
        self.write("install.sh", "echo 2\n")
        self.commit()
        self.git("push", "-q", "--no-verify", "origin", "work")
        self.write("README.md", "hi\n")
        self.commit()
        code, out = self.push()
        self.assertEqual(code, 0, out)

    def test_an_unknown_remote_commit_runs_everything(self):
        sha = self.commit_readme()
        code, out = self.run_all("--pre-push", stdin=f"refs/heads/work {sha} refs/heads/work {'1' * 40}\n")
        self.assertEqual(code, 1, out)
        self.assertIn("tests/test_install.py", out)

    def test_deleting_a_remote_branch_runs_no_tests(self):
        self.write("tests/test_bad.py", FAILING)
        self.commit()
        self.git("push", "-q", "--no-verify", "origin", "work")
        code, out = self.push("--delete", "work")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.on_remote(), "")

    def test_uncommitted_changes_get_a_warning(self):
        self.commit_readme()
        self.assertNotIn("warning: uncommitted", self.push()[1])
        self.write("README.md", "changed\n")
        sha = self.git("rev-parse", "HEAD").stdout.strip()
        code, out = self.run_all("--pre-push", stdin=f"refs/heads/work {sha} refs/heads/work {sha}\n")
        self.assertEqual(code, 0, out)
        self.assertIn("warning: uncommitted", out)

    def test_pushing_a_branch_that_is_not_checked_out_gets_a_warning(self):
        self.commit_readme()
        self.git("switch", "-q", "main")
        code, out = self.push()
        self.assertEqual(code, 0, out)
        self.assertIn("warning: work isn't checked out", out)

    def commit_readme(self):
        self.write("README.md", "hi\n")
        return self.commit()


if __name__ == "__main__":
    unittest.main()
