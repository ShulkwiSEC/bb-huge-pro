"""Deterministic vulnerability evaluation and lifecycle gates."""

from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
import json
import math
import os
import re
import uuid

from . import db
from .models import (
    Artifact,
    Asset,
    Finding,
    Hypothesis,
    InboxMessage,
    Observation,
    ReportDraft,
    TargetContext,
    VulnerabilityEvaluation,
    EVALUATION_DECISIONS,
    EVALUATION_REJECTION_REASONS,
    NEGATIVE_STATUSES,
)


RULESET_VERSION = "eval-rules/1"
SUBJECT_COLUMN = {
    Observation: VulnerabilityEvaluation.observation_id,
    Hypothesis: VulnerabilityEvaluation.hypothesis_id,
    Finding: VulnerabilityEvaluation.finding_id,
}


class EvaluationError(ValueError):
    def __init__(self, message, code="INVALID_EVALUATION"):
        super().__init__(message)
        self.code = code


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _fingerprint(value):
    return "sha256:" + hashlib.sha256(_canonical(value).encode()).hexdigest()


def _text(value):
    return str(value or "").strip()


def _slug(value):
    return re.sub(r"[^a-z0-9]+", "_", _text(value).lower()).strip("_")


def _subject_data(subject):
    if isinstance(subject, Observation):
        fields = ("program_id", "title", "summary", "category", "source_tool")
    elif isinstance(subject, Hypothesis):
        fields = (
            "program_id", "observation_id", "asset_id", "endpoint_id", "title", "weakness_hint",
            "cwe", "severity_hint", "attack_path", "impact_hypothesis",
        )
    else:
        fields = (
            "program_id", "hypothesis_id", "asset_id", "endpoint_id", "title", "target", "platform",
            "field", "severity", "cwe", "cvss", "description", "poc", "related_finding_ids",
        )
    return {field: getattr(subject, field) for field in fields}


def _artifact_rows(subject):
    rows = list(subject.artifacts)
    if isinstance(subject, Finding) and subject.hypothesis:
        rows.extend(subject.hypothesis.artifacts)
        if subject.hypothesis.observation:
            rows.extend(subject.hypothesis.observation.artifacts)
    elif isinstance(subject, Hypothesis) and subject.observation:
        rows.extend(subject.observation.artifacts)
    return {row.id: row for row in rows}


def _artifact_digest(artifact):
    if artifact.path and os.path.isfile(artifact.path):
        digest = hashlib.sha256()
        with open(artifact.path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()
    return artifact.sha256


def _fingerprints(subject, draft=None):
    artifacts = _artifact_rows(subject)
    evidence = [
        {
            "id": row.id,
            "sha256": _artifact_digest(row),
            "metadata": row.structured_metadata,
            "description": row.description,
        }
        for row in sorted(artifacts.values(), key=lambda item: item.id)
    ]
    context = TargetContext.query.filter_by(program_id=subject.program_id).first()
    program = subject.program
    policy = {
        "scope_in": program.scope_in if program else "",
        "scope_out": program.scope_out if program else "",
        "policy": context.data.get("policy", {}) if context else {},
    }
    asset_id = getattr(subject, "asset_id", None)
    if asset_id:
        asset = db.session.get(Asset, asset_id)
        policy["asset"] = asset.to_dict() if asset else None
    return {
        "subject": _fingerprint(_subject_data(subject)),
        "evidence": _fingerprint(evidence),
        "policy": _fingerprint(policy),
        "draft": _fingerprint(draft.to_dict()) if draft else None,
    }


def evaluation_is_stale(evaluation):
    subject = evaluation.observation or evaluation.hypothesis or evaluation.finding
    if not subject:
        return True
    current = _fingerprints(subject, evaluation.report_draft)
    return any(
        current[key] != getattr(evaluation, f"{key}_fingerprint")
        for key in ("subject", "evidence", "policy", "draft")
    )


def latest_evaluation(subject, phase=None, current_only=False, draft=None):
    query = VulnerabilityEvaluation.query.filter(SUBJECT_COLUMN[type(subject)] == subject.id)
    if phase:
        query = query.filter_by(phase=phase)
    if draft:
        query = query.filter_by(report_draft_id=draft.id)
    for evaluation in query.order_by(
        VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc()
    ).all():
        if not current_only or not evaluation_is_stale(evaluation):
            return evaluation
    return None


def current_evaluation_summary(subject, phase=None):
    evaluation = latest_evaluation(subject, phase)
    return evaluation.to_summary(evaluation_is_stale(evaluation)) if evaluation else None


def _scope_entries(value):
    return [item.strip().lower().rstrip("/") for item in re.split(r"[,\n\r]+", value or "") if item.strip()]


def _matches_scope(identifier, entries):
    value = _text(identifier).lower().rstrip("/")
    return any(value == item or value.endswith("." + item) or item in value for item in entries)


def _rule(rules, rule_id, outcome, explanation, hard_gate=True, refs=None):
    rules.append({
        "rule_id": rule_id,
        "outcome": outcome,
        "hard_gate": hard_gate,
        "explanation": explanation,
        "evidence_refs": refs or [],
    })


def _roundup(value):
    return math.ceil((value - 1e-10) * 10) / 10


def calculate_cvss31(vector):
    parts = _text(vector).split("/")
    if not parts or parts[0] != "CVSS:3.1":
        raise EvaluationError("cvss_vector must start with CVSS:3.1", "INVALID_CVSS_VECTOR")
    metrics = dict(part.split(":", 1) for part in parts[1:] if ":" in part)
    required = {"AV", "AC", "PR", "UI", "S", "C", "I", "A"}
    if set(metrics) != required:
        missing = ", ".join(sorted(required - set(metrics)))
        raise EvaluationError(f"cvss_vector has missing or unsupported metrics: {missing or 'unknown'}", "INVALID_CVSS_VECTOR")
    values = {
        "AV": {"N": .85, "A": .62, "L": .55, "P": .2},
        "AC": {"L": .77, "H": .44},
        "UI": {"N": .85, "R": .62},
        "CIA": {"N": 0, "L": .22, "H": .56},
    }
    try:
        scope_changed = metrics["S"] == "C"
        if metrics["S"] not in {"U", "C"}:
            raise KeyError
        pr = ({"N": .85, "L": .68, "H": .5} if scope_changed else {"N": .85, "L": .62, "H": .27})[metrics["PR"]]
        iss = 1 - math.prod(1 - values["CIA"][metrics[name]] for name in ("C", "I", "A"))
        impact = 7.52 * (iss - .029) - 3.25 * (iss - .02) ** 15 if scope_changed else 6.42 * iss
        exploitability = 8.22 * values["AV"][metrics["AV"]] * values["AC"][metrics["AC"]] * pr * values["UI"][metrics["UI"]]
    except KeyError as exc:
        raise EvaluationError("cvss_vector contains an invalid metric value", "INVALID_CVSS_VECTOR") from exc
    if impact <= 0:
        return 0.0
    return _roundup(min((1.08 if scope_changed else 1) * (impact + exploitability), 10))


def _severity(score):
    if score >= 9:
        return "critical"
    if score >= 7:
        return "high"
    if score >= 4:
        return "medium"
    if score > 0:
        return "low"
    return "informational"


def _subject_from_data(data):
    supplied = [(name, data.get(f"{name}_id")) for name in ("observation", "hypothesis", "finding") if data.get(f"{name}_id")]
    if len(supplied) != 1:
        raise EvaluationError("exactly one observation_id, hypothesis_id, or finding_id is required")
    name, subject_id = supplied[0]
    model = {"observation": Observation, "hypothesis": Hypothesis, "finding": Finding}[name]
    subject = db.session.get(model, subject_id)
    if not subject:
        raise EvaluationError(f"{name} {subject_id} was not found", "SUBJECT_NOT_FOUND")
    phase = data.get("phase") or {"observation": "intake", "hypothesis": "validation", "finding": "submission"}[name]
    expected = {"intake": Observation, "validation": Hypothesis, "submission": Finding}
    if phase not in expected or not isinstance(subject, expected[phase]):
        raise EvaluationError(f"phase {phase!r} is not valid for {name}")
    draft = None
    if phase == "submission":
        draft_id = data.get("report_draft_id")
        if not draft_id:
            raise EvaluationError("report_draft_id is required for submission evaluation")
        draft = db.session.get(ReportDraft, draft_id)
        if not draft or draft.finding_id != subject.id:
            raise EvaluationError("report_draft_id does not belong to the finding")
    elif data.get("report_draft_id"):
        raise EvaluationError("report_draft_id is only valid for submission evaluation")
    return subject, phase, draft


def _validate_reasoning(reasoning, artifacts):
    if not reasoning:
        return []
    claims = reasoning.get("claims", []) if isinstance(reasoning, dict) else []
    for claim in claims:
        refs = claim.get("evidence_refs", []) if isinstance(claim, dict) else []
        if not refs:
            raise EvaluationError("every reasoning claim requires evidence_refs", "UNCITED_REASONING")
        for ref in refs:
            if str(ref).startswith("artifact:"):
                try:
                    artifact_id = int(str(ref).split(":", 1)[1])
                except ValueError as exc:
                    raise EvaluationError(f"invalid artifact reference {ref}", "UNCITED_REASONING") from exc
                if artifact_id not in artifacts:
                    raise EvaluationError(f"reasoning cites unrelated artifact {ref}", "UNCITED_REASONING")
    return claims


def _exact_duplicate(subject, root_cause_fingerprint):
    if not isinstance(subject, Finding) or not root_cause_fingerprint:
        return None
    rows = VulnerabilityEvaluation.query.filter(
        VulnerabilityEvaluation.finding_id.isnot(None),
        VulnerabilityEvaluation.finding_id != subject.id,
        VulnerabilityEvaluation.program_id == subject.program_id,
    ).all()
    for row in rows:
        if row.result.get("root_cause_fingerprint") == root_cause_fingerprint:
            return row.finding
    return None


def _prior_rejections(subject):
    """History-informed feedback: warn when a similar finding in this program was already
    rejected, so the same class of bad submission is not repeated. Advisory only."""
    program_id = getattr(subject, "program_id", None)
    if not program_id:
        return []
    title = _text(getattr(subject, "title", "")).lower()
    cwe = _text(getattr(subject, "cwe", ""))
    query = Finding.query.filter(
        Finding.program_id == program_id,
        Finding.status.in_(NEGATIVE_STATUSES),
        Finding.resolution_code.isnot(None),
    )
    if isinstance(subject, Finding):
        query = query.filter(Finding.id != subject.id)
    warnings = []
    for other in query.all():
        same_cwe = bool(cwe and other.cwe and cwe == other.cwe)
        similar_title = bool(title and other.title and SequenceMatcher(None, title, other.title.lower()).ratio() >= .65)
        if same_cwe or similar_title:
            warnings.append(f"A similar finding (#{other.id}) was previously resolved as '{other.resolution_code}'; confirm this is not the same rejection.")
    return warnings[:3]


def run_evaluation(data):
    if not isinstance(data, dict):
        raise EvaluationError("request body must be an object")
    subject, phase, draft = _subject_from_data(data)
    facts = data.get("facts") or {}
    if not isinstance(facts, dict):
        raise EvaluationError("facts must be an object")
    classification = facts.get("classification") or {}
    technical = facts.get("technical_validity") or {}
    reproducibility = facts.get("reproducibility") or {}
    exploitability = facts.get("exploitability") or {}
    impact = facts.get("impact") or {}
    severity_input = facts.get("severity") or {}
    policy_input = facts.get("policy") or {}
    chain_hints = facts.get("next_chain_hints") or []
    for name, value in (
        ("classification", classification), ("technical_validity", technical),
        ("reproducibility", reproducibility), ("exploitability", exploitability),
        ("impact", impact), ("severity", severity_input), ("policy", policy_input),
    ):
        if not isinstance(value, dict):
            raise EvaluationError(f"facts.{name} must be an object")
    if not isinstance(chain_hints, list):
        raise EvaluationError("facts.next_chain_hints must be an array")
    root_cause_fingerprint = _text(facts.get("root_cause_fingerprint")) or None
    artifacts = _artifact_rows(subject)
    reasoning_claims = _validate_reasoning(data.get("reasoning"), artifacts)
    rules, missing, improvements, manual_reasons, hard_rejections = [], [], [], [], []

    program = subject.program
    asset_id = getattr(subject, "asset_id", None) or classification.get("affected_asset_id")
    endpoint_id = getattr(subject, "endpoint_id", None) or classification.get("affected_endpoint_id")
    asset = db.session.get(Asset, asset_id) if asset_id else None
    affected_asset = asset.identifier if asset else classification.get("affected_asset") or getattr(subject, "target", "")
    if not program:
        manual_reasons.append("The subject is not linked to a program.")
        scope_status = "UNKNOWN"
        _rule(rules, "scope.program.linked", "REVIEW", manual_reasons[-1])
    elif asset_id and (not asset or asset.program_id != program.id or not asset.active):
        scope_status = "OUT_OF_SCOPE"
        hard_rejections.append(("OUT_OF_SCOPE", "The selected asset is inactive or belongs to another program."))
        _rule(rules, "scope.asset.included", "FAIL", hard_rejections[-1][1], refs=[f"asset:{asset_id}"])
    elif _matches_scope(affected_asset, _scope_entries(program.scope_out)):
        scope_status = "OUT_OF_SCOPE"
        hard_rejections.append(("OUT_OF_SCOPE", "The affected asset matches the program's out-of-scope list."))
        _rule(rules, "scope.asset.excluded", "FAIL", hard_rejections[-1][1])
    elif asset or _matches_scope(affected_asset, _scope_entries(program.scope_in)):
        scope_status = "IN_SCOPE"
        _rule(rules, "scope.asset.included", "PASS", "The affected asset is active in the program inventory or scope list.", refs=[f"asset:{asset.id}"] if asset else [])
    else:
        scope_status = "UNKNOWN"
        manual_reasons.append("The affected asset is not explicitly mapped to current scope.")
        _rule(rules, "scope.asset.included", "REVIEW", manual_reasons[-1])

    context = TargetContext.query.filter_by(program_id=subject.program_id).first()
    policy = context.data.get("policy", {}) if context else {}
    vulnerability_type = _text(classification.get("vulnerability_type") or getattr(subject, "weakness_hint", ""))
    vulnerability_key = _slug(vulnerability_type)
    testing_method = _slug(policy_input.get("testing_method"))
    excluded = {_slug(value) for value in policy.get("excluded_vulnerability_types", [])}
    prohibited = {_slug(value) for value in policy.get("prohibited_testing_methods", [])}
    eligible = {_slug(value) for value in policy.get("eligible_vulnerability_types", [])}
    policy_clause_ids = [clause.get("id") for clause in policy.get("clauses", []) if isinstance(clause, dict) and clause.get("id")]
    if not policy:
        policy_status = "UNKNOWN"
        manual_reasons.append("No normalized program policy is stored.")
        _rule(rules, "policy.normalized", "REVIEW", manual_reasons[-1])
    elif vulnerability_key and vulnerability_key in excluded:
        policy_status = "EXCLUDED"
        hard_rejections.append(("POLICY_EXCLUDED", "The normalized policy excludes this vulnerability class."))
        _rule(rules, "policy.vulnerability.eligible", "FAIL", hard_rejections[-1][1], refs=[f"policy:{value}" for value in policy_clause_ids])
    elif testing_method and testing_method in prohibited:
        policy_status = "PROHIBITED"
        hard_rejections.append(("POLICY_EXCLUDED", "The normalized policy prohibits the recorded testing method."))
        _rule(rules, "policy.testing.permitted", "FAIL", hard_rejections[-1][1], refs=[f"policy:{value}" for value in policy_clause_ids])
    elif policy.get("default_eligible") is True or vulnerability_key in eligible:
        policy_status = "ELIGIBLE"
        _rule(rules, "policy.vulnerability.eligible", "PASS", "The normalized policy allows this vulnerability class and testing method.", refs=[f"policy:{value}" for value in policy_clause_ids])
    else:
        policy_status = "UNKNOWN"
        manual_reasons.append("The normalized policy does not decide eligibility for this class.")
        _rule(rules, "policy.vulnerability.eligible", "REVIEW", manual_reasons[-1])

    flag_rejections = (
        ("false_positive", "FALSE_POSITIVE", "The recorded behavior is a false positive."),
        ("expected_behavior", "EXPECTED_BEHAVIOR", "The behavior is expected application behavior."),
        ("theoretical_only", "THEORETICAL_ONLY", "The claim remains theoretical."),
        ("self_only", "SELF_ONLY", "The demonstrated behavior affects only the attacker's own data or state."),
        ("informational_only", "INFORMATIONAL_ONLY", "The observation has no demonstrated security impact."),
        ("version_disclosure_only", "VERSION_DISCLOSURE_ONLY", "The evidence demonstrates version disclosure only."),
        ("missing_authorization_boundary", "MISSING_AUTHORIZATION_BOUNDARY", "No authorization boundary is crossed."),
    )
    for key, code, message in flag_rejections:
        if technical.get(key) is True:
            hard_rejections.append((code, message))
            _rule(rules, f"validity.{key}", "FAIL", message)

    baseline_id = reproducibility.get("baseline_artifact_id")
    modified_ids = reproducibility.get("modified_artifact_ids") or []
    referenced_ids = ([baseline_id] if baseline_id else []) + list(modified_ids)
    unrelated = [artifact_id for artifact_id in referenced_ids if artifact_id not in artifacts]
    if unrelated:
        raise EvaluationError(f"evidence artifacts do not belong to the subject lineage: {unrelated}", "INVALID_EVIDENCE_REFERENCE")
    if not baseline_id:
        missing.append("Store a clean baseline/control artifact.")
        _rule(rules, "evidence.baseline.present", "FAIL", missing[-1])
    else:
        _rule(rules, "evidence.baseline.present", "PASS", "A linked baseline artifact is stored.", refs=[f"artifact:{baseline_id}"])
    if not modified_ids:
        missing.append("Store at least one attacker-modified artifact.")
        _rule(rules, "evidence.modified.present", "FAIL", missing[-1])
    else:
        _rule(rules, "evidence.modified.present", "PASS", "A linked modified artifact is stored.", refs=[f"artifact:{value}" for value in modified_ids])

    try:
        attempts = max(0, int(reproducibility.get("attempts") or 0))
        successes = max(0, int(reproducibility.get("successful_attempts") or 0))
    except (TypeError, ValueError) as exc:
        raise EvaluationError("reproducibility attempts must be integers") from exc
    if successes > attempts:
        raise EvaluationError("successful_attempts cannot exceed attempts")
    required_attempts = 3 if phase == "submission" else 2
    if attempts < required_attempts or successes < required_attempts:
        missing.append(f"Record {required_attempts} successful validation attempts for the {phase} gate.")
        _rule(rules, "reproducibility.minimum", "FAIL", missing[-1])
    else:
        _rule(rules, "reproducibility.minimum", "PASS", f"{successes} successful attempts are recorded.")

    if technical.get("behavior_confirmed") is not True:
        missing.append("Confirm the vulnerable behavior with a real request.")
        _rule(rules, "validity.behavior.confirmed", "FAIL", missing[-1])
    else:
        _rule(rules, "validity.behavior.confirmed", "PASS", "The vulnerable behavior is explicitly confirmed.")
    boundary = _text(technical.get("security_boundary"))
    if not boundary:
        missing.append("Identify and prove the security boundary being crossed.")
        _rule(rules, "validity.boundary.demonstrated", "FAIL", missing[-1])
    else:
        _rule(rules, "validity.boundary.demonstrated", "PASS", f"Boundary: {boundary}.")
    demonstrated = [str(value).strip() for value in impact.get("demonstrated", []) if str(value).strip()]
    if not demonstrated:
        missing.append("Demonstrate a concrete security consequence.")
        _rule(rules, "impact.demonstrated", "FAIL", missing[-1])
    else:
        _rule(rules, "impact.demonstrated", "PASS", demonstrated[0])
    if not _text(exploitability.get("attacker_controlled_input")) or exploitability.get("input_reaches_behavior") is not True:
        missing.append("Show attacker-controlled input reaching the vulnerable behavior.")
        _rule(rules, "exploitability.input.reaches_behavior", "FAIL", missing[-1])
    else:
        _rule(rules, "exploitability.input.reaches_behavior", "PASS", "Attacker control and vulnerable behavior are linked.")
    if exploitability.get("preconditions_realistic") is False:
        hard_rejections.append(("UNREALISTIC_ATTACK_PRECONDITIONS", "The recorded attack preconditions are unrealistic."))
        _rule(rules, "exploitability.preconditions.realistic", "FAIL", hard_rejections[-1][1])

    categories = [_slug(value) for value in impact.get("categories", [])]
    # The "so what?" gate: a demonstrated behavior is not impact unless it names a concrete
    # security consequence — a non-NONE CIA dimension or a recognized impact category.
    cia_present = any(_text(impact.get(key)).upper() in {"LOW", "MEDIUM", "HIGH"} for key in ("confidentiality", "integrity", "availability"))
    if demonstrated and not cia_present and not categories:
        missing.append("State the concrete security consequence (a non-NONE confidentiality/integrity/availability impact, or a recognized impact category) — a demonstrated behavior alone is not impact.")
        _rule(rules, "impact.security_consequence", "FAIL", missing[-1])
    elif demonstrated:
        _rule(rules, "impact.security_consequence", "PASS", "A concrete security consequence is recorded.")
    identity_labels = sorted({_text(value) for value in reproducibility.get("identity_labels", []) if _text(value)})
    if {"cross_user", "cross_tenant", "authorization_bypass"} & set(categories) and len(identity_labels) < 2:
        missing.append("Use two distinct identity labels to prove the authorization boundary.")
        _rule(rules, "identity.separation.proven", "FAIL", missing[-1])
    elif identity_labels:
        _rule(rules, "identity.separation.proven", "PASS", f"Identity separation: {', '.join(identity_labels)}.")

    exact_duplicate = _exact_duplicate(subject, root_cause_fingerprint)
    duplicate_risk, related_ids = 0, []
    if exact_duplicate:
        duplicate_risk = 100
        related_ids = [exact_duplicate.id]
        hard_rejections.append(("DUPLICATE_INTERNAL_FINDING", f"Finding {exact_duplicate.id} already owns the same root-cause fingerprint."))
        _rule(rules, "duplicate.root_cause.unique", "FAIL", hard_rejections[-1][1], refs=[f"finding:{exact_duplicate.id}"])
    elif isinstance(subject, Finding):
        for other in Finding.query.filter(Finding.program_id == subject.program_id, Finding.id != subject.id).all():
            similarity = round(SequenceMatcher(None, subject.title.lower(), other.title.lower()).ratio() * 100)
            if similarity >= 65:
                duplicate_risk = max(duplicate_risk, similarity)
                related_ids.append(other.id)
        _rule(rules, "duplicate.root_cause.unique", "PASS", "No exact evaluated root-cause duplicate was found.", hard_gate=False)

    confidence = (30 if technical.get("behavior_confirmed") is True else 0)
    confidence += 20 if successes >= required_attempts else min(successes * 7, 14)
    confidence += 15 if baseline_id and modified_ids else 0
    confidence += 20 if boundary else 0
    confidence += min(len(technical.get("alternative_explanations_rejected") or []) * 8, 15)
    if not baseline_id or successes < 2:
        confidence = min(confidence, 69)
    exploitability_score = (35 if exploitability.get("input_reaches_behavior") is True else 0)
    exploitability_score += 25 if exploitability.get("preconditions_realistic") is True else 0
    exploitability_score += 20 if exploitability.get("safe_proof_available") is True else 0
    exploitability_score += 20 if successes >= required_attempts else min(successes * 7, 14)

    impact_values = {"NONE": 0, "LOW": 8, "MEDIUM": 18, "HIGH": 28}
    business_score = min(sum(impact_values.get(_text(impact.get(key)).upper(), 0) for key in ("confidentiality", "integrity", "availability")) + min(len(categories) * 5, 16), 100)
    cvss_vector = _text(severity_input.get("cvss_vector")) or None
    cvss_score = calculate_cvss31(cvss_vector) if cvss_vector else None
    severity_name = _severity(cvss_score) if cvss_score is not None else getattr(subject, "severity_hint", None) or getattr(subject, "severity", None)

    report_checks = []
    if phase == "submission":
        report_checks = [
            ("title", _text(draft.title)), ("description", _text(draft.description)),
            ("poc", _text(draft.poc)), ("impact", _text(draft.impact)),
            ("cwe", _text(draft.cwe)), ("cvss_vector", cvss_vector),
        ]
        for field, value in report_checks:
            if not value:
                improvements.append(f"Complete the report {field.replace('_', ' ')}.")
                _rule(rules, f"report.{field}.present", "FAIL", improvements[-1])
            else:
                _rule(rules, f"report.{field}.present", "PASS", f"Report {field.replace('_', ' ')} is present.")
        poc_artifacts = [row for row in artifacts.values() if row.structured_metadata.get("kind") == "executable_poc" or os.path.splitext(row.original_name)[1].lower() in {".py", ".sh"}]
        if not poc_artifacts:
            improvements.append("Attach the executed Python or shell PoC artifact.")
            _rule(rules, "report.executable_poc.present", "FAIL", improvements[-1])
        else:
            _rule(rules, "report.executable_poc.present", "PASS", "An executable PoC artifact is linked.", refs=[f"artifact:{poc_artifacts[0].id}"])
            executed = [row for row in poc_artifacts if row.structured_metadata.get("executed") is True]
            if not executed:
                improvements.append("Run the PoC end-to-end from a clean state and record executed=true on the artifact.")
                _rule(rules, "report.executable_poc.executed", "FAIL", improvements[-1])
            else:
                _rule(rules, "report.executable_poc.executed", "PASS", "The PoC was executed and reproduced.", refs=[f"artifact:{executed[0].id}"])
        if cvss_score is not None and draft.cvss is not None and abs(draft.cvss - cvss_score) > .1:
            improvements.append(f"Align the claimed CVSS {draft.cvss:.1f} with calculated CVSS {cvss_score:.1f}.")
            _rule(rules, "severity.cvss.supported", "FAIL", improvements[-1])
        elif cvss_score is not None:
            _rule(rules, "severity.cvss.supported", "PASS", f"CVSS {cvss_score:.1f} matches the vector.")

    blocking_chains = [hint for hint in chain_hints if isinstance(hint, dict) and hint.get("blocking") is True]
    valid_blocking_chains = [hint for hint in blocking_chains if all(_text(hint.get(key)) for key in ("title", "rationale", "safe_action", "stop_condition"))]
    if blocking_chains and len(valid_blocking_chains) != len(blocking_chains):
        improvements.append("Complete every blocking chain hint with a safe action and stop condition.")
    high_risk = severity_name == "critical" or bool({"cross_tenant", "administrative", "financial"} & set(categories))
    if high_risk and facts.get("manual_review_resolved") is not True:
        manual_reasons.append("Critical, administrative, cross-tenant, or financial impact requires human review.")

    rejection_reason = rejection_explanation = None
    if hard_rejections:
        decision = "REJECT"
        rejection_reason, rejection_explanation = hard_rejections[0]
    elif manual_reasons:
        decision = "NEEDS_MANUAL_REVIEW"
    elif missing:
        decision = "NEEDS_VALIDATION"
    elif phase == "submission" and improvements:
        decision = "NEEDS_IMPROVEMENT"
    elif valid_blocking_chains:
        decision = "POSSIBLE_CHAIN"
    elif phase == "validation":
        decision = "APPROVE"
    elif phase == "submission":
        decision = "READY_FOR_SUBMISSION"
    else:
        decision = "NEEDS_VALIDATION"

    report_quality = 0
    if phase == "submission":
        report_quality = round(90 * sum(bool(value) for _, value in report_checks) / max(len(report_checks), 1))
        if any(row.structured_metadata.get("kind") == "executable_poc" or os.path.splitext(row.original_name)[1].lower() in {".py", ".sh"} for row in artifacts.values()):
            report_quality = min(100, report_quality + 10)
    readiness = round(
        min(confidence, 100) * .25
        + (100 if scope_status == "IN_SCOPE" and policy_status == "ELIGIBLE" else 0) * .20
        + min(100, successes / max(required_attempts, 1) * 100) * .15
        + business_score * .15
        + (100 if cvss_score is not None else 0) * .10
        + report_quality * .15
    )
    prior_rejection_warnings = _prior_rejections(subject)
    na_reasons = []
    if prior_rejection_warnings:
        na_reasons.append("a similar finding was previously rejected")
    if scope_status != "IN_SCOPE":
        na_reasons.append("scope is unresolved or excluded")
    if policy_status != "ELIGIBLE":
        na_reasons.append("policy eligibility is unresolved or excluded")
    if confidence < 70:
        na_reasons.append("technical confidence is below 70")
    if not demonstrated:
        na_reasons.append("security impact is not demonstrated")
    na_risk = min(100, len(na_reasons) * 25 + (15 if duplicate_risk >= 65 else 0))

    def risk_level(score):
        return "HIGH" if score >= 70 else "MEDIUM" if score >= 35 else "LOW"

    fingerprints = _fingerprints(subject, draft)
    result = {
        "schema_version": "1.0",
        "phase": phase,
        "decision": decision,
        "validation_status": "technically_valid" if technical.get("behavior_confirmed") is True and not hard_rejections else "unconfirmed",
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "evaluator": {"type": "hybrid" if reasoning_claims else "deterministic", "actor": _text(data.get("actor")) or "manual", "ruleset_version": RULESET_VERSION},
        "classification": {
            **classification,
            "vulnerability_type": vulnerability_type or None,
            "cwe": classification.get("cwe") or ([subject.cwe] if getattr(subject, "cwe", None) else []),
            "affected_asset_id": asset_id,
            "affected_endpoint_id": endpoint_id,
            "affected_asset": affected_asset or None,
            "security_boundary": boundary or None,
        },
        "scope": {"status": scope_status, "asset_clause_ids": [], "explanation": next((row["explanation"] for row in rules if row["rule_id"].startswith("scope.")), "")},
        "policy": {"status": policy_status, "clause_ids": policy_clause_ids, "testing_method_status": "PROHIBITED" if testing_method in prohibited else "PERMITTED" if policy_status == "ELIGIBLE" else "UNKNOWN", "explanation": next((row["explanation"] for row in rules if row["rule_id"].startswith("policy.")), "")},
        "technical_validity": {"status": "CONFIRMED" if technical.get("behavior_confirmed") is True and not hard_rejections else "UNCONFIRMED", "confidence_score": min(confidence, 100), "confirmed_claims": technical.get("confirmed_claims") or demonstrated, "alternative_explanations_rejected": technical.get("alternative_explanations_rejected") or [], "evidence_artifact_ids": referenced_ids},
        "reproducibility": {**reproducibility, "attempts": attempts, "successful_attempts": successes, "success_rate": round(successes / attempts, 2) if attempts else 0, "identity_labels": identity_labels, "reliability": "HIGH" if successes >= required_attempts else "MEDIUM" if successes else "LOW"},
        "exploitability": {**exploitability, "score": min(exploitability_score, 100)},
        "impact": {**impact, "categories": categories, "demonstrated": demonstrated, "business_impact_score": business_score},
        "severity": {"cvss_version": "3.1" if cvss_vector else None, "cvss_vector": cvss_vector, "cvss_score": cvss_score, "severity": severity_name, "suggested_bounty_severity": severity_input.get("suggested_bounty_severity") or severity_name, "justification": severity_input.get("justification") or ""},
        "submission": {
            "report_draft_id": draft.id if draft else None,
            "submission_readiness_score": readiness,
            "report_quality_score": report_quality,
            "missing_evidence": missing,
            "improvement_hints": improvements,
            "triage_risks": manual_reasons + prior_rejection_warnings,
            "duplicate_risk": {"score": duplicate_risk, "level": risk_level(duplicate_risk), "related_finding_ids": sorted(set(related_ids))},
            "na_risk": {"score": na_risk, "level": risk_level(na_risk), "reasons": na_reasons},
        },
        "rejection_reason": ({"code": rejection_reason, "explanation": rejection_explanation, "what_must_change": "Add new evidence that disproves this rejection and rerun evaluation."} if rejection_reason else None),
        "missing_evidence": missing,
        "improvement_hints": improvements,
        "next_chain_hints": chain_hints,
        "reasoning_claims": reasoning_claims,
        "rule_results": rules,
        "root_cause_fingerprint": root_cause_fingerprint,
        "fingerprints": fingerprints,
        "final_recommendation": "Promotion is approved." if decision == "APPROVE" else "The current draft is ready for operator-controlled submission preparation." if decision == "READY_FOR_SUBMISSION" else rejection_explanation or (manual_reasons + missing + improvements or ["Continue validation."])[0],
    }
    evaluation = VulnerabilityEvaluation(
        program_id=subject.program_id,
        observation_id=subject.id if isinstance(subject, Observation) else None,
        hypothesis_id=subject.id if isinstance(subject, Hypothesis) else None,
        finding_id=subject.id if isinstance(subject, Finding) else None,
        report_draft_id=draft.id if draft else None,
        phase=phase,
        decision=decision,
        rejection_reason=rejection_reason,
        confidence_score=min(confidence, 100),
        exploitability_score=min(exploitability_score, 100),
        business_impact_score=business_score,
        submission_readiness_score=readiness,
        report_quality_score=report_quality,
        duplicate_risk_score=duplicate_risk,
        na_risk_score=na_risk,
        subject_fingerprint=fingerprints["subject"],
        evidence_fingerprint=fingerprints["evidence"],
        policy_fingerprint=fingerprints["policy"],
        draft_fingerprint=fingerprints["draft"],
        ruleset_version=RULESET_VERSION,
        evaluator_type="hybrid" if reasoning_claims else "deterministic",
        actor=_text(data.get("actor")) or "manual",
        result=result,
    )
    db.session.add(evaluation)
    db.session.flush()
    if decision == "NEEDS_MANUAL_REVIEW":
        inbox = InboxMessage(
            id=uuid.uuid4().hex,
            program_id=subject.program_id,
            finding_id=subject.id if isinstance(subject, Finding) else None,
            agent=evaluation.actor,
            kind="review",
            priority="urgent" if high_risk else "high",
            subject=f"Evaluation review: {subject.title}",
            message=" ".join(manual_reasons),
            recommended="Resolve the cited scope or policy ambiguity, then record the decision with a reason.",
        )
        inbox.options = [
            {"label": "Approve", "description": "Accept the evidence-backed evaluation."},
            {"label": "Needs work", "description": "Return it with a concrete missing requirement."},
            {"label": "Reject", "description": "Reject the claim with a durable reason."},
        ]
        db.session.add(inbox)
        evaluation.review_inbox_id = inbox.id
    db.session.commit()
    return evaluation


def review_evaluation(source, data):
    if source.decision != "NEEDS_MANUAL_REVIEW":
        raise EvaluationError("only NEEDS_MANUAL_REVIEW evaluations can be reviewed", "REVIEW_NOT_REQUIRED")
    if evaluation_is_stale(source):
        raise EvaluationError("the evaluation is stale; rerun it before review", "STALE_EVALUATION")
    decision = _text(data.get("decision")).upper()
    reason = _text(data.get("reason"))
    actor = _text(data.get("actor")) or "manual"
    if decision not in EVALUATION_DECISIONS or decision == "NEEDS_MANUAL_REVIEW":
        raise EvaluationError("decision must resolve the manual review")
    expected_success = "APPROVE" if source.phase == "validation" else "READY_FOR_SUBMISSION" if source.phase == "submission" else None
    if decision in {"APPROVE", "READY_FOR_SUBMISSION"} and decision != expected_success:
        raise EvaluationError(f"{decision} is not valid for the {source.phase} phase")
    if not reason:
        raise EvaluationError("reason is required for manual review")
    failed_rules = [
        row for row in source.result.get("rule_results", [])
        if row.get("hard_gate") is True and row.get("outcome") == "FAIL"
    ]
    if decision == expected_success and failed_rules:
        raise EvaluationError("human review cannot override failed deterministic hard gates", "HARD_GATE_FAILED")
    rejection_reason = None
    if decision == "REJECT":
        rejection_reason = _text(data.get("rejection_reason")).upper()
        if rejection_reason not in EVALUATION_REJECTION_REASONS:
            raise EvaluationError("a valid rejection_reason is required when decision is REJECT")

    result = json.loads(json.dumps(source.result))
    result["decision"] = decision
    result["evaluated_at"] = datetime.now(timezone.utc).isoformat()
    result["evaluator"] = {"type": "human", "actor": actor, "ruleset_version": source.ruleset_version}
    result["manual_review"] = {"source_evaluation_id": source.id, "reason": reason}
    result["final_recommendation"] = reason
    result["rejection_reason"] = (
        {"code": rejection_reason, "explanation": reason, "what_must_change": "Record new evidence and rerun evaluation."}
        if rejection_reason else None
    )
    evaluation = VulnerabilityEvaluation(
        program_id=source.program_id,
        observation_id=source.observation_id,
        hypothesis_id=source.hypothesis_id,
        finding_id=source.finding_id,
        report_draft_id=source.report_draft_id,
        supersedes_evaluation_id=source.id,
        review_inbox_id=source.review_inbox_id,
        phase=source.phase,
        decision=decision,
        rejection_reason=rejection_reason,
        confidence_score=source.confidence_score,
        exploitability_score=source.exploitability_score,
        business_impact_score=source.business_impact_score,
        submission_readiness_score=source.submission_readiness_score,
        report_quality_score=source.report_quality_score,
        duplicate_risk_score=source.duplicate_risk_score,
        na_risk_score=source.na_risk_score,
        subject_fingerprint=source.subject_fingerprint,
        evidence_fingerprint=source.evidence_fingerprint,
        policy_fingerprint=source.policy_fingerprint,
        draft_fingerprint=source.draft_fingerprint,
        ruleset_version=source.ruleset_version,
        evaluator_type="human",
        actor=actor,
        result=result,
    )
    db.session.add(evaluation)
    if source.review_inbox_id:
        inbox = db.session.get(InboxMessage, source.review_inbox_id)
        if inbox and inbox.status == "pending":
            inbox.status = "answered"
            inbox.answer = reason
            inbox.answered_at = datetime.now(timezone.utc)
    db.session.commit()
    return evaluation


ENFORCEMENT_MODES = {"off", "advisory", "validation", "submission", "full"}


def enforcement_mode():
    """Rollout control (slice 7). `full` (default) blocks both gates; `validation` /
    `submission` enable one gate at a time; `advisory` / `off` block neither so
    enforcement can be rolled back without deleting evaluation history."""
    from flask import current_app, has_app_context
    if not has_app_context():
        return "full"
    mode = (current_app.config.get("EVALUATION_ENFORCEMENT") or "full").lower()
    return mode if mode in ENFORCEMENT_MODES else "full"


def validation_gate_enforced():
    return enforcement_mode() in {"validation", "full"}


def submission_gate_enforced():
    return enforcement_mode() in {"submission", "full"}


def hypothesis_promotion_problem(hypothesis):
    if not validation_gate_enforced():
        return None
    evaluation = latest_evaluation(hypothesis, "validation", current_only=True)
    if evaluation and evaluation.decision == "APPROVE":
        return None
    return {
        "error": {
            "code": "EVALUATION_REQUIRED",
            "message": "Hypothesis promotion requires a current APPROVE validation evaluation.",
            "fix": f"Run: bb evaluation run --hypothesis {hypothesis.id} --phase validation --facts-file <path>",
            "transient": False,
        },
        "required_decision": "APPROVE",
        "current_evaluation": evaluation.to_summary(evaluation_is_stale(evaluation)) if evaluation else None,
    }


def finding_transition_problem(finding, new_status, draft=None):
    if finding.status == "rewarded" and new_status != "rewarded":
        return {"error": {"code": "TERMINAL_FINDING", "message": "Rewarded findings are immutable.", "fix": "Add a note instead of changing lifecycle status.", "transient": False}}
    if new_status != "confirmed":
        return None
    if not submission_gate_enforced():
        return None
    evaluation = latest_evaluation(finding, "submission", current_only=True, draft=draft)
    if evaluation and evaluation.decision == "READY_FOR_SUBMISSION":
        return None
    return {
        "error": {
            "code": "EVALUATION_REQUIRED",
            "message": "Confirmation requires READY_FOR_SUBMISSION for the exact current report draft.",
            "fix": f"Create a report draft, then run: bb evaluation run --finding {finding.id} --draft <id> --phase submission --facts-file <path>",
            "transient": False,
        },
        "required_decision": "READY_FOR_SUBMISSION",
        "current_evaluation": evaluation.to_summary(evaluation_is_stale(evaluation)) if evaluation else None,
    }
