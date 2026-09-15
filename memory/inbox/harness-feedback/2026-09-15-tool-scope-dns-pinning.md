---
title: Pin scoped host resolution before network-tool execution
status: proposed
provider: codex
reported: 2026-09-15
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

## Proposed change
Add a shared scope-guard helper/wrapper that resolves every hostname once, verifies the selected address is reachable through the approved interface and remains within the program's asset mapping, then invokes tools with the pinned address and preserves the hostname for TLS/SNI/Host where needed.

## Acceptance checks
- [ ] A split-DNS fixture makes `getent` and a tool resolver disagree; the guard refuses the unpinned invocation.
- [ ] A pinned-IP invocation preserves TLS SNI/Host and records both hostname and approved address.
- [ ] Codex, Claude, and OpenCode use the same guard behavior.

## Progress
- 2026-09-15: Report created after a discarded public-address Nmap result; operator notice sent in Inbox 9ce4e93576ed4468b5d44e4f7191fa86. Next: operator review.
