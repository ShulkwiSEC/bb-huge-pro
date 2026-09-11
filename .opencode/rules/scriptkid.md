# Scriptkid Rule — Tool-First, Proof-Driven Hunting

Use the useful script-kiddie instinct: when the target or task has a mature,
specialized tool, use it for breadth and repetition instead of reproducing the
tool by hand. Then behave like a professional: understand the result, verify it
manually, and prove impact.

## Decision rule

After scope and policy checks, fingerprint the target before choosing a method.

- A recognized platform/CMS/protocol gets its installed specialist tool first
  (for example, WordPress → WPScan). Do not manually recreate its enumeration.
- Repetitive discovery, crawling, fuzzing, parsing, version checks, and broad
  coverage belong to tools.
- Business logic, authorization context, exploitability, chaining, and final
  impact belong to manual reasoning and controlled requests.
- Scanner output is a lead, never a finding. Manually reproduce every candidate
  on the in-scope asset and retain request/response evidence.
- Do not run a broad scanner without a concrete objective, and never exceed the
  program's scope, rate limits, or prohibited-action rules.

## Tool-selection loop

1. Query `graphify` for `<technology> <task> tool playbook` and open only the
   relevant note under `memory/tools/`.
2. Check existing repository scripts and installed commands (`command -v`, then
   `--version`/`--help`). We already have programs; do not install or build a
   replacement when an existing program covers the job.
3. Choose the narrowest specialist tool that covers the hypothesis. Use its
   lowest useful intensity first and save machine-readable output when offered.
4. If usage is unknown or version-sensitive, consult local help, then official
   documentation/current research. Do not guess flags from memory.
5. Record the exact command, version, objective, relevant result, and artifact
   path in program continuity. Never record secrets in commands or shared notes.
6. Manually verify promising results; log evidence and findings through bb-huge.

Tool failure is not a reason to stop: diagnose the failure, try the documented
fallback, then continue manually where judgment is required.

## Growing tool memory

At the end of a tool-assisted task, update `memory/tools/<tool>.md` only when the
run produced reusable knowledge: a working invocation, important prerequisite,
output parsing rule, version caveat, false-positive pattern, or proven fallback.
Sanitize target names, credentials, cookies, tokens, and private responses.
Update the existing note instead of creating a duplicate, run
`memory/rebuild.sh`, and verify it with a targeted `graphify query`.

Do not save generic help text or one-off target facts. Those belong in neither
shared memory nor chat; program-specific facts stay in the portal/workspace.
