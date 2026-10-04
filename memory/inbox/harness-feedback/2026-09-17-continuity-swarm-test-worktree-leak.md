---
title: bb-continuity swarm tests leak worktrees outside their tempdir, causing intermittent CI-style flakiness
status: superseded
provider: all
reported: 2026-09-17
inbox_id: none
---

# bb-continuity swarm tests leak worktrees outside their tempdir

## Goal
`tests/test_continuity.py` swarm tests must not leave state on disk after
`tearDown`, so the fast test set (used in `scripts/git-hooks/pre-commit`) is
deterministic run after run.

## Impact
Intermittent, unexplained test failure that looks like a real regression but
isn't reproducible on retry — exactly the "silent, hard to find" class of
problem this session was already chasing for agent context drops. A flaky
gate trains people to reach for `--no-verify` out of habit, which defeats a
pre-commit hook's purpose.

## Reproduction and evidence
1. `scripts/bb-continuity swarm create` computes
   `worktree = root.parent / ".bb-worktrees" / root.name / f"{safe_owner}-{digest}"`
   (`app/continuity.py` / `scripts/bb-continuity` swarm-create handler) —
   `root.parent` resolves to the *system* tmp dir, not inside the test's own
   `tempfile.TemporaryDirectory()`.
2. `test_continuity.py`'s `tearDown` only disposes `self.temp` (the
   TemporaryDirectory backing `self.root`); it never runs `git worktree
   remove` or deletes `root.parent / ".bb-worktrees" / root.name`.
3. Expected: `/tmp/.bb-worktrees/` is empty after the suite finishes.
4. Actual: confirmed 6 leaked directories accumulated across unrelated test
   runs today (`ls /tmp/.bb-worktrees/` — oldest from 12:29, still present at
   17:08). One run of `pytest tests/test_harness_parity.py tests/test_workspaces.py
   tests/test_continuity.py` failed on
   `ContinuityTests.test_cli_swarm_worktree_isolates_state_and_artifacts`
   with `CalledProcessError` exit 5 (bb-continuity's `EXIT_CONFLICT`) from the
   `swarm create` subprocess call; the identical command combo passed clean on
   immediate retry. Root cause of the flake itself isn't confirmed — the
   leaked-worktree accumulation is the most likely candidate (stale
   registrations under load / disk churn in a shared, ever-growing directory)
   but wasn't proven with a minimal repro before time ran out on this pass.

## Proposed change
Add `tearDown` cleanup in `test_continuity.py`'s swarm tests: after each test,
`git -C <worktree> worktree remove --force` (or the source repo path) and/or
`shutil.rmtree(root.parent / ".bb-worktrees" / root.name, ignore_errors=True)`.
Likely file: `tests/test_continuity.py`. Consider also making
`bb-continuity swarm create`'s worktree path test-injectable (env var or
`--worktree-root`) so tests don't need `/tmp` write access at all.

This proposal is superseded: the continuity swarm implementation and its tests were
removed as part of the replacement architecture. The historical worktree cleanup is no
longer an active acceptance requirement.

## Acceptance checks
- [ ] `/tmp/.bb-worktrees/` is empty before and after a full `pytest tests/test_continuity.py` run
- [ ] `pytest tests/test_harness_parity.py tests/test_workspaces.py tests/test_continuity.py -q` run 10x back-to-back with zero failures
- [ ] Claude, Codex, and OpenCode parity verified when applicable (test-only change, N/A)

## Progress
- 2026-09-17: Report created while building `scripts/git-hooks/pre-commit`.
  Worked around by excluding `test_continuity.py` from the pre-commit fast
  set for now (kept `test_harness_parity.py` + `test_workspaces.py`, both
  deterministic across repeated runs today). Next: someone add the teardown
  cleanup, then re-add `test_continuity.py` to the hook's fast set.
- 2026-10-04: Superseded by removing the worker worktree/continuity subsystem; focused replacement tests now cover bounded context and workspace migration.
