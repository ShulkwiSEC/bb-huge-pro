---
title: "24 — Tool-driven lanes: policy-gated offensive tooling"
tags:
  - Tooling
  - Harness
  - Policy & Scope
---

# 24 — Tool-driven lanes: policy-gated offensive tooling

Built after the operator's observation that the harness underuses common
bug-bounty tools. The tools are not missing — the host has `httpx`, `nuclei`,
`ffuf`, `feroxbuster`, `subfinder`, `dnsx`, `naabu`, `gau`, `waybackurls`,
`katana`, `amass`, `sqlmap`, `dalfox`, `nmap`, `masscan`, `gobuster`,
`wfuzz`, `whatweb`, `wafw00f`, `nikto` installed, and the deterministic recon
pipeline already drives `subfinder` + `gau`.

What was missing is the other half: **a mechanical decision about which tools
a given program permits, at what rate, and an enforcement path that a lane
cannot talk itself around.**

## The lesson from Ezviz

Every lane in that hunt stayed on manual bounded `curl`. That was correct —
the program's rules forbid automated scanners and high-volume tools — but the
reason it happened was *prose*: the lead wrote "no scanners, manual only"
into each brief by hand, and nothing checked it. The permanent fix is to make
the decision and the enforcement mechanical, so a tool-using lane is legal on
a program that permits it and impossible on a program that does not.

## The three layers

```
scripts/tool_policy.py          → verdict per tool/class + the rule sentence + rate ceiling
.opencode/skills/bb-huge/references/tools/profiles/<tool>.json → safe argv, rate/thread defaults, parser, forbidden flags
scripts/toolrun.py              → scope guard + limits + no-shell exec + normalized run manifest
```

1. **Policy first, always.** `tool_policy.py` reads the program's own files
   (`Policy.txt`, `Out-of-Scope.txt`, `Rewards.txt`, `scope.yaml`) and returns
   `ALLOW` / `ALLOW_WITH_LIMITS` / `DENY` with the exact sentence that decided
   it. Fail-closed: an unreadable policy, an unknown tool class, or an
   ambiguous rule means `DENY`.
2. **Profiles are the safety layer.** A lane never types a command line. The
   profile fixes the argv (including the flags that must never be used —
   recursive `ffuf`, `-A` `nmap`, `--os-shell` `sqlmap`), the rate default,
   and the output parser.
3. **The runner is the only path.** `toolrun.py` re-checks the verdict and
   scope, applies rate/thread/time/output limits, runs the profile argv with
   `subprocess` list args and no shell, kills on timeout, and writes a run
   directory: `manifest.json` (exact argv, policy quote, scope result, limits,
   timestamps, exit code), `command.txt`, `stdout.log`, `stderr.log`,
   `normalized.jsonl`, `summary.json`.

## How a lane is authorized

`scripts/make_brief.py` includes a `## TOOL POLICY` section generated live
from `tool_policy.py`, so every brief carries the verdict table and the rate
ceiling (validated 2026-11-03: a real `tool-runner` brief for Ezviz renders
all 21 verdicts — passive/fingerprint ALLOW at 1 rps, every active class DENY
— and passes `make_brief.py --check`). The runner re-checks both at run time.
A brief cannot be written without the policy verdict, and a lane cannot drift
from its brief.

## The role that owns it

`tool-runner` (contract: `.opencode/oh-my-opencode-slim/tool-runner.md`,
registered as a native project agent in `.opencode/opencode.json` + mirrored
into the roster and coordinators). It owns execution only: read the verdict,
dry-run, run once, normalize, classify
(`CONFIRMED` / `CONTROLLED NEGATIVE` / `BLOCKED` with the deciding rule
sentence). Strategy stays with the lead; reports stay with report-writer.

## What a run must look like in a report

The tool, its version, the exact command, the rate, and the normalized counts
— so a triager can re-run it. A `nuclei` hit is a lead until a human-readable
reproduction and impact exist; tool output is evidence, never a finding.

## Validation (2026-11-03, run against the live host)

- `tool_policy.py --program ezviz --tool nuclei` → `DENY`, quoting the
  program's "no automated scanners or high-volume tools" rule.
- `tool_policy.py --program ezviz --tool httpx` → `ALLOW` with a conservative
  rate ceiling.
- `toolrun.py --dry-run` → prints the exact argv + verdict; a real
  `httpx` run on an in-scope host executes inside the limits.
- `toolrun.py --target google.com` → scope refusal (exit 4).
- `tool_inventory.py` → installed/missing per tool, so a lane never assumes.

## Open decisions for the operator

1. Whether the deterministic recon pipeline should route through the same
   runner (one provenance model for all tooling) instead of keeping its own
   `subprocess` calls.
2. Whether `nuclei` template allowlists should be per-program files
   (`.opencode/skills/bb-huge/references/tools/templates/<slug>.txt`) so the permitted template set is
   part of the program record.
3. Whether to add the remaining roles from the retro
   (`privilege-ladder`, `stateful-flow-fuzzer`, `replay-window`,
   `error-oracle-miner`, `dup-scout`, `triager-simon`, `evidence-composer`,
   `mobile-pairing-agent`).
