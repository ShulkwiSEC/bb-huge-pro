---
title: MCP launchers miss variables stored in zshrc
status: shipped
provider: all
reported: 2026-09-14
inbox_id: none
---

# MCP launchers miss variables stored in zshrc

## Goal
Load each MCP's required variables from the operator's `~/.zshrc` even when a
provider was started outside that shell.

## Impact
Platform MCP connections start, but authenticated calls fail because their tokens
are absent from the provider process.

## Reproduction and evidence
1. Define an MCP token as a shell parameter in `~/.zshrc` and start a provider from
   a process that did not inherit the interactive Zsh environment.
2. Expected: the shared MCP launcher resolves the configured token.
3. Actual: launchers read only inherited variables and the repository `.env`.

## Proposed change
Source `~/.zshrc` in each provider MCP command under `set -a`, discard profile output,
then replace the shell with the server process. Keep `.env` loading in the existing
Python wrappers as fallback.

## Acceptance checks
- [x] MCP commands source the profile before the existing `.env` fallback.
- [x] Non-exported Zsh variables are exported to the launched MCP.
- [x] Provider launch does not request TTY input or suspend its process group.

## Progress
- 2026-09-14: Report created. A launcher-level environment extractor was removed after
  it interfered with provider TTY sessions; configuration-level sourcing is in progress.
- 2026-09-14: Shipped configuration-level profile sourcing. opencode and OpenCode report
  every configured MCP connected, opencode registers the same commands, and 23 tests pass.
- 2026-09-14: Interactive `zsh -i` caused MCP children to request terminal input and
  suspend provider process groups. Removing interactive mode and revalidating.
- 2026-09-14: Replaced `-fic` with non-interactive `-fc` everywhere. opencode and
  OpenCode MCP health checks completed under real PTYs with every server connected
  and no suspension.
