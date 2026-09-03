---
name: burp-gumgom-mcp
description: Compact, evidence-first Burp workflow for every Gumgom agent.
---

# Burp ↔ Gumgom operating guide

This skill is injected into every Gumgom agent. Use it as the default Burp
workflow, regardless of the vulnerability role. The canvas and ledger already
own orchestration; do not create TaskCreate/TaskUpdate checklists for normal
node work.

## Read efficiently before testing

Use the native filesystem tools for local artifacts, not full-file dumps:

- `Read({file_path, offset, limit})`: read a focused line window. Start with
  `offset=1, limit=120`, then expand only around a relevant section.
- `Grep({pattern, path, glob, -n, -C})`: locate a host, endpoint, evidence ID,
  parameter, or finding before opening it. Prefer `-C 3` over reading a whole
  file.
- `Glob({pattern, path})`: discover matching target artifacts or reports.
- `Bash`: use bounded output (`head`, `tail`, focused `rg`, or a script that
  prints a summary). Never `cat` raw proxy history or a large response.

The same rule applies to Burp: list compact metadata first, then fetch one
small byte window. A response preview may be truncated; that is intentional.
Use the stable exchange/evidence ID and another bounded window when needed.

## Canonical bridge sequence

1. `mcp__burp__gumgom_status({})`
2. `mcp__burp__gumgom_list_targets({query?, inScope?, offset?, limit?})`
3. `mcp__burp__gumgom_endpoint_map({origin, path?, method?, status?, authenticatedOnly?, offset?, limit?})`
4. `mcp__burp__gumgom_list_exchanges({origin?, endpointId?, method?, status?, mimeType?, authenticatedOnly?, offset?, limit?})`
5. `mcp__burp__gumgom_get_exchange({exchangeId, includeRequest?, includeResponse?, requestOffset?, responseOffset?, limit?})` (4 KB readable windows by default)

Use the exact origin returned by `list_targets`; scheme and port are part of
the identity. `status=0` and `authenticatedOnly=false` mean “unspecified” in
the bridge and must not be used as restrictive filters. Pagination is zero
based; use `nextOffset` until the needed page is found, not every page by
default.

## Stable identity and replay tools

- `mcp__burp__gumgom_list_identities({includeExpired?})` lists aliases only.
- `mcp__burp__gumgom_capture_identity({alias, exchangeId})` stores credentials
  inside Burp; never copy cookies or Authorization values into context.
- `mcp__burp__gumgom_replay({exchangeId, identityAlias?, mutations?, context?})`
  replays a known exchange. A mutation is
  `{location: path|query|json|form|header|cookie, operation: set|remove,
  name, value}`. Use aliases such as `anonymous`, `user_a`, and `user_b`.
- `mcp__burp__gumgom_compare({resultIds, keywords?, context?})` compares
  bounded results and returns observations, not a vulnerability verdict.
- `mcp__burp__gumgom_save_evidence({resultId, title, notes?, classification?, context?})`
  persists a durable evidence ID. Classifications are normally `control`,
  `suspicious`, or `confirmed` only after reproduction.

`context` is `{runId?, workflowId?, nodeId?, agent?, target?, purpose?}`. Fill
  it on replay, compare, and evidence calls so the run can be audited.

## Generic Burp tools (fallback and bounded utilities)

Use the bridge for mapped traffic. Use these only when the bridge cannot answer
the hypothesis or when a direct request is explicitly required:

- `mcp__burp__send_http1_request({targetHostname, targetPort, usesHttps,
  content})`; `send_http2_request({targetHostname, targetPort, usesHttps,
  pseudoHeaders, headers, requestBody})`. Keep requests focused. Responses are bounded
  previews; save important cases instead of repeating them.
- `mcp__burp__create_repeater_tab({content, tabName?})` creates durable manual
  evidence; prefer it before many mutations.
- `mcp__burp__url_encode/decode`, `base64_encode/decode({content})`, and
  `generate_random_string({length, characterSet})` are deterministic helpers.
- History fallbacks: `get_proxy_http_history({count, offset})`,
  `get_proxy_http_history_regex({regex, count, offset})`, and corresponding
  Organizer/WebSocket variants. Always filter/page and never request the full
  history when an origin or endpoint is known.
- `get_scanner_issues({count, offset})` and Collaborator payload/interaction
  tools are optional specialty tools; use them only for a concrete hypothesis.

## Cost and correctness rules

- Do not repeat an identical request after a non-changing response. Record the
  negative control and change the hypothesis.
- Do not paste full requests, responses, history, cookies, or tokens into a
  handoff. Cite `ep_`, `px_`, `ev_`, or replay result IDs plus byte offsets.
- One hypothesis should use one control and one or two bounded variants before
  moving on. Stop probing a branch when results are invariant and document the
  coverage gap.
- A tool observation is not a vulnerability. Confirm with a reproducible
  control/variant comparison and save the evidence before reporting.
- Keep credentials inside Burp identity aliases. Never write secrets to
  prompts, memory, logs, reports, or Bash output.
- If `gumgom_status` is disconnected, say so and use only approved manual
  target inputs; do not pretend proxy coverage exists.
