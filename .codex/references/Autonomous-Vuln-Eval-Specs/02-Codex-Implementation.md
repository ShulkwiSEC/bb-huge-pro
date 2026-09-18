# Codex Implementation

This module defines how the authoritative vulnerability-evaluation system must be integrated into `.codex`.

Do not create an independent Codex-only evaluator.

Codex must be a native interface to the shared backend defined in `05-Shared-Python-Logic.md`.

---

# 1. Inspect `.codex` First

Before editing, inspect:

```text
.codex/
```

Identify:

- skill convention
- skill registration/index
- prompt convention
- command convention
- agent/subagent convention
- Python execution/import behavior
- MCP/tool bindings
- repository-level instruction inheritance
- existing security/evaluation skills

Use actual repository conventions.

Expected paths below are semantic targets, not permission to ignore the existing structure.

---

# 2. Required Capability

Codex must expose a vulnerability-evaluation skill that:

1. receives or resolves a finding/report
2. loads current program/policy snapshot
3. invokes the shared evaluator
4. receives structured evaluation output
5. never directly mutates protected status
6. submits structured transition requests to the shared LifecycleEngine
7. renders user-facing triage output from structured facts
8. records Codex as `originating_harness` where useful
9. uses the current shared ruleset version
10. follows the same anti-loop limits as Claude/OpenCode

---

# 3. Expected Codex Files

Where compatible with the existing repository, create/update:

```text
.codex/skills/vulnerability-evaluation/SKILL.md
.codex/skills/vulnerability-evaluation/process.py
.codex/skills/vulnerability-evaluation/rules.py
.codex/skills/vulnerability-evaluation/profiles.py
.codex/skills/vulnerability-evaluation/adversarial.py
.codex/skills/vulnerability-evaluation/severity.py
.codex/skills/vulnerability-evaluation/reporting.py
.codex/skills/vulnerability-evaluation/schemas.py
```

Optional native prompt files:

```text
.codex/skills/vulnerability-evaluation/prompts/triager.md
.codex/skills/vulnerability-evaluation/prompts/defense.md
.codex/skills/vulnerability-evaluation/prompts/report-review.md
```

Optional declarative files only if the existing harness expects local rule files:

```text
.codex/skills/vulnerability-evaluation/rules/evaluation.yaml
.codex/skills/vulnerability-evaluation/rules/evidence-profiles.yaml
.codex/skills/vulnerability-evaluation/rules/transitions.yaml
```

If these would duplicate shared authoritative rules, make them generated references/adapters or omit them.

---

# 4. SKILL.md Requirements

Codex instructions must explicitly state:

1. Assertions are hypotheses, not proof.
2. Scope and policy are resolved first.
3. Select the correct evidence profile.
4. Derive facts from evidence/TestRuns.
5. Perform bounded authorized reproduction.
6. Perform negative controls.
7. Prove security boundary.
8. Prove concrete impact.
9. Check duplicates/root-cause equivalence.
10. Run one bounded adversarial Defense review.
11. Derive severity from evidence.
12. Build canonical immutable ReportDraft.
13. Validate report semantics.
14. Produce structured TriageDecision.
15. Send transition request to shared LifecycleEngine.
16. Render triage response from structured facts.
17. Use INCONCLUSIVE when proof remains insufficient.
18. Never invent evidence.
19. Never bypass program policy.
20. Never directly mutate protected state.
21. Never use Codex-specific shortcuts that weaken shared rules.
22. Always validate ruleset/schema version compatibility.

---

# 5. Codex Adapter

Codex-local `process.py` should be thin.

Conceptual pattern:

```python
from app.services.vulnerability_evaluation import evaluate_finding

def run_vulnerability_evaluation(request):
    request.originating_harness = "codex"
    return evaluate_finding(request)
```

Do not replicate:

- scope logic
- evidence-profile logic
- duplicate logic
- severity math
- transition graph
- report readiness
- staleness logic

inside `.codex`.

If Codex requires local serialization/deserialization, limit the adapter to that purpose.

---

# 6. Structured Output

Codex should consume/produce the shared typed contracts.

At minimum:

```text
AgentEvaluationRequest
AgentEvaluationResponse
TriageDecision
TransitionRequest
TransitionResult
```

Do not parse free-form prose to determine security states.

---

# 7. Codex Role Prompts

If the harness supports specialized roles/subagents, Codex may use logical roles:

```text
Validator
Defense
Report Reviewer
Senior Triager
```

Each role must return structured output.

The Defense role must not see "TRIAGED" as a desired outcome. Its role is falsification.

The Senior Triager may synthesize conclusions, but the transition engine remains authoritative.

---

# 8. Codex Parity Requirements

Add Codex-specific parity coverage.

Canonical fixtures must prove Codex produces the same structured conclusions as Claude/OpenCode for:

- valid cross-account authorization issue
- false IDOR caused by shared permissions
- passive exposure
- theoretical/no-impact issue
- mobile finding
- binary finding
- source-code finding
- out-of-scope asset
- policy-excluded finding
- duplicate
- inflated severity
- stale evaluation
- successful retest
- failed retest

---

# 9. Codex Bypass Audit

Search `.codex` for instructions or code that allow:

```text
direct finding creation as confirmed
direct status changes
advisory-only evaluation
skipping evidence
creating a finding without approved/current validation
assuming HTTP evidence universally
using confidence instead of evidence
```

Remove/update contradictory active instructions.

---

# 10. Codex Acceptance

Codex integration is complete only when:

- it invokes the shared evaluator
- protected mutations cannot bypass shared guards
- it uses current shared ruleset version
- it uses shared evidence profiles
- it uses shared severity engine
- it uses shared report schema
- parity tests pass
- no stale Codex vulnerability-evaluation instructions remain active
