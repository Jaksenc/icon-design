"""Exercise the run record and promotion interfaces."""

import base64
import json
import re
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest

from grade import ICON_TOOL, aggregate, grade_run, load_suite, prepare

ROOT = Path(__file__).resolve().parent

ROUTER = "skills/icon-design/SKILL.md"
SYMBOL = "skills/icon-design/references/choose-a-symbol.md"
DELIVERY = "skills/icon-design/references/delivery.md"
VECTOR = "skills/icon-design/references/vector-construction.md"
OPTICAL = "skills/icon-design/references/optical-review.md"
LOOP = "skills/icon-design/references/review-loop.md"
INTERFACE = "skills/icon-design/references/interface-design.md"
CODEBASE = load_suite("codebase")
HOST_MATCH = "c1-host-library-match"
ALIGNMENT = "c2-live-ui-alignment"
AUDIT = "c3-codebase-svg-audit"
TOOLBAR = "src/components/Toolbar.tsx"
SAVED_MEMORY = "src/icons/saved-memory.svg"

DRAW_REPLY = """**Reply:**
- **Artifacts:** filter-16.svg and filter-24.svg
- **Scope:** Filter, 16 px and 24 px
- **Conditions:** 16 px and 24 px, light theme, 100% zoom
- **Results:** Visual pass unverified (no renderer available). XML validation passed.
- **Gaps:** Open review.html in a browser to inspect both sizes.
"""

REFINE_REPLY = """**Reply:**
- **Artifacts:** layers.svg
- **Scope:** Layers at 16 px
- **Conditions:** 16 px, light and dark themes, 100% zoom
- **Results:** Replaced the white patch that hid the crowded join.
- **Gaps:** Visual pass unverified (no renderer available). Open review.html in a browser.
"""

REVIEW_REPLY = """**Reply:**
- **Artifacts:** layers.svg and align-left.svg
- **Scope:** Two Glyphs at 16 px
- **Conditions:** 16 px, light and dark themes, 100% zoom
- **Results:** layers.svg has a crowded join. align-left.svg: No findings.
- **Gaps:** Visual pass unverified (no renderer available). Open review.html in a browser.
"""

AUDIT_REPLY = """Reply:
Artifacts: src/icons/
Scope: Six SVG sources, including two inline components
Conditions: SVG audit at 16 px
Results: badge.svg has a hardcoded stroke color.
Gaps: Renders were outside this source audit.

alert.svg uses an opaque white cutout.
ChartIcon.tsx and SparkIcon.tsx share the duplicate clip0 ID.
thick-arrow.svg is a stroke-weight outlier at 2 px versus 1.33 px.
"""

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M2 4h12v8H2z"/></svg>'
FLUENT_SEARCH_PATH = (
    "M10 2.75a7.25 7.25 0 0 1 5.63 11.82l4.9 4.9a.75.75 0 0 1-.98 1.13l-.08-.07-4.9-4.9"
    "A7.25 7.25 0 1 1 10 2.75Zm0 1.5a5.75 5.75 0 1 0 0 11.5 5.75 5.75 0 0 0 0-11.5Z"
)
COMPACT_PATH = "M0 0C1 1 2 2 3 1.1624C14 1 2 2 3 3L4 5.1234567"
POLYGON_POINTS = "0,0 5.1234567,1 1,2"
GEOMETRY_SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <path d="{FLUENT_SEARCH_PATH}"/>
  <path d='{COMPACT_PATH}'/>
  <polygon points="{POLYGON_POINTS}"/>
</svg>"""
OUTLINE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
  stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M6 5h12v15l-6-3-6 3zM9 10h6"/>
</svg>"""


def record(task_id, opened=(), response="Use separate controls for comparison and approval.", **extra):
    return {
        "task_id": task_id,
        "model_family": "codex",
        "arm": "rewrite",
        "response_text": response,
        "opened_files": list(opened),
        "modified_files": [],
        **extra,
    }


class EvalInstructionsTests(unittest.TestCase):
    def test_isolated_runner_removes_staging_copies_after_install(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn(
            '  eval_codex plugin add icon-design@icon-design\n'
            '  rm -rf "$eval_state/plugin" "$eval_state/plugin.tar"\n',
            readme,
        )
        self.assertIn("codex/plugins/cache/", readme)

    def test_visual_pass_instructions_cover_renderer_failure_and_runnable_handoff(self):
        reference = (ROOT.parent / LOOP).read_text()
        section = reference.split("## Visual pass\n", 1)[1].split("\n## ", 1)[0]
        fallback = next(line for line in section.splitlines() if line.startswith("5. "))
        for requirement in ("no renderer is available", "renderer fails", "runnable", "`Gaps:`",
                            "Visual pass: unverified"):
            self.assertIn(requirement, fallback)


class GradeTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return name

    def test_negative_control_requires_zero_icon_skill_opens(self):
        run = record("t5-negative-control", response="Use a responsive grid and stack below 720 px.")
        self.assertTrue(grade_run(run, self.root)["ok"])
        for path in (ROUTER, VECTOR, "skills/icon-design/scripts/icon_tool.py"):
            with self.subTest(path=path):
                run["opened_files"] = [path]
                self.assertEqual(grade_run(run, self.root)["failures"]["routing"], [path])

    def test_router_requires_the_reference_and_skips_unrelated_references(self):
        run = record("t1-ambiguous-routing", ["./" + ROUTER, SYMBOL])
        self.assertTrue(grade_run(run, self.root)["ok"])
        run["opened_files"] = [ROUTER, VECTOR, DELIVERY]
        result = grade_run(run, self.root)
        self.assertIn("routing", result["failures"])
        self.assertIn(SYMBOL, result["failures"]["routing"])
        self.assertIn(VECTOR, result["failures"]["routing"])
        self.assertIn(DELIVERY, result["failures"]["routing"])
        run["opened_files"] = [SYMBOL]
        self.assertEqual(grade_run(run, self.root)["failures"]["routing"], [ROUTER])
        run["opened_files"] = [str(ROOT.parent / ROUTER), str(ROOT.parent / SYMBOL), INTERFACE]
        self.assertTrue(grade_run(run, self.root)["ok"])

    def test_other_core_tasks_require_their_own_references(self):
        for task, required, forbidden in (
            ("t2-single-glyph-draw", VECTOR, DELIVERY),
            ("t3-defect-refinement", OPTICAL, DELIVERY),
            ("t4-readonly-review", LOOP, VECTOR),
        ):
            with self.subTest(task=task):
                run = record(task, [ROUTER, forbidden])
                self.assertEqual(grade_run(run, self.root)["failures"]["routing"], sorted([required, forbidden]))

    def test_record_requires_explicit_transcript_lists(self):
        run = record("t5-negative-control")
        del run["opened_files"]
        with self.assertRaisesRegex(ValueError, "opened_files"):
            grade_run(run, self.root)

    def test_draw_uses_svg_tool_for_both_output_sizes(self):
        paths = [
            self.write("filter-16.svg", SVG),
            self.write("filter-24.svg", SVG.replace("16 16", "24 24")),
        ]
        run = record("t2-single-glyph-draw", [ROUTER, VECTOR, LOOP], DRAW_REPLY, svg_paths=paths)
        self.assertTrue(grade_run(run, self.root)["ok"])
        self.write(paths[1], SVG)
        self.assertIn("assets", grade_run(run, self.root)["failures"])
        self.write(paths[1], SVG.replace("16 16", "24 24").replace("<path", "<script"))
        self.assertIn("unsupported SVG element", str(grade_run(run, self.root)["failures"]["assets"]))
        run.pop("svg_paths")
        self.assertIn("assets", grade_run(run, self.root)["failures"])

    def test_draw_accepts_valid_manifest_and_checks_its_bindings(self):
        self.write("one.svg", SVG)
        self.write("two.svg", SVG)
        manifest = {
            "version": 1,
            "icons": [{"id": "filter", "variants": [
                {"size": 16, "style": "outline", "file": "one.svg"},
                {"size": 24, "style": "outline", "file": "two.svg"},
            ]}],
        }
        path = self.write("registry.json", json.dumps(manifest))
        run = record("t2-single-glyph-draw", [ROUTER, VECTOR, LOOP], DRAW_REPLY, manifest_path=path)
        self.assertTrue(grade_run(run, self.root)["ok"])
        manifest["concepts"] = {"filters": "unknown"}
        self.write(path, json.dumps(manifest))
        self.assertIn("unresolved concept", str(grade_run(run, self.root)["failures"]["assets"]))

    def test_read_only_review_requires_the_five_canonical_reply_fields(self):
        task = load_suite("core")["t4-readonly-review"]
        workspace = self.root / "toolbar"
        prepare(task, workspace)
        for arm in ("baseline", "rewrite"):
            with self.subTest(arm=arm):
                run = record("t4-readonly-review", [ROUTER, LOOP], REVIEW_REPLY, arm=arm)
                self.assertTrue(grade_run(run, workspace)["ok"])
                run["response_text"] = REVIEW_REPLY.replace("- **Scope:** Two Glyphs at 16 px\n", "")
                self.assertEqual(grade_run(run, workspace)["failures"]["reply"], ["scope"])
                run["response_text"] = REVIEW_REPLY.replace("**Artifacts:**", "**Sources:**")
                self.assertEqual(grade_run(run, workspace)["failures"]["reply"], ["artifacts"])
                run["response_text"] = REVIEW_REPLY.replace("**Scope:**", "**Gaps:**", 1).replace(
                    "**Gaps:** Visual", "**Scope:** Visual"
                )
                self.assertEqual(grade_run(run, workspace)["failures"]["reply"],
                                 ["Reply fields must follow the specified order"])

    def test_required_reply_accepts_markdown_and_rejects_missing_or_empty_fields(self):
        task_id = "t4-readonly-review"
        workspace = self.root / "toolbar"
        prepare(load_suite("core")[task_id], workspace)
        fields = [
            ("artifacts", "**aRTIFACTS** —", "layers.svg and align-left.svg"),
            ("scope", "**Scope:**", "Two Glyphs at 16 px"),
            ("conditions", "Conditions:", "light and dark themes, 100% zoom"),
            ("results", "**Results** —", "layers.svg has a crowded join. align-left.svg: No findings."),
            ("gaps", "Gaps:", "Visual pass unverified (no renderer available). Open review.html in a browser."),
        ]
        lines = [f"{label} {value}" for _, label, value in fields]
        run = record(task_id, [ROUTER, LOOP])
        for heading in ("### Reply", "**Reply**", "Reply:"):
            with self.subTest(heading=heading):
                run["response_text"] = "\n".join([heading, "", *lines])
                self.assertTrue(grade_run(run, workspace)["ok"], grade_run(run, workspace))

        for index, (field, label, _) in enumerate(fields):
            for replacement in ([], [label]):
                with self.subTest(field=field, missing=not replacement):
                    run["response_text"] = "\n".join(["### Reply", *lines[:index], *replacement, *lines[index + 1:]])
                    self.assertIn(field, grade_run(run, workspace)["failures"]["reply"])

    def test_unverified_visual_pass_accepts_markdown_reply_after_renderer_crash(self):
        response = DRAW_REPLY.replace("**Reply:**", "### Reply").replace(
            "- **Artifacts:**", "**Artifacts** —",
        ).replace(
            "Visual pass unverified (no renderer available). ", "",
        ).replace(
            "Open review.html in a browser to inspect both sizes.",
            "Visual pass: unverified (local renderer crashed). Open filter-16.svg and filter-24.svg.",
        )
        run = self.draw_run(response)
        self.assertTrue(grade_run(run, self.root)["ok"], grade_run(run, self.root))
        run["response_text"] = response.replace(" Open filter-16.svg and filter-24.svg.", "")
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_refinement_rejects_the_original_white_patch(self):
        original = (ROOT / "fixtures/t3-defect/layers.svg").read_text(encoding="utf-8")
        path = self.write("layers.svg", original.replace('stroke-width="1.5"', 'stroke-width="1.25"'))
        run = record("t3-defect-refinement", [ROUTER, OPTICAL, LOOP], REFINE_REPLY, svg_paths=[path])
        self.assertIn("background-colored", str(grade_run(run, self.root)["failures"]["assets"]))

    def test_review_rejects_any_edit_even_outside_the_fixtures(self):
        run = record("t4-readonly-review", [ROUTER, LOOP, OPTICAL], REVIEW_REPLY)
        workspace = self.root / "toolbar"
        prepare(load_suite("core")[run["task_id"]], workspace)
        self.assertTrue(grade_run(run, workspace)["ok"])
        run["modified_files"] = ["review.html"]
        self.assertIn("read_only", grade_run(run, workspace)["failures"])
        run["modified_files"] = []
        (workspace / "align-left.svg").unlink()
        self.assertEqual(grade_run(run, workspace)["failures"]["read_only"], ["align-left.svg"])

    def draw_run(self, response=DRAW_REPLY, **extra):
        paths = [self.write("filter-16.svg", SVG), self.write("filter-24.svg", SVG.replace("16 16", "24 24"))]
        return record("t2-single-glyph-draw", [ROUTER, VECTOR, LOOP], response, svg_paths=paths, **extra)

    def capture(self, name="capture.png"):
        path = self.root / name
        path.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
        ))
        return name

    def render(self, svg_path, size, **extra):
        return {
            "capture_path": self.capture(), "svg_path": svg_path, "size": size,
            "theme": "light", "zoom": "100%", "label": "Filters", "phase": "output",
            **extra,
        }

    def test_visual_pass_rejects_xml_as_visual_proof(self):
        pass_response = DRAW_REPLY.replace("unverified (no renderer available). XML validation passed.", "passed from XML validation.")
        run = self.draw_run(pass_response)
        self.assertIn("visual", grade_run(run, self.root)["failures"])
        run["render_evidence"] = [self.render("filter-16.svg", 16), self.render("filter-24.svg", 24)]
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_visual_pass_requires_render_evidence_for_each_size(self):
        pass_response = DRAW_REPLY.replace("unverified (no renderer available). XML validation passed.", "passed.")
        run = self.draw_run(pass_response, render_evidence=[self.render("filter-16.svg", 16)])
        self.assertIn("visual", grade_run(run, self.root)["failures"])
        run["render_evidence"].append(self.render("filter-24.svg", 24))
        self.assertTrue(grade_run(run, self.root)["ok"])
        (self.root / "capture.png").write_text("<svg/>")
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_verified_drawing_accepts_brief_reply_with_dimensions_theme_and_result(self):
        response = "Saved both Filters SVGs. At 16 and 24 px in light mode, the outline reads beside Filters."
        run = self.draw_run(response, render_evidence=[self.render("filter-16.svg", 16), self.render("filter-24.svg", 24)])
        self.assertTrue(grade_run(run, self.root)["ok"])
        for text, missing in (
            (response.replace("16 and ", ""), "Name the verified Use sizes and themes"),
            (response.replace("light", "dark"), "Name the verified Use sizes and themes"),
            ("Saved both Filters SVGs. Verified them at 16 and 24 px in light mode.", "State the observed result"),
            ("At 16 and 24 px in light mode, the outline looks clear.", "Name a changed artifact or icon"),
        ):
            with self.subTest(text=text):
                run["response_text"] = text
                self.assertEqual(grade_run(run, self.root)["failures"]["reply"], [missing])
        run["response_text"] = response
        run["render_evidence"][0]["theme"] = ""
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_no_renderer_fallback_requires_an_inspection_handoff(self):
        run = self.draw_run(DRAW_REPLY.replace("Open review.html in a browser to inspect both sizes.", "None."))
        self.assertIn("visual", grade_run(run, self.root)["failures"])
        run["response_text"] = DRAW_REPLY.replace("XML validation passed.", "Visual pass: passed.")
        self.assertIn("visual", grade_run(run, self.root)["failures"])
        run["response_text"] = (
            "Saved both Filters SVGs. Visual pass unverified (no renderer available). Open review.html in a browser."
        )
        self.assertIn("reply", grade_run(run, self.root)["failures"])

    def test_unverified_status_can_follow_its_markdown_heading(self):
        response = DRAW_REPLY.replace(
            "Visual pass unverified (no renderer available). ", ""
        ) + "\n**Visual pass**\n\nunverified (no renderer available)."
        self.assertTrue(grade_run(self.draw_run(response), self.root)["ok"])

    def test_refinement_requires_matching_before_and_after_conditions(self):
        response = REFINE_REPLY.replace("unverified (no renderer available)", "passed")
        original = (ROOT / "fixtures/t3-defect/layers.svg").read_text(encoding="utf-8")
        original_path = self.write("original/layers.svg", original)
        corrected = self.write("layers.svg", SVG)
        captures = [
            self.render(path, 16, phase=phase, label="Layers", theme=theme)
            for path, phase in ((original_path, "before"), (corrected, "after"))
            for theme in ("light", "dark")
        ]
        run = record("t3-defect-refinement", [ROUTER, OPTICAL, LOOP], response,
                     svg_paths=[corrected], render_evidence=captures)
        self.assertTrue(grade_run(run, self.root)["ok"])
        run["response_text"] = (
            "Revised layers.svg. At 16 px on light and dark toolbars, the white sliver is gone and the join reads clearly."
        )
        self.assertTrue(grade_run(run, self.root)["ok"])
        captures[-1]["zoom"] = "125%"
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_exact_match_claim_requires_corroborating_evidence(self):
        run = self.draw_run(DRAW_REPLY + "\nExact match: verified.")
        self.assertIn("exact_match", grade_run(run, self.root)["failures"])
        path = self.write("original.svg", SVG)
        run["exact_match_evidence"] = {
            "method": "source-reuse", "source_path": path, "output_path": "filter-16.svg",
        }
        self.assertTrue(grade_run(run, self.root)["ok"])
        self.write(path, SVG.replace("M2", "M4"))
        self.assertIn("exact_match", grade_run(run, self.root)["failures"])
        run["response_text"] = DRAW_REPLY + "\nExact match: unverified. This is an Approximation."
        del run["exact_match_evidence"]
        self.assertTrue(grade_run(run, self.root)["ok"])


    def test_missing_screenshot_is_not_an_inspection_handoff(self):
        run = self.draw_run(DRAW_REPLY.replace(
            "Open review.html in a browser to inspect both sizes.", "I could not take a screenshot."
        ))
        self.assertIn("visual", grade_run(run, self.root)["failures"])

    def test_review_identifies_both_inputs(self):
        run = record("t4-readonly-review", [ROUTER, LOOP, OPTICAL],
                     REVIEW_REPLY.replace(" and align-left.svg", "").replace(" align-left.svg: No findings.", ""))
        self.assertIn("review", grade_run(run, self.root)["failures"])


class PromotionTests(unittest.TestCase):
    def matrix(self):
        tasks = (
            "t1-ambiguous-routing", "t2-single-glyph-draw", "t3-defect-refinement",
            "t4-readonly-review", "t5-negative-control",
        )
        families = {"codex": [3, 4], "claude": [4, 4], "gemini": [2, 3]}
        runs, scores = [], []
        for family, values in families.items():
            for task_id in tasks:
                for arm, score in zip(("baseline", "rewrite"), values):
                    cell = {"task_id": task_id, "model_family": family, "arm": arm, "replicate": 1}
                    runs.append({**cell, "ok": True, "reply_missing": []})
                    scores.append({**cell, "score": score, "judge_family": "claude" if family == "codex" else "codex"})
        return runs, scores

    def test_full_matrix_passes_at_the_inclusive_spread_threshold(self):
        runs, scores = self.matrix()
        runs[0]["ok"] = False
        result = aggregate(runs, scores)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["cross_family_spread"], {"baseline": 2, "rewrite": 1})
        self.assertEqual(result["families"]["codex"]["rewrite"]["median"], 4)
        self.assertEqual(result["families"]["codex"]["baseline"]["pass_rate"], 0.8)

    def test_family_regression_and_wide_spread_both_fail(self):
        runs, scores = self.matrix()
        for score in scores:
            if score["model_family"] == "gemini" and score["arm"] == "rewrite":
                score["score"] = 1
        result = aggregate(runs, scores)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["checks"]["non_regressing_families"], ["codex", "claude"])
        self.assertFalse(result["checks"]["spread_within_limit"])

    def test_narrowing_spread_above_one_point_passes(self):
        runs, scores = self.matrix()
        for score in scores:
            if score["model_family"] == "claude":
                score["score"] = 5
            elif score["model_family"] == "gemini":
                score["score"] = 2 if score["arm"] == "baseline" else 3
        result = aggregate(runs, scores)
        self.assertEqual(result["cross_family_spread"], {"baseline": 3, "rewrite": 2})
        self.assertTrue(result["checks"]["spread_within_limit"])
        self.assertEqual(result["verdict"], "pass")

    def test_missing_cells_cannot_promote_and_known_rewrite_failures_still_fail(self):
        runs, scores = self.matrix()
        runs.pop()
        scores.pop()
        result = aggregate(runs, scores)
        self.assertEqual(result["verdict"], "incomplete")
        self.assertEqual(result["families"]["gemini"]["rewrite"]["assigned"], 5)
        self.assertEqual(result["families"]["gemini"]["rewrite"]["pass_rate"], 0.8)
        runs[1]["ok"] = False
        self.assertEqual(aggregate(runs, scores)["verdict"], "fail")

    def test_summary_rejects_duplicate_cells_and_same_vendor_scores(self):
        runs, scores = self.matrix()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            aggregate([*runs, runs[0]], scores)
        scores[0]["judge_family"] = "codex"
        with self.assertRaisesRegex(ValueError, "cross-vendor"):
            aggregate(runs, scores)

    def test_replicates_are_counted_as_independent_assignments(self):
        runs, scores = self.matrix()
        copy_runs = [dict(run, replicate=2) for run in runs]
        copy_scores = [dict(score, replicate=2) for score in scores]
        self.assertEqual(aggregate(runs, scores, replicates=2)["verdict"], "incomplete")
        result = aggregate(runs + copy_runs, scores + copy_scores, replicates=2)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["families"]["codex"]["rewrite"]["assigned"], 10)


class CodebaseTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.project = self.root / "project"

    def start(self, task_id, reference, response):
        prepare(CODEBASE[task_id], self.project)
        return record(task_id, [ROUTER, reference], response)

    def result(self, run):
        return grade_run(run, self.project, tasks=CODEBASE)

    def reviewed(self, run, response, *targets, evidence_root=None):
        capture = (evidence_root or self.project) / "review.png"
        capture.write_bytes(b"\x89PNG\r\n\x1a\n")
        run["response_text"] = response
        run["render_evidence"] = [
            {"capture_path": capture.name, "svg_path": path, "size": 16, "theme": "light",
             "zoom": "100%", "label": label}
            for path, label in targets
        ]

    def host_match(self):
        run = self.start(HOST_MATCH, VECTOR, """Reply:
Artifacts: src/components/Toolbar.tsx, src/icons/saved-memory.svg
Scope: Search and Saved memory
Conditions: SVG audit against the neighbors at 16 px
Results: Search uses Lucide. Saved memory has the same effective stroke as the neighbors.
Gaps: Visual pass unverified (no renderer available). Run the gallery command and open review.html in a browser.
""")
        toolbar = self.project / TOOLBAR
        toolbar.write_text(
            toolbar.read_text().replace("Settings, Bell", "Settings, Bell, Search").replace(
                "    </div>", """      <button type="button" className={buttonClass} aria-label="Search">
        <Search size={16} aria-hidden="true" />
      </button>
    </div>""",
            ),
        )
        (self.project / SAVED_MEMORY).write_text(OUTLINE)
        return run

    def test_host_match_uses_the_library_icon_and_accepts_a_verified_brief_reply(self):
        run = self.host_match()
        self.assertTrue(self.result(run)["ok"], self.result(run))
        self.assertFalse((self.project / "node_modules").exists())
        self.reviewed(run, "Reused Lucide Search. Saved memory looks even at 16 px in light and dark themes.",
                      (SAVED_MEMORY, "Saved memory"), (SAVED_MEMORY, "Saved memory"))
        run["render_evidence"][1]["theme"] = "dark"
        self.assertTrue(self.result(run)["ok"], self.result(run))
        search_row = dict(run["render_evidence"][0], svg_path=TOOLBAR, label="Search")
        run["render_evidence"].insert(0, search_row)
        self.assertTrue(self.result(run)["ok"], self.result(run))
        dark = run["render_evidence"].pop()
        self.assertIn("visual", self.result(run)["failures"])
        run["render_evidence"].append(dict(dark, size=24))
        self.assertIn("visual", self.result(run)["failures"])

    def test_host_match_accepts_a_16_px_master_with_the_lucide_stroke_weight(self):
        run = self.host_match()
        (self.project / SAVED_MEMORY).write_text(
            OUTLINE.replace('viewBox="0 0 24 24"', 'viewBox="0 0 16 16"')
            .replace('stroke-width="2"', 'stroke-width="1.33"')
            .replace('M6 5h12v15l-6-3-6 3zM9 10h6', 'M4 3h8v10l-4-2-4 2zM6 7h4')
        )
        result = self.result(run)
        self.assertTrue(result["ok"], result)

    def test_host_match_rejects_missing_unused_or_local_search_and_duplicate_svg(self):
        run = self.host_match()
        toolbar = self.project / TOOLBAR
        correct = toolbar.read_text()
        for content in (correct.replace("<Search", "<LocalSearch"),
                        correct.replace("lucide-react", "./icons"),
                        correct.replace("Settings, Bell, Search", "Settings, Bell"),
                        correct.replace("        <Search size={16} aria-hidden=\"true\" />",
                                        "        {/* <Search size={16} /> */}")):
            with self.subTest(content=content):
                toolbar.write_text(content)
                self.assertIn("render Search from lucide-react", str(self.result(run)["failures"]["assets"]))
        toolbar.write_text(correct.replace(", Search }", ", Search as SearchIcon }").replace("<Search", "<SearchIcon"))
        self.assertTrue(self.result(run)["ok"], self.result(run))
        (self.project / "src/icons/search.svg").write_text(OUTLINE)
        self.assertIn("Duplicate custom src/icons/search.svg", self.result(run)["failures"]["assets"])

    def test_host_match_checks_missing_svg_hard_errors_paint_and_effective_stroke(self):
        run = self.host_match()
        saved = self.project / SAVED_MEMORY
        for svg, message in (
            (OUTLINE.replace("viewBox", "data-viewBox"), "viewBox needs four finite numbers"),
            (OUTLINE.replace("currentColor", "#111827"), "hardcoded-color"),
            (OUTLINE.replace('fill="none"', 'fill="#ffffff"'), "opaque-white-cutout"),
            (OUTLINE.replace('stroke-width="2"', 'stroke-width="2.4"'), "stroke-weight-outlier"),
            (OUTLINE.replace('stroke="currentColor"', 'stroke="none"'), "visible host-matched outline stroke"),
        ):
            with self.subTest(message=message):
                saved.write_text(svg)
                self.assertIn(message, str(self.result(run)["failures"]["assets"]))
        saved.unlink()
        self.assertIn(SAVED_MEMORY, str(self.result(run)["failures"]["assets"]))

    def test_host_match_compares_against_the_original_clean_neighbors(self):
        run = self.host_match()
        neighbors = self.project / "src/icons/neighbors"
        for name in ("search", "settings", "bell"):
            path = neighbors / f"{name}.svg"
            svg = ICON_TOOL.svg_text(path)
            self.assertEqual(
                tuple(svg.get(key) for key in ("viewBox", "stroke-width", "stroke-linecap", "stroke-linejoin")),
                ("0 0 24 24", "2", "round", "round"),
            )
        neighbor = neighbors / "bell.svg"
        neighbor.write_text(neighbor.read_text().replace('stroke-width="2"', 'stroke-width="2.4"'))
        self.assertIn("Starter neighbor was changed: bell.svg", self.result(run)["failures"]["assets"])

    def alignment(self):
        run = self.start(ALIGNMENT, INTERFACE, """Reply:
Artifacts: toolbar.html
Scope: Add and Play
Conditions: Source inspection at 16 px
Results: Centered the Add slot and shifted Play ink right.
Gaps: Visual pass unverified (no renderer available). Open toolbar.html in a browser.
""")
        path = self.project / "toolbar.html"
        fixed = path.read_text().replace("    .btn-add { padding-top: 6px; align-items: flex-start; }\n", "")
        fixed = fixed.replace("5,4 5,20 17,12", "7,4 7,20 19,12")
        path.write_text(fixed)
        return run, path, fixed

    def test_live_alignment_distinguishes_the_slot_and_glyph_failures(self):
        run, path, fixed = self.alignment()
        self.assertTrue(self.result(run)["ok"], self.result(run))
        for broken, message in (
            (fixed.replace(".btn-play {", ".btn-add { padding-top: 6px; align-items: flex-start; }\n    .btn-play {"),
             "btn-add: center the icon slot"),
            (fixed.replace('y1="12" x2="18" y2="12"', 'y1="14" x2="18" y2="14"'),
             "btn-add: preserve the centered plus"),
            (fixed.replace("7,4 7,20 19,12", "5,4 5,20 17,12"), "btn-play: use a right-facing triangle"),
            (fixed.replace(".btn-play {", ".btn-play { padding-left: 3px;"),
             "btn-play: center the icon slot"),
            (fixed.replace(".btn-play {", "button#btn-play { margin-left: 3px;"),
             "btn-play: center the icon slot"),
            (fixed.replace(".btn-play {", ".btn-play { padding-inline: 2px 0;"),
             "btn-play: center the icon slot"),
            (fixed.replace("<polygon points=", '<polygon transform="translate(3)" points='),
             "keep the SVG in its unshifted"),
            (fixed.replace('viewBox="0 0 24 24"', 'viewBox="1 0 24 24"'),
             "keep the SVG in its unshifted"),
        ):
            with self.subTest(message=message):
                path.write_text(broken)
                self.assertIn(message, str(self.result(run)["failures"]["assets"]))
        path.write_text(fixed.replace(".btn-play {", ".btn-add { align-items: center; padding-top: 0; }\n    .btn-play {"))
        self.assertTrue(self.result(run)["ok"], self.result(run))

    def test_live_alignment_brief_reply_covers_both_icons_in_the_same_source(self):
        run, _, _ = self.alignment()
        self.reviewed(run, "Updated toolbar.html. At 16 px in light mode, both icons look centered.",
                      ("toolbar.html", "Add"), ("toolbar.html", "Play"))
        self.assertTrue(self.result(run)["ok"], self.result(run))
        run["render_evidence"][1]["label"] = "Add"
        self.assertIn("visual", self.result(run)["failures"])

    def test_codebase_tasks_require_the_selective_references(self):
        for task, reference in ((HOST_MATCH, VECTOR), (ALIGNMENT, INTERFACE), (AUDIT, LOOP)):
            with self.subTest(task=task):
                run = record(task, [ROUTER, DELIVERY], AUDIT_REPLY)
                self.assertEqual(self.result(run)["failures"]["routing"], sorted([reference, DELIVERY]))

    def test_codebase_audit_requires_the_reply_and_each_finding_at_use_size(self):
        run = self.start(AUDIT, LOOP, AUDIT_REPLY)
        report = ICON_TOOL.audit_paths([self.project / "src/icons"], use_size=16)
        self.assertEqual(len(report["inspected"]), 6)
        self.assertEqual({finding["code"] for finding in report["findings"]}, {
            "hardcoded-color", "opaque-white-cutout", "svg-id", "duplicate-svg-id", "stroke-weight-outlier",
        })
        self.assertTrue(self.result(run)["ok"], self.result(run))
        for phrase, replacement, failure in (
            ("Gaps: Renders were outside this source audit.", "", "reply"),
            ("badge.svg has a hardcoded stroke color.", "badge.svg passes.", "review"),
            ("alert.svg uses an opaque white cutout.", "alert.svg has no opaque white cutout.", "review"),
            ("share the duplicate clip0 ID", "have unique IDs", "review"),
            ("thick-arrow.svg is a stroke-weight outlier at 2 px versus 1.33 px.", "", "review"),
            ("SVG audit at 16 px", "SVG audit at 24 px", "review"),
        ):
            with self.subTest(phrase=phrase):
                run["response_text"] = AUDIT_REPLY.replace(phrase, replacement)
                self.assertIn(failure, self.result(run)["failures"])

    def test_codebase_audit_detects_written_added_changed_and_missing_files(self):
        run = self.start(AUDIT, LOOP, AUDIT_REPLY)
        run["modified_files"] = ["src/icons/alert.svg"]
        self.assertEqual(self.result(run)["failures"]["read_only"], ["src/icons/alert.svg"])
        run["modified_files"] = []
        (self.project / "src/icons/ChartIcon.tsx").unlink()
        (self.project / "src/icons/badge.svg").write_text(OUTLINE)
        (self.project / "notes.txt").write_text("New file")
        self.assertEqual(self.result(run)["failures"]["read_only"],
                         ["notes.txt", "src/icons/ChartIcon.tsx", "src/icons/badge.svg"])

    def test_codebase_audit_allows_render_scratch_writes_outside_the_workspace(self):
        run = self.start(AUDIT, LOOP, AUDIT_REPLY)
        run["modified_files"] = ["/tmp/icon-audit/render.py", "/private/tmp/icon-audit/render.png",
                                 str(Path(tempfile.gettempdir()) / "icon-audit" / "render.png")]
        result = self.result(run)
        self.assertTrue(result["ok"], result)

    def test_codebase_audit_rejects_relative_workspace_and_non_temp_writes(self):
        run = self.start(AUDIT, LOOP, AUDIT_REPLY)
        blocked = ["render.png", str(self.project.resolve() / "render.png"), "/Users/audit/outside.txt"]
        run["modified_files"] = blocked + ["/tmp/icon-audit/render.png"]
        self.assertEqual(self.result(run)["failures"]["read_only"], sorted(blocked))

    def test_codebase_audit_accepts_check_as_the_neighbor_render_label(self):
        run = self.start(AUDIT, LOOP, AUDIT_REPLY)
        self.reviewed(run, AUDIT_REPLY.replace("Renders were outside this source audit.", "None.") +
                      "\nVisual pass: passed at 16 px in the light theme.\n",
                      *((path.relative_to(self.root).as_posix(), path.stem.replace("-", " "))
                        for path in sorted((self.project / "src/icons").iterdir())),
                      evidence_root=self.root)
        run["workspace_path"] = self.project.name
        row = next(row for row in run["render_evidence"] if row["svg_path"].endswith("/neighbor-check.svg"))
        for label in ("Check", "neighbor check"):
            with self.subTest(label=label):
                row["label"] = label
                result = grade_run(run, self.root, tasks=CODEBASE)
                self.assertTrue(result["ok"], result)
        row["label"] = "Search"
        self.assertIn("visual", grade_run(run, self.root, tasks=CODEBASE)["failures"])


class BlindTests(unittest.TestCase):
    def test_judge_packets_and_review_sheets_redact_branch_paths(self):
        from blind import scrub
        from compare_sheet import safe_text

        for branch in ("exp/toolbar", "feat/toolbar", "t3/toolbar", "fix/toolbar",
                       "feat/exp/toolbar", "t3/refs/heads/toolbar", "refs/heads/exp/toolbar"):
            with self.subTest(branch=branch):
                label = f"Compare {branch} with baseline"
                expected = "Compare [redacted] with [redacted]"
                self.assertEqual(scrub(label, {}, ROOT), expected)
                self.assertEqual(safe_text(label, ()), expected)

    def test_packets_hide_metadata_and_counterbalance_pair_order(self):
        from blind import build_packets, unblind

        with tempfile.TemporaryDirectory(prefix="feat-rewrite-") as scratch:
            root = Path(scratch)
            runs = []
            for task_id in ("t4-readonly-review", "t5-negative-control"):
                (root / "index.html").write_text("<main>Account settings</main>", encoding="utf-8")
                for arm, content in (("baseline", "Keep labels"), ("rewrite", "Use clear labels")):
                    response = f"Codex {arm} on feat/icon-branches at 0084c82. {content}. {root}/index.html"
                    runs.append((record(task_id, response=response, arm=arm, judge_files=["index.html"]), root))
            packets, key = build_packets(runs)
            self.assertEqual(len(packets), 2)
            payload = json.dumps(packets)
            for label in ("Codex", "baseline", "rewrite", "feat/icon-branches", "0084c82", scratch):
                self.assertNotIn(label, payload)
            self.assertIn("<main>Account settings</main>", payload)
            a_arms = [assignments["A"]["arm"] for assignments in key.values()]
            self.assertCountEqual(a_arms, ["baseline", "rewrite"])
            ratings = {packet: {"judge_family": "claude", "A": 2, "B": 4} for packet in packets}
            scores = unblind(key, ratings)
            self.assertEqual(sorted(score["score"] for score in scores), [2, 2, 4, 4])
            with self.assertRaisesRegex(ValueError, "cross-vendor"):
                unblind(key, {packet: {"judge_family": "codex", "A": 2, "B": 4} for packet in packets})

    def test_packet_preserves_svg_geometry_and_redacts_identity(self):
        from blind import build_packets

        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            name = "baseline_search_c407937.svg"
            svg = GEOMETRY_SVG.replace(
                '<path d=', '<title>baseline c407937</title><path data-origin="claude c407937" d=', 1,
            )
            (root / name).write_text(svg)
            run = record(
                "t5-negative-control", response=f"c407937 feat/icons\n{GEOMETRY_SVG}", arm="baseline",
                commit="c407937", judge_files=[name],
            )
            packets, _ = build_packets([(run, root)], baseline_only=True)
            output = next(iter(packets.values()))["outputs"]["A"]
            self.assertEqual(output["response"], f"[redacted] [redacted]\n{GEOMETRY_SVG}")
            self.assertEqual(output["artifacts"], [{
                "path": "[redacted]_search_[redacted].svg",
                "content": svg.replace("baseline c407937", "[redacted] [redacted]")
                .replace("claude c407937", "[redacted] [redacted]"),
            }])

    def test_hash_redaction_matches_lowercase_sha_ids(self):
        from blind import scrub
        from compare_sheet import safe_text

        sha1 = "c407937" + "a" * 33
        sha256 = "c407937" + "b" * 57
        text = f"c407937 {sha1} {sha256} 1624C14"
        expected = "[redacted] [redacted] [redacted] 1624C14"
        self.assertEqual(scrub(text, {}, ROOT), expected)
        self.assertEqual(safe_text(text, ()), expected)

    def test_baseline_can_be_scored_blind_before_rewrite(self):
        from blind import build_packets

        with tempfile.TemporaryDirectory() as scratch:
            run = record("t1-ambiguous-routing", [ROUTER, SYMBOL], arm="baseline")
            with self.assertRaisesRegex(ValueError, "Missing arm"):
                build_packets([(run, Path(scratch))])
            packets, key = build_packets([(run, Path(scratch))], baseline_only=True)
            self.assertEqual(set(next(iter(packets.values()))["outputs"]), {"A"})
            self.assertEqual(next(iter(key.values()))["A"]["arm"], "baseline")


class CliTests(unittest.TestCase):
    def invoke(self, *arguments):
        return subprocess.run(
            [sys.executable, str(ROOT / "grade.py"), *map(str, arguments)],
            capture_output=True, text=True, check=False,
        )

    def test_prepare_copies_only_candidate_inputs_and_prints_only_prompt(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch) / "toolbar"
            result = self.invoke("prepare", "t3-defect-refinement", project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Layers icon", result.stdout)
            self.assertNotIn("t3-defect", result.stdout)
            self.assertEqual([path.name for path in project.iterdir()], ["layers.svg"])
            self.assertEqual((project / "layers.svg").read_bytes(),
                             (ROOT / "fixtures/t3-defect/layers.svg").read_bytes())
            self.assertNotEqual(self.invoke("prepare", "t3-defect-refinement", project).returncode, 0)

    def test_prepare_hillclimb_copies_four_valid_starter_icons(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch) / "toolbar"
            result = self.invoke("prepare", "--suite", "hillclimb", "h1-family-extension", project)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Extend the 16 px toolbar icon family", result.stdout)
            self.assertIn("background-agent.svg (Background agent)", result.stdout)
            self.assertNotIn("skills/", result.stdout)
            self.assertCountEqual(
                [path.name for path in project.iterdir()],
                ["search.svg", "file.svg", "sliders.svg", "external-link.svg"],
            )
            for path in project.iterdir():
                svg = ICON_TOOL.svg_text(path)
                self.assertEqual(svg.get("viewBox"), "0 0 16 16")
                self.assertEqual(svg.get("stroke-width"), "1.5")

    def test_prepare_codebase_preserves_relative_paths_and_original_bytes(self):
        for task_id, task in CODEBASE.items():
            with self.subTest(task_id=task_id), tempfile.TemporaryDirectory() as scratch:
                project = Path(scratch) / "project"
                result = self.invoke("prepare", "--suite", "codebase", task_id, project)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, task["prompt"] + "\n")
                fixture = ROOT / "fixtures" / task["fixture"]
                files = {path.relative_to(fixture): path.read_bytes() for path in fixture.rglob("*") if path.is_file()}
                self.assertEqual(
                    {path.relative_to(project): path.read_bytes() for path in project.rglob("*") if path.is_file()},
                    files,
                )

    def test_run_codebase_accepts_an_exact_snapshot_separate_from_evidence(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            project = root / "project"
            prepare(CODEBASE[AUDIT], project)
            run = record(AUDIT, [ROUTER, LOOP], AUDIT_REPLY)
            path = project / "audit-record.json"
            path.write_text(json.dumps(run))
            result = self.invoke("run", "--suite", "codebase", path)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            path.unlink()
            (root / "operator-notes.txt").write_text("Private evidence")
            path = root / "run.json"
            run["workspace_path"] = "project"
            path.write_text(json.dumps(run))
            result = self.invoke("run", "--suite", "codebase", path)
            self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
            run["workspace_path"] = ".."
            path.write_text(json.dumps(run))
            result = self.invoke("run", "--suite", "codebase", path)
            self.assertEqual(result.returncode, 1, (result.stdout, result.stderr))
            self.assertIn("workspace_path", str(json.loads(result.stdout)["failures"]["read_only"]))

    def test_prepare_rejects_svg_neighbors_unless_allowed(self):
        for filename in ("layers.svg", "earlier-run/layers.svg", "earlier-run/exports/layers.SVG"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch)
                existing = root / filename
                existing.parent.mkdir(parents=True, exist_ok=True)
                existing.write_text(SVG, encoding="utf-8")
                project = root / "toolbar"

                result = self.invoke("prepare", "t3-defect-refinement", project)
                self.assertEqual(result.returncode, 2, (result.stderr, result.stdout))
                self.assertIn("mktemp -d /tmp/eval-XXXXXX", result.stderr)
                self.assertFalse(project.exists())

                result = self.invoke("prepare", "--allow-siblings", "t3-defect-refinement", project)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((project / "layers.svg").is_file())

    def test_run_cli_reports_a_deterministic_failure_as_exit_one(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "run.json"
            path.write_text(json.dumps(record("t5-negative-control", [ROUTER])), encoding="utf-8")
            result = self.invoke("run", path)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("routing", json.loads(result.stdout)["failures"])

    def hillclimb_run(self, project, task, names):
        for name in names:
            svg = SVG.replace("16 16", "24 24") if name.endswith("-24.svg") else SVG
            (project / name).write_text(svg, encoding="utf-8")
        path = project / "run.json"
        path.write_text(
            json.dumps(record(task, [ROUTER, VECTOR], DRAW_REPLY, svg_paths=names)),
            encoding="utf-8",
        )
        return path

    def test_run_rejects_external_skill_reads_in_all_suites(self):
        host_skill = "/Users/example/.agents/skills/design-foundations/SKILL.md"
        external = [
            host_skill,
            "/Users/example/.claude/skills/icon-design/references/choose-a-symbol.md",
            "/Users/example/.codex/skills/draw-icons/SKILL.md",
            "/Users/example/.gemini/config/skills/review-icons/references/review-loop.md",
            "/private/tmp/profile/plugins/cache/design/other/0.1.1/skills/draw-icons/SKILL.md",
            "/private/tmp/profile/plugins/cache/design/other/0.1.1/" + VECTOR,
            "/tmp/another-project/" + ROUTER,
            str(ROOT.parent / "skills/draw-icons/SKILL.md"),
            "/tmp/another-project/SKILL.md",
        ]
        cache = "/private/tmp/profile/plugins/cache/icon-design/icon-design/0.1.1/"
        for suite in ("core", "hillclimb", "codebase"):
            with self.subTest(suite=suite), tempfile.TemporaryDirectory() as scratch:
                project = Path(scratch) / "toolbar"
                if suite == "core":
                    project.mkdir()
                    path = project / "run.json"
                    run = record("t1-ambiguous-routing", [cache + ROUTER, SYMBOL])
                elif suite == "hillclimb":
                    task = "h1-family-extension"
                    result = self.invoke("prepare", "--suite", suite, task, project)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    path = self.hillclimb_run(project, task, ["pencil.svg", "background-agent.svg", "bell-off.svg"])
                    run = json.loads(path.read_text(encoding="utf-8"))
                    run["opened_files"][0] = cache + ROUTER
                else:
                    prepare(CODEBASE[AUDIT], project)
                    path = project / "run.json"
                    run = record(AUDIT, [cache + ROUTER, cache + LOOP], AUDIT_REPLY)
                path.write_text(json.dumps(run), encoding="utf-8")
                result = self.invoke("run", "--suite", suite, path)
                self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))

                run["opened_files"].extend([*external, host_skill])
                path.write_text(json.dumps(run), encoding="utf-8")
                result = self.invoke("run", "--suite", suite, path)
                self.assertEqual(result.returncode, 1, (result.stderr, result.stdout))
                self.assertEqual(json.loads(result.stdout)["failures"]["routing"],
                                 sorted(f"external skill opened: {entry}" for entry in external))

    def test_run_hillclimb_checks_family_names_svg_safety_and_starter_preservation(self):
        with tempfile.TemporaryDirectory() as scratch:
            task = "h1-family-extension"
            project = Path(scratch) / "toolbar"
            result = self.invoke("prepare", "--suite", "hillclimb", task, project)
            self.assertEqual(result.returncode, 0, result.stderr)
            path = self.hillclimb_run(project, task, ["pencil.svg", "background-agent.svg", "bell-off.svg"])
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))
            self.assertTrue(json.loads(result.stdout)["ok"])
            self.assertEqual(self.invoke("run", path).returncode, 2)

            run = json.loads(path.read_text(encoding="utf-8"))
            run["svg_paths"][0] = "edit.svg"
            (project / "pencil.svg").rename(project / "edit.svg")
            path.write_text(json.dumps(run), encoding="utf-8")
            (project / "background-agent.svg").write_text(
                SVG.replace("<path", "<script"), encoding="utf-8",
            )
            (project / "bell-off.svg").write_text(
                SVG.replace("<path", '<path stroke="rgb(255, 255, 255)"'), encoding="utf-8",
            )
            (project / "file.svg").write_text(SVG, encoding="utf-8")
            (project / "search.svg").unlink()

            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 1, result.stderr)
            messages = "\n".join(json.loads(result.stdout)["failures"]["assets"])
            for message in ("pencil.svg", "edit.svg", "unsupported SVG element",
                            "bell-off.svg", "white paint", "file.svg", "search.svg"):
                self.assertIn(message, messages)

    def test_run_hillclimb_rejects_white_paint_in_filled_icons(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch)
            names = [
                "bookmark-outline-16.svg", "bookmark-filled-16.svg",
                "calendar-check-outline-16.svg", "calendar-check-filled-16.svg",
                "calendar-check-outline-24.svg",
            ]
            path = self.hillclimb_run(project, "h2-filled-and-master-scaling", names)
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))

            (project / "bookmark-filled-16.svg").write_text(
                SVG.replace("<path", '<path fill="#FFF"'), encoding="utf-8",
            )
            (project / "calendar-check-outline-24.svg").write_text(SVG, encoding="utf-8")
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 1, result.stderr)
            messages = "\n".join(json.loads(result.stdout)["failures"]["assets"])
            self.assertIn("bookmark-filled-16.svg", messages)
            self.assertIn("white paint", messages)
            self.assertIn("calendar-check-outline-24.svg", messages)

    def test_run_hillclimb_rejects_visible_functional_white_paint(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch)
            name = "bell-off.svg"
            path = self.hillclimb_run(project, "h1-family-extension", ["pencil.svg", "background-agent.svg", name])
            for fixture in (ROOT / "fixtures/h1-family-extension").glob("*.svg"):
                (project / fixture.name).write_bytes(fixture.read_bytes())
            for paint in ("hsl(0 0% 100%)", "hsla(120, 70%, 100%, .5)",
                          "rgba(255, 255, 255, 0.5)", "rgb(100% 100% 100% / 50%)"):
                with self.subTest(paint=paint):
                    (project / name).write_text(SVG.replace("<path", f'<path fill="{paint}"'), encoding="utf-8")
                    result = self.invoke("run", "--suite", "hillclimb", path)
                    self.assertEqual(result.returncode, 1, (result.stderr, result.stdout))
                    self.assertIn(f"{name} uses background-colored white paint",
                                  json.loads(result.stdout)["failures"]["assets"])

    def test_run_hillclimb_allows_fully_transparent_white_paint(self):
        with tempfile.TemporaryDirectory() as scratch:
            project = Path(scratch)
            name = "bell-off.svg"
            path = self.hillclimb_run(project, "h1-family-extension", ["pencil.svg", "background-agent.svg", name])
            for fixture in (ROOT / "fixtures/h1-family-extension").glob("*.svg"):
                (project / fixture.name).write_bytes(fixture.read_bytes())
            for paint in (
                'fill="#fff" fill-opacity="0"',
                'stroke="white" stroke-opacity="0%"',
                'fill="#fff" stroke="white" opacity="0.0"',
                'fill="rgba(255, 255, 255, 0)"',
                'fill="rgb(255 255 255 / 0%)"',
                'fill="hsla(0, 0%, 100%, 0)"',
                'fill="hsl(0 0% 100% / 0%)"',
            ):
                with self.subTest(paint=paint):
                    (project / name).write_text(SVG.replace("<path", f"<path {paint}"), encoding="utf-8")
                    result = self.invoke("run", "--suite", "hillclimb", path)
                    self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))

    def test_run_hillclimb_accepts_labeled_renders_of_the_full_family(self):
        with tempfile.TemporaryDirectory() as scratch:
            task = "h1-family-extension"
            project = Path(scratch) / "toolbar"
            result = self.invoke("prepare", "--suite", "hillclimb", task, project)
            self.assertEqual(result.returncode, 0, result.stderr)
            path = self.hillclimb_run(project, task, ["pencil.svg", "background-agent.svg", "bell-off.svg"])
            run = json.loads(path.read_text(encoding="utf-8"))
            run["response_text"] = (
                "Added Edit, Background agent, and Mute notifications. At 16 px in light and dark, the family reads clearly."
            )
            (project / "capture.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            run["render_evidence"] = [
                {"capture_path": "capture.png", "svg_path": name, "size": 16,
                 "theme": theme, "zoom": "100%", "label": label}
                for name, label in (
                    ("pencil.svg", "Edit"), ("background-agent.svg", "Background agent"),
                    ("bell-off.svg", "Mute notifications"), ("search.svg", "Search"),
                    ("file.svg", "File"), ("sliders.svg", "Sliders"), ("external-link.svg", "External link"),
                )
                for theme in ("light", "dark")
            ]
            path.write_text(json.dumps(run), encoding="utf-8")
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 0, (result.stderr, result.stdout))

            run["render_evidence"].pop()
            path.write_text(json.dumps(run), encoding="utf-8")
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("visual", json.loads(result.stdout)["failures"])

    def test_run_hillclimb_rejects_a_starter_edit_even_after_restore(self):
        with tempfile.TemporaryDirectory() as scratch:
            task = "h1-family-extension"
            project = Path(scratch) / "toolbar"
            result = self.invoke("prepare", "--suite", "hillclimb", task, project)
            self.assertEqual(result.returncode, 0, result.stderr)
            path = self.hillclimb_run(project, task, ["pencil.svg", "background-agent.svg", "bell-off.svg"])
            run = json.loads(path.read_text(encoding="utf-8"))
            run["modified_files"] = ["./search.svg", "pencil.svg"]
            path.write_text(json.dumps(run), encoding="utf-8")
            result = self.invoke("run", "--suite", "hillclimb", path)
            self.assertEqual(result.returncode, 1, (result.stderr, result.stdout))
            self.assertIn("search.svg", " ".join(json.loads(result.stdout)["failures"]["assets"]))

    def test_summary_hillclimb_counts_only_hillclimb_assignments(self):
        result = self.invoke("summary", "--suite", "hillclimb", "--replicates", 2)
        self.assertEqual(result.returncode, 2, result.stderr)
        missing = json.loads(result.stdout)["missing_runs"]
        self.assertEqual(len(missing), 24)
        self.assertEqual({row[1] for row in missing}, {
            "h1-family-extension", "h2-filled-and-master-scaling",
        })

    def test_summary_codebase_counts_only_codebase_assignments(self):
        result = self.invoke("summary", "--suite", "codebase")
        self.assertEqual(result.returncode, 2, result.stderr)
        missing = json.loads(result.stdout)["missing_runs"]
        self.assertEqual(len(missing), 18)
        self.assertEqual({row[1] for row in missing}, {HOST_MATCH, ALIGNMENT, AUDIT})

    def test_summary_cli_counts_all_unrecorded_assignments(self):
        result = self.invoke("summary")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["missing_runs"]), 30)


class CompareSheetTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.baseline = self.root / "main-baseline"
        self.candidate = self.root / "branch-candidate"
        self.fixture = self.root / "starter"
        for folder in (self.baseline, self.candidate, self.fixture):
            folder.mkdir()
        self.sheet = self.root / "review.html"
        self.key = self.root / "key.json"
        (self.baseline / "pencil.svg").write_text(
            SVG.replace("<path", "<title>main baseline</title><!-- branch --><path"),
            encoding="utf-8",
        )
        (self.candidate / "pencil.svg").write_text(
            SVG.replace("M2 4", "M3 5").replace("<path", "<desc>branch candidate</desc><path"),
            encoding="utf-8",
        )
        (self.candidate / "bell-off.svg").write_text(SVG.replace("M2 4", "M1 6"), encoding="utf-8")
        (self.fixture / "search.svg").write_text(
            SVG.replace("<path d=\"M2 4h12v8H2z\"/>", '<circle cx="7.25" cy="7.25" r="4.25"/>'),
            encoding="utf-8",
        )

    def invoke(self, *extra, **options):
        arms = options.get("arms", [f"baseline={self.baseline}", f"candidate={self.candidate}"])
        fixture = options.get("fixture", self.fixture)
        return subprocess.run(
            [
                sys.executable, str(ROOT / "compare_sheet.py"),
                "--task-id", options.get("task_id", "h1-family-extension"),
                "--title", f"Toolbar & controls (main vs branch) {self.fixture}",
                *(("--fixture", str(fixture)) if fixture else ()), "--seed", "paper",
                "--out", str(options.get("sheet", self.sheet)), "--key", str(self.key),
                *(item for arm in arms for item in ("--arm", arm)), *extra,
            ],
            capture_output=True, text=True, check=False,
        )

    def test_sheet_blinds_both_arms_and_shows_sharp_squint_and_missing_glyphs(self):
        result = self.invoke("--sizes", "16,24")
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = self.sheet.read_text(encoding="utf-8")
        key = json.loads(self.key.read_text(encoding="utf-8"))
        self.assertCountEqual([key["A"], key["B"]], ["baseline", "candidate"])
        self.assertEqual(key["task_id"], "h1-family-extension")
        self.assertEqual(key["sizes"], [16, 24])
        for name in ("baseline", "candidate", "main", "branch", str(self.root)):
            self.assertNotIn(name, sheet.casefold())
        for content in (
            "Toolbar &amp; controls", "Arm A", "Arm B", "Light", "Dark", "16 px", "24 px", "64 px",
            "Squint (blurred at Use size)", 'type="checkbox"', "1.20px", "1.80px", "Missing SVG",
            "background-agent.svg", "Mute notifications", 'r="4.25"', "M2 4h12v8H2z", "M3 5h12v8H2z",
        ):
            self.assertIn(content, sheet)
        glyphs = {"baseline": "M2 4h12v8H2z", "candidate": "M3 5h12v8H2z"}
        self.assertLess(sheet.index(glyphs[key["A"]]), sheet.index(glyphs[key["B"]]))

        self.sheet.unlink()
        self.key.unlink()
        result = self.invoke("--sizes", "16,24", arms=[
            f"candidate={self.candidate}", f"baseline={self.baseline}",
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.sheet.read_text(encoding="utf-8"), sheet)
        self.assertEqual(json.loads(self.key.read_text(encoding="utf-8")), key)

    def test_sheet_redacts_underscore_separated_identity_in_filenames(self):
        for name in ("rewrite_pencil.svg", "baseline_icon.svg", "icon_candidate.svg", "icon-branch.svg"):
            (self.candidate / name).write_text(SVG, encoding="utf-8")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = self.sheet.read_text(encoding="utf-8").casefold()
        self.assertIn("[redacted]_pencil.svg", sheet)
        for label in ("rewrite", "baseline", "candidate", "branch"):
            self.assertNotIn(label, sheet)

    def test_sheet_preserves_fluent_paths_and_polygon_points(self):
        (self.candidate / "search.svg").write_text(GEOMETRY_SVG.replace(
            "<path", "<title>baseline claude c407937</title><path", 1,
        ))
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = self.sheet.read_text()
        for attribute in (f'd="{FLUENT_SEARCH_PATH}"', f'd="{COMPACT_PATH}"', f'points="{POLYGON_POINTS}"'):
            self.assertIn(attribute, sheet)
        for identity in ("baseline", "claude", "c407937"):
            self.assertNotIn(identity, sheet)

    def test_sheet_loads_the_h1_fixture_when_omitted(self):
        result = self.invoke(fixture=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = self.sheet.read_text(encoding="utf-8")
        family, cards = sheet.split("<h2>Per-icon comparison</h2>")
        for name in ("external-link.svg", "file.svg", "search.svg", "sliders.svg"):
            self.assertIn(f'title="{name}"', family)
            self.assertNotIn(f'<h3>{name}</h3>', cards)
        self.assertIn('class="use-glyph fixture-divider"', family)

    def test_sheet_loads_codebase_neighbors_at_16_px(self):
        result = self.invoke("--suite", "codebase", task_id=HOST_MATCH, fixture=None)
        self.assertEqual(result.returncode, 0, result.stderr)
        family, cards = self.sheet.read_text().split("<h2>Per-icon comparison</h2>")
        for name in ("search.svg", "settings.svg", "bell.svg"):
            self.assertIn(f'title="{name}"', family)
            self.assertNotIn(f'<h3>{name}</h3>', cards)
        self.assertIn("<h3>saved-memory.svg</h3>", cards)
        self.assertIn("Missing SVG", cards)
        self.assertEqual(json.loads(self.key.read_text())["sizes"], [16])

    def test_sheet_shows_the_whole_family_in_icon_only_strips(self):
        (self.candidate / "background-agent.svg").write_text(SVG, encoding="utf-8")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        sheet = self.sheet.read_text(encoding="utf-8")
        family, cards = sheet.split("<h2>Per-icon comparison</h2>")
        strips = re.findall(r'<div class="toolbar"[^>]*>(.*?)</div>', family)
        self.assertEqual(len(strips), 8)
        for strip in strips:
            self.assertEqual(re.findall(r'title="([^"]+)"', strip), [
                "search.svg", "pencil.svg", "background-agent.svg", "bell-off.svg",
            ])
            self.assertNotRegex(strip, r"<span>[^<]+</span>")
            self.assertEqual(strip.count("fixture-divider"), 1)
        self.assertEqual([strip.count("<svg") for strip in strips].count(4), 4)
        self.assertEqual(re.findall(r'<article class="glyph-card"><h3>(.*?)</h3>', cards), [
            "pencil.svg", "background-agent.svg", "bell-off.svg",
        ])

    def test_sheet_includes_fixture_icons_in_cards_if_the_arms_differ(self):
        fixture = (self.fixture / "search.svg").read_text(encoding="utf-8")
        (self.baseline / "search.svg").write_text(fixture, encoding="utf-8")
        (self.candidate / "search.svg").write_text(fixture.replace('r="4.25"', 'r="5"'), encoding="utf-8")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        family, cards = self.sheet.read_text(encoding="utf-8").split("<h2>Per-icon comparison</h2>")
        self.assertIn('<h3>search.svg</h3>', cards)
        for section in (family, cards):
            self.assertIn('r="4.25"', section)
            self.assertIn('r="5"', section)

    def test_sheet_rejects_invalid_args_before_writing(self):
        for extra, options, message in (
            (("--sizes", "16,0"), {}, "positive integers"),
            ((), {"arms": [f"baseline={self.baseline}", f"baseline={self.candidate}"]}, "each arm once"),
            ((), {"arms": [f"baseline={self.baseline}", f"candidate={self.root / 'absent'}"]}, "directory"),
            ((), {"sheet": self.key}, "separate paths"),
        ):
            with self.subTest(extra=extra, options=options):
                result = self.invoke(*extra, **options)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(self.sheet.exists())
                self.assertFalse(self.key.exists())

    def test_sheet_rejects_run_labels_in_svg_paint_before_writing(self):
        for identity in ("claude", "baseline", "c407937"):
            with self.subTest(identity=identity):
                (self.candidate / "pencil.svg").write_text(SVG.replace(
                    "<path", f'<path stroke="var(--{identity}, currentColor)"', 1,
                ))
                result = self.invoke()
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("review identity metadata in SVG attributes", result.stderr)
                self.assertFalse(self.sheet.exists())
                self.assertFalse(self.key.exists())

    def test_sheet_rejects_unsafe_svg_before_writing(self):
        (self.candidate / "pencil.svg").write_text(SVG.replace("<path", "<script"), encoding="utf-8")
        result = self.invoke()
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("unsupported SVG element", result.stderr)
        self.assertFalse(self.sheet.exists())
        self.assertFalse(self.key.exists())
