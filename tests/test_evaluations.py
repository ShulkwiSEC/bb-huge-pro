import os
import base64
import tempfile
import unittest

from app import create_app, db


class VulnerabilityEvaluationApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        os.makedirs(os.path.join(root, ".opencode"), exist_ok=True)
        os.makedirs(os.path.join(root, "uploads"), exist_ok=True)

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MAX_CONTENT_LENGTH = 999999
            ALLOWED_EXTENSIONS = {"txt", "py"}
            SESSION_COOKIE_NAME = "session"
            SESSION_COOKIE_HTTPONLY = True
            SESSION_COOKIE_SAMESITE = "Lax"
            SESSION_COOKIE_SECURE = False
            EVALUATION_ENFORCEMENT = "full"  # exercise the blocking gate; default is advisory

        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": "test", "Content-Type": "application/json"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def create_program(self):
        response = self.client.post(
            "/api/v1/programs",
            json={"name": "Evaluation Program", "scope_in": "api.example.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def write_report(self, program, filename="report.md", title="Synthetic report"):
        path = os.path.join(self.app.config["PROGRAMS_ROOT"], program["workspace_slug"], "findings", filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# {title}\n\n" + "Reproducible evidence and impact recorded for this synthetic test fixture.\n" * 5)
        return f"findings/{filename}"

    def create_hypothesis(self, program_id):
        response = self.client.post(
            f"/api/v1/programs/{program_id}/hypotheses",
            json={
                "title": "Cross-user invoice read",
                "weakness_hint": "Broken Object Level Authorization",
                "cwe": "CWE-639",
                "attack_path": "Change the invoice identifier while authenticated.",
                "impact_hypothesis": "Read another user's invoice.",
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def prepare_validation_inputs(self, program_id, hypothesis_id, with_policy=True):
        if with_policy:
            policy = self.client.put(
                f"/api/v1/programs/{program_id}/context",
                json={
                    "policy": {
                        "version": "test-policy-1",
                        "default_eligible": True,
                        "prohibited_testing_methods": [],
                        "excluded_vulnerability_types": [],
                        "clauses": [
                            {"id": "testing-1", "effect": "allow", "text": "Manual HTTP testing is allowed."}
                        ],
                    }
                },
                headers=self.headers,
            )
            self.assertEqual(policy.status_code, 201)
        asset = self.client.post(
            f"/api/v1/programs/{program_id}/assets",
            json={"kind": "api_host", "identifier": "api.example.test", "environment": "test"},
            headers=self.headers,
        ).get_json()
        endpoint = self.client.post(
            f"/api/v1/assets/{asset['id']}/endpoints",
            json={"method": "GET", "path": "/v1/invoices/{id}", "auth_required": True},
            headers=self.headers,
        ).get_json()
        linked = self.client.patch(
            f"/api/v1/hypotheses/{hypothesis_id}",
            json={"asset_id": asset["id"], "endpoint_id": endpoint["id"]},
            headers=self.headers,
        )
        self.assertEqual(linked.status_code, 200)

        artifact_ids = []
        for role, body in (("baseline", b"HTTP/1.1 403 Forbidden"), ("modified", b"HTTP/1.1 200 OK\ninvoice")):
            response = self.client.post(
                "/api/v1/artifacts",
                json={
                    "program_id": program_id,
                    "hypothesis_id": hypothesis_id,
                    "filename": f"{role}.txt",
                    "content": base64.b64encode(body).decode(),
                    "metadata": {"role": role, "identity_label": "attacker"},
                },
                headers=self.headers,
            )
            self.assertEqual(response.status_code, 201)
            artifact_ids.append(response.get_json()["id"])
        return asset, endpoint, artifact_ids

    def valid_facts(self, asset, endpoint, artifacts, attempts=2):
        return {
            "classification": {
                "vulnerability_type": "Broken Object Level Authorization",
                "affected_asset_id": asset["id"],
                "affected_endpoint_id": endpoint["id"],
                "authentication_context": "attacker account",
                "required_privileges": "standard user",
            },
            "technical_validity": {
                "behavior_confirmed": True,
                "security_boundary": "cross-user object ownership",
                "alternative_explanations_rejected": ["public invoice", "shared account"],
            },
            "reproducibility": {
                "attempts": attempts,
                "successful_attempts": attempts,
                "baseline_artifact_id": artifacts[0],
                "modified_artifact_ids": [artifacts[1]],
                "identity_labels": ["attacker", "victim"],
            },
            "exploitability": {
                "attacker_controlled_input": "invoice id",
                "input_reaches_behavior": True,
                "preconditions_realistic": True,
                "safe_proof_available": True,
            },
            "impact": {
                "confidentiality": "HIGH",
                "integrity": "NONE",
                "availability": "NONE",
                "categories": ["authorization_bypass", "sensitive_data_access", "cross_user"],
                "demonstrated": ["another user's invoice was returned"],
                "business_impact": "Billing data exposure",
            },
            "policy": {"testing_method": "manual_http"},
        }

    def approve_and_promote(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        evaluation = self.client.post(
            "/api/v1/evaluations/run",
            json={
                "hypothesis_id": hypothesis["id"],
                "phase": "validation",
                "actor": "opencode",
                "facts": self.valid_facts(asset, endpoint, artifacts),
            },
            headers=self.headers,
        )
        self.assertEqual(evaluation.get_json()["decision"], "APPROVE")
        report_path = self.write_report(program, "cross-user-invoice-read.md", "Cross-user invoice read")
        promoted = self.client.post(
            f"/api/v1/hypotheses/{hypothesis['id']}/promote",
            json={"target": "api.example.test", "report_path": report_path},
            headers=self.headers,
        )
        self.assertEqual(promoted.status_code, 201)
        return program, promoted.get_json()["finding"], asset, endpoint, artifacts

    def test_hypothesis_promotion_requires_current_approval(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])

        response = self.client.post(
            f"/api/v1/hypotheses/{hypothesis['id']}/promote",
            json={"target": "api.example.test"},
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 409)
        body = response.get_json()
        self.assertEqual(body["error"]["code"], "EVALUATION_REQUIRED")
        self.assertEqual(body["required_decision"], "APPROVE")

    def test_approved_validation_allows_promotion_to_debugging_finding(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])

        response = self.client.post(
            "/api/v1/evaluations/run",
            json={
                "hypothesis_id": hypothesis["id"],
                "phase": "validation",
                "actor": "opencode",
                "facts": self.valid_facts(asset, endpoint, artifacts),
            },
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 201)
        evaluation = response.get_json()
        self.assertEqual(evaluation["decision"], "APPROVE")
        self.assertGreaterEqual(evaluation["technical_validity"]["confidence_score"], 70)

        report_path = self.write_report(program, "cross-user-invoice-read.md", "Cross-user invoice read")
        promoted = self.client.post(
            f"/api/v1/hypotheses/{hypothesis['id']}/promote",
            json={"target": "api.example.test", "status": "confirmed", "report_path": report_path},
            headers=self.headers,
        )
        self.assertEqual(promoted.status_code, 201)
        self.assertEqual(promoted.get_json()["finding"]["status"], "debugging")

    def test_rejected_promotion_cannot_be_bypassed_by_direct_creation(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        payload = {"title": "Anonymous onboarding", "target": "api.example.test",
                   "program_id": program["id"], "hypothesis_id": hypothesis["id"],
                   "description": "HTTP 201, registration pending", "poc": "Submit a form"}
        for mode in ("full", "advisory", "submission", "validation"):
            self.app.config["EVALUATION_ENFORCEMENT"] = mode
            rejected = self.client.post(f"/api/v1/hypotheses/{hypothesis['id']}/promote",
                                        json=payload, headers=self.headers)
            self.assertEqual(rejected.status_code, 409)
            for agent in ("opencode", "manual", "other"):
                with self.subTest(mode=mode, agent=agent):
                    response = self.client.post("/api/v1/findings", headers=self.headers,
                        json={**payload, "agent": agent, "manual_import_reason": "Legacy import"})
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.get_json()["error"]["code"], "EVALUATION_REQUIRED")
        from app.models import Finding
        with self.app.app_context():
            self.assertEqual(Finding.query.count(), 0)

    def test_direct_creation_requires_current_approval_and_keeps_program_link(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        approved = self.client.post("/api/v1/evaluations/run", headers=self.headers, json={
            "hypothesis_id": hypothesis["id"], "phase": "validation",
            "facts": self.valid_facts(asset, endpoint, artifacts),
        })
        self.assertEqual(approved.get_json()["decision"], "APPROVE")
        report_path = self.write_report(program, "validated-candidate.md", "Validated candidate")
        payload = {"title": "Validated candidate", "target": "api.example.test",
                   "agent": "opencode", "hypothesis_id": hypothesis["id"], "report_path": report_path}
        created = self.client.post("/api/v1/findings", headers=self.headers, json=payload)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["program_id"], program["id"])
        self.assertEqual(created.get_json()["lifecycle_state"], "DRAFT")
        self.client.patch(f"/api/v1/hypotheses/{hypothesis['id']}", headers=self.headers,
                          json={"impact_hypothesis": "Changed, unvalidated consequence"})
        stale = self.client.post("/api/v1/findings", headers=self.headers, json=payload)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.get_json()["error"]["code"], "EVALUATION_REQUIRED")

    def test_import_cannot_attach_an_unvalidated_hypothesis_later(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        report_path = self.write_report(program, "legacy-record.md", "Legacy record")
        created = self.client.post("/api/v1/findings", headers=self.headers, json={
            "title": "Legacy record", "target": "api.example.test", "program_id": program["id"],
            "manual_import_reason": "Historical operator-provided draft", "agent": "opencode",
            "report_path": report_path,
        }).get_json()
        response = self.client.patch(f"/api/v1/findings/{created['id']}", headers=self.headers,
                                     json={"hypothesis_id": hypothesis["id"]})
        self.assertEqual(response.status_code, 409)
        saved = self.client.get(f"/api/v1/findings/{created['id']}", headers=self.headers).get_json()
        self.assertIsNone(saved["hypothesis_id"])

    def test_submission_readiness_is_bound_to_the_exact_draft(self):
        program, finding, asset, endpoint, artifacts = self.approve_and_promote()
        script = self.client.post(
            "/api/v1/artifacts",
            json={
                "program_id": program["id"],
                "finding_id": finding["id"],
                "filename": "poc_invoice.py",
                "content": base64.b64encode(b"print('reproduced')").decode(),
                "metadata": {"kind": "executable_poc", "executed": True},
            },
            headers=self.headers,
        )
        self.assertEqual(script.status_code, 201)
        draft = self.client.post(
            f"/api/v1/findings/{finding['id']}/drafts",
            json={
                "title": "Cross-user invoice read",
                "description": "A standard user can read an invoice owned by a different test account.",
                "poc": "Run the attached script with attacker and victim test-account identifiers.",
                "summary": "Missing object ownership check on invoice reads.",
                "impact": "Exposure of another user's billing and transaction data.",
                "cwe": "CWE-639",
                "cvss": 6.5,
            },
            headers=self.headers,
        ).get_json()

        blocked = self.client.patch(
            f"/api/v1/findings/{finding['id']}/status",
            json={"status": "confirmed"},
            headers=self.headers,
        )
        self.assertEqual(blocked.status_code, 409)

        facts = self.valid_facts(asset, endpoint, artifacts, attempts=3)
        facts["severity"] = {
            "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N",
            "suggested_bounty_severity": "medium",
            "justification": "Cross-user confidential billing data is exposed without write impact.",
        }
        ready = self.client.post(
            "/api/v1/evaluations/run",
            json={
                "finding_id": finding["id"],
                "report_draft_id": draft["id"],
                "phase": "submission",
                "actor": "opencode",
                "facts": facts,
            },
            headers=self.headers,
        )
        self.assertEqual(ready.status_code, 201)
        self.assertEqual(ready.get_json()["decision"], "READY_FOR_SUBMISSION")

        confirmed = self.client.patch(
            f"/api/v1/findings/{finding['id']}/status",
            json={"status": "confirmed", "report_draft_id": draft["id"]},
            headers=self.headers,
        )
        # Legacy READY_FOR_SUBMISSION records are retained for history but cannot
        # authorize a vuln-eval-2 lifecycle transition.
        self.assertEqual(confirmed.status_code, 409)

        prepared = self.client.post(
            f"/api/v1/findings/{finding['id']}/prepare-submission",
            json={"report_draft_id": draft["id"]},
            headers=self.headers,
        )
        self.assertEqual(prepared.status_code, 409)
        self.assertEqual(prepared.get_json()["error"]["code"], "EVALUATION_REQUIRED")

    def test_ambiguous_policy_stays_in_the_autonomous_validation_loop(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(
            program["id"], hypothesis["id"], with_policy=False
        )
        evaluated = self.client.post(
            "/api/v1/evaluations/run",
            json={
                "hypothesis_id": hypothesis["id"],
                "phase": "validation",
                "actor": "opencode",
                "facts": self.valid_facts(asset, endpoint, artifacts),
            },
            headers=self.headers,
        )
        self.assertEqual(evaluated.status_code, 201)
        first = evaluated.get_json()
        self.assertEqual(first["decision"], "NEEDS_VALIDATION")
        self.assertIsNone(first["review_inbox_id"])
        self.assertTrue(any("normalize" in item for item in first["missing_evidence"]))

    def test_high_risk_impact_is_scored_without_manual_review(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        facts = self.valid_facts(asset, endpoint, artifacts)
        facts["impact"]["categories"].append("cross_tenant")

        result = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation", "facts": facts,
        }, headers=self.headers).get_json()

        self.assertEqual(result["decision"], "APPROVE")
        self.assertTrue(any("extra scrutiny" in risk for risk in result["submission"]["triage_risks"]))

    def test_deterministic_rejections_validation_and_staleness(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])

        incomplete = self.valid_facts(asset, endpoint, artifacts)
        incomplete["reproducibility"].pop("baseline_artifact_id")
        response = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation", "facts": incomplete,
        }, headers=self.headers)
        self.assertEqual(response.get_json()["decision"], "NEEDS_VALIDATION")

        rejected = self.valid_facts(asset, endpoint, artifacts)
        rejected["technical_validity"]["version_disclosure_only"] = True
        response = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation", "facts": rejected,
        }, headers=self.headers)
        self.assertEqual(response.get_json()["rejection_reason"]["code"], "VERSION_DISCLOSURE_ONLY")

        approved = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation",
            "facts": self.valid_facts(asset, endpoint, artifacts),
        }, headers=self.headers).get_json()
        self.assertEqual(approved["decision"], "APPROVE")
        self.client.put(f"/api/v1/programs/{program['id']}/context", json={
            "policy": {"version": "changed", "default_eligible": True}
        }, headers=self.headers)
        blocked = self.client.post(f"/api/v1/hypotheses/{hypothesis['id']}/promote", json={}, headers=self.headers)
        self.assertEqual(blocked.status_code, 409)

    def test_uncited_reasoning_and_invalid_attempt_counts_are_rejected(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        body = {"hypothesis_id": hypothesis["id"], "phase": "validation", "facts": self.valid_facts(asset, endpoint, artifacts)}
        body["reasoning"] = {"claims": [{"claim": "impact is high"}]}
        response = self.client.post("/api/v1/evaluations/run", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "UNCITED_REASONING")
        body.pop("reasoning")
        body["facts"]["reproducibility"]["attempts"] = "many"
        response = self.client.post("/api/v1/evaluations/run", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 400)

    def test_model_reasoning_is_advisory_and_deterministic_gate_wins(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])

        facts = self.valid_facts(asset, endpoint, artifacts)
        facts["technical_validity"]["version_disclosure_only"] = True  # hard failure
        body = {
            "hypothesis_id": hypothesis["id"],
            "phase": "validation",
            "actor": "opencode",
            "facts": facts,
            # A cited model claim arguing for approval must not override the deterministic gate.
            "reasoning": {"claims": [
                {"claim": "cross-user read is proven", "evidence_refs": [f"artifact:{artifacts[1]}"]}
            ]},
        }
        response = self.client.post("/api/v1/evaluations/run", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        result = response.get_json()
        self.assertEqual(result["decision"], "REJECT")
        self.assertEqual(result["rejection_reason"]["code"], "VERSION_DISCLOSURE_ONLY")
        self.assertEqual(result["evaluator"]["type"], "hybrid")
        self.assertEqual(len(result["reasoning_claims"]), 1)

    def test_model_reasoning_cannot_cite_unrelated_artifact(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        body = {
            "hypothesis_id": hypothesis["id"],
            "phase": "validation",
            "facts": self.valid_facts(asset, endpoint, artifacts),
            "reasoning": {"claims": [{"claim": "hallucinated", "evidence_refs": ["artifact:999999"]}]},
        }
        response = self.client.post("/api/v1/evaluations/run", json=body, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "UNCITED_REASONING")

    def test_missing_model_output_yields_deterministic_decision(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        response = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation",
            "facts": self.valid_facts(asset, endpoint, artifacts),
        }, headers=self.headers)
        self.assertEqual(response.get_json()["decision"], "APPROVE")
        self.assertEqual(response.get_json()["evaluator"]["type"], "deterministic")

    def test_demonstrated_behavior_without_consequence_needs_validation(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        asset, endpoint, artifacts = self.prepare_validation_inputs(program["id"], hypothesis["id"])
        facts = self.valid_facts(asset, endpoint, artifacts)
        # A behavior is demonstrated, but no CIA impact and no category -> "so what?"
        facts["impact"] = {"confidentiality": "NONE", "integrity": "NONE", "availability": "NONE",
                           "categories": [], "demonstrated": ["the endpoint returned a 200"]}
        result = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"], "phase": "validation", "facts": facts,
        }, headers=self.headers).get_json()
        self.assertEqual(result["decision"], "NEEDS_VALIDATION")
        self.assertTrue(any("concrete security consequence" in m for m in result["missing_evidence"]))

    def test_boolean_demonstrated_value_returns_structured_validation_error(self):
        program = self.create_program()
        hypothesis = self.create_hypothesis(program["id"])
        response = self.client.post("/api/v1/evaluations/run", json={
            "hypothesis_id": hypothesis["id"],
            "phase": "validation",
            "facts": {"impact": {"demonstrated": True}},
        }, headers=self.headers)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "INVALID_EVALUATION")
        self.assertEqual(response.get_json()["error"]["message"], "facts.impact.demonstrated must be an array")

    def test_unexecuted_poc_blocks_submission_readiness(self):
        program, finding, asset, endpoint, artifacts = self.approve_and_promote()
        self.client.post("/api/v1/artifacts", json={
            "program_id": program["id"], "finding_id": finding["id"],
            "filename": "poc_invoice.py",
            "content": base64.b64encode(b"print('reproduced')").decode(),
            "metadata": {"kind": "executable_poc"},  # executed flag intentionally absent
        }, headers=self.headers)
        draft = self.client.post(f"/api/v1/findings/{finding['id']}/drafts", json={
            "title": "Cross-user invoice read", "description": "A user reads another's invoice.",
            "poc": "Run the attached script.", "summary": "Missing ownership check.",
            "impact": "Billing data exposure.", "cwe": "CWE-639", "cvss": 6.5,
        }, headers=self.headers).get_json()
        facts = self.valid_facts(asset, endpoint, artifacts, attempts=3)
        facts["severity"] = {
            "cvss_vector": "CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N",
            "suggested_bounty_severity": "medium", "justification": "Cross-user read.",
        }
        result = self.client.post("/api/v1/evaluations/run", json={
            "finding_id": finding["id"], "report_draft_id": draft["id"],
            "phase": "submission", "facts": facts,
        }, headers=self.headers).get_json()
        self.assertEqual(result["decision"], "NEEDS_IMPROVEMENT")
        self.assertTrue(any("executed=true" in hint for hint in result["improvement_hints"]))

    def test_prior_rejection_history_warns_similar_findings(self):
        program, finding, asset, endpoint, artifacts = self.approve_and_promote()
        resolved = self.client.patch(
            f"/api/v1/findings/{finding['id']}/status",
            json={"status": "duplicate", "resolution_code": "duplicate",
                  "resolution_note": "already reported by another researcher"},
            headers=self.headers,
        )
        self.assertEqual(resolved.status_code, 409)
        self.assertEqual(resolved.get_json()["error"]["code"], "EVALUATION_REQUIRED")

    def test_resolution_code_rejected_for_positive_status(self):
        program, finding, *_ = self.approve_and_promote()
        bad = self.client.patch(
            f"/api/v1/findings/{finding['id']}/status",
            json={"status": "debugging", "resolution_code": "duplicate"},
            headers=self.headers,
        )
        self.assertEqual(bad.status_code, 400)



if __name__ == "__main__":
    unittest.main()
