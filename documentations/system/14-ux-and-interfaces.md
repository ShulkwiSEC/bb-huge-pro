# 14 — UX & interfaces (human + agent, both at once)

bb-huge has two interfaces and **two audiences on each**: the human operator *and* the autonomous
agents. The web app is where a human triages and where agents surface questions (the Inbox); the
CLI is where a human runs quick ops and where agents/scripts read stable output. The defining
constraint: **every interface must be friendly to a senior human and parseable by an agent at the
same time.** Owned by the UX team — `ux-lead`, `ux-web-architect`, `ux-cli-architect`
(`.claude/agents/`).

Design skills available and expected to be used: `frontend-design`, `impeccable` (and its
`.impeccable/` workspace) for the web; standard CLI-UX principles for the terminal.

## The dual-audience principle (the core rule)
| Property | Human needs | Agent needs | How to satisfy both |
|---|---|---|---|
| Output | scannable, styled, prioritized | stable, structured, machine-parseable | Human view renders *from* the same data an agent gets as JSON; never diverge the two |
| Errors | clear message + next step | typed code + safe-to-retry signal | message for humans, stable `error`/`code` field for agents, same payload |
| State | visual status/priority | queryable status/priority field | one source (the portal); the UI is a view, not a second store |
| Actions | confirm destructive/outward ones | idempotent, explicit | confirm in UI/CLI for humans; idempotent + operator-gated for agents |
| Discovery | menus, help, empty states | `--help`/JSON schema, tool descriptions | both derive from the same command/route registry |

Load-bearing consequence: **the human UI is a rendering of the agent-facing data, not a parallel
implementation.** When they drift, the agent and the human disagree about the same finding — the
worst bug this system can have.

## Web app (`app/templates/`, `app/static/`)
Current surfaces: `base.html`, `dashboard`, `findings`, `programs`, `recon`, `inbox`, `settings`,
`auth`. Owner: `ux-web-architect` (with `ux-lead` for the design system).

Principles:
- **Triage-first information hierarchy.** The operator's job is decisions: what to look at next,
  what's blocked, what needs approval. Surface priority (the Observation `priority` signal,
  [06](06-goals-and-prompts.md)), status, and the Inbox prominently; bury raw dumps.
- **The Inbox is the human-in-the-loop channel and must be excellent** — an operator should answer a
  blocked agent in seconds: clear question, the exact decision + consequence, 2–3 mutually
  exclusive options, one recommended. (Mirror `bb_ask_operator`'s shape in the UI.)
- **One design system** (tokens: color, spacing, type, states) owned by `ux-lead`; light + dark;
  accessible by default (contrast, focus, keyboard, semantic HTML) — accessibility is never
  simplified away. Use `frontend-design`/`impeccable` for aesthetic direction, not templated
  defaults.
- **Empty/loading/error states are designed, not afterthoughts** (a fresh program, a running recon
  job, a failed tool).
- **Never leak secrets** into the rendered page or logs (unsolved flag candidates, tokens, webhook
  URLs) — the same redaction contract the API enforces.
- Every view renders from the API/DB the agents use; don't invent a UI-only data path.

## CLI (`.claude/skills/bb-huge/scripts/bb.py` + `bb-*.py`)
`bb.py` is argparse + `json.dumps(..., indent=2)` today. Owner: `ux-cli-architect`.

Principles (agent-and-human-friendly CLI):
- **Stable, structured output for agents; readable output for humans.** Provide `--json` (stable
  schema, the contract) as the machine path and a default human table/summary; **never** change the
  JSON shape casually — scripts and agents depend on it (this is the CLI's API).
- **Exit codes are the contract:** `0` success, non-zero typed failures; agents branch on them.
- **Idempotent, explicit, safe by default:** destructive or outward-facing commands confirm for
  humans and require an explicit flag for non-interactive/agent use; never destructive-by-default.
- **Discoverable:** `--help` on every subcommand, examples, and a `--help`/schema an agent can read
  (mirrors MCP tool descriptions). New capability = new subcommand + help + JSON, in step.

Console contract: `bb status [--json]`, `bb programs list [--json]`, `bb work list --program ID
[--status STATUS] [--json]`, `bb hunt start --program ID [--dry-run] [--json]`, `bb activity
--program ID [--follow] [--json]`, `bb inbox [list|answer]`, and `bb console --program ID`.
Machine-readable success output is the corresponding portal JSON (the combined work-list shape is
`{program_id,status,items[]}`); failures use exit code 2 and emit `{error,exit_code}` when `--json`
is selected. Help/no command exits 1; success and a watcher stopped with Ctrl-C exit 0. Leaving the
interactive console never stops its worker.

The web console Provider selector launches Claude, Codex, or OpenCode through
the same worker lifecycle. Cost cap defaults to **None**; choosing a dollar value
is an explicit per-run safeguard. Provider configuration and diagnostics are
documented in [15-provider-runtime.md](15-provider-runtime.md).
- **Consistent verb-noun naming** aligned with the MCP tools (`bb_list_findings` ↔ `bb list
  findings`) so a human who knows one knows the other.
- **Read the port truth** ([09](09-deployment.md)): honor `BB_HUGE_URL`/`DEV_KEY`; fail with a clear
  message (not a raw traceback) when the portal is unreachable or the key is wrong.
- **No secrets in argv or logs** (they leak into shell history / process lists).

## How the UX team works (without the operator)
- `ux-lead` owns the shared principles above + the design system + cross-interface review: it
  guarantees the web and CLI stay consistent and dual-audience, and reviews the two specialists'
  output by these rules.
- `ux-web-architect` and `ux-cli-architect` implement within their surface, reusing existing
  components/patterns first (ponytail), and follow the [08-development-lifecycle.md](08-development-lifecycle.md)
  gate (tests, docs, memory, commit) like any other change.
- All three treat the agent as a first-class user: any change that would break the JSON contract,
  the exit-code contract, or the redaction contract is rejected the same way a broken human flow is.
