# OpenCode Implementation

This module defines how the authoritative vulnerability-evaluation system must be integrated into `.opencode`.

OpenCode must be a native client of the same shared evaluator used by Codex and Claude.

Do not build OpenCode-specific security semantics.

---

# 1. Inspect `.opencode` First

Inspect the real repository structure and determine its native:

- agent definitions
- command definitions
- skills/instruction files
- prompt files
- config
- tool/MCP integration
- Python invocation mechanism
- project instruction inheritance

Potential paths may include:

```text
.opencode/agents/
.opencode/commands/
.opencode/skills/
.opencode/prompts/
.opencode/config*
```

but use the actual repository conventions.

---

# 2. Required OpenCode Capability

OpenCode must support the same high-level flow:

```text
finding/report input
→ shared policy/scope evaluation
→ shared profile validation
→ shared adversarial review
→ shared impact/duplicate/severity logic
→ shared ReportDraft validation
→ structured TriageDecision
→ shared LifecycleEngine
→ user-facing activity/triage response
```

---

# 3. Native OpenCode Components

Create/update the native equivalents of:

- vulnerability-evaluation command/skill
- evaluation adapter
- Validator role
- Defense role
- Senior Triager role
- Report Reviewer role
- ruleset version reference
- structured schema bindings
- lifecycle/state-machine binding

Do not force Codex file naming into `.opencode`.

---

# 4. OpenCode Instruction Requirements

OpenCode's active security instructions must state:

1. Assertions are not proof.
2. Authorization/scope comes first.
3. Select field/class-specific evidence profile.
4. Reproduction must derive from evidence/TestRuns.
5. Negative controls are required where applicable.
6. Security boundary must be proven.
7. Concrete impact must be proven.
8. Benign alternative explanations must be challenged.
9. Duplicate logic uses root cause/remediation equivalence.
10. Severity is independently calculated.
11. ReportDraft is immutable/canonical.
12. OpenCode may not directly mutate protected lifecycle state.
13. Shared LifecycleEngine owns transition authority.
14. Missing proof returns INCONCLUSIVE or appropriate non-validating state.
15. Repair loops are bounded.
16. Shared ruleset/schema versions must match.

---

# 5. OpenCode Adapter

Keep the adapter thin.

Conceptual example:

```python
def evaluate_from_opencode(request):
    request.originating_harness = "opencode"
    return shared_vulnerability_evaluator.evaluate(request)
```

OpenCode-local code should primarily handle:

- native invocation
- request serialization
- tool binding
- response rendering
- harness metadata

It should not reimplement:

- scope
- profiles
- false-positive logic
- severity
- duplicate logic
- state transitions
- report validation

---

# 6. OpenCode Agent Roles

Where supported:

## Validator

Collect/normalize authorized evidence.

## Defense

Attempt to falsify the vulnerability.

## Senior Triager

Synthesize structured result.

## Report Reviewer

Validate report quality/readiness.

All must return structured outputs compatible with shared schemas.

---

# 7. OpenCode Parity

OpenCode must match Codex/Claude on canonical fixtures for:

- decisions
- state
- severity
- blockers
- evidence requirements
- duplicate determination
- report readiness
- staleness handling
- retest outcome

Add OpenCode-specific test coverage plus shared parity tests.

---

# 8. OpenCode Drift Audit

Search `.opencode` for active instructions allowing:

- bypassing evaluation
- direct confirmed/triaged mutation
- advisory-only gates
- confidence-based confirmation
- HTTP-only evidence
- unbounded retry/chaining
- unsupported severity inflation
- report generation from mutable findings

Update/remove contradictions.

---

# 9. OpenCode Acceptance

OpenCode integration is complete only when:

- shared evaluator is used
- shared transition engine is mandatory
- shared ruleset is current
- evidence profiles match
- severity matches
- report schema matches
- adversarial semantics match
- parity tests pass
