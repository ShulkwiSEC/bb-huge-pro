# 02 — Lifecycles (the biggest workflows)

A lifecycle is the largest unit of work: a long-running, re-entrant process with a start state,
phases, and a definition of done. bb-huge has **five**. The first three are *hunting* (an agent
using the system); the last two are *building* (agents maintaining the system itself).

Each hunting phase is annotated `[owner → record]`: which specialist owns it and which portal
record it writes. This is what makes a lifecycle executable by the orchestrator instead of a
human-readable wishlist. Source list: [../../Bug_Bounty_Hunting_Lifecycles.txt](../../Bug_Bounty_Hunting_Lifecycles.txt).

> Design note carried over from that file's analysis: the three hunting lists are really
> **Onboarding + one Hunt lifecycle with an auth phase**, not three separate lifecycles — the
> unauth and auth lists overlap ~80%. Auth is an **identity precondition + a set of unlocked
> hypothesis categories**, not a parallel pipeline. All hunt phases converge on **Observation**
> as the pivot record (raw surface enters → prioritized → tested → closed-with-reason or promoted).

---

## Lifecycle A — Onboarding a program
Start: operator names a program. Done: program initialized across portal + filesystem, ready to hunt.

| Phase | owner → record |
|---|---|
| Check portal + workspace for existing program/state | lead → `bb_list_programs`, workspace scan |
| Fetch + normalize scope/rules/exclusions/tech from the platform | lead → `bb_create_program` / `bb_update_program` |
| Initialize filesystem workspace (`programs/<slug>/`) | lead → `bb-init-workspace.py` (env: `BB_HUGE_URL=:5500`, `DEV_KEY`) |
| Optionally import existing reports/recon | lead → `bb-import-*` scripts |
| Build initial knowledge/context; set logo, brief | lead → `bb_save_context`, `documentations`/memory |
| Validate the Definition-of-Done checklist; mark ready | lead |

Gotchas: workspace is `programs/<slug>/` (portal auto-creates), **never** `programs/workspaces/<slug>/`;
a program PATCH clobbers `.bb-hunt-progress` (back it up). See [12-troubleshooting.md](12-troubleshooting.md).

---

## Lifecycle B — Hunt (the spine)
Start: an initialized program. Done: attack surface exhausted at the agreed depth; findings triaged.
This is a **loop with re-entry**, not a line: newly discovered assets re-enter at *discovery*.

```text
        ┌───────────────────────────────────────────────────────────┐
        ▼                                                           │ new asset / endpoint
  scope+understand ─► recon/discovery ─► attack-surface map ─► PRIORITIZE ─► hypothesize
        (lead)          (recon-agent)      (recon → Asset/Endpoint)  (Observation      (Hypothesis)
                                                                      + priority[design])
                                                                          │
   report ◄─ validate/repro ◄─ chain/escalate ◄─ test the hypothesis ◄────┘
 (report-writer)  (validator)   (chain-builder)   (lead / specialist)
        │
        └─► continuous monitoring + memory checkpoint  (lead → memory vault)
```

Phase → owner → record:
- Scope & program understanding — lead → `bb_get_program_brief`
- Passive/active recon, enumeration, tech/trust-boundary mapping — recon-agent → ReconEntry, Asset, Endpoint
- **Sort promising gates (prioritize)** — lead → Observation `priority`+`rationale` **[design gap; see 06]**
- Hypothesis generation (techstack / parameter / authz / state / business-logic) — lead → Hypothesis
- Specialized-tool use, fuzzing — recon-agent / lead → Observation/evidence (`.claude/rules/scriptkid.md`)
- Testing, differential testing — lead → Hypothesis update
- Chaining & impact escalation — chain-builder → Hypothesis/evidence
- Validation, reproduction, false-positive elimination — validator → verdict
- Reporting & triage — report-writer → Finding (draft + submission rewrite)
- Continuous monitoring for new assets — recon-agent → re-enter as new Observation
- Continuous learning — lead → memory vault (mandatory checkpoint)

Dead-ends: a `closed` Observation (with a one-line rationale) or a `rejected` Hypothesis records
"already ruled out" so the loop doesn't re-test it. (Both statuses already exist; the behavior
rule is the guard — see [05-memory.md](05-memory.md) and [06](06-goals-and-prompts.md).)

---

## Lifecycle B′ — Hunt: authenticated overlay
Not a separate lifecycle. It adds a **precondition** and **unlocks hypothesis categories**.

- **Precondition (front gate):** N identities of M roles exist with live sessions. Owned by
  `identity-manager` (`bb_provision_identity` → `bb_read_inbox` → `bb_update_identity` →
  `bb_save_session`), gated by `program.self_registration_allowed`. If the gate is off, the lead
  owns the `bb_ask_operator` approval; the specialist never flips it.
- **Unlocked categories** (meaningless without login): horizontal/vertical/cross-tenant/function-level
  authz, session, account-lifecycle & recovery-flow, self-service abuse, direct-API-vs-UI,
  client-vs-server enforcement, account-takeover impact. Distinct labels (`attacker`/`victim`/`admin`)
  for the multiple accounts an authz bug needs.

Everything else is Lifecycle B with a session attached. Full identity SOP:
[../identity-subsystem/06-workflows.md](../identity-subsystem/06-workflows.md).

---

## Lifecycle C — Development (building bb-huge itself)
Owner: `dev-lifecycle-architect`. Start: a change request (feature/fix/upgrade). Done: change is
implemented, tested, documented, memory-updated, and committed. Full SOP:
[08-development-lifecycle.md](08-development-lifecycle.md). One line: **understand → design →
smallest change → test → docs → memory rebuild → commit**, honoring the ownership boundaries in
[01-architecture.md](01-architecture.md).

## Lifecycle D — Deployment (running bb-huge)
Owner: `deployment-architect`. Start: a deployable revision. Done: it's running, healthy, and
observable, with a rollback path. Full SOP: [09-deployment.md](09-deployment.md). One line:
**build → configure (env/secrets/ports) → migrate → serve (waitress/docker) → healthcheck →
observe → rollback-on-failure.**
