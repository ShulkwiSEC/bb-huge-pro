# Harness feedback: OpenCode delegation enforcement (Task allowlist + forcing commands + doctor)

- Date: 2026-09-12. Provider/session: opencode (Muse Spark), bb-huge repo @ 5e294bd.
- Goal trigger: operator observed OpenCode doing report work inline instead of
  spawning the `report-writer` specialist; asked for OpenCode self-improvement
  per GOAL.md ("operate more effectively than opencode/opencode, no sabotage").

## Root cause (reproduced against installed behavior, not memory)

1. `opencode agent list` (installed 1.18.30) shows the `build` primary with
   `"*": allow` and NO `task` restriction: the Task catalog advertised all 26
   project subagents PLUS builtins `general`/`explore`, with nothing steering
   the model toward the matching specialist. Evidence: `/tmp/opencode/agents.txt`
   (33 agents resolved: 26 project subagents + builtins).
2. No `.opencode/commands/` existed, so no native forced-delegation path was
   available (`agent:` + `subtask: true` per `https://OpenCode/docs/commands/`).
3. `scripts/harness_doctor.py` checked opencode roles only — zero OpenCode-side
   checks, so this gap was invisible to diagnostics.

Prior turns had already landed the fix (committed @ 5e294bd "dum dum"):
`.opencode/opencode.json` build `task` deny-by-default allowlist covering all
21 coordinators, `.opencode/commands/{report,validate,hunt}.md`, canonical
delegation mandate in `.opencode/rules/orchestration.md`, PoC-script mandate in
`.opencode/rules/reporting.md` + report-writing checklist. This session verified
rather than re-implemented, and closed the remaining gaps below.

## Changes this session (89 insertions, 3 files)

- `tests/test_harness_behavior.py`: +6 cases (15–20): task-allowlist coverage
  of every coordinator via fnmatch, commands pin agent + `subtask: true`,
  delegation mandate present in all 3 providers + `context.md`, PoC-script
  mandate in all 3 reporting rules + skill checklist, agent frontmatter valid
  (canonical description + generated `mode: subagent`/`"*": deny`), coordinator
  parity (`.opencode/agents/*.md` + `.opencode/agents/*.toml`).
- `scripts/harness_eval.py`: case list extended 14 → 20.
- `scripts/harness_doctor.py`: new `_opencode()` section (opencode.json parses,
  bb-huge MCP present/enabled, build task deny-by-default, all coordinators
  reachable, agent frontmatter, forcing commands valid). Still stdlib-only.

## Baseline vs final metrics

- Baseline eval (pre-change): 14/14 pass (`artifacts/harness-eval/20260912T113013Z`).
- New-case baseline on committed tree: 19/20 (test_19 failed — bug in MY test:
  `assertRegex` without MULTILINE; fixed the test, not the harness).
- Final: 20/20 pass (`artifacts/harness-eval/20260912T113427Z`).
- Doctor: `opencode: {status ok, problems []}`, roles ok, skills ok (204),
  both generations ok. Providers: opencode 2.1.269, opencode-cli 0.154.0, opencode 1.18.30.
- Full `unittest discover -s tests`: OK. `bb-init-workspace --selftest`: exit 0.
  `compileall`: ok. `git diff --check`: clean. Double-generation hash compare:
  deterministic for both providers.

## Research provenance (all fair-use, no code copied)

- `https://OpenCode/docs/agents/`, `/commands/`, `/skills/`, `/tools/`,
  `/mcp-servers/`, `/config/` (+ `/v2/docs/*`, `dev.OpenCode` variants).
- Installed built-in `customize-opencode` skill (via `opencode debug skill`):
  authoritative config shapes for 1.18.30 — confirmed `task` accepts a
  per-pattern object (not in the flat-only list), last-match-wins, command
  frontmatter (`agent`, `subtask`), agent frontmatter allowlist. This is what
  the task-allowlist fix was verified against — NOT the public docs alone.
- opencode: `https://code.opencode.com/docs/en/{features-overview,skills,sub-agents,hooks,mcp,slash-commands}`,
  `https://agentskills.io`. opencode: `https://developers.openai.com/opencode/{concepts/customization,skills,guides/agents-md,learn/best-practices,learn/docs-mcp}`.
- Community: cefboud opencode-internals deep-dive, deliberation host notes,
  opencode-mcp bridge (pattern studied, dependency NOT added).
- No repositories cloned; no licenses to record.

## Retained / adapted / rejected

- Retained: Task-catalog shaping via `permission.task` deny+allowlist (verified
  mechanism); forcing commands via `agent:`+`subtask: true` (verified shape).
- Adapted: doctor gains provider-specific section (was opencode-only).
- Rejected: per-agent `model` overrides (operator cost decision, not harness);
  plugin hook for delegation nudges (no verified hook injects prompt hints —
  would add runtime dep for zero proven win); async start/wait/result bridge
  (pattern noted, dependency refused per no-new-dependency rule).

## Bias controls & limitations

- All 20 cases offline/deterministic; no LLM judge; no live model runs, so
  "delegation reliability up" is proven structurally (catalog + forcing paths +
  mandates present and valid), NOT by observed model behavior. Live
  three-repeat comparison is the honest next step (needs operator approval for
  quota-bearing runs).
- `opencode agent list` proves discovery (33 agents), not selection accuracy.
- unittest stderr is swallowed when `mcp_server` is imported in-process (it
  redirects stderr at import); eval captures via subprocess and file artifacts
  instead — preserved behavior, not changed.

## Evidence trigger for further work

- If a live `/report <id>` run still works inline: the `subtask: true` command
  path or Task catalog shaping regressed — re-run eval + `opencode agent list`.
- If `sync --check` goes stale: regenerate, never hand-edit generated dirs.

## Files changed (uncommitted, operator to review)

- `scripts/harness_doctor.py`, `scripts/harness_eval.py`,
  `tests/test_harness_behavior.py` (+ eval artifacts under `artifacts/`).
