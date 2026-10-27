# Harness integrity: three independent harnesses, use your own, report when it's broken

This applies to every agent backend this project runs — Claude, Codex, OpenCode,
and any provider added later. It covers three things: why the three harnesses
are fully independent of each other, staying inside your own harness namespace,
and what to do when you discover your own namespace is broken, inconsistent, or
missing something it should have.

This file is maintained identically, by hand, across `.claude/rules/`,
`.codex/rules/`, and `.opencode/rules/` — not copied by a script. A change here
must be applied to all three copies in the same pass; see "Complete
independence, not generated copies" below for why no tooling does this for you.

## Complete independence, not generated copies

`.claude/`, `.codex/`, and `.opencode/` are three separately hand-authored
harnesses. None is generated from another, and none is a symlink to another.
Each provider's rules, agents, skills, references, and hooks are written and
maintained directly in that provider's own tree, in that provider's own native
format — Claude: Markdown + YAML frontmatter; Codex: TOML agent definitions
(`.codex/agents/<role>.toml`) plus Markdown rules; OpenCode: Markdown + YAML
frontmatter with OpenCode's own `mode`/`permission` fields.

This is a deliberate choice, not a migration in progress: removing any one
harness entirely must leave the other two completely unaffected, with no
shared generation step, no shared script, and no shared source tree for the
remaining harnesses to silently depend on.

The practical consequence: a cross-cutting rule or specialist change is
authored three times, once per harness, by hand — never copy-pasted blind.
Verify each copy actually parses and reads correctly for its own harness
(Python's `tomllib` for a `.toml` agent file; read the rendered Markdown for a
`.md` rule) before treating the change as done. A historical note: this repo
used to maintain `.claude/` as a single hand-authored source with `.codex/`
and `.opencode/` generated from it by `scripts/sync_*_harness.py`. Those
scripts are deprecated and must not be run — see their docstrings — kept only
as a reference for the TOML-generation recipe when hand-authoring a new Codex
agent file.

## Use your own harness, never borrow another provider's

Each backend reads only its own namespace: Claude reads `.claude/`, Codex reads
`.codex/`, and OpenCode reads `.opencode/`. When you construct a prompt, a
workspace brief, an instruction to yourself, or any other text that names a
harness path, **name your own provider's path, not another provider's**. A
Codex session loads `.codex/skills/...` and runs `.codex/hooks/...`; an
OpenCode session loads `.opencode/skills/...` and runs `.opencode/hooks/...`.

This rule exists because of a real, repeatedly-found bug: sessions whose own
definitions said "load `.claude/skills/bb-huge/SKILL.md`" or "run
`.claude/hooks/...`" — inherited from an earlier setup where a provider dir
borrowed Claude's — read as depending on Claude's directory to function, even
when the bytes happened to resolve. Independent hand-authoring removes the
mechanism that could make two paths silently resolve to the same content, but
it does not remove the risk of a hand-authored file accidentally naming the
wrong provider's path — that is now purely a review-time mistake to catch, not
a generator bug to fix. The same class of bug has shown up in Python/JS hooks
that hardcoded `.claude/...` regardless of which backend was running — not
hypothetical, and not limited to one layer of the stack.

The same applies to tools and MCP servers: reach for your own backend's tool
surface (its own MCP registrations, its own built-in tools) and never assume
another backend's tool naming or invocation convention applies to you. Each
agent keeps its own distinct personality, possessions, status, and tools —
completely separate from the others.

## When your own harness is broken, tell the operator — don't quietly route around it

If you — at any level: lead session, coordinator, or bounded helper — discover
that something is wrong with your **own infrastructure** rather than with the
target you're hunting, report it to the operator through the Inbox
immediately, in detail. This is a distinct, always-applicable category,
separate from `.claude/rules/operator-questions.md`'s narrower bar for
ordinary ambiguous-decision questions. Examples of what belongs here:

- A harness directory you expect (rules, agents, skills, references, hooks) is
  missing, empty, or a broken symlink.
- A tool or MCP server behaves differently than its own documentation says, or
  isn't available when it should be.
- You notice your own prompt, instructions, agent definition, or hook
  referencing another provider's harness path instead of your own (the exact
  class of bug this rule exists because of).
- A cross-cutting change was applied to one harness's copy of a shared rule
  but not propagated to the other two (the hand-authoring failure mode this
  independence model trades the old generator-staleness failure mode for).
- Any other concrete evidence that the app/agentic infrastructure itself — not
  the target — is inconsistent, incomplete, or behaving unexpectedly.

Report even if you found a workaround and kept going — a silently-patched
infra bug is invisible to whoever debugs it later, and is exactly how this
class of bug went unnoticed across sessions. Use `bb_ask_operator` (it reaches
the portal Inbox from every provider). State plainly: what you expected, what
you actually found, the concrete evidence (a path, an error, a transcript
excerpt), and what you did about it (worked around it / blocked on it). This
is a report, not necessarily a question that blocks — it's fine to keep
hunting after sending it if a reasonable workaround exists.
