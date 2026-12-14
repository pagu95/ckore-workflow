"""Turns a Playwright JSON run (+ optional verdict.json, meta.json) into proof.html and pr-proof.md.

Usage: python summarize.py <proof_dir>
Stdlib only. Files are read and written as UTF-8.
"""
import base64
import html as htmllib
import json
import os
import sys
from dataclasses import dataclass, field


@dataclass
class Step:
    title: str
    status: str
    screenshot: str = ""
    scenario: str = ""
    measured: list = field(default_factory=list)


@dataclass
class Scenario:
    title: str
    steps: list = field(default_factory=list)


@dataclass
class Run:
    scenarios: list = field(default_factory=list)
    created: list = field(default_factory=list)


def _read_json(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return json.loads(raw.decode("cp1252"))


def _created(att):
    body = att.get("body")
    if body is None and att.get("path") and os.path.exists(att["path"]):
        with open(att["path"], encoding="utf-8") as f:
            body = f.read()
    if body is None:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return json.loads(base64.b64decode(body).decode("utf-8"))


def _walk(suite, run, proof_dir):
    for sub in suite.get("suites", []):
        _walk(sub, run, proof_dir)
    for spec in suite.get("specs", []):
        for test in spec.get("tests", []):
            results = test.get("results", [])
            if not results:
                continue
            res = results[-1]
            shots = {}
            measured = {}
            for att in res.get("attachments", []):
                name = att.get("name", "")
                if name == "created":
                    item = _created(att)
                    if item:
                        run.created.append(item)
                elif name.startswith("measured: "):
                    item = _created(att)
                    if item:
                        measured.setdefault(name[len("measured: "):], []).append(
                            (str(item.get("label", "")), str(item.get("value", ""))))
                elif name.startswith("screenshot: "):
                    title = name[len("screenshot: "):]
                    if att.get("body"):
                        shots[title] = "data:image/png;base64," + att["body"]
                    elif att.get("path"):
                        shots[title] = os.path.join(proof_dir, att["path"])
            steps = [s for s in res.get("steps", []) if s.get("category", "test.step") == "test.step"]
            sc = Scenario(spec.get("title", ""))
            for s in steps:
                status = "failed" if s.get("error") else "passed"
                sc.steps.append(Step(s["title"], status, shots.get(s["title"], ""), sc.title,
                               measured.get(s["title"], [])))
            if res.get("status") not in ("passed", "skipped") and sc.steps \
                    and all(s.status == "passed" for s in sc.steps):
                sc.steps[-1].status = "failed"
            if res.get("status") not in ("passed", "skipped") and not sc.steps:
                msg = ((res.get("error") or {}).get("message") or "").strip()
                title = msg.splitlines()[0] if msg else "failed before its first step"
                sc.steps.append(Step(title, "failed", "", sc.title))
            run.scenarios.append(sc)


def load_run(proof_dir):
    run = Run()
    data = _read_json(os.path.join(proof_dir, "results.json"))
    for suite in data.get("suites", []):
        _walk(suite, run, proof_dir)
    return run


def _verdict_status(verdict, scenario, step):
    for v in (verdict or {}).get("steps", []):
        if v.get("scenario") == scenario and v.get("step") == step:
            return v.get("status", "missing")
    return "missing"


def _verdict_note(verdict, scenario, step):
    for v in (verdict or {}).get("steps", []):
        if v.get("scenario") == scenario and v.get("step") == step:
            return v.get("note") or ""
    return ""


def _ok(step_status, verdict_status):
    return step_status == "passed" and verdict_status == "proven"


def _unmatched(run, verdict):
    """Verdict entries that match no run step and are not proven: {scenario: [step titles]}."""
    known = {(sc.title, s.title) for sc in run.scenarios for s in sc.steps}
    out = {}
    for v in (verdict or {}).get("steps", []):
        key = (v.get("scenario"), v.get("step"))
        if key not in known and v.get("status") != "proven":
            out.setdefault(key[0] or "", []).append(key[1] or "")
    return out


def overall(run, verdict):
    steps = [(sc.title, s) for sc in run.scenarios for s in sc.steps]
    if any(s.status != "passed" for _, s in steps):
        return "Not proven"
    if verdict is None:
        return "Not checked"
    if _unmatched(run, verdict):
        return "Not proven"
    if all(_verdict_status(verdict, t, s.title) == "proven" for t, s in steps):
        return "Proven"
    return "Not proven"


def _mark_for(run, verdict):
    def mark(step):
        if verdict is None:
            return "✓" if step.status == "passed" else "✗"
        return "✓" if _ok(step.status, _verdict_status(verdict, step.scenario, step.title)) else "✗"
    return mark


def _image_uri(path):
    if path.startswith("data:"):
        return path
    if not path or not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")


_CSS = """
body{font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;color:#1f2328;background:#f6f8fa}
main{max-width:1100px;margin:0 auto;padding:20px 24px 48px}
header{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding-bottom:12px;border-bottom:1px solid #d0d7de}
.badge{font-size:20px;font-weight:600;margin:0;padding:4px 14px;border-radius:999px;color:#fff}
.badge.proven{background:#1a7f37}.badge.not-proven{background:#cf222e}.badge.not-checked{background:#6e7781}
.meta{color:#57606a}.counts{display:flex;gap:6px}.count{padding:1px 8px;border-radius:6px;background:#eaeef2;font-size:13px}
.report{margin-left:auto}
h2{font-size:16px;margin:22px 0 8px}
.step{display:flex;gap:14px;align-items:flex-start;padding:10px 12px;margin:0 0 6px;background:#fff;border:1px solid #d0d7de;border-radius:8px}
.step .body{flex:1;min-width:0}
.title{font-weight:600}.title.ok{color:#1a7f37}.title.bad{color:#cf222e}
.note{margin:4px 0 0;color:#57606a}.measured{margin:4px 0 0;font-family:ui-monospace,Consolas,monospace;font-size:13px}
.shot{flex:none}
.thumb{display:block;width:240px;border:1px solid #8c959f;border-radius:4px;background:#fff}
.noshot{flex:none;width:240px;padding:20px 0;text-align:center;color:#8c959f;border:1px dashed #8c959f;border-radius:4px;font-size:13px}
.shot .close{display:none}
.shot:target{position:fixed;inset:0;z-index:10;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.85)}
.shot:target .thumb{width:auto;max-width:95vw;max-height:92vh}
.shot:target .close{display:block;position:fixed;top:12px;right:20px;color:#fff;font-size:28px;text-decoration:none}
ul{margin:4px 0}
"""


def _row_status(step, verdict):
    if step.status != "passed":
        return "failed"
    if verdict is None:
        return "not checked"
    return _verdict_status(verdict, step.scenario, step.title)


def render_html(run, verdict, meta):
    e = htmllib.escape
    mark = _mark_for(run, verdict)
    verdict_text = overall(run, verdict)
    extra = _unmatched(run, verdict)
    statuses = [_row_status(s, verdict) for sc in run.scenarios for s in sc.steps]
    statuses += [_verdict_status(verdict, t, step) for t, steps in extra.items() for step in steps]
    kinds = ("proven", "unclear", "missing", "failed") if verdict is not None else ("not checked", "failed")
    counts = "".join('<span class="count">%d %s</span>' % (statuses.count(k), k) for k in kinds)
    meta_text = " · ".join(str(meta[k]) for k in ("ticket", "commit", "target", "date") if meta.get(k))
    out = ["<!doctype html>",
           '<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
           "<title>Proof %s</title><style>%s</style></head><body><main>" % (e(meta.get("ticket", "")), _CSS),
           "<header>",
           '<h1 class="badge %s">%s</h1>' % (verdict_text.lower().replace(" ", "-"), e(verdict_text)),
           '<span class="meta">%s</span>' % e(meta_text),
           '<span class="counts">%s</span>' % counts,
           # report/ holds the session's cookies, so it never leaves this machine; the link only works locally.
           '<span class="report"><a href="report/index.html">Full Playwright report, local only</a></span>',
           "</header>"]
    titles = [sc.title for sc in run.scenarios]
    shot_id = 0
    for title in titles + [t for t in extra if t not in titles]:
        out.append("<h2>%s</h2>" % e(title))
        for sc in run.scenarios:
            if sc.title != title:
                continue
            for s in sc.steps:
                m = mark(s)
                row = ['<div class="step"><div class="body">',
                       '<div class="title %s">%s %s</div>' % ("ok" if m == "✓" else "bad", m, e(s.title))]
                note = _verdict_note(verdict, s.scenario, s.title)
                if note:
                    row.append('<p class="note">Checker: %s</p>' % e(note))
                row += ['<p class="measured">%s: %s</p>' % (e(k), e(v)) for k, v in s.measured]
                row.append("</div>")
                uri = _image_uri(s.screenshot)
                if uri:
                    # Clicking the thumbnail targets its own wrapper, which CSS turns into a full-size overlay,
                    # so each image is embedded once.
                    shot_id += 1
                    row.append('<div class="shot" id="shot-%d"><a href="#shot-%d"><img class="thumb" src="%s" alt="%s">'
                               '</a><a class="close" href="#">×</a></div>' % (shot_id, shot_id, uri, e(s.title)))
                else:
                    row.append('<div class="noshot">no screenshot</div>')
                row.append("</div>")
                out.append("".join(row))
        out += ['<div class="step"><div class="body"><div class="title bad">✗ %s</div></div>'
                '<div class="noshot">no screenshot</div></div>' % e(step) for step in extra.get(title, [])]
    if run.created:
        out.append("<h2>Test data created</h2><ul>")
        out += ["<li>%s: %s</li>" % (e(str(c.get("kind", ""))), e(str(c.get("name", "")))) for c in run.created]
        out.append("</ul>")
    out.append("</main></body></html>")
    return "\n".join(out)


def render_pr(run, verdict, meta):
    mark = _mark_for(run, verdict)
    lines = ["## Proof: %s" % overall(run, verdict), ""]
    extra = _unmatched(run, verdict)
    titles = [sc.title for sc in run.scenarios]
    for title in titles + [t for t in extra if t not in titles]:
        lines.append("**%s**" % title)
        for sc in run.scenarios:
            if sc.title == title:
                for s in sc.steps:
                    lines.append("- %s %s" % (mark(s), s.title))
                    lines += ["  - %s: %s" % (k, v) for k, v in s.measured]
        lines += ["- ✗ %s" % step for step in extra.get(title, [])]
        lines.append("")
    lines.append("Commit: %s" % meta.get("commit", ""))
    lines.append("Target: %s (%s)" % (meta.get("base_url", ""), meta.get("target", "")))
    if run.created:
        lines += ["", "### Test data created"]
        lines += ["- %s: %s" % (c.get("kind", ""), c.get("name", "")) for c in run.created]
    if meta.get("page_url"):
        lines += ["", "Full proof page: %s (private: share it with reviewers first)" % meta["page_url"]]
    return "\n".join(lines) + "\n"


def main(argv):
    d = argv[0]
    run = load_run(d)
    vp, mp = os.path.join(d, "verdict.json"), os.path.join(d, "meta.json")
    verdict = _read_json(vp) if os.path.exists(vp) else None
    meta = _read_json(mp) if os.path.exists(mp) else {}
    for name, text in (("proof.html", render_html(run, verdict, meta)), ("pr-proof.md", render_pr(run, verdict, meta))):
        with open(os.path.join(d, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(overall(run, verdict))


if __name__ == "__main__":
    main(sys.argv[1:])
