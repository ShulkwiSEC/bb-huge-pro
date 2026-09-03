---
name: gumgom-agent-authoring
description: Create, review, and improve Gumgom agent cards in agents/*.md with correct tool scope, target-aware context loading, evidence-safe handoffs, reusable private memory, and workflow compatibility.
---

# Gumgom agent authoring

Use this skill when adding or editing an agent card in `agents/`, especially
entrypoint, specialist, report, validator, or router agents.

## Card contract

Every card is a Markdown file with one frontmatter block:

```yaml
---
name: lowercase-card-name
description: One-line role and trigger
model: sonnet
max_turns: 20
rules: [memory-protocol, evidence-citation, burp-mcp-usage]
skill_tags: [relevant, vault, tags]
---
```

Use lowercase names matching the filename. Select the least expensive model
that can safely perform the role. Grant only rules and skill tags the agent
actually needs. Keep the body imperative and role-specific.

## Context and handoff design

- The `entrypoint` card owns program initialization, `overview.md`,
  `system.json`, Burp reconciliation, and the first endpoint/evidence map.
- Specialists read the entrypoint handoff and workspace before calling Burp;
  they narrow existing IDs instead of repeating broad discovery.
- Every card states its input source, bounded action, stop condition, output
  artifact path, and uncertainty.
- Handoffs contain target, stable IDs, observations, evidence paths, gaps, and
  next actions. Never include cookies, tokens, passwords, API keys, or whole
  request/response bodies.
- Use `{target}` in reusable task text; never hardcode a target or fixture.
- Save reusable files under `memory/artifacts/<target>/`; save target knowledge
  under `memory/targets/<target>/`; use private `.claude/agent-memory/<name>/`
  only for durable agent-specific lessons.

## Role patterns

- Entrypoint: load → reconcile → classify → hand off; do not exploit.
- Hunter: select mapped candidates → run bounded controls/variants → preserve
  stable evidence → write only confirmed or explicitly ruled-out results.
- Writer: synthesize existing evidence, never invent traffic.
- Validator: reproduce the smallest decisive claim and reject unsupported ones.

## Quality gate

Before enabling a card, verify its frontmatter parses with `factory.parse_card`,
its `rules` exist, its agent name appears in `factory.list_card_names`, and at
least one workflow can invoke it without a cycle or missing dependency. Keep
the card under 200 lines; move large domain references into the shared vault.
