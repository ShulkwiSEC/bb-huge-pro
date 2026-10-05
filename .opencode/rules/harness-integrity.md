# Harness integrity: use your own, report when it's broken

This applies to every agent backend this project runs — Claude, Codex, OpenCode,
Copilot, and any provider added later. It covers two things: staying inside your own harness
namespace, and what to do when you discover that namespace is broken, inconsistent,
or missing something it should have.

This file is one of the few that `scripts/sync_codex_harness.py` and
`scripts/sync_opencode_harness.py` copy **byte-for-byte** into `.codex/` and
`.opencode/` rather than path-rewriting, because it explicitly discusses `.claude/`,
`.codex/`, and `.opencode/` by name — a rewrite would corrupt the comparison. So a
couple of its own internal pointers below may still read `.claude/rules/...` even
from the `.codex/` or `.opencode/` copy. That's a deliberate, documented exception
for *this specific file*, not the bug the rest of this rule is about.

## Use your own harness, never borrow another provider's

Each backend gets its own native namespace: Claude reads `.claude/`, Codex
reads `.codex/`, OpenCode reads `.opencode/`, and Copilot reads `.github/agents/`,
`.github/hooks/`, and native MCP/instruction files. `.claude/rules/`,
`.claude/agents/`, `.claude/skills/`,
`.claude/references/`, and `.claude/hooks/` are the single hand-authored source.
Codex and OpenCode receive **independent, regenerated copies** of those trees,
not symlinks; their generators rewrite operational `.claude/...` references to
the provider's own namespace. Copilot receives generated native agent profiles,
instructions, hooks, and MCP configuration in `.github/`. Run
`scripts/sync_harness.py` after editing any rule, agent, skill, reference, or hook
under `.claude/` — generated adapters go stale otherwise,
the same "regenerate after any change" convention `scripts/build_memory_index.py`
already uses elsewhere. (`.claude/` remaining the authoring source is expected and
fine; the rule is about *runtime* references — what a running session is told to
load and run.)

When you construct a prompt, a workspace brief, an instruction to yourself, or any
other text that names a harness path, **name your own provider's path, not another
provider's**. A Codex session loads `.codex/skills/...` and runs `.codex/hooks/...`;
an OpenCode session loads `.opencode/skills/...` and runs `.opencode/hooks/...`;
Copilot uses `.github/agents/*.agent.md` and its native hook/MCP files while loading
skills from the canonical `.claude/skills/` location supported by Copilot CLI. This
rule exists because of a real, repeatedly-found bug: sessions whose own definitions
said "load `.claude/skills/bb-huge/SKILL.md`" or "run `.claude/hooks/...`" — inherited
from an earlier setup where a provider dir borrowed Claude's — read as depending on
Claude's directory to function, even when the bytes happened to resolve. A symlink
can make two paths resolve to the same content, but it can't make prose *inside* that
content adapt to which path reached it; the regenerated-copy approach is the fix. The
same class of bug has shown up in Python/JS hooks that hardcoded `.claude/...`
regardless of which backend was running — not hypothetical, and not limited to one
layer of the stack.

The same applies to tools and MCP servers: reach for your own backend's tool surface
(its own MCP registrations, its own built-in tools) and never assume another
backend's tool naming or invocation convention applies to you. Each agent keeps its
own distinct personality, possessions, status, and tools — completely separate from
the others.

## When your own harness is broken, tell the operator — don't quietly route around it

If you — at any level: lead session, coordinator, or bounded helper — discover that
something is wrong with your **own infrastructure** rather than with the target
you're hunting, report it to the operator through the Inbox immediately, in detail.
This is a distinct, always-applicable category, separate from
`.claude/rules/operator-questions.md`'s narrower bar for ordinary ambiguous-decision
questions. Examples of what belongs here:

- A harness directory you expect (rules, agents, skills, references, hooks, an MCP
  catalog) is missing, empty, or a broken symlink.
- A tool or MCP server behaves differently than its own documentation says, or isn't
  available when it should be.
- You notice your own prompt, instructions, agent definition, or hook referencing
  another provider's harness path instead of your own (the exact class of bug this
  rule exists because of).
- Any other concrete evidence that the app/agentic infrastructure itself — not the
  target — is inconsistent, incomplete, or behaving unexpectedly.

Report even if you found a workaround and kept going — a silently-patched infra bug
is invisible to whoever debugs it later, and is exactly how this class of bug went
unnoticed across sessions. Use `bb_ask_operator` (it reaches the portal Inbox from
every provider). State plainly: what you expected, what you actually found, the
concrete evidence (a path, an error, a transcript excerpt), and what you did about it
(worked around it / blocked on it). This is a report, not necessarily a question that
blocks — it's fine to keep hunting after sending it if a reasonable workaround exists.
