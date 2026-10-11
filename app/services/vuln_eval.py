"""Authoritative autonomous vulnerability evaluation and lifecycle service.

Provider adapters submit records here; they do not make lifecycle decisions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from fnmatch import fnmatchcase
import hashlib
import ipaddress
import json
import re
from urllib.parse import urlsplit, urlunsplit

from .. import db
from ..models import (
    Asset, EVIDENCE_PROFILES, EvaluationTestRun, Finding, RemediationRecord, ReportDraft,
    RetestRecord, TargetContext, VulnerabilityEvaluation, VulnerabilityLifecycleEvent,
)


RULESET_VERSION = "vuln-eval-2"
EVALUATOR_VERSION = "vuln-eval-core/2"
MANIFEST_VERSION = "2.0"
LIFECYCLE_VERSION = "vuln-lifecycle-2"
EVIDENCE_PROFILE_VERSION = "evidence-profiles-2"
SCHEMA_VERSION = "2.0"
MAX_VALIDATION_REPAIRS = 1
MAX_REPORT_REPAIRS = 1
MAX_ADVERSARIAL_PASSES = 1
MAX_CHAIN_DEPTH = 2
MAX_CHAIN_EXPANSIONS = 4

STATE_GRAPH = {
    "DRAFT": {"SUBMITTED"},
    "SUBMITTED": {"UNDER_REVIEW"},
    "UNDER_REVIEW": {"OUT_OF_SCOPE", "DUPLICATE", "INFORMATIVE", "NOT_APPLICABLE", "TRIAGED"},
    "OUT_OF_SCOPE": {"UNDER_REVIEW"},
    "DUPLICATE": {"UNDER_REVIEW"},
    "INFORMATIVE": {"UNDER_REVIEW"},
    "NOT_APPLICABLE": {"UNDER_REVIEW"},
    "TRIAGED": {"UNDER_REVIEW", "REMEDIATION"},
    "REMEDIATION": {"RETEST"},
    "RETEST": {"REOPENED", "RESOLVED"},
    "REOPENED": {"REMEDIATION", "UNDER_REVIEW"},
}

DECISION_STATE = {
    "OUT_OF_SCOPE": "OUT_OF_SCOPE", "DUPLICATE": "DUPLICATE",
    "INFORMATIVE": "INFORMATIVE", "NOT_APPLICABLE": "NOT_APPLICABLE",
    "TRIAGED": "TRIAGED",
}

LEGACY_STATUS_BY_STATE = {
    "DRAFT": "discovered", "SUBMITTED": "debugging", "UNDER_REVIEW": "debugging",
    "TRIAGED": "confirmed", "DUPLICATE": "duplicate", "OUT_OF_SCOPE": "n/a",
    "INFORMATIVE": "n/a", "NOT_APPLICABLE": "n/a", "REOPENED": "debugging",
    "RESOLVED": "confirmed",
}
INITIAL_STATE_BY_STATUS = {
    "debugging": "UNDER_REVIEW", "confirmed": "TRIAGED", "reported": "TRIAGED",
    "rewarded": "RESOLVED", "duplicate": "DUPLICATE", "denied": "NOT_APPLICABLE",
    "n/a": "NOT_APPLICABLE",
}

DECISION_CODES = (
    "POLICY_REJECT", "OUT_OF_SCOPE", "DUPLICATE", "NOT_REPRODUCIBLE",
    "NO_SECURITY_BOUNDARY", "NO_SECURITY_IMPACT", "BENIGN_BEHAVIOR",
    "UNREALISTIC_PRECONDITION", "TEST_ARTIFACT", "INSUFFICIENT_EVIDENCE",
    "AMBIGUOUS_SCOPE", "AMBIGUOUS_POLICY", "UNSAFE_TO_VALIDATE", "ENVIRONMENT_UNAVAILABLE",
    "UNSUPPORTED_SEVERITY_CLAIM", "VALIDATED",
)
ASSET_TYPES = (
    "DOMAIN", "WILDCARD_DOMAIN", "URL", "CIDR", "IP", "ANDROID_PACKAGE",
    "IOS_BUNDLE", "SOURCE_REPOSITORY", "EXECUTABLE", "HARDWARE", "OTHER",
)
PLACEHOLDER_RE = re.compile(
    r"(?i)(?:\b(?:todo|tbd|lorem ipsum|fill (?:this|me) in|insert logic here)\b|<[^>]+>)"
)
EXACT_PLACEHOLDERS = {"test", "n/a", "na", "issue exists", "foo", "placeholder"}
VOLATILE_HTTP_KEYS = {
    "date", "x-request-id", "request-id", "traceparent", "tracestate", "x-trace-id",
    "csrf", "csrf_token", "nonce", "timestamp", "generated_at",
}

# The literal evidence gate `_profile_result` checks per profile — also the single
# source `capability_manifest()` exposes as `profile_requirements`, so the manifest
# can never drift from the actual gate. `run_kinds` are `bb_record_test_run`
# `run_kind` values; `facts` are `record.facts.<name>` keys a PASS-outcome run must
# set (truthy, non-empty-string) before `_derived_facts` turns them into DERIVED facts.
REQUIRED_RUN_KINDS = {
    "HTTP_DIFFERENTIAL": {"baseline", "modified", "negative_control"},
    "AUTHORIZATION": {"owner_control", "unauthorized_attempt", "negative_control"},
    "PASSIVE_EXPOSURE": {"exposure_observation"},
    "CLIENT_SIDE": {"runtime_execution", "negative_control"},
    "MOBILE": {"mobile_execution", "negative_control"},
    "BINARY": {"binary_execution", "negative_control"},
    "SOURCE_CODE": {"source_trace", "negative_control"},
}
REQUIRED_FACTS = {
    "HTTP_DIFFERENTIAL": {"meaningful_delta", "attacker_controlled", "negative_control_valid",
                          "security_boundary", "protected_object", "realistic_preconditions",
                          "security_consequence", "false_positive_challenge_passed"},
    "AUTHORIZATION": {"distinct_principals", "resource_owner", "unauthorized_access",
                      "same_resource", "shared_permission_ruled_out", "negative_control_valid",
                      "security_boundary", "protected_object", "realistic_preconditions",
                      "security_consequence", "false_positive_challenge_passed"},
    "PASSIVE_EXPOSURE": {"attacker_reachable", "sensitive_exposure", "access_requirements_known",
                         "security_boundary", "protected_object", "realistic_preconditions",
                         "security_consequence", "false_positive_challenge_passed"},
    "CLIENT_SIDE": {"runtime_executed", "client_constraint_satisfied", "attacker_controlled",
                    "negative_control_valid", "security_boundary", "protected_object",
                    "realistic_preconditions", "security_consequence", "false_positive_challenge_passed"},
    "MOBILE": {"build_hash", "package_id", "version", "device_os", "clean_state_reproduction",
               "negative_control_valid", "security_boundary", "protected_object",
               "realistic_preconditions", "security_consequence", "false_positive_challenge_passed"},
    "BINARY": {"binary_hash", "version", "environment", "reproducer_input_hash", "same_input",
               "same_security_effect", "negative_control_valid", "security_boundary", "protected_object",
               "realistic_preconditions", "security_consequence", "false_positive_challenge_passed"},
    "SOURCE_CODE": {"repository", "repo_commit", "file_line", "source_sink_path", "reachable_path",
                    "runtime_reproduced_or_allowed", "negative_control_valid", "security_boundary",
                    "protected_object", "realistic_preconditions", "security_consequence",
                    "false_positive_challenge_passed"},
}


class EvaluationV2Error(ValueError):
    def __init__(self, message, code="INVALID_EVALUATION", details=None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest(value):
    return "sha256:" + hashlib.sha256(canonical_json(value).encode()).hexdigest()


def capability_manifest():
    return {
        "manifest_version": MANIFEST_VERSION,
        "schema_version": SCHEMA_VERSION,
        "lifecycle_version": LIFECYCLE_VERSION,
        "evidence_profile_version": EVIDENCE_PROFILE_VERSION,
        "ruleset_version": RULESET_VERSION,
        "evaluator_version": EVALUATOR_VERSION,
        "states": list(STATE_GRAPH) + ["RESOLVED"],
        "transition_graph": {state: sorted(targets) for state, targets in STATE_GRAPH.items()},
        "decision_codes": list(DECISION_CODES),
        "asset_types": list(ASSET_TYPES),
        "profiles": EVIDENCE_PROFILES,
        "profile_requirements": {
            profile: {
                "run_kinds": sorted(REQUIRED_RUN_KINDS[profile]),
                "facts": sorted(REQUIRED_FACTS[profile]),
            }
            for profile in EVIDENCE_PROFILES
        },
        "provenance": ["ASSERTED", "OBSERVED", "DERIVED", "CORROBORATED"],
        "limits": {"validation_repairs": 1, "report_repairs": 1, "adversarial_passes": 1,
                   "chain_depth": MAX_CHAIN_DEPTH, "chain_expansions": MAX_CHAIN_EXPANSIONS},
    }


def _check_versions(data):
    expected = {
        "manifest_version": MANIFEST_VERSION,
        "schema_version": SCHEMA_VERSION,
        "ruleset_version": RULESET_VERSION,
        "lifecycle_version": LIFECYCLE_VERSION,
        "evidence_profile_version": EVIDENCE_PROFILE_VERSION,
    }
    mismatches = {
        name: {"expected": value, "received": data[name]}
        for name, value in expected.items()
        if data.get(name) not in (None, value)
    }
    if mismatches:
        raise EvaluationV2Error(
            "incompatible vulnerability-evaluation contract version",
            "INCOMPATIBLE_EVALUATION_VERSION",
            mismatches,
        )


def _event(finding, event_type, reason_code, actor, origin, before=None, after=None,
           evaluation=None, extra=None):
    report_hash = evaluation.report_draft.content_hash if evaluation and evaluation.report_draft else None
    snapshot = {
        "subject_hash": digest({"id": finding.id, "title": finding.title, "target": finding.target}),
        "evidence_hash": digest([run.record_hash for run in finding.test_runs]),
        "policy_hash": _policy_hash(finding),
        "before": before, "after": after, "extra": extra or {},
        "decision": evaluation.decision if evaluation else None,
        "report_hash": report_hash,
        "severity_before": (extra or {}).get("before") if event_type == "SEVERITY_ADJUSTED" else finding.severity,
        "severity_after": (extra or {}).get("after") if event_type == "SEVERITY_ADJUSTED" else finding.severity,
        "actor_type": "human" if actor == "manual" else "provider",
        "actor_id": actor,
        "ruleset_version": RULESET_VERSION, "evaluator_version": EVALUATOR_VERSION,
        "lifecycle_version": LIFECYCLE_VERSION,
        "evidence_profile_version": EVIDENCE_PROFILE_VERSION,
    }
    row = VulnerabilityLifecycleEvent(
        finding_id=finding.id, event_type=event_type, from_state=before, to_state=after,
        reason_code=reason_code, evaluation_id=evaluation.id if evaluation else None,
        actor=actor, origin=origin, snapshot=snapshot,
        event_hash=digest({"finding_id": finding.id, "event_type": event_type,
                           "reason_code": reason_code, "actor": actor, "origin": origin,
                           "snapshot": snapshot, "at": datetime.now(timezone.utc).isoformat()}),
    )
    db.session.add(row)
    return row


def _activity(finding, event_type, reason_code, actor, origin, evaluation=None, extra=None):
    return _event(finding, event_type, reason_code, actor, origin,
                  evaluation=evaluation, extra=extra)


def transition(finding, to_state, reason_code, actor="manual", origin="api", evaluation=None,
               extra=None, commit=True):
    current = finding.lifecycle_state or "DRAFT"
    if to_state not in STATE_GRAPH.get(current, set()):
        raise EvaluationV2Error(
            f"invalid lifecycle transition {current} -> {to_state}", "INVALID_TRANSITION",
            {"from": current, "to": to_state, "allowed": sorted(STATE_GRAPH.get(current, set()))},
        )
    if to_state in DECISION_STATE.values():
        if not evaluation or evaluation.ruleset_version != RULESET_VERSION:
            raise EvaluationV2Error("a current v2 evaluation is required", "EVALUATION_REQUIRED")
        from .evaluation import evaluation_is_stale
        if evaluation.finding_id != finding.id or evaluation_is_stale(evaluation):
            raise EvaluationV2Error("the supplied evaluation is stale or belongs to another finding",
                                    "STALE_EVALUATION")
        expected = DECISION_STATE.get(evaluation.decision)
        if expected != to_state:
            raise EvaluationV2Error(
                f"evaluation decision {evaluation.decision} cannot enter {to_state}",
                "DECISION_MISMATCH",
            )
    finding.lifecycle_state = to_state
    if to_state in LEGACY_STATUS_BY_STATE:
        finding.status = LEGACY_STATUS_BY_STATE[to_state]
    row = _event(finding, "STATE_TRANSITION", reason_code, actor, origin, current, to_state,
                 evaluation, extra)
    activity_types = {
        "SUBMITTED": "REPORT_SUBMITTED", "UNDER_REVIEW": "VALIDATION_STARTED",
        "REMEDIATION": "REMEDIATION_STARTED", "RETEST": "RETEST_STARTED",
        "REOPENED": "REPORT_REOPENED", "RESOLVED": "REPORT_RESOLVED",
    }
    if to_state in activity_types:
        _activity(finding, activity_types[to_state], reason_code, actor, origin,
                  evaluation=evaluation, extra=extra)
    if commit:
        db.session.commit()
    return row


def apply_legacy_status(finding, status, actor="manual", origin="api", commit=True):
    """Compatibility adapter: old status writes still pass the v2 choke point."""
    if status == finding.status:
        return None
    if status == "debugging":
        if finding.lifecycle_state == "DRAFT":
            transition(finding, "SUBMITTED", "LEGACY_REVIEW_REQUEST", actor, origin, commit=False)
        if finding.lifecycle_state in {
                "SUBMITTED", "OUT_OF_SCOPE", "DUPLICATE", "INFORMATIVE",
                "NOT_APPLICABLE", "TRIAGED", "REOPENED"}:
            transition(finding, "UNDER_REVIEW", "LEGACY_REVIEW_REQUEST", actor, origin, commit=False)
    elif status == "discovered":
        if finding.lifecycle_state != "DRAFT":
            raise EvaluationV2Error("evaluated findings cannot return to DRAFT", "INVALID_TRANSITION")
    elif status == "confirmed":
        if finding.lifecycle_state not in {"TRIAGED", "RESOLVED"}:
            raise EvaluationV2Error("confirmed requires a current TRIAGED v2 evaluation", "EVALUATION_REQUIRED")
    elif status in {"duplicate", "n/a"}:
        allowed = {"duplicate": {"DUPLICATE"}, "n/a": {"OUT_OF_SCOPE", "INFORMATIVE", "NOT_APPLICABLE"}}[status]
        if finding.lifecycle_state not in allowed:
            raise EvaluationV2Error(f"{status} requires an equivalent v2 evaluation decision", "EVALUATION_REQUIRED")
    elif status in {"reported", "rewarded", "denied"}:
        if finding.lifecycle_state not in {"TRIAGED", "REMEDIATION", "RETEST", "REOPENED", "RESOLVED"}:
            raise EvaluationV2Error("platform outcomes require a triaged finding", "EVALUATION_REQUIRED")
        finding.platform_status = status
        if status == "reported":
            finding.submitted_at = datetime.now(timezone.utc)
        if status == "rewarded":
            finding.awarded_at = datetime.now(timezone.utc)
        _event(finding, "PLATFORM_OUTCOME_RECORDED", "LEGACY_PLATFORM_STATUS", actor, origin,
               extra={"platform_status": status})
    finding.status = status
    if commit:
        db.session.commit()


def reconcile_legacy_state(finding, actor="system", origin="evaluator"):
    """Repair pre-v2 rows whose lifecycle column still has its default value."""
    expected = INITIAL_STATE_BY_STATUS.get(finding.status)
    if finding.lifecycle_state != "DRAFT" or not expected:
        return False
    before = finding.lifecycle_state
    finding.lifecycle_state = expected
    if finding.status in {"reported", "rewarded", "denied"} and not finding.platform_status:
        finding.platform_status = finding.status
    _event(finding, "STATE_TRANSITION", "LEGACY_STATE_RECONCILED", actor, origin,
           before, expected, extra={"database_status": finding.status})
    return True


def activity_feed(finding, limit=30):
    """User-facing lifecycle history without duplicate internal transition chatter."""
    duplicate_transition_events = {
        "REPORT_SUBMITTED", "VALIDATION_STARTED", "REMEDIATION_STARTED", "RETEST_STARTED",
        "REPORT_REOPENED", "REPORT_RESOLVED",
    }
    events = sorted(finding.lifecycle_events, key=lambda event: event.id, reverse=True)
    return [event.to_dict() for event in events if event.event_type not in duplicate_transition_events][:limit]


def record_platform_outcome(finding, data):
    actor, origin = data.get("actor") or "manual", data.get("origin") or "api"
    before = {"external_report_id": finding.external_report_id, "platform_url": finding.platform_url,
              "status": finding.platform_status, "bounty_amount": finding.bounty_amount,
              "currency": finding.bounty_currency}
    for field in ("external_report_id", "platform_url", "platform_status", "bounty_currency"):
        if field in data:
            setattr(finding, field, str(data[field]).strip() or None)
    if "bounty_amount" in data:
        try:
            amount = float(data["bounty_amount"])
        except (TypeError, ValueError) as exc:
            raise EvaluationV2Error("bounty_amount must be a non-negative number", "INVALID_PLATFORM_OUTCOME") from exc
        if amount < 0:
            raise EvaluationV2Error("bounty_amount must be a non-negative number", "INVALID_PLATFORM_OUTCOME")
        finding.bounty_amount = amount
    for field in ("submitted_at", "awarded_at"):
        if field in data:
            try:
                setattr(finding, field, datetime.fromisoformat(str(data[field]).replace("Z", "+00:00")))
            except ValueError as exc:
                raise EvaluationV2Error(f"{field} must be ISO-8601", "INVALID_PLATFORM_OUTCOME") from exc
    after = {"external_report_id": finding.external_report_id, "platform_url": finding.platform_url,
             "status": finding.platform_status, "bounty_amount": finding.bounty_amount,
             "currency": finding.bounty_currency}
    row = _event(finding, "PLATFORM_OUTCOME_RECORDED", "PLATFORM_OUTCOME_UPDATED",
                 actor, origin, extra={"before": before, "after": after})
    db.session.commit()
    return row


def record_test_run(finding, data):
    _check_versions(data)
    profile = str(data.get("profile") or infer_profile(finding, data)).upper()
    if profile not in EVIDENCE_PROFILES:
        raise EvaluationV2Error(f"profile must be one of {EVIDENCE_PROFILES}", "INVALID_PROFILE")
    run_kind = str(data.get("run_kind") or "").strip()
    outcome = str(data.get("outcome") or "").strip().upper()
    record = data.get("record")
    if not run_kind or outcome not in {"PASS", "FAIL", "BLOCKED"} or not isinstance(record, dict):
        raise EvaluationV2Error("run_kind, PASS|FAIL|BLOCKED outcome, and record object are required", "INVALID_TEST_RUN")
    refs = record.get("evidence_refs") or []
    facts = record.get("facts") or {}
    if not isinstance(refs, list) or not isinstance(facts, dict):
        raise EvaluationV2Error("record.evidence_refs must be a list and record.facts must be an object",
                                "INVALID_TEST_RUN")
    artifact_ids = []
    for ref in refs:
        match = re.fullmatch(r"artifact:(\d+)", str(ref))
        if match:
            artifact_ids.append(int(match.group(1)))
    owned_rows = {row.id: row for row in finding.artifacts}
    if finding.hypothesis:
        owned_rows.update({row.id: row for row in finding.hypothesis.artifacts})
        if finding.hypothesis.observation:
            owned_rows.update({row.id: row for row in finding.hypothesis.observation.artifacts})
    if not artifact_ids or not set(artifact_ids).issubset(owned_rows):
        raise EvaluationV2Error(
            "each TestRun must cite at least one owned immutable artifact:<id>",
            "EVIDENCE_REFERENCE_REQUIRED",
            {"owned_artifact_ids": sorted(owned_rows)},
        )
    from .evaluation import _artifact_digest
    corrupt = [artifact_id for artifact_id in artifact_ids
               if not _artifact_digest(owned_rows[artifact_id])
               or (owned_rows[artifact_id].sha256
                   and _artifact_digest(owned_rows[artifact_id]) != owned_rows[artifact_id].sha256)]
    if corrupt:
        raise EvaluationV2Error("referenced evidence failed integrity validation",
                                "TEST_ARTIFACT", {"artifact_ids": corrupt})

    normalized = dict(record)
    normalized.update({
        "program_id": finding.program_id,
        "asset": finding.target,
        "evidence_profile": profile,
        "principal_ref": data.get("principal_label"),
        "session_ref": normalized.get("session_ref"),
        "environment_fingerprint": normalized.get("environment_fingerprint") or digest({
            "asset": finding.target,
            "profile": profile,
            "principal": data.get("principal_label"),
            "session": normalized.get("session_ref"),
            "environment": normalized.get("environment"),
        }),
        "precondition_hash": normalized.get("precondition_hash") or digest(normalized.get("preconditions") or []),
        "input_artifact_refs": normalized.get("input_artifact_refs") or list(refs),
        "output_artifact_refs": normalized.get("output_artifact_refs") or list(refs),
        "result": outcome,
        "observed_effect": normalized.get("observed_effect") or (normalized.get("facts") or {}).get("security_consequence"),
        "side_effects": (list(normalized.get("side_effects") or [])
                         if isinstance(normalized.get("side_effects") or [], list) else []),
        "evaluator_version": EVALUATOR_VERSION,
        "successful": outcome == "PASS",
        "success_classification": "successful" if outcome == "PASS" else outcome.lower(),
    })
    row = EvaluationTestRun(
        finding_id=finding.id, profile=profile, run_kind=run_kind,
        outcome=outcome, principal_label=data.get("principal_label"), record=normalized,
        record_hash=digest({"profile": profile, "run_kind": run_kind, "outcome": outcome,
                            "principal_label": data.get("principal_label"), "record": normalized}),
        actor=data.get("actor") or "manual",
    )
    db.session.add(row)
    db.session.flush()
    _event(finding, "TEST_RUN_RECORDED", "OBSERVED_EXECUTION", row.actor,
           data.get("origin") or "api", extra={"test_run_id": row.id, "record_hash": row.record_hash})
    db.session.commit()
    return row


def infer_profile(finding, data=None):
    field = (finding.field or "web").lower()
    if field == "mobile":
        return "MOBILE"
    if field == "binary":
        return "BINARY"
    if field == "source_code":
        return "SOURCE_CODE"
    text = " ".join([finding.title or "", finding.cwe or "", finding.description or "",
                     str((data or {}).get("vulnerability_class") or "")]).lower()
    if any(word in text for word in ("idor", "bola", "authorization", "access control", "privilege")):
        return "AUTHORIZATION"
    if any(word in text for word in ("dom xss", "client-side", "postmessage", "cors", "clickjack")):
        return "CLIENT_SIDE"
    if any(word in text for word in ("exposure", "disclosure", "secret", "backup", "directory listing")):
        return "PASSIVE_EXPOSURE"
    requested = str((data or {}).get("profile") or "").upper()
    return requested if requested in {"HTTP_DIFFERENTIAL", "AUTHORIZATION", "PASSIVE_EXPOSURE", "CLIENT_SIDE"} else "HTTP_DIFFERENTIAL"


def _scope_rules(finding):
    context = TargetContext.query.filter_by(program_id=finding.program_id).first()
    policy = context.data.get("policy", {}) if context else {}
    configured = policy.get("scope_rules") or (context.data.get("scope_rules") if context else None)
    if isinstance(configured, list):
        return [rule for rule in configured if isinstance(rule, dict)]
    program = finding.program
    rules = []
    for disposition, value in (("include", program.scope_in if program else ""),
                               ("exclude", program.scope_out if program else "")):
        for line in re.split(r"[,\n\r]+", value or ""):
            target = line.strip()
            if target:
                rules.append({"disposition": disposition, "type": _scope_type(target), "value": target})
    return rules


def _scope_type(value):
    value = str(value or "").strip()
    if "://" in value:
        return "URL"
    if "/" in value:
        try:
            ipaddress.ip_network(value, strict=False)
            return "CIDR"
        except ValueError:
            return "DOMAIN"
    try:
        ipaddress.ip_address(value)
        return "IP"
    except ValueError:
        value = value.rstrip(".")
    if value.startswith("*."):
        return "WILDCARD_DOMAIN"
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+){2,}", value) and "/" not in value:
        return "ANDROID_PACKAGE" if value.split(".")[0].lower() in {"com", "org", "io", "app"} else "DOMAIN"
    return "DOMAIN"


def _canonical_asset(value, kind):
    text = str(value or "").strip()
    if kind == "URL":
        parsed = urlsplit(text)
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/") or "/",
                           parsed.query, ""))
    if kind in {"DOMAIN", "WILDCARD_DOMAIN", "ANDROID_PACKAGE", "IOS_BUNDLE"}:
        return text.lower().rstrip(".")
    if kind == "CIDR":
        try:
            return str(ipaddress.ip_network(text, strict=False))
        except ValueError:
            return text
    if kind == "IP":
        try:
            return str(ipaddress.ip_address(text))
        except ValueError:
            return text
    return text


def _finding_asset_type(finding):
    asset = db.session.get(Asset, finding.asset_id) if finding.asset_id else None
    if asset:
        mapped = {
            "domain": "DOMAIN", "subdomain": "DOMAIN", "api_host": "DOMAIN",
            "mobile_app": "ANDROID_PACKAGE" if (finding.target or "").count(".") >= 2 else "IOS_BUNDLE",
            "binary": "EXECUTABLE", "source_repo": "SOURCE_REPOSITORY", "repo": "SOURCE_REPOSITORY",
            "other": "OTHER",
        }
        return mapped.get(asset.kind, "OTHER")
    return _scope_type(finding.target)


def _scope_match(target, rule):
    if not isinstance(rule, dict):
        return False
    raw_kind = str(rule.get("type") or _scope_type(rule.get("value"))).upper()
    aliases = {"SUBDOMAIN": "DOMAIN", "REPO": "SOURCE_REPOSITORY", "MOBILE_APP": "ANDROID_PACKAGE",
               "BINARY": "EXECUTABLE", "API_HOST": "DOMAIN"}
    kind = aliases.get(raw_kind, raw_kind)
    pattern = _canonical_asset(rule.get("value"), kind)
    value = _canonical_asset(target, kind)
    if not pattern:
        return False
    if kind == "URL":
        return fnmatchcase(value.rstrip("/"), pattern.rstrip("/")) if "*" in pattern else value.rstrip("/") == pattern.rstrip("/")
    if kind in {"DOMAIN", "WILDCARD_DOMAIN"}:
        host = (urlsplit(value).hostname or value.split("/")[0]).rstrip(".")
        if pattern.startswith("*."):
            suffix = pattern[2:].rstrip(".")
            return host != suffix and host.endswith("." + suffix)
        return host == pattern.rstrip(".")
    if kind == "CIDR":
        try:
            candidate = urlsplit(str(target)).hostname or str(target).strip()
            return ipaddress.ip_address(candidate) in ipaddress.ip_network(pattern, strict=False)
        except ValueError:
            return False
    if kind == "IP":
        try:
            return ipaddress.ip_address(value) == ipaddress.ip_address(pattern)
        except ValueError:
            return False
    return fnmatchcase(value, pattern) if "*" in pattern else value == pattern


def evaluate_scope(finding):
    rules = _scope_rules(finding)
    exclusions = [rule for rule in rules if str(rule.get("disposition")).lower() == "exclude"
                  and _scope_match(finding.target, rule)]
    inclusions = [rule for rule in rules if str(rule.get("disposition")).lower() == "include"
                  and _scope_match(finding.target, rule)]
    if exclusions:
        return "OUT_OF_SCOPE", exclusions
    if inclusions:
        return "IN_SCOPE", inclusions
    context = TargetContext.query.filter_by(program_id=finding.program_id).first()
    policy = context.data.get("policy", {}) if context else {}
    asset = db.session.get(Asset, finding.asset_id) if finding.asset_id else None
    if policy.get("open_scope") is True and asset and asset.active:
        if _scope_match(finding.target, {"type": _finding_asset_type(finding), "value": asset.identifier}):
            return "IN_SCOPE", [{"disposition": "include", "type": _finding_asset_type(finding),
                                 "value": asset.identifier, "source": "verified_open_scope_asset"}]
    return "AMBIGUOUS", []


def _policy_hash(finding):
    context = TargetContext.query.filter_by(program_id=finding.program_id).first()
    program = finding.program
    return digest({"scope_in": program.scope_in if program else "", "scope_out": program.scope_out if program else "",
                   "context": context.data if context else {}})


def evaluate_policy(finding, vulnerability_class, testing_method):
    context = TargetContext.query.filter_by(program_id=finding.program_id).first()
    policy = context.data.get("policy", {}) if context else {}
    normalized_class = str(vulnerability_class or "").strip().lower()
    normalized_method = str(testing_method or "").strip().lower()
    def values(key):
        value = policy.get(key) or []
        return [value] if isinstance(value, str) else value

    excluded_classes = {
        str(value).strip().lower()
        for key in ("excluded_vulnerability_classes", "vulnerability_exclusions")
        for value in values(key)
    }
    excluded_methods = {str(value).strip().lower()
                        for key in ("testing_method_exclusions", "forbidden_test_methods")
                        for value in values(key)}
    if normalized_class and normalized_class in excluded_classes:
        return "EXCLUDED", "POLICY_VULNERABILITY_EXCLUDED"
    if normalized_method and normalized_method in excluded_methods:
        return "EXCLUDED", "POLICY_TEST_METHOD_EXCLUDED"
    allowed_methods = {str(value).strip().lower() for value in values("allowed_test_methods")}
    if allowed_methods and not normalized_method:
        return "AMBIGUOUS", "AMBIGUOUS_POLICY"
    if allowed_methods and normalized_method not in allowed_methods:
        return "EXCLUDED", "POLICY_TEST_METHOD_EXCLUDED"
    return "ELIGIBLE", "POLICY_ELIGIBLE"


def _derived_facts(runs):
    observed = {}
    evidence_refs = set()
    for run in runs:
        if run.outcome != "PASS":
            continue
        evidence_refs.add(f"test-run:{run.id}")
        refs = run.record.get("evidence_refs", [])
        evidence_refs.update(str(ref) for ref in refs)
        for key, value in (run.record.get("facts") or {}).items():
            observed.setdefault(key, []).append((value, run.id, tuple(sorted(map(str, refs)))))
    facts = []
    created_at = datetime.now(timezone.utc).isoformat()
    for key, values in observed.items():
        identical = all(value == values[0][0] for value, _, _ in values)
        independent = len({refs for _, _, refs in values}) > 1
        source_refs = [f"test-run:{run_id}" for _, run_id, _ in values]
        artifact_refs = sorted({ref for _, _, refs in values for ref in refs})
        facts.append({"name": key, "value": values[0][0] if identical else None,
                      "provenance": "CORROBORATED" if len(values) > 1 and identical and independent else "DERIVED",
                      "evidence_refs": source_refs + artifact_refs,
                      "source_refs": source_refs, "derived_by": EVALUATOR_VERSION,
                      "created_at": created_at, "ruleset_version": RULESET_VERSION,
                      "conflicted": not identical})
    return {fact["name"]: fact for fact in facts}, sorted(evidence_refs), facts


def _normalize_http(value):
    if isinstance(value, dict):
        return {str(key).lower(): _normalize_http(item) for key, item in sorted(value.items())
                if str(key).lower() not in VOLATILE_HTTP_KEYS}
    if isinstance(value, list):
        return [_normalize_http(item) for item in value]
    return value


def _http_delta_proven(runs):
    baseline = next((run.record.get("http") for run in runs
                     if run.run_kind == "baseline" and run.outcome == "PASS" and hasattr(run, "record")), None)
    modified = next((run.record.get("http") for run in runs
                     if run.run_kind == "modified" and run.outcome == "PASS" and hasattr(run, "record")), None)
    return baseline is not None and modified is not None and _normalize_http(baseline) != _normalize_http(modified)


def _profile_result(profile, runs, facts):
    kinds = {run.run_kind for run in runs if run.outcome == "PASS"}
    missing = []
    required_kinds = REQUIRED_RUN_KINDS[profile]
    missing.extend(f"test_run:{kind}" for kind in sorted(required_kinds - kinds))
    required_facts = set(REQUIRED_FACTS[profile])
    if profile == "HTTP_DIFFERENTIAL" and _http_delta_proven(runs):
        required_facts.discard("meaningful_delta")
    for name in sorted(required_facts):
        if name not in facts or facts[name]["value"] in (False, None, ""):
            missing.append(f"derived_fact:{name}")
    if profile == "AUTHORIZATION":
        principals = {run.principal_label for run in runs if run.principal_label}
        if len(principals) < 2:
            missing.append("distinct_principal_labels")
        if facts.get("shared_permission") and facts["shared_permission"]["value"] is True:
            missing.append("shared_permission_false_idor")
    if profile == "BINARY" and len([run for run in runs if run.run_kind == "binary_execution" and run.outcome == "PASS"]) < 2:
        missing.append("repeatable_binary_execution")
    return not missing, missing


def _impact_assessment(facts):
    values = {name: (facts.get(name) or {}).get("value")
              for name in ("actor", "security_boundary", "protected_object", "security_consequence",
                           "realistic_preconditions")}
    blockers = []
    if not values["security_boundary"]:
        blockers.append("NO_SECURITY_BOUNDARY")
    if not values["security_consequence"] or not values["protected_object"]:
        blockers.append("NO_SECURITY_IMPACT")
    if values["realistic_preconditions"] is not True:
        blockers.append("UNREALISTIC_PRECONDITION")
    return {**values, "proven": not blockers, "blockers": blockers}


def _placeholder(value):
    return isinstance(value, str) and (
        value.strip().lower() in EXACT_PLACEHOLDERS or PLACEHOLDER_RE.search(value)
    )


def validate_report(draft, calculated_severity=None, canonical_target=None):
    if not draft:
        return False, ["report_draft"]
    body = draft.canonical
    required = ("title", "vulnerability_class", "cwe", "canonical_asset", "feature_context",
                "endpoint_location", "method_trigger", "attacker_model", "prerequisites", "reproduction_steps",
                "expected_behavior", "actual_behavior", "technical_impact", "business_impact",
                "severity", "evidence_refs", "test_run_refs", "remediation")
    missing = [name for name in required if body.get(name) in (None, "", [], {})]
    for name in required:
        value = body.get(name)
        if _placeholder(value):
            missing.append(f"placeholder:{name}")
        if isinstance(value, list) and any(_placeholder(item) for item in value):
            missing.append(f"placeholder:{name}")
    for name in ("title", "feature_context", "attacker_model", "expected_behavior",
                 "actual_behavior", "technical_impact", "remediation"):
        if isinstance(body.get(name), str) and len(body[name].strip()) < 8:
            missing.append(f"semantic:{name}")
    steps = body.get("reproduction_steps")
    if not isinstance(steps, list) or not all(
            isinstance(step, str) and len(step.strip()) >= 3 for step in steps or []):
        missing.append("semantic:reproduction_steps")
    prerequisites = body.get("prerequisites")
    if not isinstance(prerequisites, list) or not all(
            isinstance(item, str) and len(item.strip()) >= 3 for item in prerequisites or []):
        missing.append("semantic:prerequisites")
    if body.get("expected_behavior") == body.get("actual_behavior"):
        missing.append("semantic:expected_actual_differ")
    if canonical_target and _canonical_asset(body.get("canonical_asset"), _scope_type(canonical_target)) != _canonical_asset(canonical_target, _scope_type(canonical_target)):
        missing.append("semantic:canonical_asset_mismatch")
    return not missing, sorted(set(missing))


def _severity(data, evidence_refs):
    severity = data.get("severity") or {}
    if not isinstance(severity, dict):
        return None, ["severity"]
    claimed_vector = severity.get("vector")
    metrics = severity.get("metrics") or {}
    if not isinstance(metrics, dict):
        return None, ["severity_metrics"]
    required = {"AV", "AC", "PR", "UI", "S", "C", "I", "A"}
    problems = []
    vector_metrics = {}
    for metric in sorted(required):
        item = metrics.get(metric) or {}
        if not isinstance(item, dict):
            problems.append(f"severity_metric:{metric}")
            continue
        if not item.get("reason") or not item.get("evidence_refs"):
            problems.append(f"severity_metric:{metric}")
        elif not set(map(str, item["evidence_refs"])).issubset(set(evidence_refs)):
            problems.append(f"severity_evidence:{metric}")
        if item.get("value"):
            vector_metrics[metric] = str(item["value"]).upper()
        else:
            problems.append(f"severity_metric_value:{metric}")
    if set(vector_metrics) != required:
        return None, problems
    order = ("AV", "AC", "PR", "UI", "S", "C", "I", "A")
    vector = "CVSS:3.1/" + "/".join(f"{metric}:{vector_metrics[metric]}" for metric in order)
    from .evaluation import EvaluationError, calculate_cvss31
    try:
        score = calculate_cvss31(vector)
    except EvaluationError as exc:
        problems.append(f"severity_vector:{exc.code}")
        return None, problems
    label = "critical" if score >= 9 else "high" if score >= 7 else "medium" if score >= 4 else "low" if score else "informational"
    return {"vector": vector, "score": score, "label": label, "metrics": metrics,
            "claimed_vector": claimed_vector}, problems


def _duplicate(finding, data):
    supplied = data.get("root_cause") or {}
    root = {
        "weakness_class": supplied.get("weakness_class") or supplied.get("failure_mode"),
        "security_control": supplied.get("security_control") or supplied.get("component"),
        "root_cause": supplied.get("root_cause") or supplied.get("failure_mode"),
        "sink_or_boundary": supplied.get("sink_or_boundary") or supplied.get("security_boundary"),
        "affected_feature": supplied.get("affected_feature") or supplied.get("component"),
        "code_path": supplied.get("code_path"),
        "remediation_unit": supplied.get("remediation_unit") or supplied.get("remediation_key"),
    }
    needed = ("weakness_class", "security_control", "root_cause", "sink_or_boundary",
              "affected_feature", "remediation_unit")
    if not all(root.get(key) for key in needed):
        return None, root, "root_cause_fingerprint"
    signature = digest(root)
    from .evaluation import evaluation_is_stale
    seen = set()
    for row in VulnerabilityEvaluation.query.filter_by(program_id=finding.program_id).filter(
            VulnerabilityEvaluation.finding_id != finding.id).order_by(VulnerabilityEvaluation.id.desc()).all():
        if row.finding_id in seen:
            continue
        seen.add(row.finding_id)
        previous = row.result.get("root_cause") or {}
        if row.decision == "TRIAGED" and not evaluation_is_stale(row) and previous.get("signature") == signature:
            return row.finding_id, {**root, "signature": signature}, None
    return None, {**root, "signature": signature}, None


def _chain_candidates(data, evidence_refs):
    accepted = []
    problems = []
    candidates = data.get("chain_candidates") or []
    if not isinstance(candidates, list):
        return [], ["chain_candidates"]
    for index, candidate in enumerate(candidates[:MAX_CHAIN_EXPANSIONS]):
        if not isinstance(candidate, dict):
            problems.append(f"chain_candidate:{index}")
            continue
        required = ("source_finding", "proposed_next_primitive", "expected_material_impact_gain",
                    "policy_allowed", "safe_to_test", "stop_condition", "evidence_refs")
        if any(candidate.get(name) in (None, "", []) for name in required):
            problems.append(f"chain_candidate:{index}")
            continue
        try:
            depth = int(candidate.get("depth", 1))
        except (TypeError, ValueError):
            problems.append(f"chain_candidate:{index}")
            continue
        if depth < 1 or depth > MAX_CHAIN_DEPTH or candidate["policy_allowed"] is not True or candidate["safe_to_test"] is not True:
            problems.append(f"chain_candidate:{index}")
            continue
        if not set(map(str, candidate["evidence_refs"])).issubset(set(evidence_refs)):
            problems.append(f"chain_candidate_evidence:{index}")
            continue
        accepted.append({**candidate, "depth": depth})
    return accepted, problems


def _bounded_count(value, maximum):
    try:
        return max(0, min(int(value or 0), maximum))
    except (TypeError, ValueError):
        return 0


def evaluate(finding, data, actor="manual", origin="api"):
    _check_versions(data)
    if not finding.program_id or not str(finding.target or "").strip():
        raise EvaluationV2Error("a linked program and resolvable target are required", "INVALID_INTAKE")
    reconcile_legacy_state(finding, actor, origin)
    draft = ReportDraft.query.get(data.get("report_draft_id")) if data.get("report_draft_id") else None
    if draft and draft.finding_id != finding.id:
        raise EvaluationV2Error("report draft belongs to another finding", "DRAFT_OWNERSHIP")
    vulnerability_class = (draft.canonical.get("vulnerability_class") if draft else None) or data.get("vulnerability_class")
    profile = infer_profile(finding, {**data, "vulnerability_class": vulnerability_class})
    runs = EvaluationTestRun.query.filter_by(finding_id=finding.id, profile=profile).order_by(EvaluationTestRun.id).all()
    facts_by_name, evidence_refs, facts = _derived_facts(runs)
    profile_ok, profile_missing = _profile_result(profile, runs, facts_by_name)
    scope_status, scope_rules = evaluate_scope(finding)
    policy_status, policy_reason = evaluate_policy(finding, vulnerability_class, data.get("testing_method"))
    policy_context = TargetContext.query.filter_by(program_id=finding.program_id).first()
    allowed_test_methods = ((policy_context.data.get("policy", {}) if policy_context else {}).get("allowed_test_methods") or [])
    canonical_asset = _canonical_asset(finding.target, _finding_asset_type(finding))
    duplicate_id, root_cause, root_problem = _duplicate(finding, data)
    severity, severity_problems = _severity(data, evidence_refs)
    report_ok, report_missing = validate_report(draft, severity, finding.target)
    if draft:
        draft_refs = set(map(str, draft.canonical.get("evidence_refs") or []))
        if not draft_refs.issubset(set(evidence_refs)):
            report_missing.append("report:evidence_refs")
        run_refs = {f"test-run:{run.id}" for run in runs}
        if not set(map(str, draft.canonical.get("test_run_refs") or [])).issubset(run_refs):
            report_missing.append("report:test_run_refs")
        report_ok = not report_missing
    impact = _impact_assessment(facts_by_name)
    chain_candidates, chain_problems = _chain_candidates(data, evidence_refs)

    now = datetime.now(timezone.utc).isoformat()
    assertion_values = data.get("assertions") if isinstance(data.get("assertions"), dict) else {}
    assertions = [{"name": key, "value": value, "provenance": "ASSERTED",
                   "evidence_refs": [], "source_refs": [], "derived_by": origin,
                   "created_at": now, "ruleset_version": RULESET_VERSION}
                  for key, value in assertion_values.items()]
    defense = data.get("defense") if isinstance(data.get("defense"), dict) else {}
    decisive_counterexample = bool(
        (facts_by_name.get("benign_explanation_confirmed") or {}).get("value") is True
        or (facts_by_name.get("shared_permission") or {}).get("value") is True
    )
    unresolved = list((facts_by_name.get("unresolved_benign_explanations") or {}).get("value") or [])
    adversarial = {
        "pass": 1,
        "prosecutor": {
            "claim": vulnerability_class,
            "vulnerability_class": vulnerability_class,
            "required_conditions": profile_missing,
            "evidence_map": {fact["name"]: fact["evidence_refs"] for fact in facts},
            "security_boundary": impact["security_boundary"],
            "attacker_control": (facts_by_name.get("attacker_controlled") or {}).get("value"),
            "exploitability_primitive": (facts_by_name.get("unauthorized_access") or {}).get("value"),
            "demonstrated_impact": impact["security_consequence"],
            "proposed_severity": severity,
        },
        "defense": {"counterexample": defense.get("counterexample"),
                    "asserted_decisive": bool(defense.get("decisive")),
                    "decisive": decisive_counterexample,
                    "alternative_explanations_tested":
                        (facts_by_name.get("benign_explanations_tested") or {}).get("value") or [],
                    "unresolved_questions": unresolved,
                    "evidence_refs": (facts_by_name.get("false_positive_challenge_passed") or {}).get("evidence_refs") or []},
        "judge": "REJECT" if decisive_counterexample else "INCONCLUSIVE" if unresolved else "UPHOLD",
    }

    if scope_status == "OUT_OF_SCOPE":
        decision, reason_codes = "OUT_OF_SCOPE", ["OUT_OF_SCOPE"]
    elif scope_status == "AMBIGUOUS":
        decision, reason_codes = "NOT_APPLICABLE", ["AMBIGUOUS_SCOPE"]
    elif policy_status in {"EXCLUDED", "AMBIGUOUS"}:
        decision, reason_codes = "NOT_APPLICABLE", ["POLICY_REJECT" if policy_status == "EXCLUDED" else "AMBIGUOUS_POLICY"]
    elif duplicate_id:
        decision, reason_codes = "DUPLICATE", ["DUPLICATE"]
    elif decisive_counterexample:
        decision, reason_codes = "NOT_APPLICABLE", ["BENIGN_BEHAVIOR"]
    elif not profile_ok:
        if any("security_boundary" in item for item in profile_missing):
            reason_codes = ["NO_SECURITY_BOUNDARY"]
        elif any(any(token in item for token in ("security_consequence", "protected_object")) for item in profile_missing):
            reason_codes = ["NO_SECURITY_IMPACT"]
        elif any(item.startswith("test_run:") for item in profile_missing):
            reason_codes = ["NOT_REPRODUCIBLE"]
        else:
            reason_codes = ["INSUFFICIENT_EVIDENCE"]
        decision = "NOT_APPLICABLE"
    elif impact["blockers"]:
        decision, reason_codes = "INFORMATIVE", [impact["blockers"][0]]
    elif unresolved:
        decision, reason_codes = "NOT_APPLICABLE", ["INSUFFICIENT_EVIDENCE"]
    elif severity_problems:
        decision, reason_codes = "NOT_APPLICABLE", ["UNSUPPORTED_SEVERITY_CLAIM"]
    elif not report_ok or root_problem:
        decision, reason_codes = "NOT_APPLICABLE", ["INSUFFICIENT_EVIDENCE"]
    else:
        decision, reason_codes = "TRIAGED", ["VALIDATED"]

    missing = sorted(set(profile_missing + report_missing + severity_problems + chain_problems
                         + impact["blockers"] + ([root_problem] if root_problem else [])))
    severity_before = finding.severity
    if severity:
        finding.severity, finding.cvss = severity["label"], severity["score"]
    from .evaluation import _fingerprints
    fingerprints = _fingerprints(finding, draft)
    report_hash = draft.content_hash if draft else None
    reported_severity = draft.canonical.get("severity") if draft else None
    severity_adjustment = None
    if severity and isinstance(reported_severity, dict) and any(
            reported_severity.get(key) not in (None, severity.get(key)) for key in ("label", "score", "vector")):
        severity_adjustment = {"reported": reported_severity, "calculated": severity}
    missing_breakdown = _missing_breakdown(missing)
    next_action_ctx = {
        "profile": profile, "canonical_asset": canonical_asset,
        "allowed_test_methods": allowed_test_methods, "duplicate_id": duplicate_id,
    }
    triage_decision = {
        "decision": decision, "resulting_state": DECISION_STATE[decision],
        "summary": _triage_summary(decision, reason_codes, missing),
        "reason": _reason_sentence(decision, reason_codes[0], data.get("testing_method"), scope_rules, duplicate_id),
        "severity_justification": _severity_narrative(severity, severity_adjustment, severity_problems),
        "missing_breakdown": missing_breakdown,
        "next_action": _next_action(reason_codes[0], missing_breakdown, next_action_ctx),
        "reproduction_conclusion": "proven" if profile_ok else "not_proven",
        "impact_conclusion": impact, "classification": vulnerability_class,
        "cwe": draft.canonical.get("cwe") if draft else finding.cwe,
        "severity_before": severity_before, "severity_after": severity["label"] if severity else severity_before,
        "severity_rationale": severity.get("metrics") if severity else None,
        "duplicate_link": duplicate_id, "evidence_refs": evidence_refs,
        "evaluation_id": None, "policy_hash": fingerprints["policy"], "report_hash": report_hash,
        "created_at": now, "originating_harness": origin,
    }
    result = {
        "schema_version": SCHEMA_VERSION, "decision": decision, "reason_codes": reason_codes,
        "ruleset_version": RULESET_VERSION, "evaluator_version": EVALUATOR_VERSION,
        "lifecycle_version": LIFECYCLE_VERSION,
        "evidence_profile_version": EVIDENCE_PROFILE_VERSION,
        "profile": profile, "scope": {"status": scope_status, "matched_rules": scope_rules,
                                        "canonical_asset": canonical_asset,
                                        "asset_type": _finding_asset_type(finding),
                                        "matched_inclusion": next((rule for rule in scope_rules if rule.get("disposition") == "include"), None),
                                        "matched_exclusion": next((rule for rule in scope_rules if rule.get("disposition") == "exclude"), None),
                                        "policy_snapshot_hash": fingerprints["policy"]},
        "policy": {"status": policy_status, "reason_code": policy_reason,
                   "vulnerability_class": vulnerability_class,
                   "testing_method": data.get("testing_method")},
        "facts": facts + assertions, "evidence_refs": evidence_refs,
        "test_run_ids": [run.id for run in runs], "missing_evidence": missing,
        "impact_assessment": impact,
        "technical_impact": (draft.canonical.get("technical_impact") if draft else None),
        "business_impact": (draft.canonical.get("business_impact") if draft else None),
        "severity": severity, "root_cause": root_cause, "duplicate_finding_id": duplicate_id,
        "severity_adjustment": severity_adjustment,
        "adversarial_review": adversarial,
        "bounded_reasoning": {"validation_repairs": _bounded_count(data.get("validation_repairs"), 1),
                              "report_repairs": _bounded_count(data.get("report_repairs"), 1),
                              "adversarial_passes": 1,
                              "chain_candidates": chain_candidates},
        "triage_decision": triage_decision,
        "policy_snapshot_hash": fingerprints["policy"],
        "evidence_snapshot_hash": fingerprints["evidence"],
        "report_hash": report_hash, "originating_harness": origin,
        "evaluated_at": now,
    }
    previous = VulnerabilityEvaluation.query.filter_by(finding_id=finding.id).order_by(VulnerabilityEvaluation.id.desc()).first()
    row = VulnerabilityEvaluation(
        program_id=finding.program_id, finding_id=finding.id,
        report_draft_id=draft.id if draft else None, supersedes_evaluation_id=previous.id if previous else None,
        phase="triage", decision=decision,
        rejection_reason=None if decision == "TRIAGED" else reason_codes[0],
        confidence_score=100 if profile_ok else 0,
        exploitability_score=100 if profile_ok else 0,
        business_impact_score=100 if draft and draft.canonical.get("business_impact") else 0,
        submission_readiness_score=100 if decision == "TRIAGED" else 0,
        report_quality_score=100 if report_ok else 0,
        duplicate_risk_score=100 if duplicate_id else 0,
        na_risk_score=0 if decision == "TRIAGED" else 100,
        subject_fingerprint=fingerprints["subject"], evidence_fingerprint=fingerprints["evidence"],
        policy_fingerprint=fingerprints["policy"], draft_fingerprint=fingerprints["draft"],
        ruleset_version=RULESET_VERSION, evaluator_type="deterministic", actor=actor, result=result,
    )
    db.session.add(row)
    db.session.flush()
    triage_decision["evaluation_id"] = row.id
    result["evaluation_id"] = row.id
    row.result = result
    if finding.lifecycle_state in {"OUT_OF_SCOPE", "DUPLICATE", "INFORMATIVE", "NOT_APPLICABLE", "TRIAGED", "REOPENED"}:
        transition(finding, "UNDER_REVIEW", "REEVALUATION_STARTED", actor, origin, commit=False)
    if finding.lifecycle_state == "DRAFT":
        transition(finding, "SUBMITTED", "EVALUATION_REQUESTED", actor, origin, commit=False)
    if finding.lifecycle_state == "SUBMITTED":
        transition(finding, "UNDER_REVIEW", "EVALUATION_STARTED", actor, origin, commit=False)
    if profile_ok:
        _activity(finding, "VULNERABILITY_REPRODUCED", "REPRODUCTION_PROVEN", actor, origin,
                  evaluation=row, extra={"profile": profile, "test_run_ids": [run.id for run in runs]})
    if impact["proven"]:
        _activity(finding, "IMPACT_VERIFIED", "SECURITY_IMPACT_PROVEN", actor, origin,
                  evaluation=row, extra=impact)
    _activity(finding, "DUPLICATE_REVIEW_COMPLETED",
              "DUPLICATE" if duplicate_id else "NOT_DUPLICATE", actor, origin,
              evaluation=row, extra={"duplicate_finding_id": duplicate_id, "root_cause": root_cause})
    transition(finding, DECISION_STATE[decision], reason_codes[0], actor, origin, row, commit=False)
    if severity and severity_before != severity["label"]:
        _event(finding, "SEVERITY_ADJUSTED", "EVIDENCE_BACKED_SEVERITY", actor, origin,
               evaluation=row, extra={"before": severity_before, "after": finding.severity,
                                      "vector": severity["vector"], "metrics": severity["metrics"]})
    _activity(finding, "TRIAGE_RESPONSE_POSTED", reason_codes[0], actor, origin,
              evaluation=row, extra={"triage_decision": triage_decision})
    db.session.commit()
    return row


def _triage_summary(decision, reasons, missing):
    suffix = f" Missing: {', '.join(missing)}." if missing else ""
    return f"{decision}: {', '.join(reasons)}.{suffix}"[:1000]


# Human-readable triage prose, keyed by reason_codes[0] — the same vocabulary as the
# decision branches above (app/services/vuln_eval.py and _impact_assessment's blockers).
# Mirrors what a real platform triager writes: why the call was made and what changes it.
REASON_TEXT = {
    "OUT_OF_SCOPE": "the target does not match any in-scope asset in the program's scope rules",
    "AMBIGUOUS_SCOPE": "the target matched no include/exclude rule in the program's scope and no verified open-scope asset record covers it",
    "AMBIGUOUS_POLICY": "the program's policy restricts testing methods and no eligible method was recorded for this evaluation",
    "POLICY_REJECT": "the program's policy explicitly excludes this vulnerability class or testing method",
    "DUPLICATE": "an earlier TRIAGED finding already covers the same root cause, security control, and remediation unit",
    "BENIGN_BEHAVIOR": "the adversarial defense pass found a decisive benign explanation that rules out a security bug",
    "NO_SECURITY_BOUNDARY": "no test run demonstrates the request crossed a real security boundary (a different principal, tenant, or privilege level)",
    "NO_SECURITY_IMPACT": "no test run demonstrates a concrete security consequence against a protected object",
    "NOT_REPRODUCIBLE": "the test runs required by this evidence profile were never recorded, so reproduction is unproven",
    "INSUFFICIENT_EVIDENCE": "required derived facts or report fields are missing or unproven",
    "UNSUPPORTED_SEVERITY_CLAIM": "the claimed severity is not backed by an evidence-referenced reason for every CVSS metric",
    "UNREALISTIC_PRECONDITION": "the preconditions needed to exploit this are not realistic for an actual attacker",
    "VALIDATED": "every hard gate passed: scope, policy, reproduction, impact, severity, report completeness, and duplicate check",
}


def _next_action(code, missing_breakdown, ctx):
    """A context-derived hint, same shape a platform triager gives back: reproduce from the
    finding's own recon/scope/evidence instead of pinging the operator for facts the agent
    can resolve itself (rules/operator-questions.md). Only VALIDATED names the operator, and
    only because external submission approval is a hard rule, not a missing fact."""
    tests = missing_breakdown.get("Test runs not recorded")
    facts = missing_breakdown.get("Facts not proven")
    report = missing_breakdown.get("Report draft incomplete")
    severity_gaps = missing_breakdown.get("Severity evidence gaps")

    if code == "OUT_OF_SCOPE":
        return "No further action — the asset is excluded from scope; do not retest unless the program scope changes."
    if code == "AMBIGUOUS_SCOPE":
        return (f"'{ctx['canonical_asset']}' didn't match any scope.yaml include/exclude rule or a verified "
                f"open-scope asset. Re-read the program brief's scope section for the exact pattern that should "
                f"cover it (wildcard depth, IP vs hostname, casing) — recon may have the canonical host under a "
                f"different form. If it is genuinely in-scope, register it with bb_add_asset(active=True) and rerun.")
    if code == "AMBIGUOUS_POLICY":
        if ctx["allowed_test_methods"]:
            return (f"Program policy only allows these testing methods: {', '.join(sorted(ctx['allowed_test_methods']))}. "
                     f"Rerun with testing_method set to one of them instead of leaving it unset.")
        return "Re-check the program's policy document for its allowed_test_methods list, set an explicit testing_method matching it, then rerun."
    if code == "POLICY_REJECT":
        return "No further action on this target/method — the exclusion is explicit policy; pick a different in-scope class or method instead."
    if code == "DUPLICATE":
        return f"Link this finding to finding #{ctx['duplicate_id']} and stop independent report-writing on it."
    if code == "BENIGN_BEHAVIOR":
        return "Reopen only with new evidence that rules out the confirmed benign explanation from the defense pass."
    if code in ("NO_SECURITY_BOUNDARY", "NO_SECURITY_IMPACT", "UNREALISTIC_PRECONDITION"):
        need = ", ".join(tests) if tests else f"the missing {ctx['profile']} test runs"
        return f"Record {need} with bb_record_test_run, proving a real boundary crossing and a concrete consequence against a protected object, then rerun."
    if code == "NOT_REPRODUCIBLE":
        need = ", ".join(tests) if tests else f"the required {ctx['profile']} test runs"
        return f"Record {need} with bb_record_test_run, then rerun."
    if code == "INSUFFICIENT_EVIDENCE":
        parts = []
        if facts:
            parts.append(f"prove {', '.join(facts)}")
        if report:
            parts.append(f"complete the report draft ({', '.join(report)})")
        return (", and ".join(parts).capitalize() + ", then rerun.") if parts else "Fill the specific gaps below, then rerun."
    if code == "UNSUPPORTED_SEVERITY_CLAIM":
        metrics = sorted({item.split(":", 1)[1] for item in (severity_gaps or []) if ":" in item})
        need = ", ".join(metrics) if metrics else "every CVSS metric"
        return f"Recompute CVSS: supply a value plus an evidence-referenced reason for {need}, then rerun."
    if code == "VALIDATED":
        return "Submission-ready. Prepare the platform draft per rules/reporting.md and route through operator approval before any external submission."
    return "Review the blockers below and rerun once resolved."


_METRIC_NAMES = {"AV": "Attack Vector", "AC": "Attack Complexity", "PR": "Privileges Required",
                  "UI": "User Interaction", "S": "Scope", "C": "Confidentiality",
                  "I": "Integrity", "A": "Availability"}

_REPORT_FIELDS = {"title", "vulnerability_class", "cwe", "canonical_asset", "feature_context",
                   "endpoint_location", "method_trigger", "attacker_model", "prerequisites",
                   "reproduction_steps", "expected_behavior", "actual_behavior", "technical_impact",
                   "business_impact", "severity", "evidence_refs", "test_run_refs", "remediation"}


def _reason_sentence(decision, code, testing_method, scope_rules, duplicate_id):
    clause = REASON_TEXT.get(code, code.replace("_", " ").lower())
    if code == "OUT_OF_SCOPE" and scope_rules:
        clause += f" (matched exclusion: {scope_rules[0].get('value')})"
    if code in ("POLICY_REJECT", "AMBIGUOUS_POLICY") and testing_method:
        clause += f" (recorded testing method: {testing_method})"
    if code == "DUPLICATE" and duplicate_id:
        clause += f" (finding #{duplicate_id})"
    return f"{decision.replace('_', ' ').title()}: {clause}."


def _severity_narrative(severity, severity_adjustment, severity_problems):
    if severity:
        lines = [f"Severity is {severity['label'].title()} ({severity['score']}, {severity['vector']})."]
        for metric in ("AV", "AC", "PR", "UI", "S", "C", "I", "A"):
            item = (severity.get("metrics") or {}).get(metric) or {}
            if item.get("reason"):
                lines.append(f"{_METRIC_NAMES[metric]} = {item.get('value')}: {item['reason']}")
        if severity_adjustment:
            reported = severity_adjustment["reported"]
            lines.append(
                f"Note: the draft claimed {reported.get('label') or reported.get('score') or reported.get('vector')}; "
                "the evaluator recalculated independently from recorded evidence and that value governs."
            )
        return lines
    if severity_problems:
        return [f"Severity is not yet calculated — every CVSS metric needs a value plus an evidence-referenced "
                f"reason; still missing/unbacked: {', '.join(sorted(set(severity_problems)))}."]
    return []


# Missing-evidence tokens that don't carry a bucket-able prefix (impact blockers, profile-specific
# checks, duplicate root-cause fields) — named explicitly so they read as English, not raw codes.
_EXTRA_MISSING_LABELS = {
    "NO_SECURITY_BOUNDARY": ("Facts not proven", "security boundary (no request shown crossing a real trust boundary)"),
    "NO_SECURITY_IMPACT": ("Facts not proven", "security impact (no concrete consequence against a protected object)"),
    "UNREALISTIC_PRECONDITION": ("Facts not proven", "realistic preconditions (the required setup is not realistic for an attacker)"),
    "distinct_principal_labels": ("Test runs not recorded", "a second identity — record test runs under two distinct principal labels (attacker + victim)"),
    "shared_permission_false_idor": ("Facts not proven", "shared-permission check (the two principals may share legitimate access, ruling out IDOR)"),
    "repeatable_binary_execution": ("Test runs not recorded", "a second binary_execution test run (repeatability not yet proven)"),
    "root_cause_fingerprint": ("Report draft incomplete", "root cause fingerprint (weakness_class, security_control, root_cause, sink_or_boundary, affected_feature, remediation_unit)"),
}


def _missing_breakdown(missing):
    buckets = {"Test runs not recorded": [], "Facts not proven": [], "Report draft incomplete": [],
               "Severity evidence gaps": [], "Other blockers": []}
    for item in missing:
        if item in _EXTRA_MISSING_LABELS:
            bucket, label = _EXTRA_MISSING_LABELS[item]
            buckets[bucket].append(label)
            continue
        prefix, _, rest = item.partition(":")
        if prefix == "test_run":
            buckets["Test runs not recorded"].append(rest.replace("_", " "))
        elif prefix == "derived_fact":
            buckets["Facts not proven"].append(rest.replace("_", " "))
        elif prefix in ("severity_metric", "severity_metric_value", "severity_evidence", "severity_vector"):
            buckets["Severity evidence gaps"].append(item)
        elif prefix in ("report", "placeholder", "semantic") or item in _REPORT_FIELDS:
            buckets["Report draft incomplete"].append((rest or item).replace("_", " "))
        else:
            buckets["Other blockers"].append(item.replace("_", " "))
    return {name: items for name, items in buckets.items() if items}


def create_remediation(finding, data):
    _check_versions(data)
    if finding.lifecycle_state not in {"TRIAGED", "REOPENED"}:
        raise EvaluationV2Error("remediation requires TRIAGED or REOPENED", "INVALID_TRANSITION")
    summary = str(data.get("summary") or "").strip()
    fix_reference = str(data.get("fix_reference") or "").strip()
    fixed_version = str(data.get("fixed_version_or_commit") or "").strip()
    if not summary or not fix_reference or not fixed_version:
        raise EvaluationV2Error("summary, fix_reference, and fixed_version_or_commit are required",
                                "INVALID_REMEDIATION")
    actor, origin = data.get("actor") or "manual", data.get("origin") or "api"
    transition(finding, "REMEDIATION", "REMEDIATION_RECORDED", actor, origin, commit=False)
    row = RemediationRecord(finding_id=finding.id, summary=summary, owner=data.get("owner"),
                            fix_reference=fix_reference, fixed_version_or_commit=fixed_version,
                            status="recorded",
                            artifact_refs_json=canonical_json(data.get("artifact_refs") or []), actor=actor)
    db.session.add(row)
    db.session.commit()
    return row


def create_retest(finding, data):
    _check_versions(data)
    if finding.lifecycle_state != "REMEDIATION":
        raise EvaluationV2Error("retest requires REMEDIATION", "INVALID_TRANSITION")
    remediation = RemediationRecord.query.filter_by(id=data.get("remediation_id"), finding_id=finding.id).first()
    run_ids = data.get("test_run_ids") or []
    runs = EvaluationTestRun.query.filter(EvaluationTestRun.finding_id == finding.id,
                                          EvaluationTestRun.id.in_(run_ids)).all() if run_ids else []
    facts = [run.record.get("facts", {}) for run in runs]
    effective = [item.get("remediation_effective") for item in facts]
    issue_reproduced = [item.get("original_security_issue_reproduced") for item in facts]
    controls_hold = [item.get("expected_controls_hold") for item in facts]
    if (not remediation or len(runs) != len(set(run_ids)) or not runs
            or any(value not in {True, False} for value in effective)
            or any(value not in {True, False} for value in issue_reproduced)
            or any(value not in {True, False} for value in controls_hold)):
        raise EvaluationV2Error(
            "valid remediation_id and owned TestRuns with remediation_effective, original_security_issue_reproduced, and expected_controls_hold facts are required",
            "INVALID_RETEST",
        )
    scope_status, _ = evaluate_scope(finding)
    if scope_status != "IN_SCOPE":
        raise EvaluationV2Error("current scope does not authorize retest", "UNSAFE_TO_VALIDATE")
    successful = all(effective) and not any(issue_reproduced) and all(controls_hold)
    original = VulnerabilityEvaluation.query.filter_by(finding_id=finding.id, decision="TRIAGED").order_by(
        VulnerabilityEvaluation.id.desc()).first()
    if not original:
        raise EvaluationV2Error("a validated original evaluation is required", "INVALID_RETEST")
    original_refs = list(original.result.get("evidence_refs") or [])
    residual = next((str(item.get("residual_impact")) for item in facts if item.get("residual_impact")), "")
    actor, origin = data.get("actor") or "manual", data.get("origin") or "api"
    transition(finding, "RETEST", "RETEST_STARTED", actor, origin, commit=False)
    row = RetestRecord(finding_id=finding.id, remediation_id=remediation.id,
                       original_evaluation_id=original.id, successful=successful,
                       test_run_ids_json=canonical_json(run_ids),
                       original_reproducer_refs_json=canonical_json(original_refs),
                       verdict="verified_fixed" if successful else "failed_fix",
                       residual_impact=residual, notes=data.get("notes") or "", actor=actor)
    db.session.add(row)
    db.session.flush()
    transition(finding, "RESOLVED" if row.successful else "REOPENED",
               "RETEST_PASSED" if row.successful else "RETEST_FAILED", actor, origin,
               extra={"retest_id": row.id, "test_run_ids": run_ids,
                      "asserted_successful": data.get("successful")}, commit=False)
    remediation.status = "verified_fixed" if successful else "reopened"
    _activity(finding, "RETEST_COMPLETED", "RETEST_PASSED" if successful else "RETEST_FAILED",
              actor, origin, extra={"retest_id": row.id, "verdict": row.verdict,
                                    "residual_impact": residual})
    db.session.commit()
    return row


def report_readiness(finding, draft=None):
    """Use the latest decision for the latest draft; never revive an older approval."""
    from .evaluation import evaluation_is_stale, latest_evaluation
    latest_draft = ReportDraft.query.filter_by(finding_id=finding.id).order_by(
        ReportDraft.version.desc(), ReportDraft.id.desc()).first()
    draft = draft or latest_draft
    evaluation = latest_evaluation(finding, "triage")
    missing = []
    if not draft:
        missing.append("DRAFT_REQUIRED")
    elif not latest_draft or draft.id != latest_draft.id:
        missing.append("LATEST_DRAFT_REQUIRED")
    if (not evaluation or not draft or evaluation.report_draft_id != draft.id
            or evaluation.decision != "TRIAGED" or evaluation.ruleset_version != RULESET_VERSION
            or evaluation_is_stale(evaluation)):
        missing.append("CURRENT_EXACT_DRAFT_EVALUATION_REQUIRED")
    if finding.lifecycle_state != "TRIAGED":
        missing.append("TRIAGED_STATE_REQUIRED")
    return evaluation, missing


def canonical_report_sections(finding):
    """Return final report content. `report_path` is the single source of truth for
    description/poc whenever it is set — regardless of evaluation state — because that
    file IS the report per rules/reporting.md. `canonical`/`draft_id`/`missing_requirements`
    still reflect the vuln-eval-2 readiness gate so templates can render their own status
    badge, and for the synthetic reconstruction used by legacy records with no report_path."""
    evaluation, missing = report_readiness(finding)
    canonical = not missing
    body = evaluation.report_draft.canonical if canonical else {}
    title = (body.get("title") or evaluation.report_draft.title) if canonical else None

    if finding.report_path:
        from ..workspaces import read_report_content
        content, _error = read_report_content(finding.program, finding.report_path)
        return {"title": title or finding.title, "description": content or "", "poc": "",
                "canonical": canonical, "draft_id": evaluation.report_draft_id if canonical else None,
                "body": body, "missing_requirements": missing}

    if not canonical:
        return {"title": finding.title, "description": finding.description or "", "poc": finding.poc or "",
                "canonical": False, "draft_id": None, "body": {}, "missing_requirements": missing}

    steps = "\n".join(f"{index}. {step}" for index, step in enumerate(body.get("reproduction_steps") or [], 1))
    severity = evaluation.result.get("severity") or body.get("severity") or {}
    description = (
        f"## Feature Context\n\n{body.get('feature_context', '')}\n\n"
        f"## Vulnerability Details\n\n**Class:** {body.get('vulnerability_class', '')}\n\n"
        f"**CWE:** {body.get('cwe', '')}\n\n**Asset:** {body.get('canonical_asset', '')}\n\n"
        f"**Location:** {body.get('endpoint_location', '')}\n\n**Trigger:** {body.get('method_trigger', '')}\n\n"
        f"## Expected vs Actual\n\n**Expected:** {body.get('expected_behavior', '')}\n\n"
        f"**Actual:** {body.get('actual_behavior', '')}\n\n## Impact\n\n"
        f"{body.get('technical_impact', '')}\n\n{body.get('business_impact', '')}\n\n"
        f"## Severity\n\n{severity.get('label', '')} {severity.get('score', '')} — {severity.get('vector', '')}\n\n"
        f"## Remediation\n\n{body.get('remediation', '')}"
    )
    return {"title": title or finding.title, "description": description, "poc": steps, "canonical": True,
            "draft_id": evaluation.report_draft_id, "missing_requirements": missing, "body": body}


def executive_report(program_id):
    from .evaluation import evaluation_is_stale
    findings = Finding.query.filter_by(program_id=program_id).all()
    counts, severities, impacts, classes, assets, roots = {}, {}, {}, {}, {}, {}
    validated, inconclusive, top, technical_links = [], [], [], []
    for finding in findings:
        counts[finding.lifecycle_state] = counts.get(finding.lifecycle_state, 0) + 1
        latest = VulnerabilityEvaluation.query.filter_by(finding_id=finding.id).order_by(VulnerabilityEvaluation.id.desc()).first()
        body = latest.result if latest else {}
        current_validated = bool(latest and latest.decision == "TRIAGED" and not evaluation_is_stale(latest))
        if current_validated:
            validated.append(finding.id)
            severities[finding.severity] = severities.get(finding.severity, 0) + 1
            impact = body.get("business_impact") or "not_recorded"
            impacts[impact] = impacts.get(impact, 0) + 1
            root = body.get("root_cause") or {}
            cls = root.get("weakness_class") or finding.cwe or "unclassified"
            classes[cls] = classes.get(cls, 0) + 1
            signature = root.get("signature") or "unclassified"
            roots[signature] = roots.get(signature, 0) + 1
            assets[finding.target] = assets.get(finding.target, 0) + 1
            top.append({"finding_id": finding.id, "title": finding.title, "severity": finding.severity,
                        "asset": finding.target, "evaluation_id": latest.id})
            technical_links.append({"finding_id": finding.id, "evaluation_id": latest.id,
                                    "report_draft_id": latest.report_draft_id})
        elif latest and latest.decision != "TRIAGED":
            inconclusive.append({"finding_id": finding.id, "decision": latest.decision,
                                 "reason_codes": body.get("reason_codes") or [],
                                 "missing_evidence": body.get("missing_evidence") or []})
    program = Finding.query.filter_by(program_id=program_id).first().program if findings else None
    top.sort(key=lambda item: {"critical": 4, "high": 3, "medium": 2, "low": 1, "informational": 0}.get(item["severity"], 0), reverse=True)
    return {
        "program_id": program_id, "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope_and_limitations": {"scope_in": program.scope_in if program else "",
                                  "scope_out": program.scope_out if program else ""},
        "coverage": {"total_findings": len(findings), "evaluated": sum(1 for f in findings if f.vulnerability_evaluations),
                     "current_validated": len(validated)},
        "finding_count": len(findings), "current_validated_finding_ids": validated,
        "inconclusive_areas": inconclusive, "lifecycle_counts": counts,
        "severity_distribution": severities, "business_impact_distribution": impacts,
        "class_distribution": classes, "affected_assets": assets, "top_findings": top[:10],
        "recurring_root_causes": roots,
        "duplicate_clusters": {str(f.id): f.related_finding_ids for f in findings if f.related_finding_ids},
        "remediation": {"open": sum(1 for f in findings if f.lifecycle_state in {"TRIAGED", "REMEDIATION", "RETEST", "REOPENED"}),
                        "resolved": counts.get("RESOLVED", 0), "reopened": counts.get("REOPENED", 0),
                        "in_retest": counts.get("RETEST", 0)},
        "platform_outcomes": {status: sum(1 for f in findings if f.platform_status == status)
                              for status in sorted({f.platform_status for f in findings if f.platform_status})},
        "technical_appendix_links": technical_links,
    }
