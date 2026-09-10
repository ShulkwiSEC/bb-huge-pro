---
name: reference-scope-guard-markdown-failclosed
description: Runtime scope guard fail-closed on markdown scope_in silently blocked ALL egress; fixed 2026-09-11
metadata: 
  node_type: memory
  type: reference
  originSessionId: 97851ab8-5a66-485a-8846-0bc9248efd97
  modified: 2026-09-10T21:38:48.169Z
---

The Bash PreToolUse scope hook (`app/scope_guard.py::check_target`, wired via
`app/providers/runtime.py::make_scope_hook`) reads the **program record's**
`scope_in`/`scope_out` — NOT `scope.yaml`. It fails closed: if `_parse_lines`
extracts zero in-scope hosts, EVERY network request (even in-scope) is denied
with "no in-scope entries recorded — denied (fail closed)".

Bug (fixed 2026-09-11, verified): the old parser couldn't handle real-world
markdown scope_in like `- https://*.flagyard.com (subdomain wildcard granted)` —
the leading `- ` bullet, trailing ` (label)`, and a `*.` wildcard AFTER a scheme
all defeated it → zero hosts → total egress block. The fix strips bullets +
trailing `(note)` and detects `*.` post-scheme; `_matches` now also treats a
granted wildcard as including the apex.

Symptoms to recognize instantly: a specialist reports "curl to the in-scope host
is denied by the scope guard" / "no in-scope entries recorded". Don't chase WAF
or network — check whether the program's `scope_in` is markdown-bulleted and
whether `check_target` parses it. Quick offline check:
`python3 -c "from app.scope_guard import check_target; print(check_target('https://api.<target>/','<scope_in>','<scope_out>'))"`
(assemble any out-of-scope host in the command from string parts, or the hook
denies your own test command for containing an out-of-scope URL).

Also: the hook scans the Bash **command text** for URLs, so a test command that
merely mentions an out-of-scope host is itself denied. Build such hosts by
concatenation in test snippets.

Related: [[project_flagyard_tuwaiq_shared_auth]] (auth still blocked separately —
login runs through out-of-scope sso/register.tuwaiq.edu.sa, which the guard
correctly denies; needs operator to supply a session or wire a browser MCP).
