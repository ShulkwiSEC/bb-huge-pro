import os
import json
import tempfile
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mcp_server
from app import create_app, db
from app.models import Finding, Hypothesis, Note, Program, ReconJob, WebhookConfig
from sqlalchemy.exc import LegacyAPIWarning

warnings.filterwarnings("ignore", category=LegacyAPIWarning)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    DEV_KEY = "test-dev-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "txt", "md", "xml", "json", "html", "zip"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_NAME = "bb_huge_test"
    EVALUATION_ENFORCEMENT = "full"  # exercise the blocking gate; default is advisory


class V2ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, "test.db")
        upload_dir = os.path.join(self.tmpdir.name, "uploads")
        programs_root = os.path.join(self.tmpdir.name, "programs")
        harness_root = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
        os.makedirs(upload_dir, exist_ok=True)

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
            UPLOAD_FOLDER = upload_dir
            PROGRAMS_ROOT = programs_root
            HARNESS_ROOT = harness_root
            MEMORY_VAULT_ROOT = os.path.join(self.tmpdir.name, "vault")

        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _post_json(self, path, payload):
        return self.client.post(path, json=payload, headers=self.headers)

    def _patch_json(self, path, payload):
        return self.client.patch(path, json=payload, headers=self.headers)

    def _put_json(self, path, payload):
        return self.client.put(path, json=payload, headers=self.headers)

    def _get(self, path):
        return self.client.get(path, headers=self.headers)

    def _login(self):
        return self.client.post("/login", data={"dev_key": self.app.config["DEV_KEY"]}, follow_redirects=True)

    def _write_report(self, workspace_slug, filename, title):
        path = os.path.join(self.app.config["PROGRAMS_ROOT"], workspace_slug, "findings", filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(f"# {title}\n\n" + "Reproducible evidence and impact recorded for this synthetic test fixture.\n" * 5)
        return f"findings/{filename}"

    @patch("app.utils.notify_finding_created")
    def test_finding_creation_persists_victory_message_and_notifies(self, notify):
        response = self._post_json("/api/v1/findings", {
            "manual_import_reason": "Synthetic test fixture", "title": "Cross-tenant invoice access",
            "target": "api.example.test",
            "severity": "high",
            "victory_message": "I swapped the tenant-scoped invoice ID and recovered another account's PDF.",
        })

        self.assertEqual(response.status_code, 201)
        finding = response.get_json()
        self.assertEqual(finding["victory_message"], "I swapped the tenant-scoped invoice ID and recovered another account's PDF.")
        self.assertEqual(notify.call_args.args[0].id, finding["id"])

    def test_finding_creation_enforces_signal_pipeline_for_provider(self):
        response = self._post_json("/api/v1/findings", {
            "title": "Provider-authored test record",
            "target": "app.example.test",
            "agent": "opencode",
        })

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"]["code"], "SIGNAL_PIPELINE_REQUIRED")

    def test_manual_attribution_is_not_import_provenance(self):
        payload = {"title": "Imported record", "target": "app.example.test"}
        for reason in (None, "", "  ", True, {}):
            for agent in ("opencode", "manual", "other"):
                response = self._post_json("/api/v1/findings", {
                    **payload, "agent": agent, "manual_import_reason": reason,
                })
                self.assertEqual(response.status_code, 409)
        created = self._post_json("/api/v1/findings", {
            **payload, "agent": "opencode", "manual_import_reason": "Historical operator-provided draft",
        })
        self.assertEqual(created.status_code, 201)
        finding = self._get(f"/api/v1/findings/{created.get_json()['id']}").get_json()
        self.assertEqual(finding["lifecycle_state"], "DRAFT")
        self.assertIsNone(finding["current_evaluation"])
        self.assertEqual(finding["notes"][0]["agent"], "opencode")
        self.assertIn("Historical operator-provided draft", finding["notes"][0]["content"])
        self.assertIn("NOT VALIDATED", finding["notes"][0]["content"])

    def test_notes_require_a_finding_and_are_deleted_with_it(self):
        missing = self._post_json("/api/v1/findings/999/notes", {"content": "orphan"})
        self.assertEqual(missing.status_code, 404)
        with self.app.app_context():
            self.assertEqual(Note.query.count(), 0)

        with self.app.app_context():
            first_program = Program(name="First", workspace_slug="first")
            second_program = Program(name="Second", workspace_slug="second")
            first = Finding(program=first_program, title="First finding", target="first.test")
            db.session.add_all((first_program, second_program, first))
            db.session.commit()
            first_id = first.id
            second_program_id = second_program.id

        created = self._post_json(
            f"/api/v1/findings/{first_id}/notes", {"content": "first program only"}
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.client.delete(
            f"/api/v1/findings/{first_id}", headers=self.headers
        ).status_code, 200)

        with self.app.app_context():
            self.assertEqual(Note.query.filter_by(finding_id=first_id).count(), 0)
            second = Finding(program_id=second_program_id, title="Second finding", target="second.test")
            db.session.add(second)
            db.session.commit()
            self.assertEqual(second.id, first_id)
            self.assertEqual(second.notes, [])

    def test_finding_update_rejects_invalid_program_and_allows_reassignment(self):
        original = self._post_json("/api/v1/programs", {"name": "Original Program"}).get_json()
        replacement = self._post_json("/api/v1/programs", {"name": "Replacement Program"}).get_json()
        report_path = self._write_report(original["workspace_slug"], "linked-finding.md", "Linked finding")
        finding = self._post_json("/api/v1/findings", {
            "program_id": original["id"], "manual_import_reason": "Synthetic test fixture", "title": "Linked finding", "target": "app.test",
            "report_path": report_path,
        }).get_json()
        path = f"/api/v1/findings/{finding['id']}"

        self.assertEqual(self._patch_json(path, {"status": "debugging"}).get_json()["program_id"], original["id"])
        for invalid in (None, 0, max(original["id"], replacement["id"]) + 1):
            response = self._patch_json(path, {"program_id": invalid})
            self.assertIn(response.status_code, (400, 404))
            self.assertEqual(self._get(path).get_json()["program_id"], original["id"])

        response = self._patch_json(path, {"program_id": replacement["id"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["program_id"], replacement["id"])
        original_workspace = os.path.join(
            self.app.config["PROGRAMS_ROOT"], original["workspace_slug"], "findings",
            f"finding-{finding['id']}.generated.md",
        )
        replacement_workspace = os.path.join(
            self.app.config["PROGRAMS_ROOT"], replacement["workspace_slug"], "findings",
            f"finding-{finding['id']}.generated.md",
        )
        self.assertFalse(os.path.exists(original_workspace))
        self.assertTrue(os.path.exists(replacement_workspace))

    @patch("mcp_servers.webhook.create_webhook")
    @patch("mcp_servers.webhook.get_requests")
    @patch("mcp_servers.webhook.delete_request")
    def test_program_webhook_create_refresh_and_ownership(self, delete_request, get_requests, create_webhook):
        create_webhook.return_value = {
            "token": "token-1", "url": "https://webhook.site/token-1",
            "email": "token-1@emailhook.site", "dns": "token-1.dnshook.site",
        }
        program = self._post_json("/api/v1/programs", {"name": "Webhook Target"}).get_json()
        other = self._post_json("/api/v1/programs", {"name": "Other Target"}).get_json()
        created = self._post_json(
            f"/api/v1/programs/{program['id']}/webhooks",
            {"label": "Blind SSRF", "purpose": "ssrf", "created_by": "opencode"},
        )
        self.assertEqual(created.status_code, 201)
        webhook = created.get_json()

        get_requests.return_value = [{
            "uuid": "request-1", "type": "request", "method": "GET",
            "ip": "192.0.2.1", "url": "https://webhook.site/token-1?id=probe",
            "headers": {"user-agent": ["test"]}, "content": "callback",
            "created_at": "2026-09-12T12:00:00Z",
        }]
        path = f"/api/v1/programs/{program['id']}/webhooks/{webhook['id']}/refresh"
        self.assertEqual(self._post_json(path, {}).get_json()["new_callbacks"], 1)
        self.assertEqual(self._post_json(path, {}).get_json()["new_callbacks"], 0)
        callbacks = self._get(path.removesuffix("/refresh") + "/callbacks").get_json()["callbacks"]
        self.assertEqual(callbacks[0]["request_uuid"], "request-1")
        detail_path = path.removesuffix("/refresh") + f"/callbacks/{callbacks[0]['id']}"
        detail = self._get(detail_path).get_json()
        self.assertEqual(detail["headers"]["user-agent"], ["test"])
        self.assertEqual(detail["body"], "callback")
        self.assertIn("raw", detail)
        denied = self._get(
            f"/api/v1/programs/{other['id']}/webhooks/{webhook['id']}/callbacks"
        )
        self.assertEqual(denied.status_code, 400)
        self._login()
        page = self.client.get(f"/programs/{program['id']}?tab=webhooks")
        self.assertNotIn(b"<th>Webhook</th>", page.data)
        self.assertIn(b"webhook.site/token-1?id=probe", page.data)
        ui_detail = self.client.get(
            f"/programs/{program['id']}/webhook-callbacks/{callbacks[0]['id']}"
        ).get_json()
        self.assertEqual(ui_detail["request_uuid"], "request-1")
        action_base = f"/programs/{program['id']}/webhook-callbacks/{callbacks[0]['id']}"
        saved = self.client.post(action_base + "/save").get_json()
        self.assertTrue(saved["created"])
        self.assertFalse(self.client.post(action_base + "/save").get_json()["created"])
        with open(saved["artifact"]["path"], encoding="utf-8") as artifact_file:
            self.assertEqual(json.load(artifact_file)["body"], "callback")
        self.assertEqual(self.client.post(action_base + "/delete").status_code, 200)
        delete_request.assert_called_once_with("token-1", "request-1")
        self.assertEqual(self._get(detail_path).status_code, 404)

    def test_program_brief_includes_new_entities(self):
        program = self._post_json("/api/v1/programs", {"name": "Acme", "platform": "private"}).get_json()
        pid = program["id"]
        self._put_json(f"/api/v1/programs/{pid}/context", {"data": {"auth": "cookie"}})
        self._post_json(f"/api/v1/programs/{pid}/observations", {"title": "Odd redirect", "category": "auth"})
        self._post_json(f"/api/v1/programs/{pid}/hypotheses", {"title": "Possible auth bypass"})

        res = self._get(f"/api/v1/programs/{pid}/brief")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["program"]["name"], "Acme")
        self.assertEqual(data["counts"]["open_observations"], 1)
        self.assertEqual(data["counts"]["open_hypotheses"], 1)
        self.assertEqual(data["target_context"]["data"]["auth"], "cookie")

    def test_program_brief_includes_policy_gated_recon_tips(self):
        program = self._post_json("/api/v1/programs", {"name": "Tips Co", "platform": "private"}).get_json()
        pid = program["id"]
        self._put_json(f"/api/v1/programs/{pid}/context", {
            "data": {"policy": {"prohibited_testing_methods": ["automated_scanners"]}},
        })
        recon_dir = os.path.join(self.app.config["PROGRAMS_ROOT"], program["workspace_slug"], "recon", "js_miner")
        os.makedirs(recon_dir, exist_ok=True)
        with open(os.path.join(recon_dir, "endpoints.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"path": "/api/v1/user", "bundle_url": "https://tips.test/app.js"}) + "\n")

        data = self._get(f"/api/v1/programs/{pid}/brief").get_json()
        tips = data["recommended_next_actions"]
        self.assertTrue(tips)
        self.assertNotIn("ffuf", tips[0]["tip"].lower())

    def test_mcp_save_context_round_trip_preserves_one_data_layer(self):
        program = self._post_json("/api/v1/programs", {"name": "Context Target"}).get_json()
        pid = program["id"]
        context = {"engagement_type": "private"}

        with patch.object(
            mcp_server,
            "api_put",
            side_effect=lambda path, data: self._put_json(f"/api/v1{path}", data).get_json(),
        ), patch.object(
            mcp_server,
            "api_get",
            side_effect=lambda path: self._get(f"/api/v1{path}").get_json(),
        ):
            mcp_server.dispatch("bb_save_context", {"program_id": pid, "data": context})
            saved = mcp_server.dispatch("bb_get_context", {"program_id": pid})

        self.assertEqual(saved["data"], context)

    def test_workspace_sync_writes_db_authoritative_mirror(self):
        program = self._post_json("/api/v1/programs", {"name": "Mirror Target"}).get_json()
        pid = program["id"]
        observation = self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {"title": "Unexpected role", "summary": "Role returned before authorization"},
        ).get_json()
        workspace = os.path.join(self.app.config["PROGRAMS_ROOT"], program["workspace_slug"])
        observation_path = os.path.join(workspace, "observations", f"observation-{observation['id']}.generated.md")
        self.assertTrue(os.path.exists(observation_path))
        self._post_json(
            f"/api/v1/programs/{pid}/hypotheses",
            {"title": "Possible role bypass", "observation_id": observation["id"]},
        )

        response = self._post_json(f"/api/v1/programs/{pid}/workspace/sync", {})

        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["counts"]["observations"], 1)
        with open(observation_path, encoding="utf-8") as mirror:
            text = mirror.read()
        self.assertIn("Unexpected role", text)
        self.assertIn("Changes will be overwritten", text)
        self.assertTrue(os.path.exists(os.path.join(workspace, "surface", "assets.json")))

    def test_api_mutation_hook_refreshes_context_without_ai_or_cli(self):
        program = self._post_json("/api/v1/programs", {"name": "Hook Target"}).get_json()
        pid = program["id"]
        response = self._put_json(f"/api/v1/programs/{pid}/context", {"data": {"auth": "cookie"}})
        self.assertEqual(response.status_code, 201)
        context_path = os.path.join(
            self.app.config["PROGRAMS_ROOT"], program["workspace_slug"], "surface", "context.json"
        )
        with open(context_path, encoding="utf-8") as context_file:
            self.assertEqual(json.load(context_file), {"auth": "cookie"})

    def test_workspace_sync_reports_report_drift(self):
        program = self._post_json("/api/v1/programs", {"name": "Drift Target"}).get_json()
        pid = program["id"]
        # Deliberately not <fid>-*.md, since the "missing hand report" assertion below
        # requires the fid-prefixed glob under findings/ to find nothing yet.
        report_path = self._write_report(program["workspace_slug"], "report-path-source.md", "Original title")
        finding = self._post_json(
            "/api/v1/findings",
            {"program_id": pid, "manual_import_reason": "Synthetic test fixture", "title": "Original title", "target": "app.test",
             "status": "debugging", "report_path": report_path},
        ).get_json()
        fid = finding["id"]
        # Drift detection is the subject here, not the promotion gate: put the finding
        # into a reportable state directly.
        with self.app.app_context():
            db.session.get(Finding, fid).status = "confirmed"
            db.session.commit()
        workspace = os.path.join(self.app.config["PROGRAMS_ROOT"], program["workspace_slug"])

        # confirmed finding with no hand report -> missing drift
        drift = self._post_json(f"/api/v1/programs/{pid}/workspace/sync", {}).get_json()["report_drift"]
        self.assertEqual([(d["finding_id"], d["kind"]) for d in drift], [(fid, "missing")])

        # hand file containing the current title -> no drift
        hand = os.path.join(workspace, "findings", f"{fid}-original-title.md")
        with open(hand, "w", encoding="utf-8") as fh:
            fh.write("# Original title\n\nbody\n")
        drift = self._post_json(f"/api/v1/programs/{pid}/workspace/sync", {}).get_json()["report_drift"]
        self.assertEqual(drift, [])

        # rename the finding in the portal -> stale drift on the untouched hand file
        self._patch_json(f"/api/v1/findings/{fid}", {"title": "Renamed after alignment"})
        drift = self._post_json(f"/api/v1/programs/{pid}/workspace/sync", {}).get_json()["report_drift"]
        self.assertEqual([(d["finding_id"], d["kind"], d["path"]) for d in drift], [(fid, "stale", hand)])

    @patch("app.utils.notify_event_async")
    def test_inbox_create_filter_answer_and_portal_render(self, notify):
        program = self._post_json("/api/v1/programs", {"name": "Inbox Target"}).get_json()
        created = self._post_json(
            "/api/v1/inbox",
            {
                "program_id": program["id"],
                "agent": "validator",
                "kind": "blocker",
                "priority": "high",
                "subject": "Need a second account",
                "message": "BOLA validation requires another test identity.",
                "options": [{"label": "Provide account", "description": "Continue validation."}],
                "recommended": "Provide account",
            },
        )
        self.assertEqual(created.status_code, 201)
        message = created.get_json()
        notify.assert_called_once()

        filtered = self._get(
            f"/api/v1/inbox?program_id={program['id']}&agent=validator&status=pending&kind=blocker"
        ).get_json()
        self.assertEqual(filtered["count"], 1)
        self.assertEqual(filtered["messages"][0]["priority"], "high")

        answered = self._patch_json(
            f"/api/v1/inbox/{message['id']}/answer", {"answer": "Use account B"}
        )
        self.assertEqual(answered.status_code, 200)
        self.assertEqual(answered.get_json()["status"], "answered")
        self.assertEqual(answered.get_json()["answer"], "Use account B")
        self._login()
        page = self.client.get("/inbox?status=answered&agent=validator")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Need a second account", page.data)

    def test_inbox_discord_routing_toggles_existing_webhook(self):
        with self.app.app_context():
            webhook = WebhookConfig(
                name="Inbox Discord",
                wtype="discord",
                url_or_token="https://discord.com/api/webhooks/1/test",
                active=True,
            )
            webhook.events = ["finding.created"]
            db.session.add(webhook)
            db.session.commit()
            webhook_id = webhook.id

        self._login()
        response = self.client.post(
            "/inbox/settings", data={"webhook_ids": str(webhook_id)}, follow_redirects=True
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertIn("inbox.created", db.session.get(WebhookConfig, webhook_id).events)

        self.client.post("/inbox/settings", data={}, follow_redirects=True)
        with self.app.app_context():
            self.assertNotIn("inbox.created", db.session.get(WebhookConfig, webhook_id).events)

    def test_observation_to_hypothesis_to_finding_promotion_flow(self):
        program = self._post_json("/api/v1/programs", {"name": "Target"}).get_json()
        pid = program["id"]
        observation = self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {
                "title": "Profile ID changes leak data",
                "summary": "Changing numeric id changes returned profile.",
                "category": "access_control",
                "confidence": "medium",
            },
        ).get_json()

        promoted_hypothesis = self._post_json(
            f"/api/v1/observations/{observation['id']}/promote",
            {
                "weakness_hint": "IDOR",
                "cwe": "CWE-639",
                "severity_hint": "high",
                "attack_path": "Swap profile ids across accounts",
                "impact_hypothesis": "Read another user's data",
            },
        )
        self.assertEqual(promoted_hypothesis.status_code, 201)
        hypothesis = promoted_hypothesis.get_json()["hypothesis"]
        self.assertEqual(promoted_hypothesis.get_json()["observation"]["status"], "promoted")

        # Hypothesis -> finding promotion is now gated on a current APPROVE validation
        # evaluation. The approved happy path is covered in test_evaluations.py.
        promoted_finding = self._post_json(
            f"/api/v1/hypotheses/{hypothesis['id']}/promote",
            {
                "target": "api.example.test",
                "severity": "high",
                "confidence": "high",
                "description": "Confirmed across two accounts",
                "poc": "1. Login as A\n2. Request B's profile",
            },
        )
        self.assertEqual(promoted_finding.status_code, 409)
        self.assertEqual(promoted_finding.get_json()["error"]["code"], "EVALUATION_REQUIRED")
        self.assertEqual(promoted_finding.get_json()["required_decision"], "APPROVE")

    def test_similarity_check(self):
        program = self._post_json("/api/v1/programs", {"name": "Example Program"}).get_json()
        pid = program["id"]
        report_path = self._write_report(program["workspace_slug"], "idor-profile.md", "IDOR in profile endpoint")
        finding = self._post_json(
            "/api/v1/findings",
            {
                "program_id": pid,
                "manual_import_reason": "Synthetic test fixture", "title": "IDOR in profile endpoint",
                "target": "api.example.test",
                "severity": "high",
                "status": "debugging",
                "cwe": "CWE-639",
                "report_path": report_path,
            },
        ).get_json()

        similarity = self._post_json(
            "/api/v1/similarity/check",
            {
                "program_id": pid,
                "title": "IDOR profile endpoint",
                "target": "api.example.test",
                "cwe": "CWE-639",
                "description": "profile id reveals another user profile",
            },
        )
        self.assertEqual(similarity.status_code, 200)
        similarity_json = similarity.get_json()
        self.assertTrue(similarity_json["exact_matches"] or similarity_json["likely_duplicates"])

    def test_share_finding(self):
        # Create a program and finding
        program = self._post_json("/api/v1/programs", {"name": "Test Share Prog"}).get_json()
        pid = program["id"]
        report_path = self._write_report(program["workspace_slug"], "sql-injection-search.md", "SQL Injection in Search")
        finding = self._post_json(
            "/api/v1/findings",
            {
                "program_id": pid,
                "manual_import_reason": "Synthetic test fixture", "title": "SQL Injection in Search",
                "target": "api.example.test",
                "severity": "critical",
                "status": "debugging",
                "report_path": report_path,
            },
        ).get_json()
        fid = finding["id"]

        # Authenticate session
        with self.client.session_transaction() as sess:
            sess["authenticated"] = True

        mock_response = {
            "full_url": "https://privatebin.net/?testslug#key"
        }
        mock_send = Mock(return_value=mock_response)

        with patch.dict("sys.modules", {"privatebinapi": SimpleNamespace(send=mock_send)}):
            res = self.client.post(
                f"/findings/{fid}/share",
                data={
                    "passphrase": "test-password",
                    "expiration": "1week",
                    "burn_after_reading": "false"
                }
            )
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data["success"])
            self.assertEqual(data["url"], "https://privatebin.net/?testslug#key")
            self.assertEqual(data["passphrase"], "test-password")

            # Check that mock_send was called with the right data
            mock_send.assert_called_once_with(
                "https://privatebin.net/",
                text=mock_send.call_args[1]["text"],
                password="test-password",
                expiration="1week",
                formatting="markdown",
                burn_after_reading=False
            )
            self.assertIn("# Security Research Report — SQL Injection in Search", mock_send.call_args[1]["text"])
            self.assertIn("DRAFT — NOT VALIDATED", mock_send.call_args[1]["text"])

    def test_finding_detail_renders_every_component_tab(self):
        finding = self._post_json(
            "/api/v1/findings",
            {
                "manual_import_reason": "Synthetic test fixture", "title": "Componentized finding",
                "target": "app.example.test",
                "severity": "medium",
                "status": "debugging",
                "description": "## Summary\nVerified behavior.",
                "poc": "```http\nGET / HTTP/1.1\n```",
            },
        ).get_json()
        self._login()

        response = self.client.get(f"/findings/{finding['id']}")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for tab in ("writeup", "hypothesis", "artifacts", "evaluation", "related", "notes"):
            self.assertIn(f'id="tab-{tab}"', html)
        self.assertIn('class="finding-header severity-theme-medium"', html)
        self.assertNotIn("severity-signal", html)
        self.assertIn("css/finding-detail.css", html)
        self.assertIn("js/finding-detail.js", html)

    def test_work_queue_next_claim_release_and_drop_off(self):
        program = self._post_json("/api/v1/programs", {"name": "Queue Co"}).get_json()
        pid = program["id"]
        hyp = self._post_json(
            f"/api/v1/programs/{pid}/hypotheses",
            {"title": "Possible SSRF via webhook URL"},
        ).get_json()

        # Not claimed yet -> shows up as next
        res = self._get(f"/api/v1/work-queue/next?kind=validate&program_id={pid}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["item"]["id"], hyp["id"])

        # Claim it
        claim = self._post_json(
            "/api/v1/work-queue/claim",
            {"kind": "validate", "id": hyp["id"], "claimed_by": "bountyforge:validator"},
        )
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.get_json()["outcome"], "claimed")
        self.assertEqual(claim.get_json()["item"]["claimed_by"], "bountyforge:validator")

        # Same owner renews the lease without opening a duplicate assignment.
        renewed = self._post_json(
            "/api/v1/work-queue/claim",
            {"kind": "validate", "id": hyp["id"], "claimed_by": "bountyforge:validator"},
        )
        self.assertEqual(renewed.status_code, 200)
        self.assertEqual(renewed.get_json()["outcome"], "renewed")

        # No longer claimable -> next returns null
        res = self._get(f"/api/v1/work-queue/next?kind=validate&program_id={pid}")
        self.assertIsNone(res.get_json()["item"])

        # Double-claim is rejected
        dup = self._post_json(
            "/api/v1/work-queue/claim",
            {"kind": "validate", "id": hyp["id"], "claimed_by": "someone-else"},
        )
        self.assertEqual(dup.status_code, 409)

        # Claiming a nonexistent id 404s
        missing = self._post_json(
            "/api/v1/work-queue/claim",
            {"kind": "validate", "id": 999999, "claimed_by": "x"},
        )
        self.assertEqual(missing.status_code, 404)

        # Release puts it back in the pool
        wrong_release = self._post_json(
            "/api/v1/work-queue/release",
            {"kind": "validate", "id": hyp["id"], "claimed_by": "someone-else"},
        )
        self.assertEqual(wrong_release.status_code, 409)

        release = self._post_json(
            "/api/v1/work-queue/release",
            {"kind": "validate", "id": hyp["id"], "claimed_by": "bountyforge:validator"},
        )
        self.assertEqual(release.status_code, 200)
        self.assertIsNone(release.get_json()["item"]["claimed_by"])

        res = self._get(f"/api/v1/work-queue/next?kind=validate&program_id={pid}")
        self.assertEqual(res.get_json()["item"]["id"], hyp["id"])

        # Leaving the ready filter (here: promotion sets status "promoted") drops the
        # item off the queue. Promotion is gated on APPROVE (covered in
        # test_evaluations.py); this test owns the claim/release mechanics, so it moves
        # the status directly.
        with self.app.app_context():
            db.session.get(Hypothesis, hyp["id"]).status = "promoted"
            db.session.commit()

        res = self._get(f"/api/v1/work-queue/next?kind=validate&program_id={pid}")
        self.assertIsNone(res.get_json()["item"])

    def test_work_queue_invalid_kind_rejected(self):
        res = self._get("/api/v1/work-queue/next?kind=bogus")
        self.assertEqual(res.status_code, 400)

    def test_observation_priority_orders_triage_queue(self):
        program = self._post_json("/api/v1/programs", {"name": "Priority Co"}).get_json()
        pid = program["id"]

        # Created out of priority order (cold first, hot last) to prove the queue
        # sorts by priority, not insertion/updated order.
        cold = self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {"title": "Cold signal", "priority": "cold"},
        ).get_json()
        self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {"title": "Warm signal", "priority": "warm", "rationale": "maybe"},
        )
        hot = self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {
                "title": "Hot signal",
                "priority": "hot",
                "rationale": "admin API, no rate limit, reflects user input",
            },
        ).get_json()

        # priority + rationale persist on create
        self.assertEqual(hot["priority"], "hot")
        self.assertEqual(hot["rationale"], "admin API, no rate limit, reflects user input")

        # Triage dequeues hot first, then warm, then cold — regardless of insert order
        seen = []
        for expected in ("hot", "warm", "cold"):
            res = self._get(f"/api/v1/work-queue/next?kind=triage&program_id={pid}")
            item = res.get_json()["item"]
            self.assertEqual(item["priority"], expected)
            seen.append(item["priority"])
            self._post_json(
                "/api/v1/work-queue/claim",
                {"kind": "triage", "id": item["id"], "claimed_by": "t"},
            )
        self.assertEqual(seen, ["hot", "warm", "cold"])

        # Re-prioritising via PATCH works, and default priority is warm
        default = self._post_json(
            f"/api/v1/programs/{pid}/observations", {"title": "No priority given"}
        ).get_json()
        self.assertEqual(default["priority"], "warm")
        bumped = self._patch_json(
            f"/api/v1/observations/{default['id']}",
            {"priority": "hot", "rationale": "escalated"},
        ).get_json()
        self.assertEqual(bumped["priority"], "hot")

        # An invalid priority is rejected
        bad = self._post_json(
            f"/api/v1/programs/{pid}/observations",
            {"title": "bad", "priority": "nuclear"},
        )
        self.assertEqual(bad.status_code, 400)
        # (cold was created but never dequeued before hot/warm — proven above)
        self.assertEqual(cold["priority"], "cold")

    def test_session_save_upserts_and_redacts_by_default(self):
        program = self._post_json("/api/v1/programs", {"name": "Session Co"}).get_json()
        pid = program["id"]

        save = self._post_json(
            f"/api/v1/programs/{pid}/sessions",
            {
                "label": "user_a",
                "base_url": "https://app.example.test",
                "auth_type": "cookie",
                "cookies": {"session": "abc123"},
                "headers": {},
                "captured_by": "bb-import-har",
            },
        )
        self.assertEqual(save.status_code, 201)
        sid = save.get_json()["id"]
        self.assertEqual(save.get_json()["cookies"], {"session": "abc123"})

        # Default list redacts secrets
        listed = self._get(f"/api/v1/programs/{pid}/sessions")
        self.assertEqual(listed.status_code, 200)
        row = listed.get_json()[0]
        self.assertNotIn("cookies", row)
        self.assertNotIn("headers", row)

        # include_secret=1 reveals them
        listed_secret = self._get(f"/api/v1/programs/{pid}/sessions?include_secret=1")
        self.assertEqual(listed_secret.get_json()[0]["cookies"], {"session": "abc123"})

        # Re-saving the same label upserts in place (same id, not a new row)
        resave = self._post_json(
            f"/api/v1/programs/{pid}/sessions",
            {"label": "user_a", "cookies": {"session": "refreshed456"}},
        )
        self.assertEqual(resave.status_code, 201)
        self.assertEqual(resave.get_json()["id"], sid)
        all_sessions = self._get(f"/api/v1/programs/{pid}/sessions").get_json()
        self.assertEqual(len(all_sessions), 1)

    def test_session_active_lookup_is_per_label(self):
        program = self._post_json("/api/v1/programs", {"name": "Multi Account Co"}).get_json()
        pid = program["id"]
        self._post_json(f"/api/v1/programs/{pid}/sessions", {"label": "user_a", "cookies": {"session": "a-token"}})
        self._post_json(f"/api/v1/programs/{pid}/sessions", {"label": "user_b", "cookies": {"session": "b-token"}})

        res_a = self._get(f"/api/v1/programs/{pid}/sessions/active?label=user_a")
        self.assertEqual(res_a.status_code, 200)
        self.assertEqual(res_a.get_json()["cookies"], {"session": "a-token"})

        res_b = self._get(f"/api/v1/programs/{pid}/sessions/active?label=user_b")
        self.assertEqual(res_b.get_json()["cookies"], {"session": "b-token"})

        missing = self._get(f"/api/v1/programs/{pid}/sessions/active?label=nonexistent")
        self.assertEqual(missing.status_code, 404)

    def test_session_update_marks_invalid(self):
        program = self._post_json("/api/v1/programs", {"name": "Expiry Co"}).get_json()
        pid = program["id"]
        save = self._post_json(f"/api/v1/programs/{pid}/sessions", {"label": "default", "cookies": {"session": "x"}})
        sid = save.get_json()["id"]

        update = self._patch_json(f"/api/v1/sessions/{sid}", {"status": "invalid"})
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.get_json()["status"], "invalid")

        fetched = self._get(f"/api/v1/programs/{pid}/sessions/active?label=default")
        self.assertEqual(fetched.get_json()["status"], "invalid")

    def test_expired_session_is_detected_without_returning_secrets(self):
        program = self._post_json("/api/v1/programs", {"name": "Expired Co"}).get_json()
        pid = program["id"]
        self._post_json(f"/api/v1/programs/{pid}/sessions", {
            "label": "attacker", "cookies": {"session": "secret"},
            "expires_at": "2000-01-01T00:00:00Z",
        })
        response = self._get(f"/api/v1/programs/{pid}/sessions/active?label=attacker")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["session"]["status"], "expired")
        self.assertNotIn("cookies", response.get_json()["session"])

    def test_recon_batch_import_and_duplicate_skip(self):
        program = self._post_json("/api/v1/programs", {"name": "Recon Co"}).get_json()
        pid = program["id"]

        first = self._post_json(
            f"/api/v1/programs/{pid}/recon/batch",
            {"entries": [
                {"category": "subdomain", "value": "a.example.test", "source": "subfinder"},
                {"category": "subdomain", "value": "b.example.test", "source": "subfinder"},
                {"category": "subdomain", "value": ""},  # invalid -> error
            ]},
        )
        self.assertEqual(first.status_code, 201)
        body = first.get_json()
        self.assertEqual(body["total_created"], 2)
        self.assertEqual(body["total_errors"], 1)

        # Re-importing the same two values skips them as duplicates
        second = self._post_json(
            f"/api/v1/programs/{pid}/recon/batch",
            {"entries": [
                {"category": "subdomain", "value": "a.example.test"},
                {"category": "subdomain", "value": "c.example.test"},
            ]},
        )
        self.assertEqual(second.get_json()["total_created"], 1)
        self.assertEqual(second.get_json()["total_skipped_duplicates"], 1)

    def test_endpoints_batch_auto_creates_asset_and_skips_duplicates(self):
        program = self._post_json("/api/v1/programs", {"name": "Endpoint Co"}).get_json()
        pid = program["id"]

        first = self._post_json(
            f"/api/v1/programs/{pid}/endpoints/batch",
            {"endpoints": [
                {"identifier": "api.example.test", "path": "/v1/users", "method": "GET"},
                {"identifier": "api.example.test", "path": "/v1/orders", "method": "POST"},
            ]},
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.get_json()["total_created"], 2)

        # The asset was auto-created
        assets = self._get(f"/api/v1/programs/{pid}/assets").get_json()
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["identifier"], "api.example.test")
        self.assertEqual(assets[0]["kind"], "subdomain")

        # Re-importing the same (asset, method, path) is skipped
        second = self._post_json(
            f"/api/v1/programs/{pid}/endpoints/batch",
            {"endpoints": [{"identifier": "api.example.test", "path": "/v1/users", "method": "GET"}]},
        )
        self.assertEqual(second.get_json()["total_skipped_duplicates"], 1)

        # Cross-asset search finds it
        search = self._get(f"/api/v1/programs/{pid}/endpoints/search?q=orders")
        self.assertEqual(len(search.get_json()), 1)
        self.assertEqual(search.get_json()[0]["path"], "/v1/orders")

    def test_recon_summary_counts(self):
        program = self._post_json("/api/v1/programs", {"name": "Summary Co"}).get_json()
        pid = program["id"]
        self._post_json(
            f"/api/v1/programs/{pid}/recon/batch",
            {"entries": [
                {"category": "subdomain", "value": "x.example.test"},
                {"category": "subdomain", "value": "y.example.test"},
                {"category": "technology", "value": "React"},
            ]},
        )
        self._post_json(
            f"/api/v1/programs/{pid}/endpoints/batch",
            {"endpoints": [{"identifier": "x.example.test", "path": "/a"}]},
        )

        summary = self._get(f"/api/v1/programs/{pid}/recon/summary").get_json()
        self.assertEqual(summary["recon_by_category"]["subdomain"], 2)
        self.assertEqual(summary["recon_by_category"]["technology"], 1)
        self.assertEqual(summary["recon_total"], 3)
        self.assertEqual(summary["assets_total"], 1)
        self.assertEqual(summary["endpoints_total"], 1)

    def test_list_endpoints_and_assets_support_search_and_pagination(self):
        program = self._post_json("/api/v1/programs", {"name": "Paginate Co"}).get_json()
        pid = program["id"]
        self._post_json(
            f"/api/v1/programs/{pid}/endpoints/batch",
            {"endpoints": [
                {"identifier": "host1.example.test", "path": "/admin"},
                {"identifier": "host1.example.test", "path": "/login"},
            ]},
        )
        asset_id = self._get(f"/api/v1/programs/{pid}/assets").get_json()[0]["id"]

        filtered = self._get(f"/api/v1/assets/{asset_id}/endpoints?q=admin")
        self.assertEqual(len(filtered.get_json()), 1)
        self.assertEqual(filtered.get_json()[0]["path"], "/admin")

        limited = self._get(f"/api/v1/assets/{asset_id}/endpoints?limit=1")
        self.assertEqual(len(limited.get_json()), 1)

    def test_restart_scripts_rejects_wrong_dev_key(self):
        self._login()
        program = self._post_json("/api/v1/programs", {"name": "Restart Co"}).get_json()
        pid = program["id"]

        res = self.client.post(
            f"/programs/{pid}/scripts/restart",
            data={"confirm_key": "wrong-key"},
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Incorrect key", res.data)
        with self.app.app_context():
            self.assertEqual(ReconJob.query.filter_by(program_id=pid).count(), 0)

    def test_restart_scripts_queues_the_full_plan_on_the_worker_and_never_twice(self):
        self._login()
        pid = self._post_json("/api/v1/programs", {"name": "Kickoff Co", "scope_in": "*.kickoff.example.test"}).get_json()["id"]
        data = {"confirm_key": self.app.config["DEV_KEY"]}
        with patch("app.pipelines.queue.ensure_worker") as wake, patch("threading.Thread.start", side_effect=AssertionError("no thread in the web process")):
            res = self.client.post(f"/programs/{pid}/scripts/restart", data=data, follow_redirects=True)
            self.assertEqual(res.status_code, 200)
            self.assertIn(b"restarted", res.data)
            self.client.post(f"/programs/{pid}/scripts/restart", data=data)  # pressed again: attaches to the same run
            self.assertGreaterEqual(wake.call_count, 1)
        with self.app.app_context():
            (job,) = ReconJob.query.filter_by(program_id=pid).all()
            self.assertEqual((job.status, job.triggered_by), ("queued", "web-ui"))
            self.assertTrue(job.run_id)

    def test_restart_scripts_without_scope_says_so_instead_of_starting_nothing(self):
        self._login()
        pid = self._post_json("/api/v1/programs", {"name": "No Scope Co"}).get_json()["id"]
        res = self.client.post(f"/programs/{pid}/scripts/restart", data={"confirm_key": self.app.config["DEV_KEY"]}, follow_redirects=True)
        self.assertIn(b"No in-scope", res.data)
        with self.app.app_context():
            self.assertEqual(ReconJob.query.filter_by(program_id=pid).count(), 0)

    def test_recon_job_tool_not_found_marks_job_failed(self):
        """Exercise the realistic path where a tool is missing:
        the job must fail cleanly with a clear error, never hang silently."""
        from app.pipelines.recon import automatic_scripts as recon_runner

        program = self._post_json("/api/v1/programs", {"name": "No Tools Co"}).get_json()
        pid = program["id"]
        self._post_json(f"/api/v1/programs/{pid}/assets", {"kind": "domain", "identifier": "example.test"})
        with self.app.app_context():
            job = ReconJob(program_id=pid, status="running", triggered_by="test")
            db.session.add(job)
            db.session.commit()
            job_id = job.id

        with patch.object(
            recon_runner, "_run_tool", return_value=([], "tool not found in PATH")
        ):
            recon_runner.run_recon_job(self.app, job_id)

        with self.app.app_context():
            job = ReconJob.query.get(job_id)
            self.assertEqual(job.status, "failed")
            self.assertIsNotNone(job.error)
            self.assertIsNotNone(job.finished_at)

    def test_recon_job_mid_run_crash_never_leaves_job_stuck_running(self):
        """An unexpected exception mid-run must not leave status='running'
        forever — that would silently lock out every future restart via the
        already_running guard, with no diagnostic trail."""
        from app.pipelines.recon import automatic_scripts as recon_runner

        program = self._post_json("/api/v1/programs", {"name": "Crash Co"}).get_json()
        pid = program["id"]
        self._post_json(f"/api/v1/programs/{pid}/assets", {"kind": "domain", "identifier": "example.test"})
        with self.app.app_context():
            job = ReconJob(program_id=pid, status="running", triggered_by="test")
            db.session.add(job)
            db.session.commit()
            job_id = job.id

        with patch.object(recon_runner, "_run_tool", side_effect=RuntimeError("boom")):
            recon_runner.run_recon_job(self.app, job_id)

        with self.app.app_context():
            job = ReconJob.query.get(job_id)
            self.assertEqual(job.status, "failed")
            self.assertIn("boom", job.error)
            self.assertIsNotNone(job.finished_at)

    def test_assets_batch_accepts_a_plain_text_host_list(self):
        """bb_batch_add_assets' `text` path: paste a Scope.txt-shaped block, not typed objects."""
        program = self._post_json("/api/v1/programs", {"name": "Text Batch Co"}).get_json()
        pid = program["id"]
        resp = self._post_json(f"/api/v1/programs/{pid}/assets/batch", {
            "text": "# comment\napi.textbatch.test\nwww.textbatch.test\n\nhttps://scheme.textbatch.test/path\n",
        })
        self.assertEqual(resp.status_code, 201)
        data = resp.get_json()
        self.assertEqual(data["total_created"], 3)
        identifiers = sorted(a["identifier"] for a in data["created"])
        self.assertEqual(identifiers, ["api.textbatch.test", "scheme.textbatch.test", "www.textbatch.test"])

    def test_coverage_is_resumable_blocks_repeats_and_defines_exhaustion(self):
        program = self._post_json("/api/v1/programs", {"name": "Coverage Co"}).get_json()
        pid = program["id"]
        asset = self._post_json(
            f"/api/v1/programs/{pid}/assets", {"kind": "api_host", "identifier": "api.example.test"}
        ).get_json()
        endpoint = self._post_json(
            f"/api/v1/assets/{asset['id']}/endpoints", {"method": "GET", "path": "/users/{id}", "auth_required": True}
        ).get_json()
        payload = {
            "vulnerability_class": "BOLA", "identity_label": "attacker",
            "request_variant": "victim-user-id", "agent": "opencode",
        }
        created = self._post_json(f"/api/v1/endpoints/{endpoint['id']}/coverage", payload)
        self.assertEqual(created.status_code, 201)
        cid = created.get_json()["id"]

        duplicate = self._post_json(f"/api/v1/endpoints/{endpoint['id']}/coverage", payload)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.get_json()["existing"]["duplicate_attempts"], 1)
        existing = self._post_json("/api/v1/similarity/check", {
            "endpoint_id": endpoint["id"], **payload,
        }).get_json()
        self.assertEqual(existing["exact_matches"][0]["kind"], "coverage")
        fresh = self._post_json("/api/v1/similarity/check", {
            "endpoint_id": endpoint["id"], "vulnerability_class": "ssrf",
        })
        self.assertEqual(fresh.status_code, 200)
        self.assertEqual(fresh.get_json()["exact_matches"], [])

        summary = self._get(f"/api/v1/programs/{pid}/coverage").get_json()["summary"]
        self.assertFalse(summary["exhausted"])
        self.assertEqual(summary["incomplete_checks"], 1)
        missing_evidence = self._patch_json(f"/api/v1/coverage/{cid}", {"status": "passed"})
        self.assertEqual(missing_evidence.status_code, 400)
        done = self._patch_json(
            f"/api/v1/coverage/{cid}", {"status": "passed", "evidence": "artifact:17 HTTP 403"}
        )
        self.assertEqual(done.status_code, 200)
        summary = self._get(f"/api/v1/programs/{pid}/coverage").get_json()["summary"]
        self.assertTrue(summary["exhausted"])
        self.assertEqual(summary["by_status"]["passed"], 1)

    @patch("app.services.cve_lookup._query_nvd")
    def test_recon_cve_lookup_by_tech_and_by_recon_entry(self, query_nvd):
        query_nvd.return_value = [{
            "cve": {
                "id": "CVE-2021-41773",
                "descriptions": [{"lang": "en", "value": "Path traversal in nginx config"}],
                "metrics": {"cvssMetricV31": [{"cvssData": {
                    "baseScore": 9.8, "baseSeverity": "CRITICAL", "vectorString": "AV:N",
                }}]},
                "published": "2021-01-01T00:00:00",
            }
        }]
        program = self._post_json("/api/v1/programs", {"name": "CVE Co"}).get_json()
        pid = program["id"]

        by_tech = self._post_json(
            f"/api/v1/programs/{pid}/recon/cve-lookup", {"tech": "nginx", "version": "1.18.0"}
        )
        self.assertEqual(by_tech.status_code, 200)
        cves = by_tech.get_json()["cves"]
        self.assertEqual(cves[0]["id"], "CVE-2021-41773")
        self.assertEqual(cves[0]["severity"], "CRITICAL")

        recon = self._post_json(
            f"/api/v1/programs/{pid}/recon", {"category": "technology", "value": "nginx 1.18.0"}
        ).get_json()
        by_entry = self._post_json(
            f"/api/v1/programs/{pid}/recon/cve-lookup", {"recon_entry_id": recon["id"]}
        )
        self.assertEqual(by_entry.status_code, 200)
        self.assertEqual(by_entry.get_json()["tech"], "nginx 1.18.0")

        missing = self._post_json(f"/api/v1/programs/{pid}/recon/cve-lookup", {})
        self.assertEqual(missing.status_code, 400)


if __name__ == "__main__":
    unittest.main()
