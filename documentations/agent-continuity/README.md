# Agent continuity architecture

Status: implemented foundation. This is the operating contract for Claude, Codex, and OpenCode.

## Purpose and ownership

`.bb-continuity/` provides recoverable concurrent execution state without treating provider chat
as storage. It borrows four Git concepts: immutable content-addressed objects, an atomic `HEAD`, a
reflog, and compare-and-swap updates. Every program workspace also has a real, independent Git
repository for artifact history. The two histories have different jobs.

| History | Versions | Commit owner |
|---|---|---|
| `bb-continuity` | Complete resumable agent/mission state | Provider session, at semantic checkpoints |
| native Git | Reports, evidence, policy, notes, and code | No; explicit operator authorization required |

The portal remains authoritative for programs, findings, observations, evidence, identities, and
program queue claims. The memory vault remains authoritative for reusable knowledge. Continuity
stores the resumable execution cursor and references to those records.

## Layout

```text
.bb-continuity/
├── VERSION
├── HEAD                         # lead aggregate cursor
├── HEAD.lock
├── index.json                   # lead staging
├── index/<ref-sha256>.json      # private worker staging
├── objects/aa/<remaining-sha256>.json
├── refs/tasks/<sha256(task-key)>.json
├── refs/workers/<worker-id>     # independent worker cursors
└── logs/HEAD.jsonl
```

- Objects are immutable canonical JSON checkpoints; their path is the SHA-256 of their bytes.
- `HEAD` identifies the current checkpoint and is replaced atomically.
- The reflog records every old/new `HEAD`, actor, session, timestamp, and reason.
- Task refs provide compare-and-swap ownership for development work. Program claims stay in the portal.
- `HEAD.lock` serializes only the compare-and-move operation.

## Swarm isolation model

One shared `HEAD` prevents lost updates but does not make simultaneous writers collaborate: agents
still overwrite the same staging file, progress view, and artifacts. Swarm mode separates those
mutable surfaces while retaining one content-addressed object store.

```text
canonical program workspace (lead)
  ├─ aggregate continuity: HEAD
  ├─ task ownership: refs/tasks/*
  └─ reviewed Git integration
       ├─ worker worktree A → refs/workers/a + private index + branch A
       ├─ worker worktree B → refs/workers/b + private index + branch B
       └─ worker worktree C → refs/workers/c + private index + branch C
```

- The canonical program directory is the lead/integration worktree.
- One independent task key has one stable owner and one Git worktree.
- Workers share immutable checkpoint objects but stage and checkpoint through private refs.
- Worker hooks detect `.bb-worktree.json` and never advance aggregate `HEAD`.
- Portal claims remain authoritative for observations, hypotheses, validation, and reports. Local
  refs isolate files and execution state; they do not replace portal authorization.
- The lead reviews branch changes and handoffs before native Git integration.

### Start a swarm worker

Git worktrees require a baseline commit. Because program data may be sensitive, the tool never
creates that commit automatically. The operator first reviews and explicitly commits safe baseline
paths. The integration workspace must then be clean.
Runtime continuity files (`.bb-continuity`, `.bb-hunt-progress*`, console history, and worker
metadata) are ignored so lifecycle checkpoints do not make the Git integration worktree dirty.

```bash
# In programs/<slug>/, after an operator-authorized baseline commit:
./bb-continuity swarm create \
  --task-key 42:validate:117 \
  --owner codex/session-20260913-a

./bb-continuity swarm list --json
```

Run the provider from the returned sibling path under `programs/.bb-worktrees/<slug>/`. The command
creates a unique `bb-swarm/...` branch, a CAS-protected task assignment, runtime harness symlinks,
`.bb-worktree.json`, and a worker ref forked from current aggregate state. A duplicate task claim,
dirty integration worktree, invalid owner, or unborn repository fails with an actionable error.
The local assignment includes a 30-minute lease by default. A long-running worker renews it from
its own worktree with `./bb-continuity swarm renew --owner <provider/session-id>`; only the matching
owner and worktree may renew or finish the task.

### Finish and integrate

The worker changes only its assigned paths, checkpoints normally, and requests authorization before
creating its local Git commit. Once its branch is clean:

```bash
./bb-continuity swarm finish --owner codex/session-20260913-a
```

`finish` CAS-updates the task to `ready` and returns `base_commit`, `head_commit`, branch, worktree,
and exact review/merge commands. It does not merge. The lead verifies the diff, scope, evidence, and
tests, performs the native Git merge, advances aggregate continuity, and removes the worktree with
`git worktree remove`. A worker never writes another worker's branch, paths, ref, or portal record.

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

### Workspace synchronization

Flask's `refresh_workspace_after_api_mutation` refreshes the DB-authoritative mirror after a
successful API mutation. The write and mirror refresh share one application boundary, so providers
do not launch a second CLI process or repeat the API request from a post-tool hook. The portal
database remains authoritative; a mirror failure is logged and does not change the API result.

- Corrupt/missing `HEAD`: walk `logs/HEAD.jsonl` newest-to-oldest and select the last object whose
  hash verifies.
- Stale writer: reload `HEAD`, preserve independent evidence/attempts, and resolve overlapping fields.
- Worker conflict: inspect `swarm list`; only the recorded owner continues or finishes the task.
- Worker crash: preserve its branch/worktree and ref for review; release or remove it only after the
  lead records the blocker and confirms no unique evidence will be lost.
- Abandoned program claim: use portal stale-claim recovery, then checkpoint the resulting state.
- Orphan object: retain it; garbage collection is intentionally deferred.

All providers read the same `HEAD`, use their own actor identity, pass the observed head on writes,
and checkpoint before compaction, handoff, or yield. Provider hooks enforce only deterministic
structured-write boundaries; they do not invent mission state, repeat portal transactions, or steer
continuation.

Repository hooks execute only after the provider trusts the workspace: Claude uses its workspace
trust decision, and Codex requires hook trust unless explicitly launched with its dangerous bypass.
OpenCode auto-discovers project plugins under `.opencode/plugins/`. Review hook source before
granting trust; never use a trust bypass for routine interactive work.

Continuation is provider-native: Codex Goal mode (and provider equivalents) owns long-running work.
Continuity is explicit: the provider stages the complete state it actually observed and commits it
through the CAS CLI at meaningful milestones. `.bb-hunt-progress*` remains migration input only and
cannot inject a next action into a live session.

## Deliberate limits and implementation

This foundation uses only the Python standard library and native Git. It has no packfiles, garbage
collection, remote replication, automatic semantic merge, worktree auto-commit, or second database.
`fcntl` makes locking Unix-only; the current deployment is Linux. The store uses one short global
lock for ref CAS updates; move to per-ref locks only if measured contention warrants it.

- `app/services/continuity.py`: objects, integrity, CAS checkpoints, reflog, task refs, legacy parser.
- `app/workspaces.py`: program initialization/migration.
- `.claude/hooks/provider_write_guard.py`: canonical structured-write guard for generated harnesses.
- `.claude/provider-contexts/opencode-plugin.js`: canonical OpenCode plugin source, generated as
  `.opencode/plugins/bb-huge-write-guard.js` with native flat hook exports.
- `scripts/bb-continuity`: executable provider-neutral CLI, symlinked into each workspace.
- `tests/test_continuity.py`: immutability, conflict, ref, and migration tests.
