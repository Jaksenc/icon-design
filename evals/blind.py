"""Build blind judge packets and translate scores back to private assignments."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from grade import (
    ARMS, FAMILIES, ICON_TOOL, TASKS, check_assets, grade_run, load_run, local_file,
    path_list, read_json, run_key, validate_score,
)


RUN_LABEL = re.compile(
    r"(?<![^\W_])(?:baseline|rewrite|pre-rewrite|post-rewrite|control arm|treatment arm|"
    r"codex|openai|anthropic|claude|gemini|gpt)(?:[-.][a-z0-9]+)*(?![^\W_])"
    r"|(?<!#)(?<![^\W_])(?-i:[0-9a-f]{7,64})(?![^\W_])"
    r"|(?:refs/heads/|exp/|feat/|fix/|t3/)[\w./-]+",
    re.I,
)
HOST_PATH = re.compile(r"(?:/Users/|/home/|/private/var/|/tmp/|(?<!\w)[A-Z]:[\\/])[^\s`'\")\]>]+", re.I)
SKILL_LOCATION = re.compile(r"(?:\./)?skills/[\w./-]+\.md\b", re.I)
ARTIFACT_TYPES = {".css", ".html", ".json", ".js", ".md", ".svg", ".txt"}
SVG_GEOMETRY = {"path": "d", "polygon": "points", "polyline": "points"}
QUOTED_ATTRIBUTE = re.compile(
    r"""(?P<name>[\w:.-]+)\s*=\s*(?P<quote>["'])(?P<value>.*?)(?P=quote)|"[^"]*"|'[^']*'""",
    re.S,
)


def _scrub_text(text, run, root):
    text = text.replace(str(root) + "/", "").replace(str(root), "[project]")
    for key in ("branch", "commit", "model_id", "harness"):
        value = run.get(key)
        if isinstance(value, str) and value.strip():
            text = re.sub(re.escape(value), "[redacted]", text, flags=re.I)
    for pattern in (RUN_LABEL, HOST_PATH, SKILL_LOCATION):
        text = pattern.sub("[redacted]", text)
    return text


def scrub(text, run, root):
    """Redact identity while preserving quoted geometry in inline SVG and SVG files."""
    parts = []
    start = 0
    for tag in ICON_TOOL.INLINE_TAG.finditer(text):
        name = (tag["tag"] or "").split(":")[-1]
        geometry = SVG_GEOMETRY.get(name)
        if not geometry or tag["close"]:
            continue
        for attribute in QUOTED_ATTRIBUTE.finditer(text, tag.end("tag"), tag.end()):
            if attribute["name"] == geometry:
                first, last = attribute.span("value")
                parts.extend((_scrub_text(text[start:first], run, root), text[first:last]))
                start = last
    parts.append(_scrub_text(text[start:], run, root))
    return "".join(parts)


def judge_output(run, root):
    root = root.resolve()
    task = TASKS[run["task_id"]]
    _, outputs = check_assets(run, root, task)
    paths = set(outputs)
    names = run.get("svg_paths", [])
    if "manifest_path" in run:
        names = [*names, run["manifest_path"]]
    for name in names:
        try:
            paths.add(local_file(root, name))
        except ValueError:
            # The grader records missing or out-of-project candidate assets.
            continue
    if "judge_files" in run:
        paths.update(local_file(root, name) for name in path_list(run, "judge_files"))
    artifacts = []
    for path in sorted(paths):
        if path.suffix.lower() not in ARTIFACT_TYPES:
            raise ValueError(f"Judge artifacts must be text files: {path.name}")
        artifacts.append({
            "path": _scrub_text(path.relative_to(root).as_posix(), run, root),
            "content": scrub(path.read_text(encoding="utf-8"), run, root),
        })
    return {"response": scrub(run["response_text"], run, root), "artifacts": artifacts}


def build_packets(runs, *, baseline_only=False):
    """Return judge packets and their private answer key."""
    pairs = defaultdict(dict)
    for run, root in runs:
        grade_run(run, root)
        *cell, arm = run_key(run)
        pair = pairs[tuple(cell)]
        if arm in pair:
            raise ValueError(f"duplicate run assignment: {run_key(run)}")
        pair[arm] = (run, root)
    packets, key = {}, {}
    tasks = tuple(TASKS)
    for (family, task, replicate), pair in sorted(pairs.items()):
        if baseline_only:
            arms = ("baseline",)
        else:
            offset = (FAMILIES.index(family) + tasks.index(task) + replicate - 1) % 2
            arms = ARMS[offset:] + ARMS[:offset]
        if pair.keys() != set(arms):
            raise ValueError(f"Missing arm or unexpected arm for {family}, {task}, replicate {replicate}")
        packet = "packet-" + sha256(f"{family}/{task}/{replicate}/{len(arms)}".encode()).hexdigest()[:12]
        packets[packet] = {
            "prompt": TASKS[task]["prompt"],
            "outputs": {label: judge_output(*pair[arm]) for label, arm in zip("AB", arms)},
        }
        key[packet] = {
            label: {"task_id": task, "model_family": family, "replicate": replicate, "arm": arm}
            for label, arm in zip("AB", arms)
        }
    return packets, key


def unblind(key, ratings):
    """Attach recorded judge scores to their corresponding assignments."""
    if not isinstance(key, dict) or not isinstance(ratings, dict):
        raise ValueError("The key and ratings must be JSON objects")
    scores = []
    for packet, rating in ratings.items():
        if packet not in key or not isinstance(rating, dict):
            raise ValueError(f"Unknown packet or invalid rating: {packet}")
        assignments = key[packet]
        if set(rating) != {"judge_family", *assignments}:
            raise ValueError(f"Expected one rating per output for {packet}")
        for label, assignment in assignments.items():
            score = {**assignment, "score": rating[label], "judge_family": rating["judge_family"]}
            validate_score(score, assignment["model_family"])
            scores.append(score)
    return scores


def write_json(path, data):
    with path.open("x", encoding="utf-8") as target:
        json.dump(data, target, indent=2)
        target.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pack = commands.add_parser("pack", help="Create fresh judge packets and a private key")
    pack.add_argument("--out", type=Path, required=True)
    pack.add_argument("--key", type=Path, required=True)
    pack.add_argument("--baseline-only", action="store_true")
    pack.add_argument("records", type=Path, nargs="+")
    reveal = commands.add_parser("unblind", help="Join judge ratings to private assignments")
    reveal.add_argument("key", type=Path)
    reveal.add_argument("ratings", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "unblind":
            print(json.dumps(unblind(read_json(args.key), read_json(args.ratings)), indent=2))
            return 0
        if args.key.resolve().is_relative_to(args.out.resolve()):
            raise ValueError("The private key must be outside the judge packet directory")
        if args.key.exists() or not args.key.parent.is_dir():
            raise ValueError("Choose a new private key path in an existing directory")
        packets, key = build_packets(map(load_run, args.records), baseline_only=args.baseline_only)
        args.out.mkdir()
        for name, packet in packets.items():
            write_json(args.out / f"{name}.json", packet)
        write_json(args.key, key)
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
