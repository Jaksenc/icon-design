<img src="assets/icon.svg" width="52" height="52" alt="Icon Design icon">

# Icon Design

[![Spark](https://spark.entire.vc/badges/jaksenc-icon-design/spark.svg?style=flat&theme=orange&metric=none)](https://spark.entire.vc/skills/jaksenc-icon-design?utm_source=github&utm_medium=readme&utm_campaign=badge&utm_content=flat-orange-none)

A single skill for working with product icons in Claude Code, Codex, and Cursor.

Ask your agent to match the icons your app already uses, fix an off-center toolbar icon, audit a folder of SVGs, or draw a fresh set from scratch. It checks the result beside text at UI sizes on light and dark backgrounds before handing it back.

![20 icons generated with Icon Design on light and dark backgrounds](assets/showcase.png)

*20 original icons drawn from a one-word-per-icon prompt: 16 px at 1.25 px stroke, 24 px at 1.5 px stroke, and optical filled variants.*

## Install

### Quick install (Claude Code, Codex, Cursor, and more)

```bash
npx skills add Jaksenc/icon-design -g
```

Drop `-g` if you only want it in the current project.

### Cursor (no terminal needed)

Open **Settings → Plugins**, paste `https://github.com/Jaksenc/icon-design`, and click **Install**.

<details>
<summary>More install options (Claude Code plugin, Codex plugin, Cursor CLI, local checkout)</summary>

#### Claude Code

Inside Claude Code (2.1.275+):

```text
/plugin install icon-design --marketplace Jaksenc/icon-design
```

From a terminal (2.1.292+):

```bash
claude plugin install icon-design --marketplace Jaksenc/icon-design
```

Older versions:

```bash
claude plugin marketplace add Jaksenc/icon-design
claude plugin install icon-design@icon-design
```

[Claude Code plugin docs](https://code.claude.com/docs/en/plugins/install#add-a-marketplace-and-install-in-one-command)

#### Codex

```bash
codex plugin marketplace add Jaksenc/icon-design
codex plugin add icon-design@icon-design
```

[Codex plugin docs](https://learn.chatgpt.com/docs/developer-commands?surface=cli#codex-plugin)

#### Cursor CLI and Teams

- **Cursor Agent CLI**: run `agent plugin marketplace add https://github.com/Jaksenc/icon-design.git`, open `/plugin`, switch to **Marketplace**, and install **Icon Design**.
- **Teams and Enterprise**: import `https://github.com/Jaksenc/icon-design` under **Dashboard → Plugins & MCPs → Team Marketplaces**.

#### Agent Plugins 1.0.0 and local checkout

Point your client at the [root manifest](plugin.json), or run from a local clone:

| Client | Local setup |
| --- | --- |
| Claude Code | `claude --plugin-dir .` |
| Codex | `codex plugin marketplace add .` then `codex plugin add icon-design@icon-design` |
| Cursor | Copy to `~/.cursor/plugins/local/icon-design`, or run `agent --plugin-dir .` |

</details>

## What to ask

Once installed, just describe what you need in plain English. The skill triggers automatically.

**In an existing codebase** (Lucide, Heroicons, Radix, Material Symbols, SF Symbols, Phosphor, or custom SVGs):

- *"Add a custom icon for shift handoff that matches our Lucide icons."*
- *"Why does the play icon in this toolbar look off-center? Fix it."*
- *"Audit `src/icons` for dark-mode bugs, opaque white cutouts, and stroke mismatches."*
- *"Pick a clearer icon for 'share externally' from our current library."*

**Starting from scratch:**

- *"Draw 16 px and 24 px icons for Home, Copy, Save, and Archive."*
- *"Create filled active states for these sidebar icons that match the outline weight."*
- *"Turn this sketch into a clean SVG that fits our icon rules."*

## How it works

1. **Checks your app first.** Before drawing anything, it inspects your icon package, wrapper component, and neighbor SVGs. It reuses what already exists and matches the rendered stroke width when you need a custom gap filled.
2. **Uses a clean default when starting fresh.** With no host set to match, it defaults to quiet geometric strokes (`1.25 px` on 16 px Masters, `1.5 px` on 24 px Masters), transparent cutouts, and balanced optical weight across siblings.
3. **Verifies visually on light and dark.** It audits the SVG markup locally and inspects icons beside text at Use size and enlarged before finishing.

## Local SVG checker and gallery

You can also run the bundled Python tool directly (Python 3.10+, zero dependencies) to audit a folder or open an interactive Light/Dark comparison gallery with a **Squint** blur toggle:

```bash
# Scan SVGs or inline <svg> components for paint, cutout, ID, and stroke issues
python3 skills/icon-design/scripts/icon_tool.py audit skills/icon-design/examples/basic --use-size 16

# Compare a candidate icon beside neighbors in a local browser gallery
python3 skills/icon-design/scripts/icon_tool.py gallery skills/icon-design/examples/basic/search-16.svg \
  --neighbors skills/icon-design/examples/basic/plus-16.svg skills/icon-design/examples/basic/file-16.svg \
  --size 16 --out /tmp/icon-design-review.html
```

See [tooling reference](skills/icon-design/references/tooling.md) for all commands and flags.

## Skills

| Skill | What it covers |
| --- | --- |
| [Icon Design](skills/icon-design/SKILL.md) | Working in an existing icon system or designing and delivering a custom family. |

## Under the hood

- [Vector construction](skills/icon-design/references/vector-construction.md): stroke math for common libraries, greenfield defaults, cutouts, and token paint.
- [Optical review](skills/icon-design/references/optical-review.md): fixing crowded joins, dark corners, and weight outliers ([join study](skills/icon-design/examples/joins-and-curves.html), [refinement study](skills/icon-design/examples/refinement-study.html)).
- [Interface integration](skills/icon-design/references/interface-design.md): button alignment, inline SVG wrappers, and theme inheritance.
- [System decisions](skills/icon-design/references/system-decisions.md) and [Delivery](skills/icon-design/references/delivery.md): family contracts, calibration specimens, and [sample registry](skills/icon-design/examples/basic/README.md).
- [Design principles](skills/icon-design/references/design-principles.md) and [Glossary](GLOSSARY.md): visual character rules and shared terms.
