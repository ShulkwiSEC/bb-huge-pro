# Shared Python Logic

This file defines the authoritative shared Python implementation that all three harnesses must invoke.

Do not mirror three independent evaluators.

If the phrase "mirrored across all three" appears operationally, implement it as thin harness adapters around this shared core unless the repository technically forces local duplication.

---

# 1. Preferred Package Structure

Inspect the repository first.

A reasonable target structure is:

```text
app/services/vulnerability_evaluation/
    __init__.py
    schemas.py
    process.py
    transitions.py
    rules.py
    scope.py
    policy.py
    evidence.py
    test_runs.py
    profiles.py
    impact.py
    duplicates.py
    adversarial.py
    severity.py
    reporting.py
    staleness.py
    remediation.py
    parity.py
```

If the repository already has an evaluation package, refactor/extend it rather than creating a competing second system.

---

# 2. Core Typed Schemas

Define repository-native typed contracts for at least:

```python
EvaluationFact
EvidenceReference
PolicySnapshot
ScopeResult
TestRun
ProfileValidationResult
ImpactAssessment
DuplicateAssessment
AdversarialReview
SeverityMetricJustification
SeverityAssessment
ReportDraft
ReportValidationResult
TriageDecision
TriageResponse
LifecycleEvent
TransitionRequest
TransitionResult
RemediationRecord
RetestRecord
ExecutiveReportData
AgentEvaluationRequest
AgentEvaluationResponse
```

Use enums for:

```python
FactProvenance
FindingState
EvaluationDecision
EvidenceProfile
AssetType
SeverityScheme
RetestVerdict
```

---

# 3. Suggested Enums

Conceptual example:

```python
from enum import Enum

class FactProvenance(str, Enum):
    ASSERTED = "asserted"
    OBSERVED = "observed"
    DERIVED = "derived"
    CORROBORATED = "corroborated"

class FindingState(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    OUT_OF_SCOPE = "out_of_scope"
    DUPLICATE = "duplicate"
    INFORMATIVE = "informative"
    NOT_APPLICABLE = "not_applicable"
    TRIAGED = "triaged"
    REMEDIATION = "remediation"
    RETEST = "retest"
    REOPENED = "reopened"
    RESOLVED = "resolved"

class EvaluationDecision(str, Enum):
    POLICY_REJECT = "policy_reject"
    OUT_OF_SCOPE = "out_of_scope"
    DUPLICATE = "duplicate"
    NOT_REPRODUCIBLE = "not_reproducible"
    NO_SECURITY_BOUNDARY = "no_security_boundary"
    NO_SECURITY_IMPACT = "no_security_impact"
    BENIGN_BEHAVIOR = "benign_behavior"
    UNREALISTIC_PRECONDITION = "unrealistic_precondition"
    TEST_ARTIFACT = "test_artifact"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    AMBIGUOUS_POLICY = "ambiguous_policy"
    UNSAFE_TO_VALIDATE = "unsafe_to_validate"
    ENVIRONMENT_UNAVAILABLE = "environment_unavailable"
    UNSUPPORTED_SEVERITY_CLAIM = "unsupported_severity_claim"
    VALIDATED = "validated"
```

Use existing naming if the repository already has compatible enums.

---

# 4. EvaluationFact

Conceptual:

```python
@dataclass(frozen=True)
class EvaluationFact:
    name: str
    value: Any
    provenance: FactProvenance
    evidence_refs: tuple[str, ...]
    derived_by: str
    ruleset_version: str
```

Gate helper:

```python
def fact_is_gate_eligible(fact: EvaluationFact) -> bool:
    return fact.provenance in {
        FactProvenance.DERIVED,
        FactProvenance.CORROBORATED,
    }
```

Do not allow `ASSERTED` facts to satisfy protected transitions.

---

# 5. Policy Snapshot

Conceptual:

```python
@dataclass(frozen=True)
class PolicySnapshot:
    program_id: str
    policy_version: str
    captured_at: datetime
    allowed_assets: tuple[AssetRule, ...]
    excluded_assets: tuple[AssetRule, ...]
    allowed_test_methods: tuple[str, ...]
    forbidden_test_methods: tuple[str, ...]
    eligibility_rules: tuple[PolicyRule, ...]
    severity_scheme: str
    snapshot_hash: str
```

Every evaluation references one immutable snapshot.

---

# 6. Scope Resolution

Implement deterministic typed matching.

Conceptual:

```python
def resolve_scope(asset, policy_snapshot) -> ScopeResult:
    canonical = canonicalize_asset(asset)

    deny = find_exact_exclusion(canonical, policy_snapshot)
    if deny:
        return ScopeResult.out_of_scope(canonical, deny)

    allow = find_exact_inclusion(canonical, policy_snapshot)
    if allow:
        return ScopeResult.in_scope(canonical, allow)

    wildcard = find_typed_wildcard_match(canonical, policy_snapshot)
    if wildcard:
        return ScopeResult.in_scope(canonical, wildcard)

    if policy_allows_open_scope(policy_snapshot) and verify_owned_asset(canonical):
        return ScopeResult.in_scope(canonical, "open_scope_owned_asset")

    return ScopeResult.out_of_scope(canonical, None)
```

Never use naïve substring matching.

---

# 7. TestRun

Conceptual:

```python
@dataclass(frozen=True)
class TestRun:
    run_id: str
    timestamp: datetime
    environment_fingerprint: str
    program_id: str
    asset: str
    evidence_profile: EvidenceProfile
    principal_ref: str | None
    session_ref: str | None
    precondition_hash: str
    input_artifact_refs: tuple[str, ...]
    output_artifact_refs: tuple[str, ...]
    result: str
    observed_effect: str | None
    side_effects: tuple[str, ...]
    evaluator_version: str
    successful: bool
```

Never trust externally supplied successful-attempt counters.

Compute:

```python
successful_attempts = sum(run.successful for run in relevant_runs)
```

---

# 8. Evidence Profile Interface

Define a shared interface:

```python
class EvidenceProfileValidator(Protocol):
    profile: EvidenceProfile

    def validate(
        self,
        subject,
        policy: PolicySnapshot,
        artifacts,
        test_runs: list[TestRun],
        context,
    ) -> ProfileValidationResult:
        ...
```

`ProfileValidationResult` should contain:

```text
passed_requirements
failed_requirements
derived_facts
evidence_refs
blockers
recommended_targeted_repair
```

Implement validators for:

```text
HTTP_DIFFERENTIAL
AUTHORIZATION
PASSIVE_EXPOSURE
CLIENT_SIDE
MOBILE
BINARY
SOURCE_CODE
```

---

# 9. Authorization Validator

Conceptual checks:

```python
def validate_authorization_case(ctx) -> ProfileValidationResult:
    facts = []

    assert_distinct_principals(ctx)
    assert_resource_owner_known(ctx)

    owner_control = find_owner_control_run(ctx)
    unauthorized_run = find_cross_principal_run(ctx)

    if not owner_control:
        return fail("missing_owner_control")

    if not unauthorized_run:
        return fail("missing_unauthorized_reproduction")

    if shared_permissions_explain_access(ctx):
        return fail("shared_permission_explanation")

    facts.append(derived(
        "authorization_boundary_bypassed",
        True,
        evidence=[owner_control.run_id, unauthorized_run.run_id],
    ))

    return pass_result(facts)
```

---

# 10. HTTP Differential Normalization

Build a response normalization layer.

Conceptual:

```python
VOLATILE_HEADERS = {
    "date",
    "x-request-id",
    "traceparent",
}

def normalize_http_artifact(artifact):
    normalized = artifact.copy()
    normalized.headers = {
        k: v for k, v in artifact.headers.items()
        if k.lower() not in VOLATILE_HEADERS
    }
    normalized.body = normalize_known_volatile_fields(normalized.body)
    return normalized
```

Compare meaningful deltas, not raw byte inequality.

---

# 11. Impact Validation

Conceptual:

```python
def validate_impact(profile_result, context) -> ImpactAssessment:
    actor = derive_actor(context)
    boundary = derive_security_boundary(profile_result)
    protected_object = derive_protected_object(context)
    consequence = derive_observed_consequence(profile_result)

    blockers = []

    if not boundary:
        blockers.append("NO_SECURITY_BOUNDARY")

    if not consequence:
        blockers.append("NO_SECURITY_IMPACT")

    if is_self_only_without_security_consequence(context):
        blockers.append("NO_SECURITY_IMPACT")

    return ImpactAssessment(
        actor=actor,
        boundary=boundary,
        protected_object=protected_object,
        consequence=consequence,
        blockers=tuple(blockers),
    )
```

Do not infer technical impact from free-form business-impact prose.

---

# 12. Duplicate Assessment

Conceptual fingerprint:

```python
@dataclass(frozen=True)
class DuplicateFingerprint:
    weakness_class: str
    security_control: str
    root_cause: str
    sink_or_boundary: str
    affected_feature: str
    code_path: str | None
    remediation_unit: str
```

Decision:

```python
def is_duplicate(new, existing) -> bool:
    return (
        same_underlying_control_failure(new, existing)
        and same_remediation_unit(new, existing)
        and not adds_materially_distinct_security_value(new, existing)
    )
```

Similarity search should only shortlist candidates.

---

# 13. Adversarial Review

Implement bounded prosecutor/defense/judge.

Conceptual result:

```python
@dataclass(frozen=True)
class AdversarialReview:
    alternative_explanations_tested: tuple[str, ...]
    decisive_counterexample: str | None
    unresolved_questions: tuple[str, ...]
    control_run_refs: tuple[str, ...]
    verdict: str
```

Judge:

```python
def judge_adversarial_review(review, repair_cycles):
    if review.decisive_counterexample:
        return "reject"

    if review.unresolved_questions and repair_cycles == 0:
        return "targeted_repair"

    if review.unresolved_questions:
        return "inconclusive"

    return "passed"
```

Hard-code maximum one repair.

---

# 14. Severity

Use existing CVSS library/utilities where possible.

Each metric requires:

```text
value
reason
evidence_refs
```

Conceptual:

```python
@dataclass(frozen=True)
class SeverityMetricJustification:
    metric: str
    value: str
    reason: str
    evidence_refs: tuple[str, ...]
```

Then:

```python
def calculate_severity(metrics, scheme):
    validate_metric_evidence(metrics)
    vector = build_vector(metrics, scheme)
    score = calculate_score(vector)
    return SeverityAssessment(...)
```

Never trust client-supplied score.

If reporter severity differs:

```python
if claimed != calculated:
    create_severity_changed_event(...)
```

Do not reject an otherwise valid vulnerability solely for inflated claimed severity.

---

# 15. Canonical ReportDraft

Make report content immutable once evaluated.

Conceptual:

```python
@dataclass(frozen=True)
class ReportDraft:
    report_id: str
    finding_id: str
    draft_version: int
    draft_hash: str
    title: str
    vulnerability_class: str
    cwe: str
    program_id: str
    canonical_asset: str
    feature_context: str
    endpoint_or_location: str | None
    method_or_trigger: str | None
    prerequisites: tuple[str, ...]
    attacker_model: str
    reproduction_steps: tuple[str, ...]
    expected_behavior: str
    actual_behavior: str
    technical_impact: str
    business_impact: str | None
    severity: SeverityAssessment
    evidence_refs: tuple[str, ...]
    test_run_refs: tuple[str, ...]
    remediation: str
    evaluation_id: str
    policy_snapshot_hash: str
    evidence_snapshot_hash: str
    ruleset_version: str
    evaluator_version: str
```

Generate final HTML/platform outputs from this object.

---

# 16. Semantic Report Validation

Conceptual:

```python
def validate_report(report: ReportDraft) -> ReportValidationResult:
    blockers = []

    require_meaningful(report.title, "title", blockers)
    require_meaningful(report.feature_context, "feature_context", blockers)
    require_steps(report.reproduction_steps, blockers)
    require_meaningful(report.expected_behavior, "expected_behavior", blockers)
    require_meaningful(report.actual_behavior, "actual_behavior", blockers)
    require_meaningful(report.technical_impact, "technical_impact", blockers)
    require_nonempty(report.evidence_refs, "evidence_refs", blockers)
    require_meaningful(report.remediation, "remediation", blockers)

    return ReportValidationResult(
        ready=not blockers,
        blockers=tuple(blockers),
    )
```

Add placeholder detection.

One repair cycle maximum.

---

# 17. Staleness

Compute fingerprints for:

```text
subject
scope
policy
evidence
identity/session context
TestRuns
ReportDraft
ruleset
```

Conceptual:

```python
def evaluation_is_current(evaluation, current):
    return (
        evaluation.policy_hash == current.policy_hash
        and evaluation.evidence_hash == current.evidence_hash
        and evaluation.subject_hash == current.subject_hash
        and evaluation.ruleset_version == current.ruleset_version
    )
```

Use more granular logic if needed so irrelevant metadata does not cause unnecessary invalidation.

---

# 18. Transition Engine

Central allowed-transition map.

Conceptual:

```python
ALLOWED = {
    DRAFT: {SUBMITTED},
    SUBMITTED: {UNDER_REVIEW},
    UNDER_REVIEW: {
        OUT_OF_SCOPE,
        DUPLICATE,
        INFORMATIVE,
        NOT_APPLICABLE,
        TRIAGED,
    },
    TRIAGED: {REMEDIATION},
    REMEDIATION: {RETEST},
    RETEST: {RESOLVED, REOPENED},
    REOPENED: {REMEDIATION, UNDER_REVIEW},
}
```

Transition function:

```python
def transition(req: TransitionRequest) -> TransitionResult:
    if req.to_state not in ALLOWED.get(req.from_state, set()):
        return reject("illegal_transition")

    blockers = evaluate_transition_invariants(req)

    if blockers:
        return reject(*blockers)

    event = persist_immutable_lifecycle_event(req)
    update_current_state_transactionally(req.subject, req.to_state)

    return TransitionResult(accepted=True, event=event)
```

No protected route directly sets state.

---

# 19. TRIAGED Invariants

Conceptual:

```python
def triaged_blockers(ctx) -> list[str]:
    blockers = []

    require(ctx.scope.in_scope, "OUT_OF_SCOPE", blockers)
    require(ctx.policy_eligible, "POLICY_REJECT", blockers)
    require(ctx.profile_result.passed, "INSUFFICIENT_EVIDENCE", blockers)
    require(ctx.reproduction_proven, "NOT_REPRODUCIBLE", blockers)
    require(ctx.negative_controls_valid, "BENIGN_BEHAVIOR", blockers)
    require(ctx.security_boundary_proven, "NO_SECURITY_BOUNDARY", blockers)
    require(ctx.impact.proven, "NO_SECURITY_IMPACT", blockers)
    require(ctx.adversarial_review.passed, "BENIGN_BEHAVIOR", blockers)
    require(not ctx.duplicate.is_duplicate, "DUPLICATE", blockers)
    require(ctx.severity.defensible, "UNSUPPORTED_SEVERITY_CLAIM", blockers)
    require(ctx.report_validation.ready, "INSUFFICIENT_EVIDENCE", blockers)
    require(ctx.evaluation_current, "STALE_EVALUATION", blockers)

    return blockers
```

---

# 20. Shared Evaluation Orchestration

Implement functions conceptually equivalent to:

```python
evaluate_finding(...)
reevaluate_finding(...)
triage_report(...)
build_report(...)
retest_finding(...)
```

Normal flow:

```python
def evaluate_finding(req):
    policy = snapshot_policy(req)
    scope = resolve_scope(req.asset, policy)

    if not scope.in_scope:
        return finalize_out_of_scope(...)

    classification = classify(req)
    profile = select_evidence_profile(classification)

    evidence = validate_artifact_integrity(req)
    profile_result = profile.validate(
        req.subject,
        policy,
        evidence.artifacts,
        evidence.test_runs,
        req.context,
    )

    impact = validate_impact(profile_result, req.context)
    duplicate = assess_duplicate(req, profile_result, impact)

    adversarial = run_adversarial_review(
        req,
        profile_result,
        impact,
        duplicate,
        max_repair_cycles=1,
    )

    severity = calculate_evidence_backed_severity(
        req,
        profile_result,
        impact,
    )

    report = build_canonical_report(
        req,
        profile_result,
        impact,
        severity,
    )

    report_check = validate_report(report)

    decision = synthesize_triage_decision(
        scope=scope,
        profile_result=profile_result,
        impact=impact,
        duplicate=duplicate,
        adversarial=adversarial,
        severity=severity,
        report_check=report_check,
    )

    transition_result = apply_appropriate_transition(decision)

    response = render_triage_response(decision)

    return AgentEvaluationResponse(...)
```

The actual implementation must account for current database/application architecture.

---

# 21. Remediation / Retest

Conceptual:

```python
def retest_finding(finding, remediation):
    original = load_original_reproducer(finding)
    runs = replay_minimal_safe_reproducer(original, remediation)

    if original_impact_still_reproduces(runs):
        verdict = "failed_fix"
        target_state = REOPENED
    else:
        verdict = "verified_fixed"
        target_state = RESOLVED

    record_retest(...)
    transition(...)
```

---

# 22. User-Facing Triage Response Renderer

Render from structured facts.

**Implemented** in `app/vuln_eval.py` as `triage_decision.reason` (`_reason_sentence`),
`.severity_justification` (`_severity_narrative`, one line per evidence-backed CVSS
metric), `.missing_breakdown` (`_missing_breakdown`, the flat `missing_evidence` list
regrouped into test runs / facts / report fields / severity gaps), and `.next_action`
(`_next_action`, a per-reason-code hint built from the finding's own profile, scope
match, and policy — not a generic operator-escalation string). `app/templates/findings/_tab_evaluation.html`
renders these fields; the same JSON is returned to MCP/API callers so any provider
reading `bb_get_evaluation` gets the narrative, not just codes.

Example TRIAGED template:

```text
We reproduced the reported {class_name} using {reproduction_summary}.
The validation confirms that {boundary_summary}. The demonstrated impact is
{impact_summary}. The report has been moved to Triaged and assigned
{severity_label} severity.
```

Example INFORMATIVE:

```text
We reproduced the described behavior; however, validation showed that
{benign_explanation}. No additional security boundary or qualifying security
impact could be established. The report has therefore been closed as
Informative.
```

Example DUPLICATE:

```text
The reported behavior is security relevant; however, it is caused by the same
underlying control failure already tracked in {existing_report} and is addressed
by the same remediation. The report has therefore been marked Duplicate.
```

Only fill these templates from structured validated facts.

---

# 23. Activity Events

Create persistent activity records for:

```text
report_submitted
validation_started
vulnerability_reproduced
impact_verified
duplicate_review_completed
severity_changed
status_changed
triage_response_posted
remediation_started
retest_started
retest_completed
report_reopened
report_resolved
```

Do not use low-level agent logs as the primary user activity stream.

---

# 24. Executive Reporting Aggregation

Build structured aggregation first.

Conceptual:

```python
def build_executive_report(program_id):
    findings = load_current_nonstale_validated_findings(program_id)

    return ExecutiveReportData(
        validated_count=len(findings),
        severity_distribution=...,
        business_impact_distribution=...,
        affected_assets=...,
        root_cause_clusters=...,
        remediation_status=...,
        retest_status=...,
        unresolved_areas=...,
    )
```

Narrative generation consumes this object.

---

# 25. Cross-Agent Parity

Implement one canonical ruleset identifier:

```python
RULESET_VERSION = "vuln-eval-2"
```

Use repository-appropriate versioning.

Each harness request should include or resolve this version.

Reject incompatible harness/schema versions rather than silently running mismatched rules.

Add a parity utility, conceptually:

```python
def assert_harness_parity():
    expected = load_shared_manifest()

    for harness in ("codex", "claude", "opencode"):
        actual = load_harness_manifest(harness)
        assert actual.ruleset_version == expected.ruleset_version
        assert actual.lifecycle_version == expected.lifecycle_version
        assert actual.schema_version == expected.schema_version
```

Prefer generated metadata or direct references over duplicated manually maintained rules.

---

# 26. Parity Fixtures

Canonical fixtures must include:

```text
valid_authorization_bypass
shared_permission_false_idor
valid_passive_exposure
theoretical_no_impact
valid_mobile_finding
valid_binary_finding
valid_source_code_finding
out_of_scope_target
policy_excluded_issue
duplicate_issue
inflated_severity
stale_evaluation
successful_retest
failed_retest
```

For identical canonical inputs assert:

```text
decision equal
resulting state equal
severity equivalent
blockers equivalent
profile selection equivalent
duplicate conclusion equivalent
report readiness equivalent
```

Do not compare exact prose.

---

# 27. Bypass Tests

Audit all mutation surfaces:

- direct Python/ORM path
- REST
- web forms
- bulk
- CLI
- imports
- MCP
- background tasks
- Codex adapter
- Claude adapter
- OpenCode adapter

Every protected path must route through `transition()`.

Add regression tests for previously reproduced bypasses.

---

# 28. Backward Compatibility

Map old states carefully.

Potential old statuses:

```text
discovered
debugging
confirmed
reported
rewarded
denied
duplicate
n/a
```

Do not destroy history.

Prefer separating platform/financial data:

```text
external_report_id
platform_url
platform_status
submitted_at
bounty_amount
currency
awarded_at
```

`rewarded` is not a vulnerability-validity state.

Use migrations.

---

# 29. Documentation Cleanup

Search entire repository including:

```text
.codex
.claude
.opencode
app
docs
README*
SOP*
MCP instructions
agent prompts
architecture docs
```

Remove/update active contradictions involving:

- advisory vs mandatory evaluation
- direct confirmed creation
- direct finding creation bypass
- HTTP-only evidence
- stale evidence/report assumptions
- severity inflation
- report evidence "automatically carries forward"
- manual-only triage
- obsolete lifecycle semantics

---

# 30. Required Tests

At minimum create/update tests covering:

```text
test_vulnerability_state_machine
test_vulnerability_evaluation
test_evidence_profiles
test_adversarial_validation
test_severity_validation
test_report_readiness
test_transition_bypasses
test_remediation_retest
test_executive_reporting
test_agent_harness_parity
```

Use repository naming conventions.

---

# 31. Final Acceptance

The shared implementation is complete only when:

```text
one core evaluator exists
three harness adapters use it
no protected lifecycle bypass remains
assertions alone cannot validate
field-specific evidence profiles work
Defense actively falsifies findings
severity is independently derived
ReportDraft is canonical
staleness works
remediation/retest work
executive report uses authoritative data
parity tests pass
full suite passes except clearly pre-existing unrelated failures
```
