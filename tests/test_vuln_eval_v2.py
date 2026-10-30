import os
import json
import sqlite3
import tempfile
import unittest
import base64
from types import SimpleNamespace

from app import create_app, db


class AutonomousVulnerabilityEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.root = root
        os.makedirs(f"{root}/uploads")
        os.makedirs(f"{root}/.opencode")

        class Config:
            TESTING = True
            SECRET_KEY = DEV_KEY = "test"
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MAX_CONTENT_LENGTH = 999999
            ALLOWED_EXTENSIONS = {"txt"}
            EVALUATION_ENFORCEMENT = "full"

        self.app = create_app(Config)
        with self.app.app_context():
            db.create_all()
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": "test"}

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, path, data):
        return self.client.post(path, json=data, headers=self.headers)

    def _write_report(self, program, filename="report.md", title="IDOR exposes another user's invoice"):
        path = os.path.join(self.app.config["PROGRAMS_ROOT"], program["workspace_slug"], "findings", filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# {title}\n\n" + "Reproducible evidence and impact recorded for this synthetic test fixture.\n" * 5)
        return f"findings/{filename}"

    def _finding(self, target="api.example.test"):
        program = self.post("/api/v1/programs", {
            "name": "Program", "scope_in": "api.example.test", "scope_out": "admin.example.test",
        }).get_json()
        report_path = self._write_report(program)
        finding = self.post("/api/v1/findings", {
            "manual_import_reason": "Synthetic test fixture", "program_id": program["id"], "title": "IDOR exposes another user's invoice",
            "target": target, "severity": "low", "status": "debugging", "cwe": "CWE-639",
            "report_path": report_path,
        }).get_json()
        return program, finding

    def _run(self, finding_id, kind, principal, facts):
        artifact = self.post("/api/v1/artifacts", {
            "finding_id": finding_id, "filename": f"{kind}.txt",
            "content": base64.b64encode(f"{kind}:{principal}:{facts}".encode()).decode(),
            "description": f"Observed {kind} output", "metadata": {"kind": "test_run_evidence"},
        })
        self.assertEqual(artifact.status_code, 201, artifact.get_json())
        response = self.post(f"/api/v1/findings/{finding_id}/test-runs", {
            "profile": "AUTHORIZATION", "run_kind": kind, "outcome": "PASS",
            "principal_label": principal,
            "record": {"facts": facts, "evidence_refs": [f"artifact:{artifact.get_json()['id']}"]},
            "actor": "opencode",
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def _draft(self, finding_id, refs):
        severity = self._severity(refs)
        body = {
            "title": "Cross-user invoice disclosure", "vulnerability_class": "BOLA",
            "cwe": "CWE-639",
            "canonical_asset": "api.example.test", "feature_context": "Invoice detail API",
            "endpoint_location": "/v1/invoices/{id}", "method_trigger": "GET with another user's ID",
            "attacker_model": "Authenticated basic user", "prerequisites": ["Two test users"],
            "reproduction_steps": ["Create invoices as victim", "Request the victim ID as attacker"],
            "expected_behavior": "The API returns 403.", "actual_behavior": "The API returns the victim invoice.",
            "technical_impact": "Cross-account confidentiality boundary bypass.",
            "business_impact": "Billing data can be disclosed to other customers.",
            "severity": severity, "evidence_refs": refs,
            "test_run_refs": refs, "remediation": "Enforce invoice ownership in the data query.",
        }
        response = self.post(f"/api/v1/findings/{finding_id}/drafts", {"canonical": body})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    @staticmethod
    def _severity(refs):
        values = {"AV": "N", "AC": "L", "PR": "L", "UI": "N",
                  "S": "U", "C": "H", "I": "N", "A": "N"}
        return {
            "vector": "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N",
            "label": "medium",
            "metrics": {key: {"value": value, "reason": "Supported by the authorization runs",
                               "evidence_refs": refs} for key, value in values.items()},
        }

    def _evaluate(self, shared_permission=False):
        program, finding = self._finding()
        common = {"distinct_principals": True, "resource_owner": "victim", "same_resource": True,
                  "shared_permission_ruled_out": not shared_permission,
                  "shared_permission": shared_permission,
                  "negative_control_valid": True, "security_boundary": "customer account",
                  "protected_object": "victim invoice", "realistic_preconditions": True,
                  "false_positive_challenge_passed": True,
                  "security_consequence": "cross-user invoice disclosure"}
        runs = [
            self._run(finding["id"], "owner_control", "victim", common),
            self._run(finding["id"], "unauthorized_attempt", "attacker", {**common, "unauthorized_access": True}),
            self._run(finding["id"], "negative_control", "attacker", common),
        ]
        refs = [f"test-run:{row['id']}" for row in runs]
        draft = self._draft(finding["id"], refs)
        response = self.post(f"/api/v1/findings/{finding['id']}/evaluate", {
            "report_draft_id": draft["id"], "profile": "AUTHORIZATION",
            "severity": self._severity(refs),
            "root_cause": {"component": "invoice query", "failure_mode": "missing ownership predicate",
                           "security_boundary": "customer account", "remediation_key": "owner-scoped query"},
            "assertions": {"severity": "critical"}, "defense": {"decisive": True}, "actor": "opencode",
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return program, finding, runs, response.get_json()

    def test_full_lifecycle_uses_derived_evidence_and_retest(self):
        program, finding, runs, evaluation = self._evaluate()
        self.assertEqual(evaluation["decision"], "TRIAGED")
        self.assertEqual(evaluation["severity"]["label"], "medium")
        self.assertEqual(evaluation["adversarial_review"]["pass"], 1)
        self.assertEqual(evaluation["adversarial_review"]["judge"], "UPHOLD")
        self.assertTrue(evaluation["adversarial_review"]["defense"]["asserted_decisive"])
        current = self.client.get(f"/api/v1/findings/{finding['id']}", headers=self.headers).get_json()
        self.assertEqual(current["lifecycle_state"], "TRIAGED")
        self.assertEqual(current["status"], "confirmed")
        self.assertEqual(current["severity"], "medium")
        with sqlite3.connect(f"{self.root}/test.db") as connection:
            persisted = connection.execute(
                "SELECT status, lifecycle_state, severity, cvss FROM findings WHERE id = ?",
                (finding["id"],),
            ).fetchone()
        self.assertEqual(persisted, ("confirmed", "TRIAGED", "medium", 6.5))

        mirror = os.path.join(self.root, "programs", program["workspace_slug"], "findings",
                              f"finding-{finding['id']}.generated.md")
        with open(mirror, encoding="utf-8") as mirror_file:
            mirrored = mirror_file.read()
        self.assertIn('status: "confirmed"', mirrored)
        self.assertIn('severity: "medium"', mirrored)
        evaluations_mirror = os.path.join(self.root, "programs", program["workspace_slug"],
                                          "surface", "evaluations.json")
        with open(evaluations_mirror, encoding="utf-8") as evaluations_file:
            self.assertEqual(json.load(evaluations_file)[-1]["decision"], "TRIAGED")

        self.client.post("/login", data={"dev_key": "test"})
        detail = self.client.get(f"/findings/{finding['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Final decision", detail.data)
        self.assertIn(b"Finding status", detail.data)
        self.assertIn(b"Confirmed", detail.data)
        self.assertIn(b"Devil&#39;s Advocate Check: Passed", detail.data)
        self.assertIn(b"State changed to Triaged", detail.data)
        self.assertIn(b"Severity adjusted to Medium", detail.data)
        self.assertNotIn(b"subject_hash", detail.data)

        remediation = self.post(f"/api/v1/findings/{finding['id']}/remediations", {
            "summary": "Added an owner predicate", "fix_reference": "PR-42",
            "fixed_version_or_commit": "abc123", "actor": "manual",
        }).get_json()
        retest_run = self._run(finding["id"], "negative_control", "attacker", {
            "remediation_effective": True, "original_security_issue_reproduced": False,
            "expected_controls_hold": True,
        })
        retest = self.post(f"/api/v1/findings/{finding['id']}/retests", {
            "remediation_id": remediation["id"], "successful": False,
            "test_run_ids": [retest_run["id"]], "actor": "opencode",
        })
        self.assertEqual(retest.status_code, 201, retest.get_json())
        current = self.client.get(f"/api/v1/findings/{finding['id']}", headers=self.headers).get_json()
        self.assertEqual(current["lifecycle_state"], "RESOLVED")
        outcome = self.post(f"/api/v1/findings/{finding['id']}/platform-outcome", {
            "external_report_id": "H1-123", "platform_status": "rewarded",
            "bounty_amount": 500, "bounty_currency": "USD", "actor": "opencode",
        })
        self.assertEqual(outcome.status_code, 201, outcome.get_json())
        current = self.client.get(f"/api/v1/findings/{finding['id']}", headers=self.headers).get_json()
        self.assertEqual(current["lifecycle_state"], "RESOLVED")
        self.assertEqual(current["platform_outcome"]["status"], "rewarded")
        executive = self.client.get(f"/api/v1/programs/{program['id']}/executive-report", headers=self.headers).get_json()
        self.assertEqual(executive["lifecycle_counts"]["RESOLVED"], 1)
        activity = self.client.get(f"/api/v1/findings/{finding['id']}/activity", headers=self.headers).get_json()["events"]
        self.assertTrue(all(event["message"] and event["event_hash"] for event in activity))
        self.assertTrue(any("report_hash" in event["snapshot"] for event in activity))

    def test_legacy_database_state_is_reconciled_before_evaluation(self):
        from app.models import Finding
        from app.services.vuln_eval import reconcile_legacy_state

        _, finding_data = self._finding()
        with self.app.app_context():
            finding = db.session.get(Finding, finding_data["id"])
            finding.status = "confirmed"
            finding.lifecycle_state = "DRAFT"
            db.session.commit()
            self.assertTrue(reconcile_legacy_state(finding))
            db.session.commit()
            db.session.expire_all()
            repaired = db.session.get(Finding, finding.id)
            self.assertEqual((repaired.status, repaired.lifecycle_state), ("confirmed", "TRIAGED"))
            latest_event = max(repaired.lifecycle_events, key=lambda event: event.id)
            self.assertEqual(latest_event.reason_code, "LEGACY_STATE_RECONCILED")

    def test_debugging_status_reopens_a_closed_evaluation_state(self):
        _, finding_data = self._finding()
        with self.app.app_context():
            from app.models import Finding
            finding = db.session.get(Finding, finding_data["id"])
            finding.status = "n/a"
            finding.lifecycle_state = "NOT_APPLICABLE"
            db.session.commit()
        response = self.client.patch(
            f"/api/v1/findings/{finding_data['id']}/status",
            json={"status": "debugging"}, headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        refreshed = self.client.get(
            f"/api/v1/findings/{finding_data['id']}", headers=self.headers,
        ).get_json()
        self.assertEqual((refreshed["status"], refreshed["lifecycle_state"]),
                         ("debugging", "UNDER_REVIEW"))

    def test_exclusion_wins_and_bulk_status_cannot_bypass(self):
        _, finding = self._finding("admin.example.test")
        bypass = self.client.patch("/api/v1/findings/bulk/status", json={
            "ids": [finding["id"]], "status": "confirmed"}, headers=self.headers)
        self.assertEqual(bypass.status_code, 409)
        result = self.post(f"/api/v1/findings/{finding['id']}/evaluate", {
            "profile": "AUTHORIZATION", "severity": {}, "root_cause": {}, "actor": "opencode",
        }).get_json()
        self.assertEqual(result["decision"], "OUT_OF_SCOPE")
        self.assertEqual(self.client.get(f"/api/v1/findings/{finding['id']}", headers=self.headers).get_json()["lifecycle_state"],
                         "OUT_OF_SCOPE")

    def test_unbacked_test_run_and_specialized_transition_are_rejected(self):
        _, finding = self._finding()
        unbacked = self.post(f"/api/v1/findings/{finding['id']}/test-runs", {
            "profile": "PASSIVE_EXPOSURE", "run_kind": "exposure_observation",
            "outcome": "PASS", "record": {"facts": {"sensitive_exposure": True}},
        })
        self.assertEqual(unbacked.status_code, 409)
        self.assertEqual(unbacked.get_json()["error"]["code"], "EVIDENCE_REFERENCE_REQUIRED")
        bypass = self.post(f"/api/v1/findings/{finding['id']}/transition", {
            "to_state": "RESOLVED", "reason_code": "caller_says_fixed",
        })
        self.assertEqual(bypass.status_code, 409)
        self.assertEqual(bypass.get_json()["error"]["code"], "SPECIALIZED_TRANSITION_REQUIRED")

    def test_incompatible_manifest_version_fails_closed(self):
        _, finding = self._finding()
        response = self.post(f"/api/v1/findings/{finding['id']}/test-runs", {
            "manifest_version": "1.0", "profile": "AUTHORIZATION",
            "run_kind": "owner_control", "outcome": "PASS", "record": {},
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"]["code"], "INCOMPATIBLE_EVALUATION_VERSION")

    def test_manifest_exposes_profile_requirements_matching_the_actual_gate(self):
        from app.services.vuln_eval import REQUIRED_RUN_KINDS, REQUIRED_FACTS

        manifest = self.client.get("/api/v1/evaluation/manifest", headers=self.headers).get_json()
        requirements = manifest["profile_requirements"]["AUTHORIZATION"]
        self.assertEqual(requirements["run_kinds"], sorted(REQUIRED_RUN_KINDS["AUTHORIZATION"]))
        self.assertEqual(requirements["facts"], sorted(REQUIRED_FACTS["AUTHORIZATION"]))
        for profile in manifest["profiles"]:
            self.assertEqual(manifest["profile_requirements"][profile]["run_kinds"],
                             sorted(REQUIRED_RUN_KINDS[profile]))
            self.assertEqual(manifest["profile_requirements"][profile]["facts"],
                             sorted(REQUIRED_FACTS[profile]))

    def test_policy_exclusion_precedes_evidence_claims(self):
        program, finding = self._finding()
        saved = self.client.put(f"/api/v1/programs/{program['id']}/context", json={
            "data": {"policy": {"excluded_vulnerability_classes": ["BOLA"]}}
        }, headers=self.headers)
        self.assertEqual(saved.status_code, 201, saved.get_json())
        result = self.post(f"/api/v1/findings/{finding['id']}/evaluate", {
            "profile": "AUTHORIZATION", "vulnerability_class": "BOLA",
            "assertions": {"security_consequence": "critical"},
            "severity": {}, "root_cause": {},
        }).get_json()
        self.assertEqual(result["decision"], "NOT_APPLICABLE")
        self.assertEqual(result["reason_codes"], ["POLICY_REJECT"])

    def test_report_placeholders_and_assertions_never_satisfy_hard_gates(self):
        _, finding = self._finding()
        draft = self._draft(finding["id"], ["assertion:1"])
        body = draft["canonical"]
        body["technical_impact"] = "TODO"
        bad = self.post(f"/api/v1/findings/{finding['id']}/drafts", {"canonical": body}).get_json()
        response = self.post(f"/api/v1/findings/{finding['id']}/evaluate", {
            "report_draft_id": bad["id"], "profile": "AUTHORIZATION",
            "assertions": {"unauthorized_access": True, "security_consequence": "data leak"},
            "severity": {}, "root_cause": {},
        })
        self.assertEqual(response.status_code, 201)
        result = response.get_json()
        self.assertEqual(result["decision"], "NOT_APPLICABLE")
        self.assertIn("NO_SECURITY_BOUNDARY", result["reason_codes"])
        self.assertIn("placeholder:technical_impact", result["missing_evidence"])

    def test_all_evidence_profiles_have_native_sufficient_fixtures(self):
        from app.services.vuln_eval import _profile_result

        def run(kind, principal=None):
            return SimpleNamespace(run_kind=kind, outcome="PASS", principal_label=principal)

        common = {"security_boundary": "trust boundary", "protected_object": "protected object",
                  "realistic_preconditions": True, "false_positive_challenge_passed": True,
                  "negative_control_valid": True}
        cases = {
            "HTTP_DIFFERENTIAL": (
                [run("baseline"), run("modified"), run("negative_control")],
                {"meaningful_delta": True, "attacker_controlled": True,
                 "security_consequence": "data changed"}),
            "AUTHORIZATION": (
                [run("owner_control", "victim"), run("unauthorized_attempt", "attacker"),
                 run("negative_control", "attacker")],
                {"distinct_principals": True, "resource_owner": "victim", "same_resource": True,
                 "unauthorized_access": True, "shared_permission_ruled_out": True,
                 "security_consequence": "cross-user read"}),
            "PASSIVE_EXPOSURE": (
                [run("exposure_observation")],
                {"attacker_reachable": True, "sensitive_exposure": True, "access_requirements_known": True,
                 "security_consequence": "secret disclosed"}),
            "CLIENT_SIDE": (
                [run("runtime_execution"), run("negative_control")],
                {"runtime_executed": True, "client_constraint_satisfied": True, "attacker_controlled": True,
                 "security_consequence": "script ran in victim origin"}),
            "MOBILE": (
                [run("mobile_execution"), run("negative_control")],
                {"build_hash": "sha256:x", "package_id": "app.test", "version": "1.0",
                 "device_os": "Android 16", "clean_state_reproduction": True,
                 "security_consequence": "auth token exposed"}),
            "BINARY": (
                [run("binary_execution"), run("binary_execution"), run("negative_control")],
                {"binary_hash": "sha256:x", "version": "1.0", "environment": "linux-amd64",
                 "reproducer_input_hash": "sha256:y", "same_input": True, "same_security_effect": True,
                 "security_consequence": "controlled write"}),
            "SOURCE_CODE": (
                [run("source_trace"), run("negative_control")],
                {"repository": "repo", "repo_commit": "abc", "file_line": "a.py:10",
                 "source_sink_path": "q->sql", "reachable_path": True,
                 "runtime_reproduced_or_allowed": True, "security_consequence": "SQL injection"}),
        }
        for profile, (runs, values) in cases.items():
            facts = {name: {"value": value} for name, value in {**common, **values}.items()}
            with self.subTest(profile=profile):
                self.assertEqual(_profile_result(profile, runs, facts), (True, []))

    def test_shared_permission_false_idor_is_rejected(self):
        from app.services.vuln_eval import _profile_result
        runs = [SimpleNamespace(run_kind="owner_control", outcome="PASS", principal_label="victim"),
                SimpleNamespace(run_kind="unauthorized_attempt", outcome="PASS", principal_label="attacker"),
                SimpleNamespace(run_kind="negative_control", outcome="PASS", principal_label="attacker")]
        facts = {name: {"value": value} for name, value in {
            "distinct_principals": True, "resource_owner": "victim", "unauthorized_access": True,
            "shared_permission_ruled_out": True, "shared_permission": True,
            "security_consequence": "read",
        }.items()}
        valid, missing = _profile_result("AUTHORIZATION", runs, facts)
        self.assertFalse(valid)
        self.assertIn("shared_permission_false_idor", missing)

        _, _, _, evaluation = self._evaluate(shared_permission=True)
        self.assertEqual(evaluation["decision"], "NOT_APPLICABLE")
        self.assertIn("BENIGN_BEHAVIOR", evaluation["reason_codes"])
        self.assertIn("shared_permission_false_idor", evaluation["missing_evidence"])

    def test_failed_retest_reopens(self):
        _, finding, runs, _ = self._evaluate()
        remediation = self.post(f"/api/v1/findings/{finding['id']}/remediations", {
            "summary": "Attempted owner filter", "fix_reference": "PR-43",
            "fixed_version_or_commit": "def456", "actor": "manual",
        }).get_json()
        retest_run = self._run(finding["id"], "negative_control", "attacker", {
            "remediation_effective": False, "original_security_issue_reproduced": True,
            "expected_controls_hold": False,
        })
        response = self.post(f"/api/v1/findings/{finding['id']}/retests", {
            "remediation_id": remediation["id"], "successful": True,
            "test_run_ids": [retest_run["id"]], "actor": "opencode",
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        current = self.client.get(f"/api/v1/findings/{finding['id']}", headers=self.headers).get_json()
        self.assertEqual(current["lifecycle_state"], "REOPENED")

    def test_new_draft_invalidates_report_readiness_on_all_surfaces(self):
        from app.models import Finding
        from app.services.vuln_eval import canonical_report_sections
        _, finding, runs, evaluation = self._evaluate()
        fid = finding["id"]
        with self.app.app_context():
            content = canonical_report_sections(db.session.get(Finding, fid))
            self.assertTrue(content["canonical"])
            old_draft_id = content["draft_id"]
        new_draft = self._draft(fid, [f"test-run:{row['id']}" for row in runs])
        self.assertNotEqual(new_draft["id"], old_draft_id)
        with self.app.app_context():
            content = canonical_report_sections(db.session.get(Finding, fid))
            self.assertFalse(content["canonical"])
            self.assertTrue(content["missing_requirements"])
            # report_path stays the authoritative content even when not yet re-validated.
            self.assertIn("IDOR exposes another user's invoice", content["description"])
            self.assertNotIn("DRAFT — NOT VALIDATED", content["description"])
        for draft_id in (old_draft_id, new_draft["id"]):
            blocked = self.post(f"/api/v1/findings/{fid}/prepare-submission", {"report_draft_id": draft_id})
            self.assertEqual(blocked.status_code, 409)
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        for path in (f"/findings/{fid}", f"/findings/{fid}/report.html"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("DRAFT — NOT VALIDATED", response.get_data(as_text=True))

    def test_stale_latest_decision_does_not_revive_an_older_approval(self):
        from app.models import Finding, VulnerabilityEvaluation
        from app.services.vuln_eval import canonical_report_sections
        _, finding, _, result = self._evaluate()
        with self.app.app_context():
            approved = db.session.get(VulnerabilityEvaluation, result["evaluation_id"])
            values = {attr.key: getattr(approved, attr.key)
                      for attr in VulnerabilityEvaluation.__mapper__.column_attrs
                      if attr.key not in {"id", "created_at"}}
            values.update(decision="NOT_APPLICABLE", subject_fingerprint="stale-test-fingerprint")
            db.session.add(VulnerabilityEvaluation(**values))
            db.session.commit()
            content = canonical_report_sections(db.session.get(Finding, finding["id"]))
            self.assertFalse(content["canonical"])
        response = self.post(f"/api/v1/findings/{finding['id']}/prepare-submission", {})
        self.assertEqual(response.status_code, 409)

    def test_current_evaluation_becomes_stale_after_new_test_run(self):
        _, finding, runs, evaluation = self._evaluate()
        current = self.client.get(f"/api/v1/evaluations/{evaluation['evaluation_id']}", headers=self.headers).get_json()
        self.assertFalse(current["stale"])
        added = self._run(finding["id"], "negative_control", "attacker", {
            "distinct_principals": True, "resource_owner": "victim",
            "shared_permission_ruled_out": True, "security_consequence": "cross-user invoice disclosure",
        })
        stale = self.client.get(f"/api/v1/evaluations/{evaluation['evaluation_id']}", headers=self.headers).get_json()
        self.assertTrue(stale["stale"])
        from app.models import Finding
        from app.services.vuln_eval import canonical_report_sections
        with self.app.app_context():
            self.assertFalse(canonical_report_sections(db.session.get(Finding, finding["id"]))["canonical"])
        refs = [f"test-run:{row['id']}" for row in [*runs, added]]
        draft = self._draft(finding["id"], refs)
        replacement = self.post(f"/api/v1/findings/{finding['id']}/evaluate", {
            "report_draft_id": draft["id"], "profile": "AUTHORIZATION",
            "severity": self._severity(refs),
            "root_cause": {"component": "invoice query", "failure_mode": "missing ownership predicate",
                           "security_boundary": "customer account", "remediation_key": "owner-scoped query"},
        })
        self.assertEqual(replacement.status_code, 201, replacement.get_json())
        self.assertEqual(replacement.get_json()["decision"], "TRIAGED")
        self.assertEqual(replacement.get_json()["supersedes_evaluation_id"], evaluation["evaluation_id"])

    def test_severity_is_derived_from_metrics_not_claimed_vector(self):
        from app.services.vuln_eval import _severity
        refs = ["test-run:1"]
        payload = {"severity": self._severity(refs)}
        payload["severity"]["vector"] = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"
        calculated, problems = _severity(payload, refs)
        self.assertEqual(problems, [])
        self.assertEqual(calculated["vector"], "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N")
        self.assertEqual(calculated["label"], "medium")

    def test_duplicate_uses_structured_root_cause_not_title(self):
        program, original, _, _ = self._evaluate()
        with self.app.app_context():
            from app.models import Finding
            from app.services.vuln_eval import _duplicate
            candidate = Finding(program_id=program["id"], title="Completely unrelated wording",
                                target="api.example.test", severity="low")
            db.session.add(candidate)
            db.session.flush()
            duplicate_id, root, problem = _duplicate(candidate, {"root_cause": {
                "component": "invoice query", "failure_mode": "missing ownership predicate",
                "security_boundary": "customer account", "remediation_key": "owner-scoped query",
            }})
            self.assertEqual(duplicate_id, original["id"])
            self.assertTrue(root["signature"].startswith("sha256:"))
            self.assertIsNone(problem)


if __name__ == "__main__":
    unittest.main()
