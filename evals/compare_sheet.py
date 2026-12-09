"""Build a blinded Review sheet from two folders of SVGs."""

import argparse
from html import escape
import json
from pathlib import Path
import random
import re
from secrets import token_hex
from string import Template
import sys
import xml.etree.ElementTree as ET

from blind import HOST_PATH, RUN_LABEL, SVG_GEOMETRY
from grade import ICON_TOOL, SUITES, fixture_directory, icon_label, load_suite, local_file, named_size


ARM_NAMES = ("baseline", "candidate")
THEMES = ("Light", "Dark")
PRIVATE_WORDS = re.compile(r"(?<![^\W_])(?:candidate|main|branch)(?![^\W_])", re.I)
IDENTITY_PATTERNS = (HOST_PATH, RUN_LABEL, PRIVATE_WORDS)
SVG_METADATA = {f"{{{ICON_TOOL.NS}}}{tag}" for tag in ("title", "desc")}
ENLARGED_SIZE = 64

PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title · Review sheet</title>
<style>
  * { box-sizing: border-box }
  html, body { margin: 0; background: transparent }
  body { color: var(--foreground, #20232a); font: 14px/1.5 var(--font-sans, system-ui, sans-serif) }
  .page { max-width: 1500px; margin: auto; padding: 4px 0 }
  p, h1, h2, h3, h4 { margin: 0 }
  h1 { font-size: 22px; line-height: 1.25 }
  h2 { font-size: 16px }
  h3 { font-size: 13px; margin-block: 12px 6px }
  h4 { font-size: 12px; margin-bottom: 6px }
  .kicker { margin-bottom: 2px; font-size: 12px; color: var(--muted-foreground, #535965) }
  .squint-label { display: inline-block; margin: 10px 0 8px; font-size: 13px; font-weight: 600; cursor: pointer }
  .measure, .glyph-card { margin-block: 10px; background: var(--card, #ffffff); color: var(--card-foreground, #20232a);
    border: 1px solid var(--border, #d7d9df); border-radius: var(--radius, 10px); padding: 12px }
  .glyph-card > h3 { margin-block: 0 8px; overflow-wrap: anywhere }
  .arms, .samples { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px }
  .theme { min-width: 0; padding: 8px 10px; border: 1px solid #d7d9df;
    border-radius: 6px; background: #ffffff; color: #20232a }
  .dark { background: #191919; color: #f4f5f7; border-color: #2f3239 }
  .theme + .theme { margin-top: 6px }
  .samples .theme { margin: 0; padding: 8px 10px; display: grid; gap: 6px; align-content: start }
  .theme-name, .diagnostic-size { display: block; font-size: 11px; margin-bottom: 2px; opacity: .75 }
  .toolbar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; padding: 4px 6px }
  .use-glyph { display: inline-flex; gap: 6px; align-items: center; min-height: 24px; font-size: 12px; line-height: 1.25 }
  .toolbar .use-glyph { flex: none; min-width: 0; max-width: 100%; position: relative }
  .toolbar svg, .diagnostic svg { max-width: 100%; height: auto }
  .fixture-divider::before { content: ""; position: absolute; inset-block: 2px; left: -6px;
    border-left: 1px solid currentColor; opacity: .22 }
  .missing-glyph { display: grid; place-items: center; border: 1px dashed currentColor; line-height: 1 }
  svg { display: block; flex: none }
  .samples .use-glyph { display: flex; align-items: center; gap: 6px; overflow-wrap: break-word }
  .diagnostic { margin: 0; padding-top: 6px; border-top: 1px solid #8884; display: flex; align-items: center; gap: 8px }
  .static-squint svg, #squint:checked ~ .content .use-glyph svg { filter: blur(var(--squint-blur)) }
  .missing { border: 1px dashed currentColor; padding: 1px 4px; font-size: 11px }
  :focus-visible { outline: 2px solid #4d78bc; outline-offset: 2px }
  @media (min-width: 721px) {
    .families { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 10px }
  }
  @media (max-width: 720px) { .arms { grid-template-columns: minmax(0, 1fr) } }
  @media (max-width: 300px) { .samples { grid-template-columns: minmax(0, 1fr) } }
</style>
</head>
<body>
<div class="page">
  <header><p class="kicker">Review sheet</p><h1>$title</h1></header>
  <input type="checkbox" id="squint"> <label class="squint-label" for="squint">Squint (blur)</label>
  <div class="content">$sections</div>
</div>
</body>
</html>
""")


def parse_sizes(value):
    fields = [field.strip() for field in value.split(",")]
    if any(not re.fullmatch(r"[0-9]+", field) or int(field) <= 0 for field in fields):
        raise argparse.ArgumentTypeError("sizes must be comma-separated positive integers")
    return tuple(dict.fromkeys(map(int, fields)))


def checked_directory(path):
    if not path.is_dir():
        raise ValueError(f"Expected an existing SVG directory: {path}")
    return path.resolve()


def arm_directories(values):
    arms = {}
    for value in values:
        name, _, directory = value.partition("=")
        if name not in ARM_NAMES or not directory or name in arms:
            raise ValueError("Supply each arm once as baseline=<dir> and candidate=<dir>")
        arms[name] = checked_directory(Path(directory))
    if set(arms) != set(ARM_NAMES):
        raise ValueError("Supply each arm once as baseline=<dir> and candidate=<dir>")
    if len(set(arms.values())) != len(ARM_NAMES):
        raise ValueError("Use a separate directory for each arm")
    return arms


def load_glyphs(folder, input_paths):
    glyphs = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != ".svg":
            continue
        try:
            svg = ICON_TOOL.svg_text(local_file(folder, path.name))
            for node in svg.iter():
                node.text = node.tail = None
                for child in list(node):
                    if child.tag in SVG_METADATA:
                        node.remove(child)
            for node in svg.iter():
                geometry = SVG_GEOMETRY.get(node.tag.rsplit("}", 1)[-1])
                for name, value in node.attrib.items():
                    if name == geometry:
                        continue
                    if (any(pattern.search(value) for pattern in IDENTITY_PATTERNS)
                            or any(path in value.casefold() for path in input_paths)):
                        raise ValueError("review identity metadata in SVG attributes")
            glyphs[path.name] = svg
        except (OSError, ValueError, ET.ParseError) as error:
            raise ValueError(f"{path.name}: {error}") from error
    return glyphs


def safe_text(value, folders):
    for folder in sorted(folders, key=lambda folder: len(str(folder)), reverse=True):
        if len(folder.parts) > 1:
            value = re.sub(re.escape(str(folder)), "[redacted]", value, flags=re.I)
        if folder.name:
            value = re.sub(rf"(?<!\w){re.escape(folder.name)}(?!\w)", "[redacted]", value, flags=re.I)
    for pattern in IDENTITY_PATTERNS:
        value = pattern.sub("[redacted]", value)
    return escape(value)


def blur_at(size):
    # Match the Gallery's size-scaled blur.
    return f"--squint-blur:{max(0.8, size * 0.075):.2f}px"


def glyph_markup(svg, size):
    return ICON_TOOL.glyph(svg, size) if svg is not None else '<span class="missing">Missing SVG</span>'


def use_glyph(svg, size, label, filename):
    return (f'<span class="use-glyph" title="{filename}">'
            f'{glyph_markup(svg, size)}<span>{label}</span></span>')


def theme_panel(theme, content):
    return f'<div class="theme {theme.lower()}"><span class="theme-name">{theme}</span>{content}</div>'


def arm_columns(columns):
    return '<div class="arms">' + "".join(
        f'<section><h4>Arm {label}</h4>{content}</section>' for label, content in zip("AB", columns)
    ) + '</div>'


def toolbar_glyph(svg, size, filename, divider):
    classes = "use-glyph fixture-divider" if divider else "use-glyph"
    label = filename
    if svg is None:
        label += " (Missing SVG)"
        icon = f'<span class="missing-glyph" style="width:{size}px;height:{size}px" aria-hidden="true">×</span>'
    else:
        icon = glyph_markup(svg, size)
    return f'<span class="{classes}" role="img" aria-label="{label}" title="{filename}">{icon}</span>'


def family_rows(size, names, glyphs, fixture, filenames):
    first_target = next((name for name in names if name not in fixture), None)
    show_divider = names[0] in fixture
    columns = []
    for arm in glyphs:
        row = "".join(toolbar_glyph(arm.get(name), size, filenames[name], show_divider and name == first_target)
                      for name in names)
        columns.append("".join(theme_panel(
            theme, f'<div class="toolbar" role="group" aria-label="{theme} toolbar">{row}</div>',
        ) for theme in THEMES))
    comparison = arm_columns(columns)
    return (f'<section class="measure" style="{blur_at(size)}"><h2>{size} px Use size</h2>'
            f'<h3>Family row</h3>{comparison}'
            f'<div class="static-squint"><h3>Squint (blurred at Use size)</h3>{comparison}</div></section>')


def icon_card(name, sizes, glyphs, label, filename):
    columns = []
    for arm in glyphs:
        svg = arm.get(name)
        views = "".join(
            f'<div style="{blur_at(size)}"><span class="diagnostic-size">{size} px</span>'
            f'{use_glyph(svg, size, label, filename)}</div>' for size in sizes
        )
        enlarged = (f'<figure class="diagnostic"><figcaption class="diagnostic-size">{ENLARGED_SIZE} px</figcaption>'
                    f'{glyph_markup(svg, ENLARGED_SIZE)}</figure>')
        columns.append('<div class="samples">' + "".join(
            theme_panel(theme, '<div>' + views + '</div>' + enlarged) for theme in THEMES
        ) + '</div>')
    return f'<article class="glyph-card"><h3>{filename}</h3>{arm_columns(columns)}</article>'


def review_sheet(title, sizes, fixture, glyphs, expected, folders):
    names = list(dict.fromkeys((*fixture, *expected, *sorted(glyphs[0].keys() | glyphs[1].keys()))))
    if not names:
        raise ValueError("No SVG files to compare")
    labels = {name: safe_text(icon_label(name), folders) for name in names}
    filenames = {name: safe_text(name, folders) for name in names}
    use_sizes = {name: tuple(size for size in sizes if named_size(name) in (None, size)) for name in names}
    families = []
    for size in sizes:
        family = [name for name in names if size in use_sizes[name]]
        if family:
            families.append(family_rows(size, family, glyphs, fixture, filenames))
    changed_fixtures = [
        name for name in fixture
        if ET.canonicalize(glyph_markup(glyphs[0][name], ENLARGED_SIZE))
        != ET.canonicalize(glyph_markup(glyphs[1][name], ENLARGED_SIZE))
    ]
    card_names = [name for name in names if name not in fixture] + changed_fixtures
    cards = [icon_card(name, use_sizes[name], glyphs, labels[name], filenames[name])
             for name in card_names]
    sections = ('<div class="families">' + "".join(families) + '</div>'
                '<section><h2>Per-icon comparison</h2>' + "".join(cards) + '</section>')
    return PAGE.substitute(title=safe_text(title, folders), sections=sections)


def write_outputs(out, key, html, metadata):
    if out.resolve() == key.resolve():
        raise ValueError("Use separate paths for the Review sheet and reveal key")
    created = []
    try:
        for path, content in ((key, json.dumps(metadata, indent=2) + "\n"), (out, html)):
            with path.open("x", encoding="utf-8") as target:
                created.append(path)
                target.write(content)
    except (OSError, UnicodeError):
        for path in created:
            path.unlink()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="hillclimb")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--arm", required=True, action="append")
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--sizes", type=parse_sizes)
    parser.add_argument("--seed", help="Repeat the same blinded assignment with this seed")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    try:
        if not args.task_id.strip() or not args.title.strip():
            raise ValueError("Task ID and title must be nonempty")
        arms = arm_directories(args.arm)
        task = load_suite(args.suite).get(args.task_id, {})
        sizes = args.sizes or task.get("sizes", (16, 24))
        fixture_path = args.fixture or fixture_directory(task)
        if not args.fixture and task.get("comparison_fixture"):
            fixture_path /= task["comparison_fixture"]
        fixture = checked_directory(fixture_path) if fixture_path else None
        folders = (*arms.values(), *(Path(arm.partition("=")[2]) for arm in args.arm))
        if fixture:
            folders += (fixture, fixture_path)
        input_paths = {str(folder).casefold() for folder in folders if len(folder.parts) > 1}
        shared = load_glyphs(fixture, input_paths) if fixture else {}
        seed = args.seed if args.seed is not None else token_hex(16)
        order = list(ARM_NAMES)
        random.Random(seed).shuffle(order)
        glyphs = [{**shared, **load_glyphs(arms[name], input_paths)} for name in order]
        expected = task.get("expected_svgs", [
            Path(target["path"]).name for target in task.get("render_targets", [])
            if Path(target["path"]).suffix == ".svg"
        ])
        sheet = review_sheet(args.title, sizes, shared, glyphs, expected, folders)
        metadata = dict(zip("AB", order), task_id=args.task_id, title=args.title, sizes=sizes, seed=seed)
        write_outputs(args.out, args.key, sheet, metadata)
        return 0
    except (OSError, ValueError, OverflowError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
