## Agent skills

### Issue tracker

Issues and specs are tracked as GitHub Issues in `Jaksenc/icon-design` via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout at the repo root: `GLOSSARY.md` is tracked; `docs/adr/` is local-only (gitignored). See `docs/agents/domain.md`.

### Research notes

Save research notes under `docs/research/` (local-only, gitignored).

## Skill-writing standards

Follow [CODING_STANDARDS.md](CODING_STANDARDS.md) when you write or review changes to skills and references.

Enable the tracked pre-commit hook once per clone with `git config core.hooksPath .githooks`.
