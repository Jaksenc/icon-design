# Evaluation summary (`v0.2.0`)

This repository ships deterministic grading and blinded review tooling across three suites documented in [README.md](README.md):

- **Core (`tasks.json`):** `t1`–`t5` covering symbol selection, custom drawing, optical refinement, read-only audits, and a non-icon control task.
- **Hillclimb (`hillclimb-tasks.json`):** `h1`–`h2` covering family extension beside starter fixtures, filled/outline weight matching with transparent cutouts, and distinct 16 px / 24 px Masters.
- **Codebase (`codebase-tasks.json`):** `c1`–`c3` covering host-library reuse and stroke matching, live toolbar alignment, and read-only codebase SVG audits (standalone `.svg` and inline `<svg>` components).

## Key lessons folded into `v0.2.0`

1. **Single-skill entrypoint with a 1–2 reference budget:** Collapsing six stage skills into `skills/icon-design/SKILL.md` with direct links to `references/*.md` eliminated cross-skill over-triggering and cut unnecessary reference opens on drawing tasks.
2. **Concise defaults beat micro-geometry prose:** Over-prescriptive coordinate rules degraded filled slashed icons in blind comparisons. Pruning back to short structural rules, a single-sided cutout/mask preference on filled slashed Glyphs, and a clean greenfield baseline (`1.25 px` at 16 px, `1.5 px` at 24 px) improved both visual consistency and token efficiency.
3. **Accurate SVG auditing:** `icon_tool.py audit` skips `hardcoded-color` inside `<mask>` and `<clipPath>` luminance definitions while continuing to flag `svg-id`, opaque white cutouts, hardcoded visible colors, and stroke-weight outliers.

## Running fresh evaluations

Follow [README.md](README.md) to run isolated paired arms, grade outputs with `evals/grade.py`, and generate blinded review packets with `evals/blind.py` or `evals/compare_sheet.py`.
