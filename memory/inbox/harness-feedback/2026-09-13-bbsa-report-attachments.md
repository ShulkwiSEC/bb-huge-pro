---
title: Bugbounty.sa reports omit PoC and evidence attachments
status: shipped
provider: all
reported: 2026-09-13
inbox_id: none
---

# Bugbounty.sa reports omit PoC and evidence attachments

## Goal
Every Bugbounty.sa draft records its mandatory PoC and selected sanitized
evidence, and an authorized push uploads those files with the report.

## Impact
Reports referenced local evidence but submitted `attachments: []`, leaving
triagers without the executable PoC and supporting artifacts needed to verify
the finding.

## Reproduction and evidence
1. Create a bbsa draft containing an executed PoC file.
2. Expected: the draft tracks the file and the eventual report payload contains
   its platform upload ID.
3. Actual: bbsa had no attachment option and always submitted an empty list;
   its skill instructed users to attach files manually through the web UI.

## Proposed change
Add repeatable `--attach PATH` and MCP `attachment_paths`, validate paths while
drafting, upload only during an explicitly authorized push, and require the
report-writer handoff/dry-run to account for the attached PoC and evidence.

## Acceptance checks
- [x] Drafting and dry-run perform no upload.
- [x] Disabled push fails before any upload.
- [x] Authorized push uploads files and sends returned IDs in `attachments`.
- [x] Missing paths block readiness.
- [x] Claude, Codex, and OpenCode report-writer parity verified.

## Progress
- 2026-09-13: SHIPPED in the working trees. bbsa supports attachment paths in
  CLI/MCP drafts and uploads them at push; shared provider reporting rules now
  require the executed PoC and minimum sanitized evidence. 31 bbsa tests pass.
