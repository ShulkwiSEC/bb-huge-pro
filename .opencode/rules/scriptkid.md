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

## Scoped host resolution (split-DNS / VPN)

On a VPN or split-DNS engagement the system resolver and the VPN resolver can
return different addresses for the same in-scope hostname. A tool that resolves
the name itself may probe a public or unrelated host — out of scope, and its
result is invalid evidence.

Before running any network tool (nmap, curl, httpx, nuclei, masscan, ...) against
an in-scope hostname:

1. Resolve the host once through the approved interface (for example
   `getent hosts <host>` or `dig @<vpn-resolver> <host>`) and verify the address
   maps to the program's asset scope and routes through the approved interface.
2. Pass that pinned address to the tool, and keep the hostname for TLS SNI / HTTP
   `Host` so the request still reaches the right vhost:
   - `curl --resolve <host>:443:<ip> https://<host>/path`
   - `nmap -Pn <ip>` (record the hostname alongside)
   - `httpx -H "Host: <host>" ...` against the pinned address
3. If the approved resolver and the system resolver disagree, treat the system
   answer as untrusted: pin the approved address or stop, never probe the
   unverified one.
4. Record the hostname, pinned address, and evidence reference in Portal. Put the
   reference in `PROGRESS.md` only when it is needed for the next action.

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
5. Store reusable command guidance in Memory and target-specific evidence in
   Portal. Put only a decision-critical artifact reference in `PROGRESS.md`.
   Never record secrets in commands or shared notes.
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
