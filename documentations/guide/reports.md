---
title: Test Accounts & Reports
description: How BB-Huge Pro verifies bugs with dual-session test accounts, pre-submission evaluation, platform report templates, and the local Practice Lab.
tags:
  - Guide
  - Identity
  - Reports
  - Evaluation
  - Practice Lab
---

# Test Accounts & Reports

Turning a technical clue into an accepted bounty report requires reproducible proof. **BB-Huge Pro** enforces a four-step evidence path from raw clue to submission-ready export.

```mermaid
flowchart LR
    A["1. Observation<br/>Raw signal + capture"] --> B["2. Hypothesis<br/>Testable claim"]
    B --> C["3. Verified Finding<br/>HTTP pair + 2 accounts"]
    C --> D["4. Ready Report<br/>Evaluated · Human submits"]
```

---

## Dual-session Test Accounts (Identity Subsystem)

Proving IDOR, broken access control, privilege escalation, or OAuth flaws requires **two isolated test accounts** (Account A and Account B) without mixing sessions.

- Provisions and tracks multi-role test accounts per program (with disposable email backend support).
- Exposes clean session tools to Harness agents while enforcing ToS boundaries so agents only touch explicitly provisioned test accounts.

*Deep guide: [Identity Subsystem](../identity-subsystem/README.md).*

---

## Pre-Submission Evaluation & Platform Export

![Findings Registry showing severity, CVSS, validation tags, and evaluation status](../assets/ui/findings.webp)

Before exporting, BB-Huge Pro checks every finding against the **Vulnerability Evaluation Contract** (reproducibility, attached HTTP request/response proof via `bb_attach_http_pair`, impact clarity, and duplicate checks) and formats it for your platform:

| Platform | Reporting support |
|---|---|
| **HackerOne** | Structured template, CWE/severity checks, optional API token |
| **Bugcrowd** | VRT-aligned structure and proof checklist |
| **Intigriti** | Submission formatting and impact framing |
| **YesWeHack** | Required fields and clean export |
| **Hackenproof** | Web and Web3 reporting guidelines |
| **BugBounty.sa** | Platform rules and `bbsa` CLI integration |

---

## Practice Lab (`gym/`) & BB-Toolkits Pack

- **Practice Lab (`gym/`):** A seeded vulnerable range + scorer + deterministic harness checks so you can measure whether changes to your Harness actually catch more bugs before hunting live targets.
- **BB-Toolkits Pack:** Curated profiled offensive tools, webhooks, scripts, and knowledge playbooks wired into the workbench.

*Deep guides: [Pre-Submission Evaluation](../vulnerability-evaluation/README.md) · [Platform Report Rules](../system/15-platform-reporting.md) · [Practice Lab (Training Gym)](../system/18-training-gym.md).*

[Explore All 121 Portal MCP Tools :material-api:](../reference/mcp-tools.md){ .md-button .md-button--primary }
[Open BB-Huge Pro Slides :material-presentation-play:](../../slides/){ .md-button }
