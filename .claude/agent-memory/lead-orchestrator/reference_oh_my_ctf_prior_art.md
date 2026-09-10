---
name: reference-oh-my-ctf-prior-art
description: "oh-my-ctf is the built-out prior art for bb-huge's autonomous multi-SDK redesign"
metadata: 
  node_type: memory
  type: reference
  originSessionId: b1cde63f-bb72-4a55-b52f-fad5324d36a6
  modified: 2026-09-10T19:24:09.731Z
---

`/data/Work/oh-my-ctf` is the user's prior, more-mature project: same idea as bb-huge
(autonomous agent + portal + MCP + memory vault) but specialized for CTF, not bug bounty.
It already solves the things bb-huge is now designing. Reuse its shape, don't reinvent.

Key transferable mechanisms (pointers into that repo):
- **Tri-harness, one source**: author `.claude/` only; `scripts/sync_codex_harness.py` +
  `sync_opencode_harness.py` generate `.codex/`/`.opencode/`. This is the answer to "use Claude +
  Codex + OpenCode SDKs" — generate two, maintain one.
- **Dynamic system-prompt injection**: `src/oh_my_ctf/providers/instructions.py`
  `solver_instructions(category, backend)` assembles the prompt at runtime (harness_dir + category
  role → coordinator + preloaded skills). Playbooks stay on disk.
- **Short/long-term goals as files**: `docs/tasks/solver-agent-strengthening/long-term-goal.md`
  (outcome + completion gates + non-goals) + `short-term-goals.md` (live checklist + "current truth"
  + stop conditions). Loop advances one incomplete item.
- **Memory by cognitive purpose** (`.claude/rules/memory.md`): episodic/recognition/procedural/
  semantic + heuristics/failures/observations/reasoning, graphify graph over all. bb-huge's upgrade
  = re-cut its domain-organized Tier B along these purposes + adopt mandatory-retention discipline.
- **SQLite = truth, transcript = disposable**; MCP bridge; operator Inbox; Discord notify-only — all
  mirror bb-huge.

Full write-up with mappings: `documentations/sdk-references/oh-my-ctf-prior-art.md`.
SDK references (Claude/Codex/OpenCode): `documentations/sdk-references/`.
See [[program_workspace_init]] for bb-huge's own workspace layout.
