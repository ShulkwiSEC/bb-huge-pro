---
title: Three unrelated pre-existing harness/parity bugs on main, found while touching vuln-eval-2 manifest clarity
status: proposed
provider: all
reported: 2026-10-11
inbox_id: none
---

# Three unrelated pre-existing harness/parity bugs on main

## Goal

Fix three independent, reproducible drift bugs discovered on `main` while doing an
unrelated vuln-eval-2 manifest-clarity task. None are caused by that task; all three
pre-date it and were already failing their covering tests on `main` before any of
its changes.

## Impact

- `tests/test_vuln_eval_parity.py::test_harness_drift_detectors_pass` and
  `tests/test_harness_parity.py::test_generated_harnesses_not_stale` fail on a clean
  `main` checkout, so CI/local "run the suite" checks give a false-negative signal
  for every unrelated change that happens to touch the harness.
- `tests/test_vuln_eval_parity.py::test_no_application_status_writer_bypasses_transition_core`
  catches a real lifecycle-integrity bug: a legacy-status write bypasses the
  `vuln-eval-2` transition core.

## Reproduction and evidence

1. **`.opencode/agents/programs-management.md` has no YAML frontmatter.** Every other
   `.opencode/agents/*.md` starts with a `---\nname: ...\ndescription: ...\n---` block;
   this one goes straight into prose. `scripts/sync_opencode_harness.py::_validation_problems`
   (line ~401) requires the generated native-agent TOML's `name`/`description`/
   `developer_instructions` to be non-empty, so the opencode-native role for this agent
   fails validation: `python scripts/sync_opencode_harness.py --check` reports
   `invalid native agent role: agents/programs-management.toml`. Fix: add the
   standard frontmatter block to `.opencode/agents/programs-management.md` (match the
   shape used by e.g. `.opencode/agents/vulnerability-evaluator.md`).

2. **`tests/test_vuln_eval_parity.py::test_provider_contracts_are_generated_from_identical_canonical_bytes`
   (lines 33-46) still reads `references/Autonomous-Vuln-Eval-Specs/*.md`** under
   each provider dir, but that directory was intentionally deleted in commit
   `5b701d4` ("cleaup dum :| no need for references/Autonomous-Vuln-Eval-Specs").
   The test was never updated, so it now errors with `FileNotFoundError` on a clean
   checkout. Fix: delete that blueprint-comparison block from the test (or restore
   the directory, if the deletion was itself a mistake — `5b701d4`'s message reads
   as intentional).

3. **`app/routes/findings.py:1012`** (`submit_to_inspectiv` route, on a non-dry-run
   submission) sets `finding.status = "reported"` directly instead of going through
   `app.services.vuln_eval.apply_legacy_status`/`transition`. This is exactly the
   bypass `tests/test_vuln_eval_parity.py::test_no_application_status_writer_bypasses_transition_core`
   exists to catch (it scans `app/**/*.py` for a direct `finding.status =`/
   `finding.lifecycle_state =` assignment outside `vuln_eval.py`). Fix: route that
   assignment through `apply_legacy_status(finding, "reported", actor=..., origin="inspectiv")`
   so an Inspectiv submission can't silently skip the v2 lifecycle gate (e.g. marking
   a finding "reported" without ever having reached `TRIAGED`).

All three reproduce today on `main` with:
```
source .venv/bin/activate
python -m unittest tests.test_vuln_eval_parity -v
python scripts/sync_opencode_harness.py --check
```

## Proposed change

- Add frontmatter to `.opencode/agents/programs-management.md`, then
  `scripts/sync_harness.py`.
- Delete the stale `Autonomous-Vuln-Eval-Specs` comparison block from
  `test_provider_contracts_are_generated_from_identical_canonical_bytes`.
- Guard `app/routes/findings.py:1012` behind `apply_legacy_status`.

## Acceptance checks

- [ ] `python scripts/sync_opencode_harness.py --check` and `sync_opencode_harness.py --check` exit 0
- [ ] `tests/test_vuln_eval_parity.py` passes in full
- [ ] `tests/test_harness_parity.py::test_generated_harnesses_not_stale` passes
- [ ] OpenCode parity verified (`scripts/sync_harness.py --check`)

## Progress

- 2026-10-11: Report created while working an unrelated vuln-eval-2
  manifest-clarity task (branch `vuln-eval-manifest-clarity`). Confirmed all three
  reproduce on `main` before that task's changes (via `git stash`), so none of them
  are caused by it. Next: operator review/prioritization.
