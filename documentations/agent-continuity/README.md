# Agent continuity architecture

Status: implemented foundation. This is the operating contract for Claude, Codex, and OpenCode.

## Purpose and ownership

`.bb-continuity/` provides recoverable concurrent execution state without treating provider chat
as storage. It borrows four Git concepts: immutable content-addressed objects, an atomic `HEAD`, a
reflog, and compare-and-swap updates. Every program workspace also has a real, independent Git
repository for artifact history. The two histories have different jobs.

| History | Versions | Automatic commits |
|---|---|---|
| `bb-continuity` | Complete resumable agent/mission state | Yes, at lifecycle checkpoints |
| native Git | Reports, evidence, policy, notes, and code | No; explicit operator authorization required |

The portal remains authoritative for programs, findings, observations, evidence, identities, and
program queue claims. The memory vault remains authoritative for reusable knowledge. Continuity
stores the resumable execution cursor and references to those records.

## Layout

```text
.bb-continuity/
├── VERSION
├── HEAD
├── HEAD.lock
├── objects/aa/<remaining-sha256>.json
├── refs/tasks/<sha256(task-key)>.json
└── logs/HEAD.jsonl
```

- Objects are immutable canonical JSON checkpoints; their path is the SHA-256 of their bytes.
- `HEAD` identifies the current checkpoint and is replaced atomically.
- The reflog records every old/new `HEAD`, actor, session, timestamp, and reason.
- Task refs provide compare-and-swap ownership for development work. Program claims stay in the portal.
- `HEAD.lock` serializes only the compare-and-move operation.

## Checkpoint and concurrency protocol

Every object contains `schema`, `parent`, monotonic `sequence`, UTC `timestamp`, provider `actor`,
`session_id`, `reason`, and complete `state`. Program state includes mission identity, normalized
phase, descriptive status, objective, hypothesis, portal claim reference, completed task keys,
evidence, attempts, dead ends, memory activity, Inbox state, and one next action.

1. Read `HEAD` and its object.
2. Resolve required portal and memory references.
3. Produce the complete next state without modifying an old object.
4. Checkpoint with the exact observed `expected_head`.
5. Under the lock, compare current `HEAD` with that value.
6. If equal, write the object, atomically move `HEAD`, and append the reflog.
7. If unequal, reload and merge; never overwrite the newer checkpoint.

Object hashes are verified on read. A stale provider receives `ConcurrentCheckpointError` rather
than silently losing another provider's work.

## Root development continuity

The repository root uses the same engine with `mission.kind=development`. This is valuable for
long changes moving between providers: objective, owned files, decisions, tests, blockers, and next
action survive session changes. Dynamic state is git-ignored; the architecture and code remain
version-controlled.

```bash
scripts/bb-continuity init --kind development --mission-id repo:bb-huge --actor codex
scripts/bb-continuity status --json
scripts/bb-continuity add --state /tmp/next-state.json
scripts/bb-continuity commit --actor codex --session-id <id> --message "checkpoint reason"
scripts/bb-continuity log --oneline
scripts/bb-continuity verify
```

Program workspaces expose the same executable as `./bb-continuity`. `add` stages the complete state
with the `HEAD` it observed; `commit` uses that value for compare-and-swap. Exit code `5` means a
concurrent writer advanced `HEAD`; reload, merge, and stage again. Other stable codes are `2` for
usage, `3` for missing state, and `78` for invalid store/configuration. Every command accepts
`--json`; mutating commands accept `--dry-run`, and state can be piped with `--state -`.

## Program migration

`ensure_program_workspace()` initializes `programs/<slug>/.bb-continuity/` from existing
`.bb-hunt-progress` without deleting it. The parser extracts phase, objective, claim, completed
tasks, evidence, attempts, dead ends, memory, Inbox, and next action. The Markdown file remains a
compatibility view during staged adoption; the immutable checkpoint is the protected cursor.
The same idempotent operation runs `git init`, merges a managed secret/runtime block into
`.gitignore`, and creates the `bb-continuity` symlink. It never stages or Git-commits files.

Because each program is its own Git working directory, provider subprocess configuration must not
resolve repository tools relative to the session's current directory. The Codex harness generator
therefore writes the absolute repository path to `scripts/run_bb_huge_mcp.py`; validate MCP startup
from inside a program workspace, not only from the repository root.

## Recovery

### Provider post-tool synchronization

Claude `PostToolUse`, Codex `PostToolUse`, and OpenCode `tool.execute.after` invoke the shared
`.claude/hooks/provider_workspace_sync.py` adapter after successful mutating bb-huge MCP calls.
The adapter resolves the program ID from the tool payload/result or the active workspace and runs
`bb workspace sync --program <id> --json`. This keeps observations, hypotheses, findings, and
surface files available to agents without asking the model to remember a second persistence step.
The hook is silent and best-effort: the portal database remains authoritative, and a filesystem
failure cannot turn a successful portal mutation into an error. Regenerate provider harnesses with
`python scripts/sync_codex_harness.py` and `python scripts/sync_opencode_harness.py` after changing
the canonical hook or settings.

- Corrupt/missing `HEAD`: walk `logs/HEAD.jsonl` newest-to-oldest and select the last object whose
  hash verifies.
- Stale writer: reload `HEAD`, preserve independent evidence/attempts, and resolve overlapping fields.
- Abandoned program claim: use portal stale-claim recovery, then checkpoint the resulting state.
- Orphan object: retain it; garbage collection is intentionally deferred.

All providers read the same `HEAD`, use their own actor identity, pass the observed head on writes,
and checkpoint before compaction, handoff, or yield. Hooks can enforce boundaries, but cannot invent
mission state or replace portal transactions.

Repository hooks execute only after the provider trusts the workspace: Claude uses its workspace
trust decision, and Codex requires hook trust unless explicitly launched with its dangerous bypass.
OpenCode auto-discovers project plugins under `.opencode/plugins/`. Review hook source before
granting trust; never use a trust bypass for routine interactive work.

Lifecycle automation is provider-native: Claude and Codex invoke `provider_checkpoint_hook.py` on
pre-compaction and stop; OpenCode invokes it on `session.compacted` and `session.idle`. The hook
walks upward from the provider working directory to the nearest store, snapshots structured legacy
progress for program workspaces or preserves root development state, and performs a CAS checkpoint.

## Deliberate limits and implementation

This foundation uses only the Python standard library. It has no packfiles, garbage collection,
remote replication, automatic semantic merge, or second database. `fcntl` makes locking Unix-only;
the current deployment is Linux.

- `app/continuity.py`: objects, integrity, CAS checkpoints, reflog, task refs, legacy parser.
- `app/workspaces.py`: program initialization/migration.
- `.claude/hooks/`: executable Claude hooks and canonical source for generated `.codex/hooks/`.
- `.claude/provider-contexts/opencode-plugin.js`: canonical OpenCode plugin source, generated as
  `.opencode/plugins/bb-huge-write-guard.js` with native flat hook exports.
- `scripts/bb-continuity`: executable provider-neutral CLI, symlinked into each workspace.
- `tests/test_continuity.py`: immutability, conflict, ref, and migration tests.
