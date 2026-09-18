# Architecture and State Machine

This file defines the authoritative security semantics for the autonomous vulnerability-evaluation system.

The rules in this file apply equally to `.codex`, `.claude`, `.opencode`, API, web, CLI, MCP, background execution, and import paths.

---

# 1. End-to-End Evaluation Pipeline

The internal evaluator must follow this bounded pipeline:

```text
Authorization / policy snapshot
        ↓
Scope resolution
        ↓
Vulnerability classification
        ↓
Evidence-profile selection
        ↓
Artifact integrity / lineage validation
        ↓
Controlled reproduction
        ↓
Negative/control testing
        ↓
Security-boundary validation
        ↓
Attacker-control validation
        ↓
Impact validation
        ↓
Duplicate / systemic-root-cause analysis
        ↓
Adversarial false-positive challenge
        ↓
Severity calculation and justification
        ↓
Canonical immutable ReportDraft construction
        ↓
Semantic report validation
        ↓
Final structured triage decision
        ↓
Lifecycle transition + user-facing triage response
        ↓
Remediation / retest / resolution
```

LLM agents may reason about the finding.

They do not own final lifecycle authority.

Lifecycle authority belongs to deterministic transition rules operating on structured evidence.

---

# 2. User-Facing Lifecycle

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

## DRAFT → SUBMITTED

Require:

- structurally valid intake
- linked program
- target/asset supplied or resolvable

## SUBMITTED → UNDER_REVIEW

Automatic.

Creates a current immutable evaluation snapshot.

## UNDER_REVIEW → OUT_OF_SCOPE

Require deterministic scope resolution proving the target is not eligible.

## UNDER_REVIEW → DUPLICATE

Require duplicate logic proving substantially the same defect and remediation unit as an existing finding.

## UNDER_REVIEW → INFORMATIVE / NOT_APPLICABLE

Applicable when:

- behavior may exist but no qualifying security consequence is demonstrated
- policy/taxonomy excludes the issue
- intended behavior explains the effect
- the issue represents optional hardening rather than a security-boundary failure

## UNDER_REVIEW → TRIAGED

Require all applicable conditions:

```text
IN_SCOPE
POLICY_ELIGIBLE
REQUIRED_EVIDENCE_PROFILE_SATISFIED
REPRODUCTION_PROVEN
NEGATIVE_CONTROL_VALID
SECURITY_BOUNDARY_PROVEN
ATTACKER_CONTROL_PROVEN where relevant
SECURITY_IMPACT_PROVEN
REALISTIC_PRECONDITIONS
FALSE_POSITIVE_CHALLENGE_PASSED
NOT_DUPLICATE
SEVERITY_DEFENSIBLE
REPORT_READY
EVALUATION_CURRENT
```

`TRIAGED` means the autonomous system has accepted the vulnerability as a valid security finding.

It must not mean "probably valid."

## TRIAGED → REMEDIATION

Require a remediation/fix record.

## REMEDIATION → RETEST

Require:

- fix reference/version/commit
- original reproducer available
- retest authorized by current policy where relevant

## RETEST → RESOLVED

Require:

- original security issue no longer reproduces
- expected controls now hold
- retest evidence stored

## RETEST → REOPENED

Require original security impact remains reproducible.

---

# 3. Evaluation Fact Provenance

Every important evaluation fact should include:

```text
name
value
provenance
evidence_refs
derived_by
created_at
ruleset_version
```

Allowed provenance:

```text
ASSERTED
OBSERVED
DERIVED
CORROBORATED
```

Hard gates do not trust `ASSERTED`.

Examples:

Bad:

```json
{
  "behavior_confirmed": true,
  "attempts": 3
}
```

Good:

```json
{
  "fact": "cross_account_access",
  "value": true,
  "provenance": "DERIVED",
  "evidence_refs": [
    "testrun-owner-control",
    "testrun-attacker-cross-account"
  ]
}
```

---

# 4. Typed Scope Resolution

Replace substring matching.

Support canonical types such as:

```text
DOMAIN
WILDCARD_DOMAIN
URL
CIDR
IP
ANDROID_PACKAGE
IOS_BUNDLE
SOURCE_REPOSITORY
EXECUTABLE
HARDWARE
OTHER
```

Recommended precedence:

```text
1. explicit exact exclusion
2. explicit exact inclusion
3. typed wildcard inclusion
4. verified-owned asset permitted by explicit open-scope policy
5. OUT_OF_SCOPE
```

Never allow an internally created `Asset(active=True)` record to override authoritative scope exclusions.

Persist:

```text
canonical_asset
asset_type
matched_inclusion
matched_exclusion
scope_result
policy_snapshot_hash
```

---

# 5. Evidence Profiles

There is no universal evidence contract.

The evaluator selects the correct profile by field + vulnerability class.

## 5.1 HTTP_DIFFERENTIAL

Applicable evidence may include:

- clean baseline/control request
- attacker-modified request
- same relevant environment/session context
- meaningful deterministic response delta
- attacker-controlled modification
- named security boundary
- negative control

Normalize volatile response differences such as:

- timestamps
- request IDs
- CSRF values
- trace IDs
- rotating nonces
- irrelevant cache headers

## 5.2 AUTHORIZATION

Represent identities structurally:

```text
principal_A
principal_B
role_A
role_B
session_A
session_B
resource
resource_owner
```

Derive, where applicable:

```text
owner access succeeds
unauthorized principal succeeds
same resource involved
principals genuinely distinct
shared/team/group permission does not explain access
negative/unauthenticated control behaves correctly
```

Arbitrary strings such as `["user1","user2"]` do not prove identity separation.

## 5.3 PASSIVE_EXPOSURE

Do not fabricate "modified attacker request" requirements.

Possible requirements:

- target is in scope
- exposure is attacker reachable
- sensitive/security-relevant data/configuration is actually exposed
- access requirements are known
- resulting security consequence is demonstrated

## 5.4 CLIENT_SIDE

Account for real browser/client constraints.

Do not promote purely theoretical browser behavior without concrete security consequence.

## 5.5 MOBILE

Support evidence such as:

```text
application build hash
package/bundle ID
version
device/OS
static code location
runtime trace
authorized ADB/Frida output
device-state evidence
security control/boundary
observed result
clean-state reproduction
```

Do not require `.py` or `.sh`.

## 5.6 BINARY

Support:

```text
binary hash
version/build
environment
reproducer input hash
repeatable fault/security primitive
crash dump
register/control evidence
security relevance
```

A crash does not automatically prove exploitable security impact.

## 5.7 SOURCE_CODE

Support:

```text
repository
commit hash
file/line
source-to-sink/control flow
reachable entry point
missing/incorrect security control
runtime/unit reproduction where reasonably possible
```

Static theory alone should normally remain `INCONCLUSIVE` unless explicitly allowed by the program/evidence profile.

---

# 6. TestRun Records

Caller-provided attempt counters are not trusted.

Each controlled validation execution should create an immutable `TestRun` with at least:

```text
run_id
timestamp
environment_fingerprint
program_id
asset
evidence_profile
principal/session context
precondition_hash
input_artifact_refs
output_artifact_refs
result
observed_effect
side_effects
tool/evaluator_version
success/failure classification
```

Successful attempt counts are derived from these records.

Reproduction thresholds are profile-specific.

---

# 7. Impact Validation

Separate:

```text
technical_security_impact
business_impact
```

A valid technical impact should identify, where relevant:

```text
attacker/actor
violated boundary
protected object/operation
demonstrated consequence
```

Potential technical impact classes:

- confidentiality violation
- integrity violation
- unauthorized action
- privilege boundary bypass
- authentication bypass
- code execution
- sandbox escape
- security-control bypass
- authorized availability impact only where explicitly permitted

Do not accept:

- generic impact prose
- purely theoretical consequence
- self-only effect without meaningful security consequence
- optional hardening
- best-practice disagreement
- intended behavior
- unsupported business speculation

---

# 8. Devil's Advocate False-Positive Eradication

Implement exactly one bounded adversarial review:

```text
PROSECUTOR
   ↓
DEFENSE
   ↓
JUDGE
```

Maximum:

```text
adversarial_challenge_cycles = 1
targeted_validation_repair_cycles = 1
```

## PROSECUTOR

Produces structured:

```text
claim
vulnerability_class
required_conditions
evidence_map
security_boundary
attacker_control
exploitability_primitive
demonstrated_impact
proposed_severity
```

## DEFENSE

Its job is to defeat the finding if a plausible benign explanation fits the evidence.

Test, where relevant:

- intended functionality
- requester already authorized
- self-only effect
- shared/team/group permissions
- same principal accidentally reused
- stale state
- stale credentials
- session contamination
- cached response
- reverse-proxy behavior
- browser/tool artifact
- race/randomness mistaken for causation
- mismatched environment
- unsupported configuration
- unrealistic attacker prerequisites
- control enforced elsewhere
- defense-in-depth only
- no actual security boundary
- theoretical-only impact
- program exclusion
- third-party ownership
- known issue
- duplicate/systemic issue
- negative control also succeeds
- behavior occurs without malicious input
- artifact corruption/mismatch

Execute safe authorized negative controls when useful.

## JUDGE

Deterministic logic:

```text
if decisive benign counterexample:
    reject / informative / N/A

elif required fact missing and repair_cycles == 0:
    execute one targeted repair validation
    rerun defense

elif required fact remains missing:
    INCONCLUSIVE

elif material benign explanation remains unresolved:
    INCONCLUSIVE

else:
    FALSE_POSITIVE_CHALLENGE_PASSED
```

Never convert uncertainty into validity.

---

# 9. Internal Decision Codes

Implement structured reason codes:

```text
POLICY_REJECT
OUT_OF_SCOPE
DUPLICATE
NOT_REPRODUCIBLE
NO_SECURITY_BOUNDARY
NO_SECURITY_IMPACT
BENIGN_BEHAVIOR
UNREALISTIC_PRECONDITION
TEST_ARTIFACT
INSUFFICIENT_EVIDENCE
AMBIGUOUS_SCOPE
AMBIGUOUS_POLICY
UNSAFE_TO_VALIDATE
ENVIRONMENT_UNAVAILABLE
UNSUPPORTED_SEVERITY_CLAIM
VALIDATED
```

`AMBIGUOUS_SCOPE` (target matched no include/exclude rule and no verified
open-scope asset) and `AMBIGUOUS_POLICY` (policy restricts testing methods and
none eligible was recorded) were originally one merged code; split so the
rendered reason and next action name the actual blocker instead of a generic
"scope or policy" catch-all.

Recommended precedence:

```text
POLICY_REJECT
> OUT_OF_SCOPE
> DUPLICATE
> NOT_REPRODUCIBLE
> NO_SECURITY_IMPACT
> BENIGN_BEHAVIOR
> INSUFFICIENT_EVIDENCE
> UNSUPPORTED_SEVERITY_CLAIM
> VALIDATED
```

---

# 10. Duplicate / Systemic Root-Cause Logic

Build a structured fingerprint:

```text
weakness_class
security_control
root_cause
sink_or_boundary
affected_feature
code_path
remediation_unit
```

Similarity search may identify candidates.

Final duplicate decision should require:

```text
same underlying defect/control failure
AND
substantially the same remediation
AND
no materially distinct impact/code path/remediation requirement
```

A similar title is insufficient.

Use the question:

> Would essentially the same fix eliminate both findings?

as a primary signal.

Store duplicate linkage and rationale.

---

# 11. Chaining

`POSSIBLE_CHAIN` is not a lifecycle state.

Represent bounded `ChainCandidate` records:

```text
source_finding
proposed_next_primitive
expected_material_impact_gain
policy_allowed
safe_to_test
stop_condition
evidence_refs
```

Limits:

```text
max_chain_depth = 2
max_chain_expansions = 4
```

Continue only if:

- authorized
- safe
- material impact gain is plausible

Stop if:

- no material gain
- unsafe testing required
- policy boundary reached
- new primitive cannot be validated

---

# 12. Severity

Severity is evidence-backed.

For every metric store:

```text
metric
value
reason
evidence_refs
```

Independently calculate vector/score.

If the report claimed an unsupported severity:

- keep the vulnerability if otherwise valid
- compute defensible severity
- record the adjustment
- create immutable severity history

Never silently overwrite severity without event history.

Keep business impact separate from technical CVSS severity.

---

# 13. Canonical Immutable ReportDraft

The final report source is an immutable evaluated `ReportDraft`.

Never render final technical output from mutable `Finding.description` / `Finding.poc`.

Recommended fields:

## Identification

```text
report_id
finding_id
draft_version
draft_hash
title
vulnerability_class
CWE
```

## Target / Context

```text
program
canonical_asset
feature_context
endpoint/location
method/trigger
```

## Preconditions

```text
attacker_model
required account/role
environmental assumptions
```

## Reproduction

```text
steps
TestRun refs
expected_behavior
actual_behavior
```

## Impact

```text
technical_security_impact
business_impact
affected boundary/data/action
```

## Severity

```text
scheme
label
score
vector
metric justifications
```

## Evidence

```text
artifact refs
evidence refs
TestRun refs
```

## Remediation

Concrete recommendation.

## Provenance

```text
evaluation_id
policy_snapshot_hash
evidence_snapshot_hash
ruleset_version
evaluator_version
```

---

# 14. Report Semantic Validation

Non-empty text is insufficient.

`REPORT_READY` requires a report that another evaluator could use to reconstruct the conclusion.

Require:

- meaningful title
- correct target
- feature context
- prerequisites
- reproducible steps
- expected behavior
- actual behavior
- demonstrated impact
- evidence refs
- CWE/classification
- defensible severity
- remediation
- platform field compliance where configured

Reject placeholders such as:

```text
test
N/A
issue exists
foo
```

Allow at most one report repair cycle.

---

# 15. Triage Response

Generate structured `TriageDecision` before prose.

Recommended fields:

```text
decision
resulting_state
summary
reproduction_conclusion
impact_conclusion
classification
CWE
severity_before
severity_after
severity_rationale
duplicate_link
evidence_refs
evaluation_id
policy_hash
report_hash
created_at
originating_harness
```

Then render the user-facing triage response from these facts.

Prose must never invent unsupported evidence.

---

# 16. Activity Timeline

User-facing events should include:

```text
Report submitted
Validation started
Vulnerability reproduced
Impact verified
Duplicate review completed
Severity changed
Status changed
Triage response posted
Remediation started
Retest started
Retest completed
Report reopened
Report resolved
```

Internal agent operations stay in the audit layer.

---

# 17. Staleness / Fingerprinting

Fingerprint at least:

```text
subject state
target/scope
policy snapshot
evidence set
identity/session context when relevant
TestRuns
ReportDraft
ruleset version
```

Material dependency changes invalidate downstream readiness.

Examples:

```text
evidence changes      → reevaluate
policy changes        → reevaluate where relevant
ReportDraft changes   → report readiness invalidated
severity evidence changes → severity reevaluated
```

A READY result for draft A cannot authorize draft B.

---

# 18. Remediation / Retest

Add structured remediation data.

`RemediationRecord`:

```text
finding_id
owner where applicable
description
fix_reference
fixed_version_or_commit
created_at
status
```

`RetestRecord`:

```text
finding_id
remediation_id
original_evaluation_id
original_reproducer_refs
retest_run_refs
verdict
residual_impact
created_at
```

Successful retest:

```text
RETEST → RESOLVED
```

Failed retest:

```text
RETEST → REOPENED
```

---

# 19. Executive Reporting

Create program-level structured aggregation for:

- scope and limitations
- coverage
- active validated findings
- inconclusive areas
- severity distribution
- business-impact distribution
- affected assets/capabilities
- top findings
- recurring root causes
- duplicate/systemic clusters
- remediation priorities
- remediation status
- retest status
- resolved/reopened counts
- submission/platform outcomes where modeled
- technical appendix links

Do not count stale/unvalidated findings as current validated risk.

---

# 20. Anti-Loop Policy

Hard limits:

```text
validation_repair_cycles = 1
report_repair_cycles = 1
adversarial_challenge_cycles = 1
chain_depth = 2
chain_expansions = 4
```

When exhausted:

```text
stop
preserve evidence
return INCONCLUSIVE or correct non-triaged outcome
```

Never:

- retry indefinitely
- invent missing evidence
- fabricate tool success
- convert uncertainty into confidence
