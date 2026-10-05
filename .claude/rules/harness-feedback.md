# Harness Feedback Loop

Every Claude, Codex, OpenCode, and Copilot session must treat reproducible harness
friction as improvement work, not disposable chat context.

## What to capture

Capture a report when the harness itself causes or repeatedly contributes to:

- an incorrect stop, missed objective, lost state, repeated work, or bad handoff;
- a broken/missing tool, skill, rule, provider integration, or automation path;
- behavior that required operator correction; or
- a concrete feature that would make future agents safer, faster, or more reliable.

Do not report target behavior, ordinary one-off command errors, unsupported wishes
without a use case, or duplicates of an existing harness report.

## Durable report and goal

1. Search `memory/inbox/harness-feedback/` and Graphify for the symptom first.
2. Create one file named `YYYY-MM-DD-<short-slug>.md` from that directory's
   `README.md` template, or update the existing report. The report's `Goal` is
   the durable improvement objective; do not create a second goal for the same
   root cause.
3. Record provider, reproduction, expected/actual behavior, impact, evidence,
   likely owner/files, proposed acceptance checks, status, and next action. Never
   include credentials, unrestricted sessions, private target responses, or PII.
4. Update the same report whenever new evidence, a workaround, implementation,
   test result, or operator decision appears. Keep it open until shipped,
   declined, or proven invalid.
5. Run `memory/rebuild.sh` and a targeted `graphify query` after creation or a
   material update so every provider can retrieve it.

## Notify the operator

- In the current response, always surface a new or materially updated report as
  `Harness feedback ready to ship: <clickable path>` with a one-line impact and
  recommendation.
- In a bb-huge program context, also send one `bb_ask_operator` notice for the
  report and record its Inbox ID in the file. Reuse that record; do not send a
  duplicate notice every turn.
- Notification requests review/ship priority only. It must not pause unrelated
  work or grant permission for external submission, destructive changes, or
  scope expansion.

When the operator says to ship it, implement the smallest root-cause fix in the
canonical `.claude/` source, regenerate `.codex/`, `.opencode/`, and Copilot's
`.github/` adapter with `scripts/sync_harness.py`, run parity and relevant tests,
then update the report status to `shipped` with proof.
