# Skill-writing standards

Apply these standards when you write or review skill Markdown. Use the [Glossary](GLOSSARY.md) terms and preserve their distinctions.

1. Start with the skill's job or first action. Keep sentences that change a decision. Use ordered steps when sequence matters. Give a reason when it prevents a specific error.
2. Give each shared rule one reference. Link to that reference with a relative path. Put the condition before the link when only one branch needs it.
3. Name the evidence each gate requires and the shortcut that fails it. Link visual checks to the [Visual pass](skills/icon-design/references/review-loop.md#visual-pass).
4. Preserve the evidence requirements for [Exact match and Approximation](skills/icon-design/references/reference-matching.md), [before-and-after refinement](skills/icon-design/references/review-loop.md#correct-and-recheck), and [Acceptance](skills/icon-design/references/system-decisions.md#rule-status).
5. Link to the [reply format](skills/icon-design/references/review-loop.md#reply-format). Use the five-line `Reply:` contract for read-only audits, family contracts, package or migration handoffs, and unverified or blocked Visual passes. For a verified everyday edit or drawing, use a brief natural summary that names what changed, the verified display conditions, and the result.
6. Use one [skill entrypoint](skills/icon-design/SKILL.md) with distinct plain-English discovery phrases and direct links to `references/*.md`. Give each reference its own scope. Keep skill prose usable across clients and models. Put client-specific prefixes, commands, tool names, and model settings in the relevant manifest or UI metadata when needed.

Run `./scripts/check.sh` to verify package hygiene, eval grading, and delivery tooling whenever you change a skill, reference, manifest, or check.
