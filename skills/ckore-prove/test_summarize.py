"""Pure parts of summarize.py: reading a Playwright JSON run, the overall verdict, proof.html and pr-proof.md.

Run: python -I -m unittest discover -s skills/ckore-prove -p "test_*.py"
"""
import base64
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAHnOcQAAAAABJRU5ErkJggg=="
)
META = {"ticket": "T-1", "commit": "abc1234", "target": "staging", "base_url": "https://staging.example.test",
        "date": "2026-12-14"}

spec = importlib.util.spec_from_file_location("summarize", os.path.join(HERE, "summarize.py"))
summarize = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summarize)


def verdict(*statuses, scenario="Adjust stock", steps=None):
    steps = steps or ["Given a book \"Βιβλίο\" exists", "Then \"Βιβλίο\" / stock = 5"]
    return {"steps": [{"scenario": scenario, "step": s, "status": st, "note": ""} for s, st in zip(steps, statuses)]}


class Base(unittest.TestCase):
    def proof(self, kind="pass"):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        shutil.copy(os.path.join(HERE, "fixtures", kind, "results.json"), d)
        for n in ("shot1.png", "shot2.png"):
            with open(os.path.join(d, n), "wb") as f:
                f.write(PNG)
        return d


class Overall(Base):
    def test_all_passed_and_proven(self):
        run = summarize.load_run(self.proof())
        self.assertEqual(summarize.overall(run, verdict("proven", "proven")), "Proven")

    def test_failed_step_is_not_proven_even_if_verdict_says_proven(self):
        run = summarize.load_run(self.proof("fail"))
        v = verdict("proven", "proven", steps=["Given a book exists", "Then stock = 5"])
        self.assertEqual(summarize.overall(run, v), "Not proven")

    def test_no_verdict_is_not_checked(self):
        run = summarize.load_run(self.proof())
        self.assertEqual(summarize.overall(run, None), "Not checked")

    def test_one_unclear_is_not_proven(self):
        run = summarize.load_run(self.proof())
        self.assertEqual(summarize.overall(run, verdict("proven", "unclear")), "Not proven")


class NoStepFailure(Base):
    def proof_with(self, results):
        d = self.proof()
        data = json.load(open(os.path.join(d, "results.json"), encoding="utf-8"))
        data["suites"][0]["suites"][0]["specs"][0]["tests"][0]["results"][0].update(results)
        with open(os.path.join(d, "results.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        return d

    def test_failure_before_first_step_is_not_proven_with_cross(self):
        d = self.proof_with({"status": "failed", "steps": [], "attachments": [],
                             "error": {"message": "Timeout in beforeEach\nmore detail"}})
        run = summarize.load_run(d)
        self.assertEqual(summarize.overall(run, None), "Not proven")
        pr = summarize.render_pr(run, None, META)
        self.assertIn("- ✗ Timeout in beforeEach", pr)
        self.assertNotIn("more detail", pr)
        self.assertIn("✗ Timeout in beforeEach", summarize.render_html(run, None, META))

    def test_failure_before_first_step_without_message(self):
        d = self.proof_with({"status": "timedOut", "steps": [], "attachments": []})
        pr = summarize.render_pr(summarize.load_run(d), None, META)
        self.assertIn("- ✗ failed before its first step", pr)

    def test_zero_step_passed_run_is_unchanged(self):
        d = self.proof_with({"status": "passed", "steps": [], "attachments": []})
        self.assertEqual(summarize.overall(summarize.load_run(d), None), "Not checked")


class UnmatchedVerdict(Base):
    def test_missing_verdict_entry_is_not_proven_and_listed(self):
        run = summarize.load_run(self.proof())
        v = verdict("proven", "proven")
        v["steps"].append({"scenario": "Adjust stock", "step": "Then the audit log shows it",
                           "status": "missing", "note": ""})
        self.assertEqual(summarize.overall(run, v), "Not proven")
        pr = summarize.render_pr(run, v, META)
        self.assertIn("- ✗ Then the audit log shows it", pr)
        self.assertEqual(pr.count("✓"), 2)
        self.assertIn("✗ Then the audit log shows it", summarize.render_html(run, v, META))

    def test_proven_entry_with_no_step_does_not_count(self):
        run = summarize.load_run(self.proof())
        v = verdict("proven", "proven")
        v["steps"].append({"scenario": "Other", "step": "x", "status": "proven", "note": ""})
        self.assertEqual(summarize.overall(run, v), "Proven")


class VerdictEncoding(Base):
    def test_cp1252_verdict_loads_and_matches_step(self):
        title = "Given the landing at 1440×900"
        run = summarize.Run(scenarios=[summarize.Scenario("Landing", [summarize.Step(title, "passed", "", "Landing")])])
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "verdict.json")
        with open(path, "wb") as f:
            f.write(json.dumps(verdict("proven", scenario="Landing", steps=[title]), ensure_ascii=False).encode("cp1252"))
        v = summarize._read_json(path)
        self.assertEqual(v["steps"][0]["step"], title)
        self.assertEqual(summarize.overall(run, v), "Proven")

    def test_utf8_bom_verdict_loads(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, "verdict.json")
        with open(path, "wb") as f:
            f.write(b"\xef\xbb\xbf" + json.dumps({"a": "×"}, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(summarize._read_json(path), {"a": "×"})


class Loading(Base):
    def test_nested_suites_steps_and_created_items(self):
        run = summarize.load_run(self.proof())
        sc = run.scenarios[0]
        self.assertEqual(sc.title, "Adjust stock")
        self.assertEqual([(s.title, s.status) for s in sc.steps],
                         [('Given a book "Βιβλίο" exists', "passed"), ('Then "Βιβλίο" / stock = 5', "passed")])
        self.assertTrue(sc.steps[0].screenshot.endswith("shot1.png"))
        self.assertEqual(run.created, [{"kind": "book", "name": "Test book 1"}])

    def test_failed_step_status(self):
        run = summarize.load_run(self.proof("fail"))
        self.assertEqual([s.status for s in run.scenarios[0].steps], ["passed", "failed"])

    def test_created_body_may_be_base64(self):
        d = self.proof()
        data = json.load(open(os.path.join(d, "results.json"), encoding="utf-8"))
        att = data["suites"][0]["suites"][0]["specs"][0]["tests"][0]["results"][0]["attachments"][2]
        att["body"] = base64.b64encode(json.dumps({"kind": "book", "name": "Βιβλίο 2"}).encode()).decode()
        with open(os.path.join(d, "results.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual(summarize.load_run(d).created, [{"kind": "book", "name": "Βιβλίο 2"}])


class Measured(Base):
    STEP = 'Then "Βιβλίο" / stock = 5'

    def proof_measured(self):
        d = self.proof()
        data = json.load(open(os.path.join(d, "results.json"), encoding="utf-8"))
        atts = data["suites"][0]["suites"][0]["specs"][0]["tests"][0]["results"][0]["attachments"]
        atts.append({"name": "measured: " + self.STEP, "contentType": "application/json",
                     "body": base64.b64encode(json.dumps({"label": "padding <x>", "value": "45px"}).encode()).decode()})
        atts.append({"name": "measured: " + self.STEP, "contentType": "application/json",
                     "body": json.dumps({"label": "cards", "value": 3})})
        with open(os.path.join(d, "results.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        return d

    def test_measured_values_are_collected_per_step(self):
        run = summarize.load_run(self.proof_measured())
        steps = run.scenarios[0].steps
        self.assertEqual(steps[0].measured, [])
        self.assertEqual(steps[1].measured, [("padding <x>", "45px"), ("cards", "3")])

    def test_measured_values_render_in_html_escaped_and_in_pr(self):
        run = summarize.load_run(self.proof_measured())
        self.assertIn("padding &lt;x&gt;: 45px", summarize.render_html(run, None, META))
        pr = summarize.render_pr(run, None, META)
        self.assertIn("- ✓ " + self.STEP + "\n  - padding <x>: 45px\n  - cards: 3\n", pr)


class Rendering(Base):
    def test_pr_checklist_and_test_data(self):
        run = summarize.load_run(self.proof())
        pr = summarize.render_pr(run, verdict("proven", "proven"), META)
        self.assertIn("Proven", pr)
        self.assertEqual(pr.count("✓"), 2)
        self.assertNotIn("✗", pr)
        self.assertIn("abc1234", pr)
        self.assertIn("https://staging.example.test", pr)
        self.assertIn("Test data created", pr)
        self.assertIn("Test book 1", pr)

    def test_failed_step_shows_cross(self):
        run = summarize.load_run(self.proof("fail"))
        v = verdict("proven", "proven", steps=["Given a book exists", "Then stock = 5"])
        pr = summarize.render_pr(run, v, META)
        self.assertIn("Not proven", pr)
        self.assertEqual(pr.count("✗"), 1)
        self.assertEqual(pr.count("✓"), 1)

    def test_share_line_only_with_page_url(self):
        run = summarize.load_run(self.proof())
        v = verdict("proven", "proven")
        self.assertNotIn("share", summarize.render_pr(run, v, META).lower())
        pr = summarize.render_pr(run, v, dict(META, page_url="https://pages.example.test/p1"))
        self.assertIn("https://pages.example.test/p1", pr)
        self.assertIn("share", pr.lower())

    def test_html_embeds_screenshot_and_escapes_title(self):
        run = summarize.load_run(self.proof())
        html = summarize.render_html(run, verdict("proven", "proven"), META)
        self.assertIn("data:image/png;base64,", html)
        self.assertIn("Then &quot;Βιβλίο&quot; / stock = 5", html)
        self.assertNotIn("<script", html)
        self.assertLess(html.index("Proven"), html.index("Adjust stock"))

    def test_html_embeds_inline_body_screenshot(self):
        d = self.proof()
        data = json.load(open(os.path.join(d, "results.json"), encoding="utf-8"))
        atts = data["suites"][0]["suites"][0]["specs"][0]["tests"][0]["results"][0]["attachments"]
        for att in atts:
            if att.get("name", "").startswith("screenshot: "):
                att.pop("path", None)
                att["contentType"] = "image/png"
                att["body"] = base64.b64encode(PNG).decode()
        with open(os.path.join(d, "results.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        for n in ("shot1.png", "shot2.png"):
            os.remove(os.path.join(d, n))
        html = summarize.render_html(summarize.load_run(d), verdict("proven", "proven"), META)
        self.assertIn("data:image/png;base64," + base64.b64encode(PNG).decode(), html)

    def test_cli_writes_both_files_as_utf8(self):
        d = self.proof()
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(META, f)
        with open(os.path.join(d, "verdict.json"), "w", encoding="utf-8") as f:
            json.dump(verdict("proven", "proven"), f)
        summarize.main([d])
        with open(os.path.join(d, "pr-proof.md"), encoding="utf-8") as f:
            self.assertIn("Βιβλίο", f.read())
        with open(os.path.join(d, "proof.html"), encoding="utf-8") as f:
            self.assertIn("Βιβλίο", f.read())


class ReportLinkAndNotes(Base):
    def test_html_links_the_local_report_right_under_the_verdict(self):
        html = summarize.render_html(summarize.load_run(self.proof()), verdict("proven", "proven"), META)
        link = '<a href="report/index.html">Full Playwright report, local only</a>'
        self.assertIn(link, html)
        self.assertLess(html.index('class="badge'), html.index(link))
        self.assertLess(html.index(link), html.index("<h2>"))

    def test_checker_note_shows_under_its_step_escaped(self):
        run = summarize.load_run(self.proof())
        v = verdict("proven", "unclear")
        v["steps"][1]["note"] = "Blank page <no> stock shown"
        html = summarize.render_html(run, v, META)
        title = html.index(summarize.htmllib.escape("Then \"Βιβλίο\" / stock = 5"))
        note = html.index("Blank page &lt;no&gt; stock shown")
        self.assertLess(title, note)

    def test_no_note_paragraph_when_note_is_empty(self):
        html = summarize.render_html(summarize.load_run(self.proof()), verdict("proven", "proven"), META)
        self.assertNotIn('class="note"', html)


class Layout(Base):
    def html(self, v, kind="pass"):
        return summarize.render_html(summarize.load_run(self.proof(kind)), v, META)

    def test_badge_colour_follows_the_verdict(self):
        self.assertIn('class="badge proven">Proven<', self.html(verdict("proven", "proven")))
        self.assertIn('class="badge not-proven">Not proven<', self.html(verdict("proven", "unclear")))
        self.assertIn('class="badge not-checked">Not checked<', self.html(None))

    def test_header_has_meta_and_counts(self):
        html = self.html(verdict("proven", "unclear"))
        header = html[:html.index("<h2>")]
        for value in ("T-1", "abc1234", "staging", "2026-12-14", "1 proven", "1 unclear", "0 missing", "0 failed"):
            self.assertIn(value, header)

    def test_counts_include_failed_steps_and_checker_missing_lines(self):
        run = summarize.load_run(self.proof("fail"))
        v = verdict("proven", "proven", steps=["Given a book exists", "Then stock = 5"])
        v["steps"].append({"scenario": "Adjust stock", "step": "Then the log shows it", "status": "missing", "note": ""})
        html = summarize.render_html(run, v, META)
        self.assertIn("1 failed", html)
        self.assertIn("1 missing", html)

    def test_step_rows_have_a_bordered_thumbnail_that_opens_full_size_without_a_second_copy(self):
        html = self.html(verdict("proven", "proven"))
        uri = "data:image/png;base64," + base64.b64encode(PNG).decode()
        self.assertEqual(html.count(uri), 2)  # two steps, one embed each
        self.assertIn('class="thumb"', html)
        self.assertIn(":target", html)
        self.assertIn('href="#shot-1"', html)
        self.assertIn('id="shot-1"', html)
        self.assertRegex(html, r"\.thumb[^}]*border")
        self.assertNotIn("<script", html)

    def test_checklist_rows_come_before_any_full_size_section(self):
        html = self.html(verdict("proven", "proven"))
        self.assertLess(html.index("<h2>"), html.index('class="thumb"'))
        self.assertLess(html.index('class="step'), html.index('class="thumb"'))

    def test_step_without_screenshot_says_so(self):
        run = summarize.Run(scenarios=[summarize.Scenario("S", [summarize.Step("Given x", "passed", "", "S")])])
        self.assertIn("no screenshot", summarize.render_html(run, None, META))

    def test_test_data_is_at_the_bottom(self):
        html = self.html(verdict("proven", "proven"))
        self.assertLess(html.rindex('class="step'), html.index("Test data created"))


if __name__ == "__main__":
    unittest.main()
