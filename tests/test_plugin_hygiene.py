"""Check the shipped plugin package with the Python standard library."""

from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
LOCAL_ONLY_DOCS = (ROOT / "docs" / "adr", ROOT / "docs" / "research")
SKILLS_ROOT = "./skills/"
EXPECTED_SKILLS = ["icon-design"]
AGENT_PLUGINS_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
MANIFEST_FIELDS = {
    "plugin.json": {"$schema", "repository", "license", "keywords"},
    ".codex-plugin/plugin.json": {"skills", "interface"},
    ".claude-plugin/plugin.json": {"skills", "license"},
    ".cursor-plugin/plugin.json": {"skills", "displayName"},
}
LINK_LABEL = r"(?:\\.|[^\[\]\\]|\[[^\[\]]*\])*"
LINK_DESTINATION = r"""(?:<([^<>\n]*)>|((?:\\.|[^\s\\()<>]|\([^()\s]*\))*))"""
LINK_TITLE = r"""(?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?"""
INLINE_LINK = re.compile(rf"(?<!\\)\[{LINK_LABEL}\]\(\s*{LINK_DESTINATION}{LINK_TITLE}\s*\)")
REFERENCE_DEFINITION = re.compile(rf"^ {{0,3}}\[([^\[\]\n]+)\]:[ \t]*{LINK_DESTINATION}", re.M)
REFERENCE_LINK = re.compile(rf"(?<!\\)\[({LINK_LABEL})\](?:\[([^\[\]]*)\])?")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def invalid_json_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def skill_folders():
    return sorted(path for path in (ROOT / "skills").iterdir() if path.is_dir())


def skill_markdown():
    return sorted((ROOT / "skills").rglob("*.md"))


def skill_frontmatter(markdown):
    metadata, _ = split_skill_document(markdown)
    return yaml_mapping(metadata)


def split_skill_document(markdown):
    lines = markdown.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("SKILL.md must start with a delimited YAML mapping")
    boundary = lines.index("---", 1)
    return "\n".join(lines[1:boundary]), "\n".join(lines[boundary + 1:])


def yaml_scalar(raw):
    if raw.startswith(("'", '"')):
        quoted = re.fullmatch(r"""('(?:[^']|'')*'|"(?:[^"\\]|\\.)*")(?: +#.*)?""", raw)
        if not quoted:
            raise ValueError("invalid quoted YAML scalar")
        token = quoted[1]
        if token.startswith("'"):
            return token[1:-1].replace("''", "'")
        return json.loads(token)

    value = re.split(r"(?:^| +)#", raw, maxsplit=1)[0].rstrip()
    if not value or value.lower() in {"~", "null"}:
        return None
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value[0] in "[]{}&*!|>@`%,?" or re.match(r"-(?:\s|$)", value) or re.search(r":(?:\s|$)", value):
        raise ValueError(f"invalid or unsupported plain YAML scalar: {value}")
    return value


def yaml_mapping(source):
    """Read the block mappings and single-line scalars used by this package."""
    root = {}
    levels = [(0, root)]
    pending_child = None
    for line_number, line in enumerate(source.splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            entry = re.fullmatch(r"""( *)(['"]?)([\w-]+)\2:(?: +(\S.*))? *""", line)
            if not entry:
                raise ValueError("expected a YAML mapping entry")
            indent, _, key, raw = entry.groups()
            width = len(indent)
            if width > levels[-1][0]:
                if pending_child is None:
                    raise ValueError("unexpected YAML indentation")
                parent, parent_key = pending_child
                child = {}
                parent[parent_key] = child
                levels.append((width, child))
            else:
                while width < levels[-1][0]:
                    levels.pop()
                if width != levels[-1][0]:
                    raise ValueError("inconsistent YAML indentation")

            mapping = levels[-1][1]
            if key in mapping:
                raise ValueError(f"duplicate YAML key: {key}")
            value = yaml_scalar((raw or "").rstrip())
            mapping[key] = value
            pending_child = (mapping, key) if raw is None or raw.startswith("#") else None
        except ValueError as error:
            raise ValueError(f"YAML line {line_number}: {error}") from error
    return root


def markdown_prose(markdown):
    """Remove comments and fenced examples before reading Markdown structure."""
    lines = []
    fence = ""
    for line in re.sub(r"<!--.*?-->", "", markdown, flags=re.S).splitlines():
        if fence:
            if re.fullmatch(rf" {{0,3}}{fence[0]}{{{len(fence)},}}[ \t]*", line):
                fence = ""
            continue
        opening = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if opening:
            fence = opening[1]
            lines.append("")
            continue
        lines.append(line)
    return "\n".join(lines)


def markdown_destinations(markdown):
    prose = re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", " ", markdown_prose(markdown))
    for match in INLINE_LINK.finditer(prose):
        yield match[1] if match[1] is not None else match[2]

    definitions = {}
    for match in REFERENCE_DEFINITION.finditer(prose):
        label = " ".join(match[1].split()).casefold()
        destination = match[2] if match[2] is not None else match[3]
        definitions.setdefault(label, destination)
    references = REFERENCE_DEFINITION.sub("", INLINE_LINK.sub("", prose))
    for match in REFERENCE_LINK.finditer(references):
        label = " ".join((match[2] or match[1]).split()).casefold()
        if label in definitions:
            yield definitions[label]


class ExplicitAnchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and (key == "id" or (tag == "a" and key == "name")):
                self.ids.add(value)


def heading_anchors(markdown):
    headings = []
    previous = ""
    for line in markdown.splitlines():
        atx = re.fullmatch(r" {0,3}#{1,6}[ \t]+(.+?)\s*", line)
        underline = re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line)
        if atx:
            headings.append(re.sub(r"[ \t]+#+$", "", atx[1]))
        elif previous and underline:
            headings.append(previous)
        previous = "" if atx or underline else line.strip()

    anchors = set()
    for heading in headings:
        heading = re.sub(rf"\[({LINK_LABEL})\]\([^)]*\)", r"\1", heading)
        heading = re.sub(r"<[^>]*>", "", unescape(heading))
        heading = re.sub(r"(?<!\w)(_+)(.+?)\1(?!\w)", r"\2", heading)
        slug = "".join(
            character for character in heading.lower().replace(" ", "-")
            if character in "-_" or unicodedata.category(character)[0] in "LMN"
        )
        anchor = slug
        suffix = 1
        while anchor in anchors:
            anchor = f"{slug}-{suffix}"
            suffix += 1
        anchors.add(anchor)
    return anchors


def resolve_link(source, destination):
    escaped = re.sub(r"\\([!-/:-@\[-\x60{-~])", r"\1", unescape(destination))
    url = urlsplit(escaped)
    if (url.scheme and url.scheme != "file") or (url.netloc and not url.scheme):
        return None
    path = Path(unquote(url.path))
    if url.scheme == "file" or path.is_absolute():
        raise ValueError(f"expected a repository-relative link: {destination}")
    target = (source.parent / path).resolve() if url.path else source
    if ROOT not in (target, *target.parents):
        raise ValueError(f"link escapes repository: {destination}")
    if any(target.is_relative_to(directory) for directory in LOCAL_ONLY_DOCS):
        raise ValueError(f"link targets a local-only directory: {destination}")
    if not target.exists() or (url.path.endswith("/") and not target.is_dir()):
        raise ValueError(f"link target does not exist: {destination}")
    for component in (target, *target.parents):
        if component == ROOT:
            break
        if component.name not in {child.name for child in component.parent.iterdir()}:
            raise ValueError(f"link path has incorrect case: {destination}")
    if url.fragment:
        fragment = unquote(url.fragment)
        anchors = set()
        if target.suffix.lower() in {".md", ".html"} and target.is_file():
            content = target.read_text(encoding="utf-8")
            if target.name == "SKILL.md":
                _, content = split_skill_document(content)
            if target.suffix.lower() == ".md":
                content = markdown_prose(content)
                anchors = heading_anchors(content)
            explicit = ExplicitAnchors()
            explicit.feed(content)
            anchors.update(explicit.ids)
        if fragment not in anchors:
            raise ValueError(f"link anchor does not exist: {destination}")
    return target


class PluginHygieneTests(unittest.TestCase):
    def test_readme_inventory_lists_each_shipped_skill_once(self):
        readme = ROOT / "README.md"
        sections = re.split(r"^## +", markdown_prose(readme.read_text(encoding="utf-8")), flags=re.M)
        inventory = [section for section in sections[1:] if section.splitlines()[0].strip() == "Skills"]
        self.assertEqual(len(inventory), 1, "README must have one Skills section")
        table = inventory[0].partition("\n")[2].strip().split("\n\n", 1)[0]
        rows = table.splitlines()[2:]
        self.assertEqual(len(rows), len(EXPECTED_SKILLS))
        targets = []
        for row in rows:
            cell = row.strip().lstrip("|").partition("|")[0]
            links = list(markdown_destinations(cell))
            self.assertEqual(len(links), 1, f"expected one skill link in {cell.strip()}")
            targets.append(resolve_link(readme, links[0]))
        self.assertCountEqual(targets, [folder / "SKILL.md" for folder in skill_folders()])

    def test_skill_markdown_uses_portable_language(self):
        slugs = "|".join(re.escape(path.name) for path in skill_folders())
        prefixed_skill = re.compile(
            rf"(?:\$|(?<![\w./-])/)(?:{slugs}|{SLUG}:{SLUG})(?![\w/-])",
            re.IGNORECASE,
        )
        model_name = re.compile(r"\b(?:gpt-|claude-|gemini-|opus\b|sonnet\b|codex\b)", re.IGNORECASE)
        for path in skill_markdown():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                with self.subTest(file=path.relative_to(ROOT), line=number):
                    self.assertNotRegex(line, prefixed_skill)
                    self.assertNotRegex(line, model_name)

    def test_skill_markdown_avoids_retired_glossary_terms(self):
        retired = re.compile(r"\b(?:actual size|normal size|proof sheet)\b", re.IGNORECASE)
        for path in skill_markdown():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                with self.subTest(file=path.relative_to(ROOT), line=number):
                    self.assertNotRegex(line, retired)

    def test_skill_declares_canonical_reply_contract(self):
        labels = ("Artifacts:", "Scope:", "Conditions:", "Results:", "Gaps:")
        path = ROOT / "skills/icon-design/SKILL.md"
        _, body = split_skill_document(path.read_text(encoding="utf-8"))
        destination = "references/review-loop.md#reply-format"
        self.assertIn(destination, list(markdown_destinations(body)))
        reference = resolve_link(path, destination)
        _, heading, reply = reference.read_text(encoding="utf-8").partition("\n## Reply format\n")
        self.assertTrue(heading)
        contract = re.search(r"^Reply:\n((?:[^\n]+\n){5})```$", reply, re.M)
        self.assertIsNotNone(contract, "reply format must show five lines after Reply:")
        self.assertEqual(tuple(line.split(":", 1)[0] + ":" for line in contract[1].splitlines()), labels)

    def test_markdown_links_stay_in_the_repository_and_resolve(self):
        sources = sorted(
            path for path in ROOT.rglob("*.md")
            if not {".git", ".venv"}.intersection(path.relative_to(ROOT).parts)
            and not any(path.is_relative_to(directory) for directory in LOCAL_ONLY_DOCS)
        )
        for source in sources:
            for destination in markdown_destinations(source.read_text(encoding="utf-8")):
                with self.subTest(file=source.relative_to(ROOT), link=destination):
                    resolve_link(source, destination)

    def test_references_are_reachable_from_skill_entrypoints(self):
        entrypoints = {folder / "SKILL.md" for folder in skill_folders()}
        references = {
            path for folder in skill_folders()
            if (folder / "references").is_dir()
            for path in (folder / "references").rglob("*.md")
        }
        reachable = set()
        pending = list(entrypoints)
        while pending:
            source = pending.pop()
            if source in reachable:
                continue
            reachable.add(source)
            for destination in markdown_destinations(source.read_text(encoding="utf-8")):
                target = resolve_link(source, destination)
                if target in references | entrypoints:
                    pending.append(target)
        self.assertEqual(
            sorted(path.relative_to(ROOT) for path in references - reachable),
            [],
            "references must be linked from an entrypoint or a reachable reference",
        )

    def test_skill_frontmatter_names_align_and_allow_discovery(self):
        folders = skill_folders()
        self.assertEqual([folder.name for folder in folders], EXPECTED_SKILLS)
        for folder in folders:
            with self.subTest(skill=folder.name):
                path = folder / "SKILL.md"
                metadata = skill_frontmatter(path.read_text(encoding="utf-8"))
                self.assertRegex(folder.name, rf"\A{SLUG}\Z")
                self.assertEqual(metadata["name"], folder.name)
                self.assert_nonempty_text(metadata["description"])
                self.assertIs(metadata.get("disable-model-invocation", False), False)

    def test_codex_prompts_name_their_skill_and_allow_discovery(self):
        for folder in skill_folders():
            with self.subTest(skill=folder.name):
                path = folder / "agents/openai.yaml"
                metadata = yaml_mapping(path.read_text(encoding="utf-8"))
                interface = metadata["interface"]
                self.assertIsInstance(interface, dict)
                for field in ("display_name", "short_description", "default_prompt"):
                    self.assert_nonempty_text(interface[field])
                mentions = re.findall(r"\$([\w:-]+)", interface["default_prompt"])
                self.assertEqual(set(mentions), {folder.name})

                policy = metadata.get("policy", {})
                self.assertIsInstance(policy, dict)
                self.assertIs(policy.get("allow_implicit_invocation", True), True)
                self.assertNotIn("allow_implicit_invocation", metadata)
                self.assertNotIn("allow_implicit_invocation", interface)

    def test_manifests_describe_one_package_and_skills_root(self):
        self.assertTrue((ROOT / SKILLS_ROOT).is_dir())
        self.assertEqual((ROOT / SKILLS_ROOT).resolve(), ROOT / "skills")
        self.assertTrue((ROOT / "LICENSE").is_file())

        common_fields = {"name", "version", "description", "author"}
        manifests = {}
        for filename, extra_fields in MANIFEST_FIELDS.items():
            with self.subTest(manifest=filename):
                manifest = json.loads(
                    (ROOT / filename).read_text(encoding="utf-8"),
                    object_pairs_hook=unique_object,
                    parse_constant=invalid_json_constant,
                )
                self.assertIsInstance(manifest, dict)
                self.assertEqual(set(manifest), common_fields | extra_fields)
                for field in ("name", "version", "description"):
                    self.assert_nonempty_text(manifest[field])
                self.assertEqual(manifest["name"], "icon-design")
                self.assertIsInstance(manifest["author"], dict)
                self.assertEqual(set(manifest["author"]), {"name"})
                self.assert_nonempty_text(manifest["author"]["name"])

                if filename == "plugin.json":
                    # Agent Plugins 1.0.0 discovers ./skills/ by convention.
                    self.assertEqual(manifest["$schema"], AGENT_PLUGINS_SCHEMA)
                    self.assert_nonempty_text(manifest["repository"])
                    self.assertIsInstance(manifest["keywords"], list)
                    for keyword in manifest["keywords"]:
                        self.assert_nonempty_text(keyword)
                else:
                    self.assertEqual(manifest["skills"], SKILLS_ROOT)
                if "license" in extra_fields:
                    self.assertEqual(manifest["license"], "MIT")
                if filename.startswith(".cursor-plugin/"):
                    self.assert_nonempty_text(manifest["displayName"])
                if filename.startswith(".codex-plugin/"):
                    self.assert_codex_interface(manifest["interface"])
                manifests[filename] = {field: manifest[field] for field in common_fields}

        if "plugin.json" in manifests:
            for filename, identity in manifests.items():
                with self.subTest(manifest=filename):
                    self.assertEqual(identity, manifests["plugin.json"])

    def test_marketplace_manifests_expose_the_root_plugin(self):
        root_plugin = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        codex_plugin = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        for filename in (
            ".claude-plugin/marketplace.json",
            ".agents/plugins/marketplace.json",
            ".cursor-plugin/marketplace.json",
        ):
            with self.subTest(manifest=filename):
                marketplace = json.loads(
                    (ROOT / filename).read_text(encoding="utf-8"),
                    object_pairs_hook=unique_object,
                    parse_constant=invalid_json_constant,
                )
                self.assertEqual(marketplace["name"], "icon-design")
                self.assertIsInstance(marketplace["plugins"], list)
                self.assertEqual(len(marketplace["plugins"]), 1)
                plugin = marketplace["plugins"][0]
                self.assertEqual(plugin["name"], "icon-design")
                self.assertEqual(plugin["description"], root_plugin["description"])

                if filename == ".agents/plugins/marketplace.json":
                    interface = codex_plugin["interface"]
                    self.assertEqual(marketplace["interface"]["displayName"], interface["displayName"])
                    self.assertEqual(plugin["category"], interface["category"])
                    self.assertEqual(plugin["source"], {"source": "local", "path": "./"})
                    self.assertEqual((ROOT / plugin["source"]["path"]).resolve(), ROOT)
                    self.assertEqual(plugin["policy"], {
                        "installation": "AVAILABLE",
                        "authentication": "ON_USE",
                    })
                else:
                    self.assertEqual(marketplace["owner"]["name"], root_plugin["author"]["name"])
                    self.assertEqual(marketplace["metadata"]["description"], root_plugin["description"])
                    self.assertEqual(plugin["source"], "./")
                    self.assertEqual((ROOT / plugin["source"]).resolve(), ROOT)

    def assert_nonempty_text(self, value):
        self.assertIsInstance(value, str)
        self.assertTrue(value.strip())

    def assert_codex_interface(self, interface):
        text_fields = {
            "displayName", "shortDescription", "longDescription", "developerName",
            "category", "defaultPrompt",
        }
        self.assertIsInstance(interface, dict)
        self.assertEqual(set(interface), text_fields | {"capabilities"})
        for field in text_fields:
            self.assert_nonempty_text(interface[field])
        self.assertIsInstance(interface["capabilities"], list)
        for capability in interface["capabilities"]:
            self.assert_nonempty_text(capability)
