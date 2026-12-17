"""ckore-prove/featuremap.py reads a feature map folder and lists the features a change touches, so
`ckore-prove` step 1 offers their kept scenarios and step 4 reuses their drivers instead of redrafting.

Run: python -I -m unittest discover tests
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "skills", "ckore-prove"))
import featuremap  # noqa: E402

MENU = """# Admin menu editor

## How to get to it
Admin sidebar → Menu.

## Code
- `src/app/admin/menu/**`
- `src/app/shared/price.pipe.ts`

## Scenarios
- Given a signed-in admin on the menu page
- When they rename an item
- Then the new name shows in the list
- Given a signed-in admin on the menu page
- When they hide an item
- Then the public menu no longer shows it

## Driver
`drivers/admin-menu.spec.ts`

## Gotchas
The list re-sorts after a save.
"""

CHECKOUT = """# Checkout

## Code
- src/app/checkout/*.ts

## Scenarios
- Given a cart with one item
- When the guest pays
- Then the order page shows

## Driver
none yet
"""


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = featuremap.main(list(argv))
    return code, out.getvalue()


class FeatureMap(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="feature map ")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.map = os.path.join(self.root, "map")
        os.makedirs(os.path.join(self.map, "drivers"))
        self.write("README.md", "- Admin menu editor — sidebar → Menu\n- Checkout — cart → Pay\n")
        self.write("admin-menu.md", MENU)
        self.write("checkout.md", CHECKOUT)
        self.write("drivers/admin-menu.spec.ts", "// kept spec\n")

    def write(self, rel, text):
        with open(os.path.join(self.map, rel), "w", encoding="utf-8") as f:
            f.write(text)

    def test_parses_a_feature_file(self):
        feat = featuremap.read_feature(os.path.join(self.map, "admin-menu.md"))
        self.assertEqual(feat["name"], "Admin menu editor")
        self.assertEqual(feat["code"], ["src/app/admin/menu/**", "src/app/shared/price.pipe.ts"])
        self.assertEqual(feat["scenarios"], 2)
        self.assertEqual(feat["driver"], "drivers/admin-menu.spec.ts")

    def test_changed_path_picks_only_the_matching_feature(self):
        code, out = run(self.map, "src/app/admin/menu/edit/edit.component.ts")
        self.assertEqual(code, 0)
        self.assertIn("Admin menu editor", out)
        self.assertIn("2 scenarios", out)
        self.assertIn("drivers/admin-menu.spec.ts", out)
        self.assertNotIn("Checkout", out)

    def test_windows_paths_match(self):
        _, out = run(self.map, r".\src\app\shared\price.pipe.ts")
        self.assertIn("Admin menu editor", out)

    def test_single_star_stays_in_one_folder(self):
        _, out = run(self.map, "src/app/checkout/deep/pay.ts")
        self.assertEqual(out, "")
        _, out = run(self.map, "src/app/checkout/pay.ts")
        self.assertIn("Checkout", out)

    def test_feature_without_driver_says_so(self):
        _, out = run(self.map, "src/app/checkout/pay.ts")
        self.assertIn("no driver", out)

    def test_driver_named_but_missing_says_so(self):
        os.remove(os.path.join(self.map, "drivers", "admin-menu.spec.ts"))
        _, out = run(self.map, "src/app/admin/menu/x.ts")
        self.assertIn("driver missing", out)

    def test_no_paths_lists_every_feature_but_not_the_readme(self):
        _, out = run(self.map)
        self.assertIn("Admin menu editor", out)
        self.assertIn("Checkout", out)
        self.assertNotIn("README", out)

    def test_missing_map_prints_nothing(self):
        code, out = run(os.path.join(self.root, "nope"), "src/a.ts")
        self.assertEqual((code, out), (0, ""))

    def test_missing_map_skips_git_even_with_a_bad_base(self):
        os.chdir(self.root)
        self.addCleanup(os.chdir, REPO)
        code, out = run(os.path.join(self.root, "nope"), "--base", "nosuchref")
        self.assertEqual((code, out), (0, ""))

    def repo(self):
        repo = os.path.join(self.root, "repo")
        os.makedirs(os.path.join(repo, "src", "app", "checkout"))
        os.makedirs(os.path.join(repo, "src", "app", "admin", "menu"))

        def git(*args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                            "-c", "commit.gpgsign=false", *args], cwd=repo, check=True,
                           capture_output=True, stdin=subprocess.DEVNULL)

        git("init", "-q", "-b", "main")
        with open(os.path.join(repo, "README.md"), "w") as f:
            f.write("x\n")
        git("add", ".")
        git("commit", "-q", "-m", "base")
        git("checkout", "-q", "-b", "work")
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        return repo, git

    def touch(self, *parts):
        with open(os.path.join(*parts), "w", encoding="utf-8") as f:
            f.write("x\n")

    def test_base_reads_the_branch_diff(self):
        repo, git = self.repo()
        self.touch(repo, "src", "app", "checkout", "pay.ts")
        git("add", ".")
        git("commit", "-q", "-m", "work")
        os.chdir(repo)
        _, out = run(self.map, "--base", "main")
        self.assertIn("Checkout", out)
        self.assertNotIn("Admin menu editor", out)

    def test_base_sees_untracked_and_odd_names_from_a_subfolder(self):
        repo, _ = self.repo()
        self.touch(repo, "src", "app", "admin", "menu", "café.ts")
        os.chdir(os.path.join(repo, "src"))
        _, out = run(self.map, "--base", "main")
        self.assertIn("Admin menu editor", out)

    def test_base_sees_uncommitted_edits(self):
        repo, git = self.repo()
        self.touch(repo, "src", "app", "checkout", "pay.ts")
        git("add", ".")
        os.chdir(repo)
        _, out = run(self.map, "--base", "main")
        self.assertIn("Checkout", out)

    def test_bad_base_says_what_git_said(self):
        repo, _ = self.repo()
        os.chdir(repo)
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = run(self.map, "--base", "nosuchref")
        self.assertEqual(code, 2)
        self.assertIn("nosuchref", err.getvalue())

    def test_base_without_ref_is_a_usage_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = run(self.map, "--base")
        self.assertEqual(code, 2)
        self.assertIn("--base", err.getvalue())


if __name__ == "__main__":
    unittest.main()
