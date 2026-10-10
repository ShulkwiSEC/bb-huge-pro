# OpenCode-only persona roster (explorer/librarian/oracle/designer/fixer/observer + recon/vuln-analysis/poc-verification/reports-management)

OpenCode has a second, smaller agent roster beside the shared bug-bounty
hunting coordinators. It is adapted from the general-purpose OpenCode plugin
`oh-my-opencode-slim` and exists only in OpenCode — Claude and Codex have no
equivalent, by design (see "Why OpenCode-only" below).

## What was vendored

- **Origin**: https://github.com/alvinunreal/oh-my-opencode-slim
- **Commit**: `43791019a2618566ac904776178b93b1e173e2c7` (2026-10-09)
- **License**: MIT
- **Location**: `vendor/oh-my-opencode-slim/` — only `src/agents/{role-prompts,
  role-definitions,role-routing,permissions,orchestrator,council,councillor,
  council-agents,designer,explorer,fixer,librarian,observer,oracle}.ts`,
  `LICENSE`, and `package.json` (for version/license metadata). See
  `vendor/oh-my-opencode-slim/VENDOR.md` for exactly what was kept and why
  (short version: the six specialist prompts/permissions and the council/
  orchestrator type deps; not the companion desktop app, marketing assets,
  TUI, marketplace, or build tooling — none of that is bug-bounty-relevant).

Read in full before adapting: `role-prompts.ts` (the six prompts),
`role-definitions.ts` (permission posture per role), `role-routing.ts`
(when-to-delegate criteria), `orchestrator.ts`/`council.ts`/`councillor.ts`/
`council-agents.ts` (the multi-model council pattern and the
`AgentDefinition`/`resolvePrompt` types the role factories share).

## The six personas and their role-mapping decisions

Each kept the original's reasoning pattern and permission posture, re-skinned
toward security engineering:

| Upstream role | bb-huge persona | File | Mapping decision |
|---|---|---|---|
| Explorer (fast codebase search, read-only) | Attack-surface/evidence explorer | `.opencode/agent/explorer.md` | Direct mapping — search recon data, source, JS bundles instead of a generic codebase. |
| Librarian (external docs/library research) | Vulnerability research librarian | `.opencode/agent/librarian.md` | Direct mapping — CVE/advisory/exploit-DB research, wired to the existing `bb_recon_cve_lookup` tool and `memory/kb/` corpora instead of generic library docs. |
| Oracle (strategic advisor, read-only) | Hunt-strategy oracle | `.opencode/agent/oracle.md` | Direct mapping — EV/chaining/triage judgment calls, explicitly deferring the lifecycle verdict to `report-writer`/`vulnerability-evaluator` per the reporting hard rule. |
| Designer (UI/UX implementer, writes files) | Evidence-presentation advisor | `.opencode/agent/designer.md` | **Judgment call, narrowed on two axes.** Not portal UI (that's `ux-lead`/`ux-web-architect`/`ux-cli-architect`'s job already) and not a report writer (`.claude/rules/reporting.md`: "only `report-writer` writes, creates, edits, repairs, or hands off report drafts"). Reframed as advisory-only: recommends how to lay out multi-image PoC evidence (step tables, before/after pairs, captions per `.opencode/rules/report-images.md`); `report-writer` applies the recommendation. Permission dropped from read+write to read-only to make that boundary load-bearing, not just stated. |
| Fixer (bounded implementer, writes files) | PoC/exploit-script implementer | `.opencode/agent/fixer.md` | Direct mapping — writes and runs the `poc_<id>_<slug>.py`/`.sh` artifact `.opencode/rules/reporting.md` already requires. Explicitly no portal-mutation tools: hands the script + run output back to the caller, same "implement, don't decide" posture as upstream. |
| Observer (visual analysis, read-only, vision model) | Visual evidence analyst | `.opencode/agent/observer.md` | Direct mapping — Burp/DevTools/terminal-recording frame analysis feeding `.opencode/rules/report-images.md`'s evidence requirement, same OCR-exact / no-paraphrase behavior as upstream. |

## The four requested core-security-function entry points

The operator's goal also asked for "suggested core security personas (e.g.,
Reconnaissance, Vulnerability Analysis, PoC Verification, and Reports
Management) as ready-to-use modes alongside the adapted default roles." These
exist as four more files in the same directory:

| Name | File | Hands off to |
|---|---|---|
| Reconnaissance | `.opencode/agent/recon.md` | `recon-agent` (pipeline) and/or `js-recon-hunter` (bundle depth) |
| Vulnerability Analysis | `.opencode/agent/vuln-analysis.md` | the matching `*-hunter` (16 vuln-class specialists + `web3-auditor`) |
| PoC Verification | `.opencode/agent/poc-verification.md` | `vulnerability-evaluator` (authoritative) and/or `validator` (fast gate) |
| Reports Management | `.opencode/agent/reports-management.md` | `report-writer` (sole report-writing authority) |

Each is a **thin advisory front door, not a reimplementation**: read-only
(`read`/`glob`/`grep`/`skill` only — no `edit`, `bash`, or `task`), its entire
output is "dispatch X because Y." The underlying implementation stays exactly
where it already lived — `recon-agent`, the `*-hunter` roster,
`vulnerability-evaluator`/`validator`, `report-writer` — so the four
requested names exist and are genuinely ready to use without duplicating
~20 existing specialists' logic. Verified directly (not relayed from a
sub-agent): `opencode debug agent <name> --pure` for all four resolves
`mode: subagent` with exactly that read-only permission set, and
`opencode debug agent build --pure` shows `task` → `allow` for all four
names.

### Orchestrator/council pattern — deliberately not ported

Upstream's `orchestrator.ts` is its own 431-line primary-agent prompt-builder,
and `council.ts`/`councillor.ts`/`council-agents.ts` implement a multi-model
consensus mechanism (dispatch N "councillor" agents on different models, then
a synthesis-only `council` agent reconciles them). Neither was adapted:

- bb-huge already owns orchestration end to end
  (`.opencode/modes/bb-huge.md`, generated from
  `.claude/provider-contexts/orchestrator.md`); a second competing
  orchestrator agent would fragment, not extend, the lead's authority.
- The need council solves — multiple independent perspectives on a
  high-stakes call before committing — is already covered by
  `.opencode/rules/brainstorm-poll.md`'s 3-perspective poll (attacker /
  defender-triager / chain), which bb-huge already runs before every
  CONFIRM verdict. Building a parallel multi-model dispatch mechanism for
  the same need would be the second system, not the better one.

The vendored `orchestrator.ts`/`council*.ts` stay in `vendor/` purely as
reference (type deps, pattern documentation) — not wired into the harness.

## Baseline-agent audit (inspect-before-change)

Every existing specialist's purpose is already documented in one place —
the "Work | Existing specialist owner" table in
`.claude/provider-contexts/orchestrator.md` (rendered into
`.opencode/modes/bb-huge.md`): 22 rows, one per baseline specialist, from
`recon-agent` through `vulnerability-evaluator`. That table predates this
change and was read in full, unedited, before any new file was written —
restated here only as the audit trail, not duplicated as new prose.

`oh-my-opencode-slim`'s own baseline, read in full before adapting anything
(`src/agents/role-definitions.ts`, `role-prompts.ts`): exactly six roles —
`explorer`, `librarian`, `oracle`, `designer`, `fixer`, `observer` — plus the
non-role `orchestrator`/`council` dispatch layer. **No `Dreamer` role has
ever existed in this repository.** Checked exhaustively, not just at the
vendored commit: unshallowed the clone to its full history (2,922 commits,
tags `v2.2.4`-`v3.0.3`) and ran `git log --all -i --grep="dreamer"` (zero
commit messages) and `git log --all -i -S"dreamer"` (zero commits ever
added or removed that string, across every branch and tag) — plus a plain
`grep -ril dreamer` over the full working tree and the companion app's
persona asset list (`council/designer/explorer/fixer/librarian/observer/
oracle/orchestrator/question/unknown` — no `dreamer` image either). There is
nothing to retain or adapt because there is nothing upstream to find; the
operator's goal text names a role this project has never had. Nothing was
renamed or quietly substituted to manufacture a match.

## Wired into the lead orchestrator

`.claude/provider-contexts/opencode.md` — the OpenCode-exclusive section
appended to the orchestrator persona by `scripts/sync_opencode_harness.py`
(never shared with `.claude/`'s Claude-facing prompt or `.codex/`) — names
`.opencode/coordinators-local.json` and all six personas explicitly,
alongside an explicit statement that the goal's four requested core
categories (Reconnaissance, Vulnerability Analysis, PoC Verification,
Reports Management) are the pre-existing `recon-agent` / `*-hunter` roster /
`vulnerability-evaluator` / `report-writer`, not new duplicate agents. Edit
that canonical file, then run `scripts/sync_harness.py`, to change this —
never hand-edit the generated `.opencode/modes/bb-huge.md`,
`.opencode/context.md`, or `.opencode/agents/bb-huge.md` directly (all three
are in `sync_opencode_harness.py`'s `GENERATED_DIRS`/`GENERATED_FILES` and
get overwritten on the next sync). Verified post-sync: `.codex/` has zero
references to `coordinators-local` or the six persona names — the addition
is OpenCode-exclusive, as intended, confirmed by grep rather than assumed.

## Why OpenCode-only (not added to the shared roster)

These six are generic dev-support personas with no bug-bounty function —
there is nothing for `access-control-hunter` or `report-writer` to hand off
to a "codebase explorer" or "UI designer" that isn't already covered by an
existing bb-huge specialist or by direct tool use. `.claude/coordinators.json`
and `.codex/`'s generated roster stay bounty-hunting-only
(`.claude/agent-memory/dev-lifecycle-architect/project_system_build_agents.md`
already documents the same boundary for the system-build agents). Neither
`.claude/` nor `.codex/` was touched for this change.

## How the wiring works (and why it's not a `.claude/` edit)

`.opencode/agents/` (plural) is fully regenerated by
`scripts/sync_opencode_harness.py` from `.claude/agents/` on every run — any
file dropped there with no `.claude/` counterpart is wiped on the next sync.
OpenCode's own CLI help text documents that a custom agent may instead live
in `.opencode/agent/` (**singular** — confirmed via `strings` on the
installed `opencode` binary: `.opencode/agent/my-reviewer.md  OR
.opencode/agents/my-reviewer.md`), a second, independent discovery directory
the sync script never touches. The six personas live there:

```
.opencode/agent/
  explorer.md  librarian.md  oracle.md  designer.md  fixer.md  observer.md
```

`.opencode/coordinators-local.json` is a sibling manifest (same shape as
`.opencode/coordinators.json`, but never synced) listing the six names, for
any future reader/agent that wants the OpenCode-only roster without grepping
a directory listing.

`.opencode/opencode.json` (hand-maintained, not regenerated — the sync
script only patches specific keys via `_update_required_config`) got six new
`agent.build.permission.task` entries (`explorer`/`librarian`/`oracle`/
`designer`/`fixer`/`observer`: `allow`) so the default "build" primary agent
can dispatch them via the `Task` tool, matching the existing
`*-hunter`/`recon-agent`/etc. entries already there. The dedicated `bb-huge`
primary mode needs no such edit — its own frontmatter already carries
`permission: "*": allow`, which covers `task` unconditionally (verified via
`opencode debug agent bb-huge --pure`).

## Pure drop-in extensibility, verified empirically

Under the primary controller this goal names (`bb-huge` mode — not
OpenCode's generic stock `build` mode), adding a new persona is **one file,
zero other edits**. Verified directly: created a throwaway
`.opencode/agent/zzz-extensibility-probe.md` with no entry in
`coordinators-local.json` or `opencode.json`, confirmed
`opencode debug agent zzz-extensibility-probe --pure` resolves it
immediately (OpenCode auto-discovers any `.opencode/agent/*.md` file — no
registration step exists), then deleted the probe file. `bb-huge`'s full
582-entry permission dump has **zero `task`-specific rules** — its blanket
`"*": allow` (the first and only entry that matches `permission: task`)
already covers dispatching any subagent name, known or brand new, with
nothing to edit. Dropping a `.md` file *is* "configuration" in the fullest
sense: no code, no JSON, no sync run.

The `coordinators-local.json` line and the `opencode.json`
`agent.build.permission.task` entry added for each of the ten personas above
are **optional, not required** for the bb-huge-mode workflow:
`coordinators-local.json` is a discoverability index (so a reader/agent
doesn't have to `ls` a directory), and the `opencode.json` entries only
matter if a user also wants to dispatch these personas from OpenCode's
*generic* `build` primary mode, which — unlike `bb-huge` — does enforce a
`task` allowlist (the same allowlist the shared bounty roster already relies
on; that's a deliberate, pre-existing security boundary for `build` and
should not be loosened just for this roster's convenience). Net effect:
adding an eleventh OpenCode-only persona later needs only the new
`.opencode/agent/<name>.md` file to be usable from `bb-huge`; the other two
edits stay optional extras for `build`-mode discoverability.

## Verification performed

- `python3 scripts/sync_opencode_harness.py --check` and
  `sync_codex_harness.py --check` both report clean before and after adding
  the new directory/file/edits (neither sync script's `SYNCED_DIRS` /
  `GENERATED_DIRS` / `SYNCED_FILES` / `GENERATED_FILES` lists include
  `.opencode/agent/`, `.opencode/coordinators-local.json`, or
  `.opencode/opencode.json`, so they're invisible to the diff).
- `opencode debug agent explorer --pure` (and the other five) resolves with
  the expected `mode: subagent` and tool permissions (e.g. `fixer` has
  `bash`/`edit: true`, `explorer`/`observer` have them `false`).
- `opencode debug agent build --pure` confirms the Task-tool permission rule
  for each of the six names evaluates to `allow`.
- `python -m unittest discover -s tests` — unaffected; the two pre-existing
  failures (`test_recon_sync.py`, `test_vuln_eval_parity.py`) reproduce
  identically on a clean `main` with this change stashed out, so they're
  unrelated to this work.
