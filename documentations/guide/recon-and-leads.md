---
title: Automated Recon & Leads
description: How BB-Huge Pro runs 24 checkpointed recon stages with zero AI token cost and ranks the strongest targets first.
tags:
  - Guide
  - Recon
  - Policy & Scope
---

# Automated Recon & Leads

Running basic recon through an LLM burns tokens and produces gaps. **BB-Huge Pro** executes **24 deterministic recon stages** as regular Python code (zero AI cost), checkpoints progress after every unit of work, and ranks discovered targets into actionable **Leads**.

![Ranked Target Leads: hosts sorted by priority with exposed files, raw proof, and suggested next checks](../assets/target-leads.jpg)

---

## How the 24-stage pipeline runs

```mermaid
flowchart LR
    A["Program Rules<br/>Scope.txt + Policy.txt"] --> B["Policy Gate<br/>tool_policy.py"]
    B -->|"Allowed"| C["24 Recon Stages<br/>Zero AI cost"]
    B -->|"Not allowed"| D["Skipped + Quoted<br/>Policy Clause"]
    C --> E["ScopeGuard<br/>+ Content Proof"]
    E --> F["Atomic Checkpoint<br/>+ Ranked Leads"]
```

### Key capabilities

- **Six organized phases:** Asset discovery (`crt.sh`, `puredns`, `alterx`, `httpx`, cloud), surface mapping (`port_scan`, tech, crawlers `katana`/`gospider`/`hakrawler`), content discovery, deep JS endpoint & secret mining (`jsluice`, `js_deep`), targeted probes, and change monitoring.
- **Crash-safe checkpoints:** Each unit writes atomically (`run → write part → record SHA-256 → commit`). Interrupted runs resume cleanly without redoing finished work.
- **Content-proof detection:** Status-code-only checks trigger `58/58` false alarms on soft-200 servers. BB-Huge Pro verifies actual response content (`0/58` false alarms) and stores secrets masked.
- **Two-way `assets.generated.txt`:** Edit your host list directly in text or bulk-import in the portal — asset inventory stays synced while decoupled from bounty scope.

*See every stage, gate tool, and default rate limit in [All 24 Recon Stages](../reference/recon-stages.md) or [Deep Recon Architecture](../system/20-recon-engine.md).*

[Next: 6. Web App Tour :material-arrow-right:](web-app.md){ .md-button .md-button--primary }
