# bbhunt — Working Rules

## Platforms & report style
Two platforms in use. Pick style by where the report goes:

- **Bugbounty.sa** — Basic Markdown is supported. Use headings, lists, emphasis,
  blockquotes, inline code, and fenced code blocks. Avoid advanced constructs
  such as tables or embedded HTML unless the platform preview confirms them.
  Load `.claude/references/report-style-bugbountysa.txt` before writing.
- **HackerOne** — Markdown IS supported; use it. Load
  `.claude/references/report-style-hackerone.md` before writing.

Both: PoC/exploit code is mandatory, one vuln per report, no raw scanner
output as the body, must show impact on the in-scope asset.

## Memory & token discipline
Source of truth = bb-huge portal + the repository-wide Obsidian/Graphify vault,
NOT raw chat. Recall before you read; query the graph before dumping files:
`graphify query "<q>" --graph graphify-out/graph.json`. Rebuild after code,
documentation, skill, or memory changes with `memory/rebuild.sh`.
Full architecture (repo-wide + per-program, how to write/query/rebuild):
see `.claude/rules/memory.md`.

## Operator Inbox
Use `bb_list_inbox` at session start to recover answered requests. Use
`bb_ask_operator` only for operator-only knowledge, approval, credentials, or a
materially ambiguous choice; save the returned ID and continue independent
work. Full contract: `.claude/rules/operator-questions.md` and
`.claude/skills/bb-huge/references/inbox.md`.

## Scope guard
Only test assets in the active program's scope.yaml. No subdomain wildcard
unless explicitly granted.

## Test accounts (self-service)
Don't stop and ask the operator for a login. If a target needs an account and
none is stored, self-register: `bb_provision_identity` (disposable email),
sign up, `bb_read_inbox` for the OTP/link, store the secret, capture the
session. Gated by the program's `self_registration_allowed` flag — off by
default because creating accounts can violate a target's ToS/scope; get
operator approval once via `bb_ask_operator` if it's off. Use distinct labels
(attacker/victim/admin) for the multiple accounts an authz bug needs. SMS/phone
and CAPTCHA are the only steps that still need a human. Full SOP:
`.claude/skills/bb-huge/references/identity-management.md`.

## Tool-first hunting
Apply `.claude/rules/scriptkid.md`: fingerprint first, reuse installed specialist
programs for repetitive breadth, and manually verify every candidate and impact.
Recall and grow sanitized usage knowledge through `memory/tools/`; scanners never
replace reasoning, evidence, or scope controls.
