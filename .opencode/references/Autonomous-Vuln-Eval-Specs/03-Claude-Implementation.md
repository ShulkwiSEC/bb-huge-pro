# Claude Implementation

This module defines how the authoritative vulnerability-evaluation system must be integrated into `.claude`.

Claude must not implement a separate evaluator.

Claude must act as a native interface to the same shared backend used by Codex and OpenCode.

---

# 1. Inspect `.claude` First

Inspect the actual repository structure.

Determine whether the project uses:

- `.opencode/skills/`
- `.opencode/agents/`
- `.opencode/commands/`
- `.opencode/rules/`
- hooks
- settings
- project instructions
- `CLAUDE.md`
- MCP integrations
- another native structure

Do not assume these paths exist.

Use the repository's real Claude conventions.

---

# 2. Required Claude Capability

Claude must expose the same semantic vulnerability-evaluation flow:

```text
resolve request
→ load current shared ruleset
→ call shared evaluator
→ consume structured result
→ invoke protected transition service
→ render triage response/activity
```

Claude may use native subagents if available, but all security decisions must ultimately be enforced by the shared core.

---

# 3. Native Claude Components

Create/update the native equivalents of:

- vulnerability-evaluation instructions/skill
- evaluator orchestration adapter
- Validator role
- Defense/falsification role
- Report Reviewer role
- Senior Triager role
- structured output schema references
- ruleset version reference
- shared lifecycle/state-machine reference
- evidence-profile reference

Where the repository supports agent definitions, logical roles may be represented separately.

Where it does not, encode them clearly in the main skill with structured phases.

---

# 4. Claude Instruction Requirements

Claude's active instructions must state:

1. User/agent assertions are not proof.
2. Scope/policy validation precedes technical validation.
3. The evidence profile must be selected by field/class.
4. TestRun/evidence objects, not caller counters, determine reproduction.
5. Negative/control validation is mandatory where applicable.
6. Benign alternative explanations must be actively tested.
7. Concrete security impact must be demonstrated.
8. Duplicate analysis uses root cause + remediation equivalence.
9. Severity is independently derived.
10. Canonical ReportDraft is immutable and authoritative.
11. Claude cannot directly mutate protected states.
12. Claude submits structured transition proposals to the shared LifecycleEngine.
13. INCONCLUSIVE is preferred over unsupported certainty.
14. Repair/adversarial loops are bounded.
15. The shared ruleset version must match.
16. Claude-specific convenience must never weaken shared security rules.

---

# 5. Claude Adapter

Claude-specific executable glue should remain thin.

Conceptually:

```python
def evaluate_from_claude(request):
    request.originating_harness = "claude"
    return shared_vulnerability_evaluator.evaluate(request)
```

No duplicated core rules.

If Claude uses MCP/tool calls, expose the shared evaluator through a structured tool/service and validate schemas at the boundary.

---

# 6. Claude Structured Roles

If using native subagents:

## Validator

Purpose:

- inspect structured evidence
- suggest/execute bounded validation actions
- return observations
- never decide final lifecycle state

## Defense

Purpose:

- search for benign explanations
- challenge identity separation
- challenge impact
- challenge cache/session/state assumptions
- challenge scope/policy interpretation
- return structured adversarial result

## Senior Triager

Purpose:

- synthesize structured findings
- propose decision/severity
- never bypass LifecycleEngine

## Report Reviewer

Purpose:

- validate semantic completeness
- ensure report claims map to evidence
- return structured readiness result

---

# 7. Claude Prompt Isolation

If possible, keep Defense logically isolated from persuasive prosecutor narrative.

Provide Defense:

- canonical claim
- raw/structured evidence
- policy context
- profile requirements

Avoid feeding it "we believe this is valid" framing.

Its job is to falsify.

---

# 8. Claude Parity

For all canonical parity fixtures:

```text
Claude structured decision
Claude resulting state
Claude severity
Claude blockers
Claude evidence-profile selection
Claude duplicate conclusion
Claude report readiness
```

must match Codex/OpenCode.

The prose may differ.

Security meaning may not.

---

# 9. Claude Drift Audit

Search all active Claude files for:

- manual-human-only triage assumptions
- direct status mutation
- evaluation-as-advisory instructions
- obsolete lifecycle states
- HTTP-only evidence assumptions
- "high confidence == confirmed" behavior
- contradictory report requirements
- old PII/evidence guidance that conflicts with current policy

Update active instructions.

---

# 10. Claude Acceptance

Claude integration is complete only when:

- it invokes the shared evaluator
- protected mutations are impossible outside shared transition service
- current ruleset version is enforced
- evidence profiles match all other harnesses
- severity logic is shared
- report schema is shared
- adversarial review semantics match
- parity tests pass
