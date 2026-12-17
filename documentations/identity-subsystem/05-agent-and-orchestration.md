---
title: "Agent, Orchestration & Context Wiring"
tags:
  - Identity
  - Harness
  - Multi-Agent
---

# Agent, Orchestration & Context Wiring

How the subsystem plugs into how opencode actually works in this repo — the specialist
agent, the ownership rules, the operator-escalation policy, and the skill/context
surfaces that make an agent use it instead of stalling.

## The specialist: `identity-manager`

`.opencode/agents/identity-manager.md` — a coordinator agent registered in
`.opencode/coordinators.json`. It **owns authenticated access** end to end and is the
only specialist allowed to provision accounts and mutate identity/session state.

**Responsibilities:** check the gate → provision disposable email → drive signup
(browsermcp / curl) → verify via inbox OTP/link → log in → capture the reusable
session (HAR → `bb_save_session`) → store creds → set lifecycle. Handles multiple
accounts (attacker/victim), maintenance (re-verify expired, mark burned), and returns
labels to the lead.

**Boundaries:** it never flips the gate, never submits externally, never touches
finding lifecycle. SMS/phone, CAPTCHA, and a closed gate are returned as **blockers**
for the lead to escalate — not forced.

**Tools** (frontmatter): the bb-huge identity/session/inbox MCP tools + `bb_add_note`
+ `bb_get_program_brief`, `Bash` (curl, `bb-import-har.py`), `Read/Write/Edit/Grep/
Glob`, and the browsermcp browser tools (`browser_navigate/click/type/snapshot/…`).

> **Browser stack note:** the repo's documented browser MCP is **browsermcp**. In a
> session where a different browser MCP is connected (e.g. opencode-in-chrome), the
> lead maps to whatever's live. The bb-huge MCP + Bash tools are unambiguous and
> always present.

## Orchestration model (`.opencode/rules/orchestration.md`)

The lead orchestrator routes; specialists own bounded stages. Additions:

- **New primary owner** — `identity-manager`: "establish/maintain authenticated
  access… dispatch when a target needs a login none is stored, or a second account is
  needed for authorization testing."
- **Ownership clause** — identity-manager is the only specialist that provisions
  accounts and mutates identity/session state; it's gated by
  `self_registration_allowed` (off → blocker, lead owns the `bb_ask_operator`
  approval; it never flips the gate); other specialists consume the result read-only
  by label (`bb_get_session` / `bb_get_identity`) and never self-register; when
  dispatching authenticated work the lead passes the identity label in the handoff
  and ensures an active account/session exists first.

Dispatch table (`references/bb-multiagent-orchestration.md`) gains an `auth-access`
row: target needs a login / second account, none active → `identity-manager` →
"active account(s) by label + captured reusable session, or exact blocker."

## Operator escalation (`.opencode/rules/operator-questions.md`)

Refined so agents don't waste a human round-trip: **account acquisition is
self-service** via `identity-manager`. Only escalate about accounts when:

1. the `self_registration_allowed` gate is **off** (needs approval),
2. a step needs a human the agent can't do (**SMS/phone, CAPTCHA**), or
3. the account is **operator-only knowledge** (existing privileged credentials).

Never put a password, token, or verification code in a message.

## Handoff (`.opencode/rules/handoffs.md`)

identity-manager returns the standard compact handoff: item, verdict (per label:
`active` + session captured, or the exact blocker), evidence (identity IDs + labels +
statuses + session labels + HAR paths, **no secrets**), mutation accounting,
verification (`bb_get_session`/`bb_get_identity`), next action (one owner, one step).

## Context surfaces (so an agent discovers/uses it)

| Surface | What it says |
|---|---|
| `.opencode/opencode.md` → "Test accounts (self-service)" | Don't stop to ask for a login; self-register; gated; use labels; SMS/CAPTCHA need a human |
| `SKILL.md` → "Identities — Self-Managed Target Accounts" | Tool table + gate/multi-account/session/human-only rules |
| `references/identity-management.md` | Full SOP (the agent playbook) |
| `references/tools-list.md` | The 7 tools in the master list |
| `bb_get_program_brief` | `self_registration_allowed` + `identities[]` at session start |
| `bb_get_config` | `features.identity_vault: true` |

## Memory

- `memory/architecture/identity-subsystem.md` — vault note (graph-indexed), names the
  owner agent + rules.
- `.opencode/agent-memory/lead-orchestrator/feedback_self_register_accounts.md` — lead's
  behavioral memory: "don't stop to ask for a target login; dispatch identity-manager."

Both are retrievable via `graphify query` after `memory/rebuild.sh`.
