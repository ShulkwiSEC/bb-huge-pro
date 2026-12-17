---
title: Web App Tour
description: Walkthrough of all 7 views inside the BB-Huge Pro local web portal.
tags:
  - Guide
  - Web App
---

# Web App Tour

Everything your 24 recon stages, CLI commands, and **Harness** agents discover lands in one local web portal (`http://127.0.0.1:5500`).

=== "1. Dashboard"

    ![BB-Huge Pro Command Dashboard showing total findings, severity breakdown, discovery timeline, recent findings, and active programs](../assets/ui/dashboard.webp)

    Tracks total findings, critical/high queues, confirmed counts, discovery momentum, and evaluation-ready reports across every program. Launch **+ New Finding** anywhere with ++n++.

=== "2. Programs"

    ![BB-Huge Pro Programs page with status filters, 24-stage progress bars, host/endpoint counts, and one-click Rescan](../assets/ui/programs.webp)

    Filter dozens of programs by **Needs you**, **In progress**, **Idle**, or platform. Every card shows live 24-stage progress dots, host/endpoint counts, and one-click **Scan / Rescan**.

=== "3. Target Surface"

    ![Target Surface Inspector showing priority-scored hosts, live HTTP preview, exposure badges, and CDN/IP identity](../assets/ui/target-tab.webp)

    Sorts thousands of hosts so exposed files, auth-gated apps, and high-value APIs sit at the top with live HTTP previews, CDN/IP metadata, and keyboard-first triage (++j++/++k++, ++s++, ++d++, ++slash++).

    ??? example "Ranked Target Leads panel (demo `.test` hosts)"
        ![Target Leads panel showing critical and high severity leads with proof and suggested next steps](../assets/target-leads.jpg)

=== "4. Hunt Graph v9"

    ![Typed Hunt Graph v9 rendered with Sigma.js and Graphology showing connected hosts, endpoints, artifacts, and workflow controls](../assets/ui/hunt-graph.webp)

    WebGL Sigma.js + Graphology canvas connecting hosts, endpoints, parameters, identities, observations, and findings — dashed amber edges highlight inferred multi-step chains with interactive review controls.

=== "5. Intelligence"

    ![Intelligence tab showing Observations with one-click Promote to Hypothesis alongside Identities, Knowledge, Artifacts, and Webhooks](../assets/ui/intelligence.webp)

    Disciplined evidence ladder: weak signals land as **Observations** with source captures attached, promoted to **Hypotheses** only when they earn focused testing, alongside **Identities**, **Knowledge**, **Artifacts**, and **Webhooks**.

=== "6. Findings"

    ![Findings Registry with CWE, severity, CVSS scores, validation tags, evaluation state, and agent attribution](../assets/ui/findings.webp)

    Displays CWE, severity, CVSS, validation tags, pre-submission evaluation state, and agent attribution — filter by **Active / Open**, **Critical & High**, or **Needs Evaluation** and export platform-formatted reports.

=== "7. Operator Inbox"

    ![Operator Inbox showing agent requests, priority filters, and Discord routing tab](../assets/ui/inbox.webp)

    Human-in-the-loop channel (`bb_ask_operator`): whenever an agent hits 2FA, CAPTCHA, or a sensitive checkout step, it posts here and optionally routes to Discord so you unblock the hunt cleanly.

---

## Portal keyboard shortcuts

| Context | Shortcut | Action |
|---|---|---|
| Global | ++n++ | Open New Finding form |
| Target Surface | ++j++ / ++k++ | Next / previous ranked host |
| Target Surface | ++s++ | Star host for follow-up |
| Target Surface | ++d++ | Mark host done |
| Target Surface | ++lbracket++ / ++rbracket++ | Previous / next page |
| Target Surface | ++slash++ | Focus instant filter |

[Next: Identities, Proof & Practice Lab :material-arrow-right:](reports.md){ .md-button .md-button--primary }
