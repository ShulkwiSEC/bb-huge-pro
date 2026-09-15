# Codex custom prompts (`.codex/prompts/`)

Codex-only reusable prompts, invoked as slash commands (`/prompts:<name>`) in a
Codex CLI/IDE session. This directory is the **committed source of truth**; it is
hand-authored and Codex-owned (the harness generator does not touch it, so it
survives `scripts/sync_harness.py`).

## How Codex actually loads them (important)
Codex reads custom prompts **only from the global `~/.codex/prompts/`**, not from a
project's `.codex/prompts/` (per <https://learn.chatgpt.com/docs/custom-prompts>;
project-root support is an open request, openai/codex#4734). So activate them once:

```bash
python3 scripts/install_codex_prompts.py      # symlinks *.md here -> ~/.codex/prompts/
python3 scripts/install_codex_prompts.py --list
```

Then in a Codex session, open the slash menu with `/` and run e.g.
`/prompts:self-improve` (optionally `FOCUS=<area>` / `DRY_RUN=1`).

## Format
Markdown + YAML frontmatter (`description`, `argument-hint`). Placeholders: `$1`–`$9`,
`$ARGUMENTS` (all args), named `$FILE`/`$TICKET_ID`, and `$$` for a literal `$`.

## Deprecation note
OpenAI marks custom prompts *deprecated* in favor of **skills** (`.codex/skills/`),
which are repo-shareable and implicitly triggerable. These prompts still work today;
graduate a heavily-used one into a skill when it earns it. A prompt is the fast way
to weaponize a new workflow; a skill is the durable home.

## Prompts here
- `self-improve.md` → `/prompts:self-improve` — bounded Codex self-improvement cycle:
  pick one real gap and safely upgrade your own harness/skills/prompts/tool use. Also
  grows this arsenal over time (it can author new prompts/skills). Ledger:
  `self-improve.log.md`.
