---
title: Policy Gate & Scope Guardrail
description: How BB-Huge Pro parses Policy.txt and enforces scope boundaries in Python code before active scanners run.
tags:
  - Guide
  - Policy & Scope
---

# Policy Gate & Scope Guardrail

Prompt instructions alone are not a safety boundary. **BB-Huge Pro** checks program rules and scope **in Python code** (`scripts/tool_policy.py` and `ScopeGuard`) before active tools send traffic.

---

## How `tool_policy.py` reacts to four real policies

Every outcome below comes directly from running `scripts/tool_policy.py` against the 24 recon stages. Want to test it interactively with keys `1`–`4`? Open the [interactive gate slide](../../slides/#/17).

=== "A · Bans automation"

    > *“Automated scanners and brute forcing are not allowed on this program. Please test manually.”*

    - **13 of 24 stages run** (passive discovery, JS parsing, passive recon).
    - **11 of 11 gated active stages skipped** (`port_scan`, `dir_bruteforce`, `content_fuzz`, `source_leaks`, `api_discovery`, `static_files`, `vuln_probes`, `cve_verify`, `misconfig_scan`, `fuzz_bypass`, `takeover_scan`).

=== "B · Allows with rate limit"

    > *“Automated scanning is allowed, but please keep it under 5 requests per second.”*

    - **24 of 24 stages run** — active and rate-capped stages automatically enforce `≤ 5.0 req/s`.

=== "C · Allows scanning, bans brute force"

    > *“Limited use of automated scanners is allowed, up to 5 requests per second. Do not attempt brute-force attacks.”*

    - **17 of 24 stages run** (`port_scan`, `cve_verify`, `misconfig_scan`, `takeover_scan` run at `≤ 5.0 req/s`).
    - **7 brute-force / fuzzing stages skipped** (`dir_bruteforce`, `content_fuzz`, `source_leaks`, `api_discovery`, `static_files`, `vuln_probes`, `fuzz_bypass`).

=== "D · Silent policy (fail-closed)"

    > *“Please be respectful and do not access other users' data.”*

    - **13 of 24 stages run** — silence is never treated as permission, so all **11 active stages stay off** until you explicitly verify or document permission.

!!! tip "Verify any of your own programs locally"
    ```bash
    python scripts/tool_policy.py --program <workspace-slug> --tool nuclei
    ```
    Prints `ALLOW` or `DENY`, any rate cap, and the exact sentence in `Policy.txt` that decided it.

---

## Five safety guarantees built into the code

| Guarantee | Where enforced | What it does |
|---|---|---|
| **Silence fails closed** | `scripts/tool_policy.py` · `policy.py` | If `Policy.txt` does not clearly allow automated scanning, all 11 active scan stages stay off. |
| **Rate ceilings respected** | `GATE_RATE` & `RATE_ONLY` | When a policy states a speed cap (e.g. `5 req/s`), active and rate-capped stages obey it automatically. |
| **Row-level `ScopeGuard`** | `app/pipelines/checkpoint/state.py` | Every discovered host and URL is checked against in-scope and out-of-scope rules before being saved. |
| **Asset list ≠ Bounty scope** | `assets.generated.txt` vs `scope.generated.yaml` | Your known host inventory stays decoupled from authorized bounty scope rules. |
| **Leads, never auto-reports** | `app/services/pipeline_findings.py` | Recon outputs ranked leads for inspection; nothing becomes a finding or submission automatically. |

*See every stage and worked policy-parsing example in [All 24 Recon Stages](../reference/recon-stages.md).*

[Explore All 121 Portal MCP Tools :material-api:](../reference/mcp-tools.md){ .md-button .md-button--primary }
