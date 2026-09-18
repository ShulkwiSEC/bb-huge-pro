# MASTER DIRECTIVE — Autonomous Vulnerability Evaluation

## Goal

Implement the fully autonomous `vulnerability-evaluation` capability across the three local agent environments used by the `bb-huge` workspace:

- `.codex`
- `.claude`
- `.opencode`

The final repository must expose **three native agent integrations backed by one authoritative vulnerability-evaluation architecture**.

The system must autonomously handle:

- intake
- scope/policy validation
- vulnerability classification
- evidence-profile selection
- reproduction validation
- false-positive eradication
- impact validation
- duplicate analysis
- severity calculation
- canonical report generation
- triage decisions
- lifecycle transitions
- remediation
- retesting
- resolution/reopening
- executive reporting

Ordinary operation must require **zero human intervention for internal lifecycle decisions**.

All active testing must remain bounded to explicit program authorization and policy. Never introduce destructive testing, unsafe exploitation, credential theft, persistence, social engineering, availability attacks, or testing outside authorized scope.

---

# How To Execute This Specification

You are the implementation agent operating inside the local `bb-huge` repository.

Do **not** try to solve the entire task from this file alone.

Read and execute the specification modules **in this exact order**:

1. `01-Architecture-and-State-Machine.md`
2. `05-Shared-Python-Logic.md`
3. `02-Codex-Implementation.md`
4. `03-Claude-Implementation.md`
5. `04-OpenCode-Implementation.md`

Then return to this file and complete the final verification checklist.

Do not skip files.

Do not assume the harness layouts described in the implementation files are exact until you inspect the repository. Each implementation file describes the required semantic capability and expected paths, but the actual repository conventions take precedence.

---

# Execution Strategy

## Phase 1 — Inspect Before Editing

Inspect at minimum:

- `.codex/`
- `.opencode/`
- `.opencode/`
- `app/models.py`
- `app/evaluation.py`
- `app/config.py`
- `app/routes/api.py`
- relevant `app/services/`
- relevant `app/agents/`
- relevant `app/mcp/`
- background/task infrastructure
- migrations
- report templates
- tests
- architecture/SOP documentation

Build an internal map of:

- all current lifecycle states
- all status mutation paths
- existing evaluation functions
- bypass routes
- current report representations
- current evidence models
- current agent skill/command structures
- contradictory instructions
- reusable shared components

Do not finish with this analysis. Use it to implement the system.

---

## Phase 2 — Establish One Authoritative Core

There must be only **one authoritative vulnerability-evaluation engine**.

Preferred architecture:

```text
                    ┌──────────────────────────┐
                    │ SHARED EVALUATION CORE   │
                    │ app/services/...         │
                    └────────────┬─────────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
              ▼                  ▼                  ▼
           .codex             .claude           .opencode
           adapter             adapter            adapter
```

The three harnesses may differ in:

- skill registration
- command syntax
- prompt layout
- subagent mechanism
- manifest/config format

They must **not** differ in:

- lifecycle semantics
- evidence requirements
- decision codes
- scope rules
- false-positive rules
- severity rules
- duplicate logic
- staleness rules
- report-readiness rules
- anti-loop limits
- protected transition behavior

If identical canonical inputs are evaluated from Codex, Claude, and OpenCode, the structured outcome must be semantically equivalent.

---

# Cross-Agent Parity Is Mandatory

Implement a shared `ruleset_version` and parity mechanism.

All three harnesses must use the same:

- lifecycle version
- evaluation ruleset version
- evidence-profile version
- schema version
- decision enum
- protected state-transition graph
- anti-loop constants

Add automated parity tests.

A change is incomplete if:

```text
Codex accepts a report Claude rejects
Claude assigns a different state than OpenCode
OpenCode uses weaker evidence requirements
one harness can bypass a protected transition
severity differs for identical evidence
TRIAGED has different semantics across harnesses
```

Natural-language responses may differ slightly. Structured security conclusions may not.

---

# Fundamental Security Invariant

## Assertions Are Not Proof

These must never independently satisfy validation:

```text
behavior_confirmed=true
attempts=3
impact=confidentiality
identities=["A","B"]
severity=critical
```

Represent evaluation facts using provenance levels:

```text
ASSERTED
OBSERVED
DERIVED
CORROBORATED
```

Definitions:

- `ASSERTED`: supplied by user, API, agent, importer, report, or existing record.
- `OBSERVED`: directly recorded by an authorized test/tool/artifact.
- `DERIVED`: computed from observed evidence.
- `CORROBORATED`: supported by multiple independent observations/validation methods.

Protected gates may only rely on `DERIVED` or `CORROBORATED` facts unless an explicit profile rule allows `OBSERVED`.

Model/agent confidence is diagnostic only.

Confidence must never substitute for evidence.

---

# System Behavior

The user-facing lifecycle must remain simple:

```text
DRAFT
  ↓
SUBMITTED
  ↓
UNDER_REVIEW
  ├── OUT_OF_SCOPE
  ├── DUPLICATE
  ├── INFORMATIVE
  ├── NOT_APPLICABLE
  └── TRIAGED
        ↓
    REMEDIATION
        ↓
      RETEST
      /    \
 REOPENED  RESOLVED
```

Internal validation may include many more phases.

The user should see professional lifecycle events such as:

```text
Report submitted
Validation started
Vulnerability reproduced
Impact verified
Duplicate review completed
Severity changed: Medium → High
Status changed: Under Review → Triaged
Triage response posted
Remediation started
Retest completed
Status changed: Retest → Resolved
```

Do not expose internal chatter such as:

```text
DefenseAgent iteration 1
validator tool call 14
LLM confidence increased
```

Those belong in audit/provenance data.

---

# State Mutation Rule

There must be exactly one protected transition engine.

Conceptual interface:

```python
transition(
    subject,
    from_state,
    to_state,
    evaluation_snapshot,
    actor,
    reason,
)
```

No REST route, bulk action, web form, CLI command, importer, MCP tool, Codex agent, Claude agent, OpenCode agent, or background task may directly bypass this engine.

Every protected transition must create an immutable lifecycle event.

At minimum record:

```text
event_id
finding_id/report_id
from_state
to_state
decision
reason
evaluation_id
evidence_snapshot_hash
policy_snapshot_hash
report_hash when relevant
severity_before
severity_after
created_at
actor_type
actor_id/evaluator_version
originating_harness where applicable
```

---

# Implementation Discipline

You must:

- modify real application code
- create migrations where needed
- create tests
- update active documentation
- eliminate lifecycle bypasses
- update all three agent harnesses
- run focused tests
- run project tests
- report pre-existing unrelated failures separately

You must not:

- leave TODO-only implementations
- create three separate evaluation engines
- rely on route-specific guards
- trust caller-supplied evidence counters
- make HTTP evidence universal
- let agents directly mutate protected lifecycle state
- allow endless repair/reasoning loops
- silently preserve contradictory old instructions

---

# Final Verification Checklist

After implementing all modules, verify:

## Core

- [ ] one authoritative evaluation engine exists
- [ ] all protected lifecycle changes pass through one transition service
- [ ] evaluation facts have provenance
- [ ] assertions alone cannot validate a finding
- [ ] evidence profiles are field/class aware
- [ ] false-positive defense is active
- [ ] duplicate logic uses root-cause/remediation equivalence
- [ ] severity is independently calculated
- [ ] immutable ReportDraft is canonical
- [ ] staleness invalidates downstream readiness
- [ ] remediation/retest are first-class
- [ ] executive reporting uses authoritative structured data

## Harnesses

- [ ] `.codex` integration complete
- [ ] `.claude` integration complete
- [ ] `.opencode` integration complete
- [ ] all use the same ruleset version
- [ ] all call the same core evaluator
- [ ] all enforce the same state machine
- [ ] all use the same evidence profiles
- [ ] all use the same anti-loop limits
- [ ] parity tests pass

## Bypass Testing

- [ ] REST bypass impossible
- [ ] web bypass impossible
- [ ] bulk bypass impossible
- [ ] MCP bypass impossible
- [ ] background-task bypass impossible
- [ ] Codex bypass impossible
- [ ] Claude bypass impossible
- [ ] OpenCode bypass impossible

## Behavioral Acceptance

- [ ] valid authorization issue can become TRIAGED
- [ ] shared-permission false IDOR cannot become TRIAGED
- [ ] valid passive exposure works without fake HTTP modified request
- [ ] mobile evidence profile works
- [ ] binary evidence profile works
- [ ] source-code evidence profile works
- [ ] theoretical/no-impact issues do not become TRIAGED
- [ ] inflated severity is corrected, not blindly accepted
- [ ] successful retest becomes RESOLVED
- [ ] failed retest becomes REOPENED

---

# Completion Output

At completion provide a concise engineering report containing:

- shared backend files changed
- `.codex` files changed
- `.claude` files changed
- `.opencode` files changed
- migrations added
- state-machine changes
- evidence profiles implemented
- adversarial validation implementation
- severity implementation
- reporting changes
- lifecycle guard changes
- parity mechanism
- parity tests
- drift detector
- test results
- pre-existing unrelated failures
- compatibility behavior intentionally retained

End with:

```text
CROSS-AGENT PARITY: PASS
```

or:

```text
CROSS-AGENT PARITY: FAIL
```

with concrete evidence.

Do not claim PASS unless the parity checks actually pass.
