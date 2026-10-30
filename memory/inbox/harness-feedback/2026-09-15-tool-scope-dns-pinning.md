---
title: Pin scoped host resolution before network-tool execution
status: shipped
provider: opencode
reported: 2026-09-15
shipped: 2026-09-15
inbox_id: 9ce4e93576ed4468b5d44e4f7191fa86
---

# Pin scoped host resolution before network-tool execution

## Goal
Ensure network tools use the same verified, scope-approved address selected by the VPN/DNS guard instead of independently resolving the hostname.

## Impact
In split-DNS/VPN engagements, a hostname-based tool can probe a public or unrelated address. This creates unsafe scope ambiguity and invalid evidence; the workaround is to resolve first and pass the approved IP explicitly.

## Reproduction and evidence
1. Resolve an in-scope hostname through the VPN resolver and verify its route.
2. Run `nmap -sU -Pn -n -p 161 <hostname>`.
3. Expected: Nmap uses the verified VPN address or the harness blocks execution until the address is pinned.
4. Actual: Nmap independently selected a different public DNS result; the result was discarded and the probe was repeated against the verified VPN address.

## Corrected premise
The report assumed network tools should reuse "the address selected by the VPN/DNS guard." No scope/VPN/DNS guard is implemented: the "Scope Guard" in `.opencode/rules/hooks.md` is aspirational documentation. The only PreToolUse hook is `provider_write_guard.py` on `Write|Edit|MultiEdit|ApplyPatch`; nothing fires before Bash/network tools. So there is no guard-selected address to reuse.

## Resolution (shipped — rule/reference, operator-chosen)
Operator reviewed the corrected premise and chose a documented discipline over a new fail-closed Bash hook (a from-scratch network guard would block every session's tooling on any bug). Added a "Scoped host resolution (split-DNS / VPN)" section to `.opencode/rules/scriptkid.md`: resolve the in-scope host once through the approved interface, verify it maps to program scope and routes through the approved interface, pin that address for the tool while keeping the hostname for TLS SNI/HTTP Host, treat a system-vs-approved resolver disagreement as untrusted, and record both hostname and pinned address. Synced verbatim (paths rewritten) to `.opencode/rules/scriptkid.md` and `.opencode/rules/scriptkid.md` via `scripts/sync_harness.py`.

## Acceptance checks
- [x] Discipline encoded once and read by all three harnesses (opencode source + opencode/OpenCode regenerated copies). Verified present in all three `rules/scriptkid.md`.
- [x] Pin-and-preserve pattern documented: `curl --resolve`, `nmap <ip>`, `httpx -H "Host: ..."` against the pinned address; record hostname + pinned IP.
- [~] Runtime enforcement of an unpinned invocation was declined in favor of model-followed guidance (no PreToolUse network hook). Revisit only if a live engagement shows the rule is insufficient.

## Progress
- 2026-09-15: Report created after a discarded public-address Nmap result; operator notice sent in Inbox 9ce4e93576ed4468b5d44e4f7191fa86.
- 2026-09-15: Corrected premise (no guard exists). Operator chose rule/reference over a new fail-closed hook. Shipped the discipline into `scriptkid.md` across all three harnesses. Status: shipped.
