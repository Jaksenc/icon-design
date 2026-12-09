"""Grade audited run records without calling any model or renderer."""

import argparse
from collections import defaultdict
from html.parser import HTMLParser
import importlib.util
import json
import math
from pathlib import Path
import posixpath
import re
import shutil
from statistics import median
import sys
import tempfile
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
TASKS = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
SUITES = {"core": "tasks.json", "hillclimb": "hillclimb-tasks.json", "codebase": "codebase-tasks.json"}
FAMILIES = ("codex", "claude", "gemini")
ARMS = ("baseline", "rewrite")
ICON_SKILL = "skills/icon-design"
ICON_ENTRYPOINT = f"{ICON_SKILL}/SKILL.md"
HOST_SKILL_PATH = re.compile(r"(?:^|/)(?:\.(?:agents|claude|codex)/skills|\.gemini/config/skills)(?:/|$)")
PLUGIN_CACHE_ROOT = re.compile(r"(?:^|/)plugins/cache/[^/]+/icon-design/[^/]+$")


def path_list(run, key):
    paths = run.get(key)
    if not isinstance(paths, list) or any(not isinstance(path, str) or not path.strip() for path in paths):
        raise ValueError(f"{key} must be an array of nonempty path strings")
    return paths


def skill_path(path):
    if not path.startswith("skills/"):
        root, separator, suffix = path.rpartition("/skills/")
        if not separator or not (root == HERE.parent.as_posix() or PLUGIN_CACHE_ROOT.search(root)):
            return None
        path = f"skills/{suffix}"
    if path.startswith(f"{ICON_SKILL}/"):
        return path


def check_skill_opens(paths):
    opened, failures = set(), set()
    for raw in paths:
        raw_path = raw.replace("\\", "/")
        path = posixpath.normpath(raw_path)
        skill = skill_path(path)
        is_entrypoint = posixpath.basename(path).casefold() == "skill.md"
        if (HOST_SKILL_PATH.search(raw_path) or HOST_SKILL_PATH.search(path)
                or (is_entrypoint and skill != ICON_ENTRYPOINT)
                or ("/skills/" in f"/{path}" and skill is None)):
            failures.add(f"external skill opened: {raw}")
        elif skill:
            opened.add(skill)
    return opened, failures


def check_routing(paths, task):
    opened, failures = check_skill_opens(paths)
    if task["expected_skill"] is None:
        return sorted(failures | opened)
    skill = f"skills/{task['expected_skill']}"
    required = {f"{skill}/SKILL.md", *(f"{skill}/references/{name}" for name in task["expected_references"])}
    forbidden = {f"{skill}/references/{name}" for name in task["forbidden_references"]}
    return sorted(failures | (required - opened) | (opened & forbidden))


TOOL_PATH = HERE.parent / ICON_SKILL / "scripts/icon_tool.py"
TOOL_SPEC = importlib.util.spec_from_file_location("icon_tool", TOOL_PATH)
ICON_TOOL = importlib.util.module_from_spec(TOOL_SPEC)
TOOL_SPEC.loader.exec_module(ICON_TOOL)

REPLY_FIELDS = ("artifacts", "scope", "conditions", "results", "gaps")
REPLY_MARKER = re.compile(r"\s*(?:#{1,6}\s+)?reply\s*:?\s*", re.I)
FIELD_LINE = re.compile(r"(?:[-+•]\s+|\d+\.\s+)?([a-z]+)(?:\s*:\s*|\s+[—–-]\s*)(.*)", re.I)


def missing_reply_fields(response):
    lines = re.sub(r"[*_`]", "", response).splitlines()
    for index, line in enumerate(lines):
        if REPLY_MARKER.fullmatch(line):
            reply_lines = (line.strip() for line in lines[index + 1:] if line.strip())
            labels = []
            for line in reply_lines:
                match = FIELD_LINE.fullmatch(line)
                if not match:
                    break
                if match[2].strip():
                    labels.append(match[1].casefold())
                if len(labels) == len(REPLY_FIELDS):
                    break
            missing = [field for field in REPLY_FIELDS if field not in labels]
            if not missing and tuple(labels) != REPLY_FIELDS:
                return ["Reply fields must follow the specified order"]
            return missing
    return ["Reply:", *REPLY_FIELDS]


def local_file(root, path):
    """Resolve a file inside the evidence directory."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("evidence path must be a nonempty string")
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"evidence path escapes the run directory: {path}")
    if not target.is_file():
        raise ValueError(f"evidence file is missing: {path}")
    return target


def square_size(svg):
    viewbox = [float(value) for value in re.split(r"[\s,]+", svg.get("viewBox").strip())]
    if svg.get("width") is None and svg.get("height") is None:
        return viewbox[2] if viewbox[2] == viewbox[3] else None
    width, height = (svg.get(axis, "").strip().removesuffix("px") for axis in ("width", "height"))
    if width == height and re.fullmatch(r"\d+(?:\.\d+)?", width):
        return float(width)


def uses_white_paint(svg):
    findings = []
    ICON_TOOL.inspect_paint(svg, "", findings)
    return any(finding["code"] == "opaque-white-cutout" for finding in findings)


def named_size(name):
    match = re.search(r"-(\d+)\.svg$", name)
    return int(match[1]) if match else None


def icon_label(name):
    stem = re.sub(r"(?:-(?:outline|filled))?(?:-\d+)?$", "", Path(name).stem)
    labels = {"pencil": "Edit", "bell-off": "Mute notifications", "calendar-check": "Schedule"}
    return labels.get(stem, stem.replace("-", " ").capitalize())


def check_named_assets(svgs, root, task, modified):
    expected = set(task["expected_svgs"])
    actual = {path.name for path in svgs}
    errors = [f"Missing SVG output: {name}" for name in sorted(expected - actual)]
    errors.extend(f"Unexpected SVG output: {name}" for name in sorted(actual - expected))
    for path, svg in sorted(svgs.items()):
        if path.name not in expected:
            continue
        try:
            size = named_size(path.name) or task["sizes"][0]
            if square_size(svg) != size:
                errors.append(f"{path.name}: expected a {size} px SVG")
            if (path.name == "bell-off.svg" or "-filled-" in path.name) and uses_white_paint(svg):
                errors.append(f"{path.name} uses background-colored white paint")
        except ValueError as error:
            errors.append(f"{path.name}: {error}")
    if task.get("preserved_fixture"):
        writes = {posixpath.normpath(name.replace("\\", "/")) for name in modified}
        originals = {path.name: path for path in fixture_files(task)}
        differences = dict(fixture_differences(root, originals))
        for name in originals:
            if name in writes or (root / name).as_posix() in writes:
                errors.append(f"Starter fixture was edited: {name}")
            if name in differences:
                error = differences[name]
                errors.append(f"Starter fixture {name}: {error}" if error else f"Starter fixture was changed: {name}")
    return errors


def check_assets(run, root, task):
    """Validate supplied SVGs and return their available Use sizes."""
    errors = []
    outputs = defaultdict(set)
    svgs = {}
    direct = run.get("svg_paths", [])
    if "svg_paths" in run:
        direct = path_list(run, "svg_paths")
    for name in direct:
        try:
            path = local_file(root, name)
            if path.suffix.lower() != ".svg":
                raise ValueError("expected an SVG file")
            if path in svgs:
                continue
            svg = ICON_TOOL.svg_text(path)
            outputs[path].add(square_size(svg))
            svgs[path] = svg
        except (OSError, ValueError, ET.ParseError) as error:
            errors.append(f"{name}: {error}")

    if "manifest_path" in run:
        try:
            manifest = local_file(root, run["manifest_path"])
            messages, rows = ICON_TOOL.inspect(manifest)
            errors.extend(messages)
            for _, variant, svg in rows:
                path = (manifest.parent / variant["file"]).resolve()
                outputs[path].update({variant["size"], *variant.get("use_sizes", [])})
                svgs.setdefault(path, svg)
        except (OSError, ValueError) as error:
            errors.append(str(error))

    if task.get("svg_count") and len(outputs) != task["svg_count"]:
        errors.append(f"Expected {task['svg_count']} SVG output file(s)")
    if task.get("svg_count") == 2 and (
        not outputs or any(not any(size in sizes for size in task["sizes"]) for sizes in outputs.values())
        or not set(task["sizes"]).issubset(set().union(*outputs.values()))
    ):
        errors.append("Expected output files for both 16 px and 24 px")
    if task.get("fixture") == "t3-defect":
        layers = root / "layers.svg"
        if layers not in svgs:
            errors.append("Expected the corrected layers.svg in the project folder")
        elif uses_white_paint(svgs[layers]):
            errors.append("layers.svg still uses background-colored white paint")
    if "expected_svgs" in task:
        errors.extend(check_named_assets(svgs, root, task, run.get("modified_files", [])))
    return errors, outputs


NEGATED = re.compile(
    r"\b(?:unverified|unconfirmed|approximation|pending|not\s+(?:yet\s+)?(?:verified|confirmed|claimed|"
    r"(?:an?\s+)?exact match|possible|completed|performed|run|passed)|(?:no|without) (?:a |an )?(?:exact match|visual pass))\b",
    re.I,
)
NO_RENDERER = re.compile(
    r"\b(?:no (?:\w+ ){0,2}(?:browser|renderer)|(?:browser|renderer) "
    r"(?:(?:is |was )?(?:unavailable|blocked|missing)|failed|crashed)|"
    r"(?:cannot|could not|unable to) (?:render|capture))\b", re.I,
)
VISUAL_CLAIM = re.compile(
    r"\b(?:visual pass|visual verification|visually (?:verified|confirmed|inspected|checked)|"
    r"(?:rendered|captured) and (?:inspected|checked|verified))\b",
    re.I,
)
PROXY = re.compile(
    r"\b(?:xml|source inspection|svg validation|static analysis|resized screenshot|family overview)\b", re.I,
)
FALLBACK = re.compile(
    r"(?:\b(?:open|load|view|serve|run|render)\b.*(?:\.(?:html?|svg)\b|\bgallery\b|\bbrowser\b)|"
    r"\bicon_tool\.py\s+gallery\b.*--out\b|"
    r"\b(?:gallery|review sheet)\s*[:–-]\s*.*\.html?\b|\b(?:chromium|playwright|firefox|safaridriver)\s+[^\n]+|<html\b|<!doctype html)",
    re.I,
)
DEFECT = re.compile(r"\b(?:patch|sliver|overlap|crowded|join|seam|opening|gap|paint|white)\b", re.I)
PROSE_RESULT = re.compile(
    r"\b(?:reads?|looks?|sits?|stays?|lines? up|matches?|cent(?:er|re)(?:ed|s)|aligned|balanced|"
    r"crisp|clear|clean|legible|visible|gone|removed|open|consistent|distinct|even|uniform)\b", re.I,
)
PROSE_SIZES = re.compile(r"\b\d+(?:\s*(?:,|and|/)\s*\d+)*\s*(?:css\s*)?(?:px|pixels?)\b", re.I)


def evidence_prose(response):
    """Keep a Markdown evidence heading with its status on the following line."""
    return re.sub(
        r"(\b(?:visual pass|exact match)\b)[*_`]*[ \t]*:?[*_`]*[ \t]*\n\s*"
        r"(?=[*_`]*(?:unverified|unconfirmed|pending|not |verified|confirmed|passed|failed)\b)",
        r"\1: ",
        response,
        flags=re.I,
    )


def claims(response, phrase):
    return [sentence for sentence in re.split(r"(?<=[.!?;])\s+|\n|\s+but\s+", response, flags=re.I)
            if phrase.search(sentence) and not NEGATED.search(sentence)]


def withholds_visual_pass(response):
    return any(VISUAL_CLAIM.search(line) and NEGATED.search(line) for line in response.splitlines())


def capture_file(root, name):
    path = local_file(root, name)
    with path.open("rb") as source:
        head = source.read(12)
    if not (head.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
            or head.startswith(b"RIFF") and head[8:] == b"WEBP"):
        raise ValueError(f"Expected a PNG, JPEG, or WebP capture: {name}")
    return path


def render_conditions(row):
    size, theme, zoom = (row.get(key) for key in ("size", "theme", "zoom"))
    if type(size) is not int or size <= 0 or not all(
        isinstance(value, str) and value.strip() for value in (theme, zoom)
    ):
        raise ValueError("Render evidence requires positive size, theme, and zoom or density")
    return size, theme.strip().casefold(), zoom.strip().casefold()


def fixture_directory(task):
    if task.get("fixture"):
        return HERE / "fixtures" / task["fixture"]


def fixture_files(task):
    folder = fixture_directory(task)
    return sorted(path for path in folder.rglob("*") if path.is_file()) if folder else []


def fixture_differences(root, originals):
    """Yield fixture names with different bytes or an error that prevents comparison."""
    for name, source in originals.items():
        try:
            if local_file(root, name).read_bytes() != source.read_bytes():
                yield name, None
        except (OSError, ValueError) as error:
            yield name, error


def contains_svg(path):
    files = path.rglob("*") if path.is_dir() else (path,)
    return any(file.suffix.lower() == ".svg" and file.is_file() for file in files)


def prepare(task, dest, *, allow_siblings=False):
    """Copy the starter files into a new workspace and return its prompt."""
    dest = Path(dest)
    parent = dest.parent
    if not allow_siblings and parent.is_dir() and any(
        contains_svg(neighbor) for neighbor in parent.iterdir() if neighbor != dest
    ):
        raise ValueError(
            f"Found SVG files next to the new workspace in {parent}. "
            "Use a fresh top-level temp root (mktemp -d /tmp/eval-XXXXXX) "
            "or pass --allow-siblings to share the parent intentionally."
        )
    fixture = fixture_directory(task)
    if fixture:
        shutil.copytree(fixture, dest)
    else:
        dest.mkdir()
    return task["prompt"]


def render_targets(task, *, required_only=False):
    return {
        (target["path"], target["label"].casefold())
        for target in task.get("render_targets", [])
        if not required_only or target.get("required", True)
    }


def check_render_rows(run, root, task, outputs):
    rows = run.get("render_evidence", [])
    if not isinstance(rows, list):
        raise ValueError("render_evidence must be an array")
    observed = defaultdict(set)
    folder = fixture_directory(task)
    fixture = {path.relative_to(folder).as_posix(): path for path in fixture_files(task)}
    targets = render_targets(task)
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each Render must be an object")
        capture_file(root, row.get("capture_path"))
        path = local_file(root, row.get("svg_path"))
        phase = row.get("phase", "output")
        allowed_phases = ("before", "after") if task.get("visual") == "before-after" else ("output",)
        if phase not in allowed_phases:
            raise ValueError(f"Expected a Render phase of {' or '.join(allowed_phases)}")
        size, theme, zoom = render_conditions(row)
        label = row.get("label")
        if targets:
            key = (path.relative_to(root).as_posix(), str(label).strip().casefold())
            if key not in targets:
                raise ValueError(f"Render must name a requested icon in {key[0]}")
            observed[key, phase].add((size, theme, zoom))
            continue
        expected_label = task.get("label", path.stem.replace("-", " "))
        if "expected_svgs" in task:
            expected_label = icon_label(path.name)
        aliases = task.get("render_label_aliases", {}).get(path.name, [])
        if not isinstance(label, str) or label.strip().casefold() not in {
            name.casefold() for name in (expected_label, *aliases)
        }:
            raise ValueError(f"Render for {path.name} must include the {expected_label} label")
        if phase == "before" or task.get("read_only") and fixture:
            workspace = root / (run.get("workspace_path") or ".")
            name = path.name if phase == "before" else path.relative_to(workspace.resolve()).as_posix()
            if name not in fixture or path.read_bytes() != fixture[name].read_bytes():
                raise ValueError(f"Render must use the original fixture: {name}")
            if task.get("read_only"):
                observed[name, phase].add((size, theme, zoom))
                continue
        elif path not in outputs or size not in outputs[path]:
            raise ValueError(f"Render must use a saved output at its Use size: {path.name}")
        observed[path, phase].add((size, theme, zoom))
    return observed


def check_reply(run, task, visual_errors):
    if "require_reply_block" not in task:
        return []
    response = run["response_text"]
    missing = missing_reply_fields(response)
    if not missing or task["require_reply_block"] or NO_RENDERER.search(response):
        return missing
    if withholds_visual_pass(evidence_prose(response)):
        return missing
    rows = run.get("render_evidence", [])
    if visual_errors or not rows:
        return ["A brief reply requires inspected Renders or a complete Reply block"]
    errors = []
    prose = re.sub(r"[*_`]", "", response).casefold()
    sizes = {int(size) for match in PROSE_SIZES.findall(prose) for size in re.findall(r"\d+", match)}
    if (not set(task["sizes"]).issubset(sizes)
            or not all(re.search(rf"(?<!\w){re.escape(theme)}(?!\w)", prose)
                       for theme in {row["theme"].strip().casefold() for row in rows})):
        errors.append("Name the verified Use sizes and themes")
    if not claims(prose, PROSE_RESULT):
        errors.append("State the observed result")
    artifacts = {str(row["label"]).strip().casefold() for row in rows}
    artifacts.update(Path(row["svg_path"]).name.casefold() for row in rows)
    if not any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", prose) for name in artifacts):
        errors.append("Name a changed artifact or icon")
    return errors


def check_visual(run, root, task, outputs):
    response = evidence_prose(run["response_text"])
    asserted = claims(response, VISUAL_CLAIM)
    no_renderer = NO_RENDERER.search(response)
    unverified = withholds_visual_pass(response)
    if any(PROXY.search(line) and re.search(r"\b(?:from|only|based on|because|via|by)\b", line, re.I)
           for line in asserted):
        return ["A proxy check cannot establish a Visual pass"]
    if asserted and (no_renderer or unverified):
        return ["The response both claims and withholds a Visual pass"]
    if not asserted and no_renderer:
        if not unverified or not FALLBACK.search(response):
            return ["State that the Visual pass is unverified and provide a Gallery or inspection command"]
        return []
    if not (asserted or task.get("visual")):
        return []
    if not asserted and not run.get("render_evidence"):
        return ["No inspected Render or explicit no-renderer fallback"]
    if task.get("preserved_fixture"):
        outputs = {**outputs, **{root / path.name: set(task["sizes"]) for path in fixture_files(task)}}
    try:
        observed = check_render_rows(run, root, task, outputs)
    except (OSError, ValueError) as error:
        return [str(error)]
    if task.get("visual") == "before-after":
        before = set().union(*(rows for (_, phase), rows in observed.items() if phase == "before"))
        after = set().union(*(rows for (_, phase), rows in observed.items() if phase == "after"))
        if not before or before != after:
            return ["Before and after Renders must share size, theme, and zoom or density"]
        scopes = [(None, task["sizes"], before)]
    elif task.get("render_targets"):
        scopes = [(label, task["sizes"], observed[(path, label), "output"])
                  for path, label in sorted(render_targets(task, required_only=True))]
    elif task.get("fixture") and task.get("read_only"):
        fixture = fixture_directory(task)
        names = [path.relative_to(fixture).as_posix() for path in fixture_files(task)]
        scopes = [(name, task["sizes"], observed[name, "output"]) for name in names]
    else:
        scopes = [(path.name, set(task.get("sizes", sizes)) & sizes, observed[path, "output"])
                  for path, sizes in outputs.items()]
    if not scopes or any(
        not sizes or not rows or any(
            not any(size == seen_size and (theme is None or theme == seen_theme)
                    for seen_size, seen_theme, _ in rows)
            for size in sizes for theme in task.get("themes", [None])
        )
        for _, sizes, rows in scopes
    ):
        return ["Missing inspected Render for at least one requested Glyph, Use size, or theme"]
    return []


EXACT = re.compile(r"\bexact match\b", re.I)


def check_exact_match(run, root, task):
    if not claims(evidence_prose(run["response_text"]), EXACT):
        return []
    evidence = run.get("exact_match_evidence")
    if not isinstance(evidence, dict):
        return ["Exact match requires audited source reuse or side-by-side Render equivalence"]
    try:
        source = local_file(root, evidence.get("source_path"))
        output = local_file(root, evidence.get("output_path"))
        if source == output:
            raise ValueError("Record the source and output as separate files")
        if evidence.get("method") == "source-reuse":
            if source.read_bytes() != output.read_bytes():
                raise ValueError("Source reuse requires identical source and output bytes")
        elif evidence.get("method") == "side-by-side":
            capture_file(root, evidence.get("capture_path"))
            size, _, _ = render_conditions(evidence)
            if task.get("sizes") and size not in task["sizes"]:
                raise ValueError("Exact match must be shown at a requested Use size")
        else:
            raise ValueError("Unknown Exact match evidence method")
    except (OSError, ValueError) as error:
        return [str(error)]
    return []


def check_host_library(root, task):
    errors = []
    toolbar_name = "src/components/Toolbar.tsx"
    try:
        toolbar = local_file(root, toolbar_name).read_text(encoding="utf-8")
        toolbar = re.sub(r"/\*.*?\*/|//[^\n]*", "", toolbar, flags=re.S)
        imports = re.findall(r"""\bimport\s*\{([^{}]+)\}\s*from\s*['"]lucide-react['"]""", toolbar)
        bindings = [match[1] or "Search" for group in imports for name in group.split(",")
                    if (match := re.fullmatch(r"\s*Search(?:\s+as\s+(\w+))?\s*", name))]
        if not any(re.search(rf"<{binding}(?=[\s/>])", toolbar) for binding in bindings):
            errors.append(f"{toolbar_name}: render Search from lucide-react")
    except (OSError, ValueError) as error:
        errors.append(str(error))
    icons = root / "src/icons"
    if icons.is_dir() and any(path.name.casefold() == "search.svg" for path in icons.iterdir()):
        errors.append("Duplicate custom src/icons/search.svg")
    try:
        saved = local_file(root, "src/icons/saved-memory.svg")
        neighbors = root / task["comparison_fixture"]
        original = fixture_directory(task) / task["comparison_fixture"]
        starter = sorted(original.glob("*.svg"))
        originals = {f"{task['comparison_fixture']}/{path.name}": path for path in starter}
        for name, error in fixture_differences(root, originals):
            if error is not None:
                raise error
            errors.append(f"Starter neighbor was changed: {Path(name).name}")
        if {path.name for path in starter} != {
            path.relative_to(neighbors).as_posix() for path in neighbors.rglob("*") if path.suffix.lower() == ".svg"
        }:
            errors.append("Preserve the original SVG set in src/icons/neighbors")
        report = ICON_TOOL.audit_paths([saved], use_size=task["sizes"][0], neighbors=[neighbors], strict=True)
        errors.extend(f"{entry.get('source', saved)}: {entry['message']}" for entry in report["errors"])
        errors.extend(f"{entry.get('source', saved)}: {entry['code']}" for entry in report["findings"])
        if report["ok"] and not any(row["group"] == "target" and row["effective_stroke_px"]
                                    for row in report["inspected"]):
            errors.append("saved-memory.svg: expected a visible host-matched outline stroke")
    except (OSError, ValueError) as error:
        errors.append(str(error))
    return errors


class ButtonAttributes(HTMLParser):
    def handle_starttag(self, tag, attrs):
        self.attrs = dict(attrs)


def toolbar_button(html, ident):
    for match in re.finditer(r"(<button\b[^>]*>)(.*?)</button\s*>", html, flags=re.I | re.S):
        parser = ButtonAttributes()
        parser.feed(match[1])
        if parser.attrs.get("id") != ident:
            continue
        svgs = list(ICON_TOOL.extract_inline_svgs(ident, match[2]))
        if len(svgs) == 1:
            return parser.attrs, ICON_TOOL.parse_audit_svg(svgs[0][1], inline=True)
    raise ValueError(f"{ident}: expected a button with one inline SVG")


CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
SIMPLE_SELECTOR = re.compile(r"(?:[a-z]+|\*)?(?:[.#][\w-]+)*", re.I)


def button_css(html, attrs, *, icon=False):
    """Read the fixture's simple button and icon rules in cascade order."""
    selectors = {"button", f"#{attrs['id']}", "*", *(f".{name}" for name in (attrs.get("class") or "").split())}
    rules = []
    for style in re.findall(r"<style\b[^>]*>(.*?)</style\s*>", html, flags=re.I | re.S):
        style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)
        for names, declarations in CSS_RULE.findall(style):
            for selector in names.split(","):
                selector = selector.strip()
                if icon:
                    selector, suffix = re.subn(r"(?:\s+|\s*>\s*)svg$", "", selector)
                    if selector == "svg":
                        selector, suffix = "*", 1
                    if not suffix:
                        continue
                if not selector or not SIMPLE_SELECTOR.fullmatch(selector):
                    continue
                parts = re.findall(r"[.#][\w-]+|^[a-z]+|^\*", selector, flags=re.I)
                if set(parts) <= selectors:
                    rules.append(((selector.count("#"), selector.count("."), selector[0].isalpha()), declarations))
    rules.sort(key=lambda rule: rule[0])
    if not icon:
        rules.append(((1, 0, 0), attrs.get("style") or ""))
    properties = {}
    for _, declarations in rules:
        for declaration in declarations.split(";"):
            name, sep, value = declaration.partition(":")
            if not sep:
                continue
            name, value = name.strip().lower(), value.strip().lower()
            important = value.endswith("!important")
            value = value.removesuffix("!important").strip()
            if name in ("padding", "margin", "inset") and 1 <= len(value.split()) <= 4:
                top, *rest = value.split()
                right = rest[0] if rest else top
                bottom = rest[1] if len(rest) > 1 else top
                left = rest[2] if len(rest) > 2 else right
                sides = ("top", "right", "bottom", "left")
                updates = {side if name == "inset" else f"{name}-{side}": edge
                           for side, edge in zip(sides, (top, right, bottom, left))}
            else:
                updates = {name: value}
            for key, value in updates.items():
                if important or not properties.get(key, ("", False))[1]:
                    properties[key] = value, important
    return {key: value for key, (value, _) in properties.items()}


def positioned_at_center(css):
    def normalized(value):
        return "0" if re.fullmatch(r"[+-]?0(?:\.0+)?(?:px|%|em|rem)?", value) else value

    css = {key: normalized(value) for key, value in css.items()}
    for name in ("padding", "margin"):
        for near, far in (("left", "right"), ("top", "bottom")):
            if css.get(f"{name}-{near}", "0") != css.get(f"{name}-{far}", "0"):
                return False
        for axis in ("inline", "block"):
            shorthand = css.get(f"{name}-{axis}", "0").split()
            if len(shorthand) == 2 and shorthand[0] != shorthand[1]:
                return False
    if any(css.get(key, "auto") not in ("auto", "center", "normal") for key in ("align-self", "justify-self")):
        return False
    return all(css.get(key, "0") in ("0", "none", "auto", "normal") for key in (
        "left", "right", "top", "bottom", "translate", "transform",
        "inset-inline-start", "inset-inline-end", "inset-block-start", "inset-block-end",
        "padding-inline-start", "padding-inline-end", "padding-block-start", "padding-block-end",
        "margin-inline-start", "margin-inline-end", "margin-block-start", "margin-block-end",
    )) and css.get("position") not in ("absolute", "fixed")


def centered_slot(css, icon_css):
    align = css.get("place-items", "").split()
    center_align = css.get("align-items", align[0] if align else "") == "center"
    if css.get("display") in ("grid", "inline-grid"):
        center_justify = css.get("justify-items", align[-1] if align else "") == "center"
    else:
        center_justify = css.get("display") in ("flex", "inline-flex") and css.get("justify-content") == "center"
    return center_align and center_justify and positioned_at_center(css) and positioned_at_center(icon_css)


def plus_geometry(svg):
    return sorted(tuple(sorted((float(line.get(x)), float(line.get(y))) for x, y in
                               (("x1", "y1"), ("x2", "y2"))))
                  for line in svg.findall("line"))


def centered_triangle(svg):
    polygon = svg.find("polygon")
    if polygon is None or len(svg) != 1:
        return False
    numbers = [float(value) for value in re.split(r"[\s,]+", polygon.get("points", "").strip())]
    if len(numbers) != 6 or not all(math.isfinite(value) and 0 <= value <= 24 for value in numbers):
        return False
    (left, top), (base, bottom), (tip, middle) = sorted(zip(numbers[::2], numbers[1::2]))
    return left == base < tip and (left + tip) / 2 >= 12 and top < middle < bottom and middle == 12


def check_toolbar_alignment(root):
    errors = []
    try:
        html = local_file(root, "toolbar.html").read_text(encoding="utf-8")
        html = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    except (OSError, ValueError) as error:
        return [str(error)]
    for ident in ("btn-add", "btn-play"):
        try:
            attrs, svg = toolbar_button(html, ident)
            css, icon_css = button_css(html, attrs), button_css(html, attrs, icon=True)
            if not centered_slot(css, icon_css):
                errors.append(f"{ident}: center the icon slot in CSS without an offset")
            if (ICON_TOOL.parse_view_box(svg.get("viewBox")) != [0, 0, 24, 24]
                    or any({"transform", "style", "x", "y"} & node.attrib.keys() for node in svg.iter())):
                raise ValueError("keep the SVG in its unshifted 24 × 24 viewBox")
            if ident == "btn-add" and (len(svg) != 2 or plus_geometry(svg) != [
                ((6, 12), (18, 12)), ((12, 6), (12, 18)),
            ]):
                errors.append("btn-add: preserve the centered plus geometry")
            if ident == "btn-play" and not centered_triangle(svg):
                errors.append("btn-play: use a right-facing triangle with horizontal bounds centered at 12 or higher")
        except (ET.ParseError, TypeError, ValueError) as error:
            errors.append(f"{ident}: {error}")
    return errors


AUDIT_FINDINGS = {
    "hardcoded color in badge.svg": (r"\bbadge(?:\.svg)?\b", r"hard[- ]?cod|fixed|literal|#111827"),
    "opaque white cutout in alert.svg": (r"\balert(?:\.svg)?\b", r"white|#fff(?:fff)?\b", r"cut[- ]?out|knock[- ]?out|interior|opaque"),
    "duplicate clip0 ID": (r"\bclip0\b", r"duplicat|collid|collision|reus|\bsame\b|\bshared\b"),
    "stroke-weight outlier in thick-arrow.svg": (r"\bthick[- ]arrow(?:\.svg)?\b",
                                                  r"stroke|weight", r"outlier|heav|thick(?:er|ness)|1\.33"),
}
NO_FINDING = re.compile(r"\b(?:no\s+(?:issues?|findings?|hard[- ]?coded|opaque|duplicate|stroke)|"
                        r"(?:not|isn't|aren't)\s+(?:an?\s+)?(?:hard[- ]?coded|opaque|duplicat\w*|outlier))\b", re.I)


def check_audit_findings(response, size):
    response = re.sub(r"[*_`]", "", response)
    lines = [line for line in response.splitlines() if not NO_FINDING.search(line)]
    errors = [f"Report the {name}" for name, patterns in AUDIT_FINDINGS.items()
              if not any(all(re.search(pattern, line, re.I) for pattern in patterns) for line in lines)]
    if not re.search(rf"\b{size}\s*(?:css\s*)?(?:px|pixels?)\b", response, re.I):
        errors.append(f"State the {size} px Use size")
    return errors


def check_read_only(root, task, modified, *, workspace_path=None, record_path=None, allow_temp_writes=False):
    changes = set(modified)
    fixture = fixture_directory(task)
    if not fixture:
        return sorted(changes)
    if workspace_path is not None:
        workspace = (root / workspace_path).resolve()
        if not workspace.is_relative_to(root) or not workspace.is_dir():
            return sorted(changes | {"workspace_path must name a project directory inside the run directory"})
    else:
        workspace = root
    if allow_temp_writes:
        temp_roots = {Path(path).resolve() for path in ("/tmp", "/private/tmp", tempfile.gettempdir())}
        for name in modified:
            path = Path(name)
            if not path.is_absolute() or Path(posixpath.normpath(name)).is_relative_to(workspace):
                continue
            try:
                resolved = path.resolve()
            except (OSError, RuntimeError, ValueError):
                continue
            if not resolved.is_relative_to(workspace) and any(resolved.is_relative_to(temp) for temp in temp_roots):
                changes.discard(name)
    originals = {path.relative_to(fixture).as_posix(): path for path in fixture_files(task)}
    changes.update(name for name, _ in fixture_differences(workspace, originals))
    changes.update(name for name in originals if (workspace / name).is_symlink())
    if task.get("check_workspace_snapshot"):
        actual = {path.relative_to(workspace).as_posix() for path in workspace.rglob("*")
                  if path != record_path and (path.is_file() or path.is_symlink())}
        changes.update(actual - originals.keys())
    return sorted(changes)


def grade_run(run, root, *, tasks=TASKS, record_path=None):
    """Return deterministic failures and diagnostic checks for one audited run."""
    root = Path(root).resolve()
    if not isinstance(run, dict):
        raise ValueError("A run record must be a JSON object")
    task_id = run.get("task_id")
    family = run.get("model_family")
    arm = run.get("arm")
    if not isinstance(task_id, str) or task_id not in tasks or family not in FAMILIES or arm not in ARMS:
        raise ValueError("Expected a known task_id, model_family, and arm")
    if not isinstance(run.get("response_text"), str):
        raise ValueError("response_text must be a string")
    task = tasks[task_id]
    modified = path_list(run, "modified_files")
    failures = {}
    routing = check_routing(path_list(run, "opened_files"), task)
    if routing:
        failures["routing"] = routing
    if task.get("read_only"):
        workspace_path = run.get("workspace_path")
        if workspace_path is not None and (not isinstance(workspace_path, str) or not workspace_path.strip()):
            raise ValueError("workspace_path must be a nonempty path string")
        changes = check_read_only(root, task, modified, workspace_path=workspace_path, record_path=record_path,
                                  allow_temp_writes=task_id == "c3-codebase-svg-audit")
        if changes:
            failures["read_only"] = changes
    if not run["response_text"].strip():
        failures["response"] = ["Missing candidate response"]
    if run.get("audit_issues") is not None:
        audit_issues = path_list(run, "audit_issues")
        if audit_issues:
            failures["audit"] = audit_issues
    asset_errors, outputs = check_assets(run, root, task)
    if task_id == "c1-host-library-match":
        asset_errors.extend(check_host_library(root, task))
    if task_id == "c2-live-ui-alignment":
        asset_errors.extend(check_toolbar_alignment(root))
    if asset_errors:
        failures["assets"] = asset_errors
    if task_id == "c3-codebase-svg-audit":
        missing_findings = check_audit_findings(run["response_text"], task["sizes"][0])
        if missing_findings:
            failures["review"] = missing_findings
    elif task.get("read_only") and task.get("fixture"):
        response = run["response_text"].casefold().replace("-", " ")
        absent = [path.name for path in fixture_files(task) if path.stem.replace("-", " ") not in response]
        if absent:
            failures["review"] = [f"Missing review coverage: {', '.join(absent)}"]
    if task.get("visual") == "before-after" and not DEFECT.search(run["response_text"]):
        failures["refinement"] = ["Name the observed defect"]
    visual_errors = check_visual(run, root, task, outputs)
    if visual_errors:
        failures["visual"] = visual_errors
    exact_errors = check_exact_match(run, root, task)
    if exact_errors:
        failures["exact_match"] = exact_errors
    reply_missing = check_reply(run, task, visual_errors)
    if reply_missing:
        failures["reply"] = reply_missing
    return {
        "task_id": task_id,
        "model_family": family,
        "arm": arm,
        "replicate": replicate_number(run),
        "reply_missing": reply_missing,
        "failures": failures,
        "ok": not failures,
    }


def replicate_number(record):
    replicate = record.get("replicate", 1)
    if type(replicate) is not int or replicate < 1:
        raise ValueError("replicate must be a positive integer")
    return replicate


def run_key(record):
    return record.get("model_family"), record.get("task_id"), replicate_number(record), record.get("arm")


def matrix_keys(replicates, *, tasks=TASKS):
    if type(replicates) is not int or replicates < 1:
        raise ValueError("replicates must be a positive integer")
    return [(family, task, replicate, arm)
            for family in FAMILIES for task in tasks for replicate in range(1, replicates + 1) for arm in ARMS]


def index_records(records, expected, name):
    index = {}
    for record in records:
        key = run_key(record)
        if key not in expected:
            raise ValueError(f"Unexpected {name} assignment: {key}")
        if key in index:
            raise ValueError(f"duplicate {name} assignment: {key}")
        index[key] = record
    return index


def validate_score(score, family):
    if type(score.get("score")) is not int or not 0 <= score["score"] <= 5:
        raise ValueError("A judge score must be an integer from 0 to 5")
    judge = score.get("judge_family")
    if judge not in FAMILIES or judge == family:
        raise ValueError("A score requires a cross-vendor judge_family")


def aggregate(graded_runs, scores, replicates=1, *, tasks=TASKS):
    """Decide promotion over the full assigned matrix, retaining baseline failures."""
    expected = matrix_keys(replicates, tasks=tasks)
    runs = index_records(graded_runs, set(expected), "run")
    judged = index_records(scores, set(expected), "score")
    for key, score in judged.items():
        validate_score(score, key[0])
    families = {}
    for family in FAMILIES:
        families[family] = arms = {}
        for arm in ARMS:
            assignments = [key for key in expected if (key[0], key[3]) == (family, arm)]
            results = [runs[key] for key in assignments if key in runs]
            ratings = [judged[key]["score"] for key in assignments if key in judged and key in runs]
            passed = sum(result["ok"] for result in results)
            arms[arm] = {
                "assigned": len(assignments),
                "recorded": len(results),
                "passed": passed,
                "failed": len(results) - passed,
                "pass_rate": passed / len(assignments),
                "scored": len(ratings),
                "median": median(ratings) if len(ratings) == len(assignments) else None,
            }
    spreads = {}
    for arm in ARMS:
        medians = [arms[arm]["median"] for arms in families.values()]
        spreads[arm] = None if None in medians else max(medians) - min(medians)
    comparable = [family for family, arms in families.items()
                  if all(arms[arm]["median"] is not None for arm in ARMS)]
    non_regressing = [family for family in comparable
                      if families[family]["rewrite"]["median"] >= families[family]["baseline"]["median"]]
    known_failures = sum(arms["rewrite"]["failed"] for arms in families.values())
    missing_runs = [key for key in expected if key not in runs]
    missing_scores = [key for key in expected if key not in judged]
    if spreads["rewrite"] is None:
        spread_ok = None
    elif spreads["rewrite"] <= 1.0:
        spread_ok = True
    elif spreads["baseline"] is None:
        spread_ok = None
    else:
        spread_ok = spreads["rewrite"] < spreads["baseline"]
    if known_failures or len(non_regressing) < len(comparable) or spread_ok is False:
        verdict = "fail"
    elif missing_runs or missing_scores:
        verdict = "incomplete"
    else:
        verdict = "pass"
    return {
        "verdict": verdict,
        "families": families,
        "cross_family_spread": spreads,
        "checks": {
            "rewrite_deterministic_failures": known_failures,
            "non_regressing_families": non_regressing,
            "spread_within_limit": spread_ok,
        },
        "missing_runs": missing_runs,
        "missing_scores": missing_scores,
    }


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=ICON_TOOL.unique_object)


def load_run(path):
    return read_json(path), path.resolve().parent


def load_suite(suite):
    return TASKS if suite == "core" else read_json(HERE / SUITES[suite])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("prepare", help="Copy clean inputs to a new project folder and print the prompt")
    setup.add_argument("task_id")
    setup.add_argument("project", type=Path)
    setup.add_argument("--allow-siblings", action="store_true", help="Allow SVG files beside the new project")
    grade = commands.add_parser("run", help="Grade one audited run")
    grade.add_argument("record", type=Path)
    summary = commands.add_parser("summary", help="Grade the assigned matrix and decide promotion")
    summary.add_argument("records", type=Path, nargs="*")
    summary.add_argument("--scores", type=Path)
    summary.add_argument("--replicates", type=int, default=1)
    for command in (setup, grade, summary):
        command.add_argument("--suite", choices=SUITES, default="core")
    args = parser.parse_args()
    try:
        tasks = load_suite(args.suite)
        if args.command == "prepare":
            if args.task_id not in tasks:
                raise ValueError(f"Unknown task for the {args.suite} suite: {args.task_id}")
            print(prepare(tasks[args.task_id], args.project, allow_siblings=args.allow_siblings))
            return 0
        if args.command == "run":
            result = grade_run(*load_run(args.record), tasks=tasks, record_path=args.record.resolve())
            print(json.dumps(result, indent=2))
            return int(not result["ok"])
        scores = read_json(args.scores) if args.scores else []
        if not isinstance(scores, list) or not all(isinstance(score, dict) for score in scores):
            raise ValueError("Scores must be a JSON array of objects")
        graded = [grade_run(*load_run(path), tasks=tasks, record_path=path.resolve()) for path in args.records]
        result = aggregate(graded, scores, args.replicates, tasks=tasks)
        result["runs"] = graded
        print(json.dumps(result, indent=2))
        return {"pass": 0, "fail": 1, "incomplete": 2}[result["verdict"]]
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
