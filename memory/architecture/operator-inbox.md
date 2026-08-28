---
type: architecture
status: current
tags: [inbox, orchestration, operator]
---

# Operator Inbox

The portal `/inbox` is the durable human-in-the-loop boundary. Agents create
classified messages through `bb_ask_operator`, save the returned ID in program
continuity, and retrieve portal answers with `bb_get_inbox_message`. The call is
non-blocking so only the dependent branch pauses.

Messages carry program, agent, status, type, priority, and optional finding
context. Discord delivery reuses configured webhooks and is outbound-only; the
portal record remains authoritative.

This is separate from the `memory/inbox/` note-intake directory.

See [[repo-architecture]], [[program-workspaces]], and [[knowledge-capture]].
