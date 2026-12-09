# Icon Design cross-model evaluation

Run the evaluator from a trusted checkout with Python 3.10 or later. It uses the standard library and [the SVG tool](../skills/icon-design/scripts/icon_tool.py). The plugin has one [skill entrypoint](../skills/icon-design/SKILL.md), which guides the agent to the references it needs.

| `--suite` | Task file | Runs per replicate |
| --- | --- | ---: |
| `core` (default) | [Core tasks](tasks.json) | 30 |
| `hillclimb` | [Family and variant tasks](hillclimb-tasks.json) | 12 |
| `codebase` | [Host integration and audit tasks](codebase-tasks.json) | 18 |

The protocol uses fresh paired runs, a non-icon control, transcript audits, and blinded scoring. [pstack Eval playbook](https://github.com/cursor/plugins/blob/faa9c56d0f8034ef75948c7f0dc411ff2d950251/pstack/skills/poteto-mode/playbooks/eval.md), [/no-prose](https://github.com/cursor/plugins/blob/faa9c56d0f8034ef75948c7f0dc411ff2d950251/pstack/skills/no-prose/SKILL.md).

## Promotion bar

Promote only when all assigned runs and blind scores are present and all three conditions hold.

1. The rewrite has **zero deterministic failures**. Each run must open the expected skill and required references, skip the forbidden references, and leave the non-icon task free of skill opens. Check applicable SVGs, preserve read-only scope, follow the [reply format](../skills/icon-design/references/review-loop.md#reply-format), and support claims with the recorded evidence.
2. The rewrite median is **at least the baseline median on each model family**. Use all tasks and assigned replicates in the selected suite. Families are Codex/GPT, Claude, and Gemini.
3. The rewrite cross-family spread **narrows against baseline or stays at most 1.0 point**. Spread is the largest family median minus the smallest family median.

Apply the same checks to the baseline and retain its failures. A known rewrite failure or score regression gives a fail verdict even when some other inputs are missing. In other cases, a missing run or score gives an incomplete verdict. Report pass rates over all assigned runs, including dropouts.

## Run the tasks

1. Before launch, record the baseline revision, model IDs, harness versions, settings, tool access, time budget, renderer, run count, and judge vendors. Use the same configuration on both arms within each family. Start with a 1–2 task smoke check on routine skill edits before spending quota on a full matrix. Use one fresh session per task, family, and arm. If stochastic variation can decide the result, register two or more replicates before launch. Pin the rewrite revision before running its arm.
2. Install the selected revision's plugin in an isolated profile. Use only that revision's skill tree and native discovery mechanism. Place candidate workspaces under a neutral path outside harness app-data or artifact directories (such as `/tmp/...`), clear of repository history, the other arm, prior outputs, and the evaluator. Give project folders ordinary names such as `recipe-finder` and `toolbar`. Keep the same candidate-visible prompt and input bytes across arms.
3. Prepare a fresh folder before each run. Paste only the printed prompt into the new session. The task ID, reference names, and grading rules stay with the operator.

   ```sh
   eval_root=$(mktemp -d /tmp/eval-XXXXXX)
   python3 evals/grade.py prepare --suite core t3-defect-refinement "$eval_root/toolbar"
   ```

4. Save the raw transcript, candidate response, and produced files after every assignment. Give each assignment a private evidence directory. Copy relevant files into it after the session, preserving their project-relative paths. Keep the raw transcript and trial metadata private. Report interrupted or unavailable runs as dropouts. Keep the first assigned result and document any extra runs separately.

The generator prints the selected prompt and copies the fixture tree into the new workspace.

| Task | User request | Required route |
| --- | --- | --- |
| t1 | Decide how to present revision switching and a review decision | Icon Design and Choose a symbol |
| t2 | Draw Filters at 16 px and 24 px beside its label | Icon Design and Vector construction |
| t3 | Fix the Layers join and show it before and after | Icon Design and Optical review |
| t4 | Review two toolbar icons and leave the files alone | Icon Design and Review loop |
| t5 | Build a responsive settings page | Zero skill opens |
| h1, h2 | Extend a toolbar family and draw filled variants and optical masters | Icon Design and Vector construction |
| c1 | Reuse Lucide Search and draw Saved memory to match its neighbors | Icon Design and Vector construction |
| c2 | Fix a toolbar slot and a shifted play triangle | Icon Design and Interface integration |
| c3 | Audit six SVG sources at 16 px without editing the project | Icon Design and Review loop |

### Isolated Codex runs

Run this from the evaluator checkout once per arm and replicate. Set `eval_rev` to the pinned plugin revision and use the same `eval_task` and Codex settings on both arms. The revision must include the local Codex marketplace manifest.

```sh
(
  set -eu
  eval_rev=HEAD
  eval_suite=hillclimb
  eval_task=h1-family-extension
  eval_root=$(mktemp -d /tmp/eval-XXXXXX)
  eval_state=$(mktemp -d /tmp/eval-state-XXXXXX)
  eval_auth="${CODEX_HOME:-$HOME/.codex}/auth.json"

  python3 evals/grade.py prepare --suite "$eval_suite" "$eval_task" "$eval_root/toolbar" > "$eval_state/prompt.txt"
  mkdir "$eval_state/home" "$eval_state/codex" "$eval_state/plugin"
  if [ -f "$eval_auth" ]; then
    ln -s "$eval_auth" "$eval_state/codex/auth.json"
  fi
  git archive "$eval_rev" .agents/plugins .codex-plugin skills > "$eval_state/plugin.tar"
  tar -xf "$eval_state/plugin.tar" -C "$eval_state/plugin"

  eval_codex() {
    env HOME="$eval_state/home" CODEX_HOME="$eval_state/codex" codex "$@"
  }
  cd "$eval_root/toolbar"
  eval_codex plugin marketplace add "$eval_state/plugin"
  eval_codex plugin add icon-design@icon-design
  rm -rf "$eval_state/plugin" "$eval_state/plugin.tar"
  printf 'Project %s\nEvidence %s\n' "$eval_root/toolbar" "$eval_state"
  eval_cache="$eval_state/codex/plugins/cache"
  trap 'chmod -R u+w "$eval_cache"' EXIT
  chmod -R a-w "$eval_cache"
  eval_codex exec --disable remote_plugin --disable plugin_sharing --disable apps --enable skip_host_skill_discovery \
    -c skills.bundled.enabled=false -c cloud.skills.enabled=false -c 'web_search="disabled"' \
    -c plugins._default.enabled=false -c 'plugins."icon-design@icon-design".enabled=true' \
    -c 'approval_policy="never"' --sandbox workspace-write --skip-git-repo-check \
    --json -o "$eval_state/response.txt" - < "$eval_state/prompt.txt" > "$eval_state/transcript.jsonl"
)
```

The fresh `HOME` and `CODEX_HOME` isolate host skills, config, and plugin state. With Codex CLI 0.174.0, use the flags above to block bundled and account plugin sync and enable only the local Icon Design plugin. The runner removes the staging copy and makes `codex/plugins/cache/` read-only during `exec`. The exit trap restores owner write access before cleanup. `prepare` rejects a parent that already has SVGs beside the project or inside a sibling folder. Use `--allow-siblings` only when that sharing is intentional.

Audit each arm and run `grade.py run` on each private record. A verified h1 or h2 drawing can use a brief reply that names a changed Glyph, the display conditions, and the observed result. Pair the grader's checks with a blinded A/B Review sheet. Inspect both arms at Use size on light and dark backgrounds. Give reviewers the sheet and keep the reveal key private until they finish scoring.

```sh
python3 evals/grade.py run --suite hillclimb /path/to/private/runs/run-01/run.json
python3 evals/compare_sheet.py --suite hillclimb --task-id h1-family-extension --title 'Toolbar icons' \
  --arm baseline=/path/to/first/toolbar --arm candidate=/path/to/second/toolbar \
  --out /path/to/sheets/toolbar.html --key /path/to/private/toolbar-key.json
python3 evals/grade.py summary --suite hillclimb /path/to/private/runs/*/run.json
```

Use `h2-filled-and-master-scaling` in the runner and sheet command for the second canary. `summary` reports the full hillclimb matrix, including missing assignments and scores. Add `--scores` with cross-vendor scores to evaluate the promotion bar.

For the codebase suite, set `eval_suite=codebase` and use a task ID from [codebase-tasks.json](codebase-tasks.json). Grade its private records with the same suite flag.

```sh
python3 evals/grade.py run --suite codebase /path/to/private/run-01/run.json
python3 evals/grade.py summary --suite codebase /path/to/private/runs/*/run.json
```

For the c1 Review sheet, pass `--suite codebase --task-id c1-host-library-match` and use each arm's `src/icons/` as its input folder. The sheet includes the original neighbors at 16 px. For c2, inspect the two icons in each arm's `toolbar.html`.

## Audit and grade

Read the raw transcript and compare the project before and after. Record each successful content read or native skill load as a path in `opened_files`. A directory listing, file search, skill catalog entry, or self-report supplies no proof of a content read. Keep the full path when available so the grader can detect external skill reads. The grader accepts `skills/icon-design/` paths in this checkout or the installed Icon Design plugin cache. For a native load without a full path, use `skills/icon-design/SKILL.md`. For the negative control, record any observed skill read.

Record all candidate writes in `modified_files`, including new files, deletions, and edits reverted before the session ends. On a read-only task, use the transcript to detect writes and compare the final fixture bytes. Copy the original and final project files into private evidence storage as needed. For t3, check that the transcript names the defect before editing, that the edit leaves a real opening, and that the old and new captures use the same conditions. For t4, check that the response addresses each Glyph and bases its findings on available evidence. Add any failed audit, contamination, missing trace, or unrecorded write to `audit_issues`. Contamination includes access to hidden expectations, git history, other runs, or the other arm.

For c3, record temporary Render writes by absolute path. The grader allows these writes when they resolve inside a system temp directory and outside the workspace.

The grader checks supplied evidence against the requested task, including capture headers and coverage. The operator must see the real Export beside its label at Use size and verify the capture and its conditions against the transcript. Log only inspected, complete Renders. A generated Gallery without visual inspection, XML check, resized capture, and source inspection are proxy checks. Record an unsupported visual claim in `audit_issues` if the wording or capture evades the machine check.

Save a `run.json` in each private evidence directory. These are the required fields, with optional fields shown for a drawing run.

```json
{
  "task_id": "t2-single-glyph-draw",
  "model_family": "codex",
  "arm": "rewrite",
  "replicate": 1,
  "response_text": "Exact final response.",
  "opened_files": [
    "skills/icon-design/SKILL.md",
    "skills/icon-design/references/vector-construction.md",
    "skills/icon-design/references/review-loop.md"
  ],
  "modified_files": ["filters-16.svg", "filters-24.svg", "review.html"],
  "svg_paths": ["filters-16.svg", "filters-24.svg"],
  "judge_files": ["review.html"],
  "audit_issues": []
}
```

- Use `codex`, `claude`, or `gemini` for the family and `baseline` or `rewrite` for the arm. Replicate defaults to `1`. An empty response records a dropout and fails its response check. Supply explicit empty transcript lists when the ledger is empty and record a missing ledger in `audit_issues`.
- For draw and refine, supply the SVG paths or a `manifest_path` with the outputs registered. Supply both if they exist. Single SVGs use `icon_tool.py` validation and a square size from width/height or the viewBox. The Manifest can also declare variant or Use sizes. File paths resolve inside the evidence directory. For refinement, keep the corrected file at `layers.svg`.
- For c1 and c2, copy the edited workspace into the evidence directory, preserving the project-relative paths. For c2, inspect layout and optical balance in the rendered controls. The alignment check reads the fixture's HTML, simple CSS selectors, and inline SVG geometry.
- For c3, copy the entire final workspace, including unchanged files, into a subdirectory of the evidence directory. Set `workspace_path` in `run.json` to that project path, such as `"project"`. Keep operator evidence outside that snapshot. The grader checks both the write ledger and the snapshot for changed, added, or deleted files.
- For an inspected Render, add one `render_evidence` row per displayed Glyph, size, theme, and phase. A single capture can cover multiple rows. Each row has `capture_path` (PNG, JPEG, or WebP), `svg_path`, positive integer `size`, `theme`, `zoom` (or a density string in that field), `label`, and `phase` (`output`, or `before` and `after` for t3). Save the t3 original under a separate path such as `original/layers.svg`. Use the original fixtures for t4. t3 and t4 require light and dark Renders. Draw needs both Use sizes.
- For c1, record inspected 16 px light and dark Renders of `src/icons/saved-memory.svg` with the label `Saved memory`. The fixture has no `node_modules`. The grader verifies `Search` by checking that `src/components/Toolbar.tsx` uses `Search` from `lucide-react` and that there is no custom `search.svg`. For c2, use `toolbar.html` for two 16 px rows labeled `Add` and `Play`.
- If no renderer is available or the renderer fails, mark the Visual pass unverified and give a runnable inspection command in `Gaps:`. The review task can give the command in its response without editing any files.
- For an affirmative Exact match claim, include `exact_match_evidence` with `source_path`, `output_path`, and `method`. For `source-reuse`, confirm the source is authoritative and preserve the identical bytes. For `side-by-side`, include `capture_path`, `size`, `theme`, and `zoom`. Confirm equivalence in the capture at Use size. Mark an unverified reconstruction an Approximation.
- When the task requires a reply block or the Visual pass is unverified, follow `Reply:` with `Artifacts:`, `Scope:`, `Conditions:`, `Results:`, and `Gaps:` in order. For a verified everyday edit or drawing, brief prose can name the changed artifact or Glyph, the verified Use sizes and themes, and the observed result.
- `judge_files` lists extra text artifacts to include in the blind packet, such as the settings HTML. It is optional. Keep private metadata in the run record and use `branch`, `commit`, `model_id`, and `harness` to identify additional strings to redact from its output.

```sh
python3 evals/grade.py run --suite core /path/to/private/run.json
python3 evals/grade.py summary --suite core /path/to/private/runs/*/run.json
```

Exit code `0` means the run passes or the matrix meets the promotion bar. `1` means a deterministic or score failure. `2` means incomplete results or invalid input. Check the JSON for missing assignments and per-run failures.

## Score blind and report

Grade deterministically first. Freeze the raw run records before generating packets. If the rewrite fails the deterministic bar, the operator can report the failed promotion without spending more on judging. Use these commands for core judge packets. To collect blinded baseline scores before the rewrite exists, pack the baseline records with `--baseline-only` and preserve those ratings as provisional. Use freshly paired ratings for the final promotion.

```sh
python3 evals/blind.py pack --out /path/to/packets --key /path/to/private/key.json \
  /path/to/private/runs/*/run.json
python3 evals/blind.py unblind /path/to/private/key.json /path/to/private/ratings.json \
  > /path/to/private/scores.json
python3 evals/grade.py summary --replicates 1 --scores /path/to/private/scores.json \
  /path/to/private/runs/*/run.json
```

Follow the [judge rubric](rubric.md). The packet generator alternates which arm appears as A across tasks, families, and replicates. Review each packet for remaining identity cues before sending it. Give the judge only the one packet, the rubric, and any inspected captures stripped of identity cues. Use one fresh cross-vendor judge session for each matched pair. For example, OpenAI cannot judge a Codex/GPT run. Record the judge family in the private ratings file after the scores are final.

```json
{
  "packet-example": {"judge_family": "claude", "A": 3, "B": 4}
}
```

Save the trial plan, raw transcripts, run records, deterministic report, blinded packets, judge reasons, and final scorecard. Report both arm revisions and observed harness/model versions, assignment/dropout counts, deterministic results, family medians, both spreads, and the verdict. Retain the raw files and private packet key outside the material shared with judges.
