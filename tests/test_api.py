import os
import json
import signal
import tempfile
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import create_app, db
from app.models import ReconJob, WebhookConfig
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


class V2ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, "test.db")
        upload_dir = os.path.join(self.tmpdir.name, "uploads")
        programs_root = os.path.join(self.tmpdir.name, "programs")
        harness_root = os.path.join(self.tmpdir.name, ".claude")
        os.makedirs(upload_dir, exist_ok=True)
        os.makedirs(harness_root, exist_ok=True)

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
            UPLOAD_FOLDER = upload_dir
            PROGRAMS_ROOT = programs_root
            HARNESS_ROOT = harness_root

        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

    def tearDown(self):
        # the worker registry is a module global — clear it so a mocked worker in
        # one test doesn't leak into another (fresh DBs reuse program id 1).
        from app.routes.api import _WORKERS
        _WORKERS.clear()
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
        activity = self._get(f"/api/v1/programs/{program['id']}/events?after=0").get_json()["events"]
        self.assertEqual([event["type"] for event in activity], ["question", "question_answered"])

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

        promoted_finding = self._post_json(
            f"/api/v1/hypotheses/{hypothesis['id']}/promote",
            {
                "target": "api.example.test",
                "severity": "high",
                "status": "confirmed",
                "confidence": "high",
                "description": "Confirmed across two accounts",
                "poc": "1. Login as A\n2. Request B's profile",
            },
        )
        self.assertEqual(promoted_finding.status_code, 201)
        finding = promoted_finding.get_json()["finding"]
        self.assertEqual(finding["hypothesis_id"], hypothesis["id"])
        self.assertEqual(promoted_finding.get_json()["hypothesis"]["status"], "promoted")

    def test_similarity_check(self):
        program = self._post_json("/api/v1/programs", {"name": "Example Program"}).get_json()
        pid = program["id"]
        finding = self._post_json(
            "/api/v1/findings",
            {
                "program_id": pid,
                "title": "IDOR in profile endpoint",
                "target": "api.example.test",
                "severity": "high",
                "status": "confirmed",
                "cwe": "CWE-639",
                "description": "Changing profile id reveals another user's profile.",
                "poc": "Swap ids",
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
        finding = self._post_json(
            "/api/v1/findings",
            {
                "program_id": pid,
                "title": "SQL Injection in Search",
                "target": "api.example.test",
                "severity": "critical",
                "status": "confirmed",
                "description": "Exploit with sqlmap",
                "poc": "sqlmap -u ...",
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

    def test_finding_detail_renders_every_component_tab(self):
        finding = self._post_json(
            "/api/v1/findings",
            {
                "title": "Componentized finding",
                "target": "app.example.test",
                "severity": "medium",
                "status": "confirmed",
                "description": "## Summary\nVerified behavior.",
                "poc": "```http\nGET / HTTP/1.1\n```",
            },
        ).get_json()
        self._login()

        response = self.client.get(f"/findings/{finding['id']}")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for tab in ("writeup", "hypothesis", "artifacts", "related", "notes"):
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
        self.assertEqual(claim.get_json()["item"]["claimed_by"], "bountyforge:validator")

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
        release = self._post_json("/api/v1/work-queue/release", {"kind": "validate", "id": hyp["id"]})
        self.assertEqual(release.status_code, 200)
        self.assertIsNone(release.get_json()["item"]["claimed_by"])

        res = self._get(f"/api/v1/work-queue/next?kind=validate&program_id={pid}")
        self.assertEqual(res.get_json()["item"]["id"], hyp["id"])

        # Promoting moves status out of the ready-filter -> drops off the queue
        promote = self._post_json(
            f"/api/v1/hypotheses/{hyp['id']}/promote",
            {"target": "webhook.example.test", "severity": "high", "status": "confirmed"},
        )
        self.assertEqual(promote.status_code, 201)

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

    def test_autonomy_metrics_derive_pipeline_quality_and_cost(self):
        program = self._post_json("/api/v1/programs", {"name": "Metrics Co"}).get_json()
        observation = self._post_json(f"/api/v1/programs/{program['id']}/observations", {
            "title": "Strong signal", "priority": "hot", "rationale": "cross-account object ID",
        }).get_json()
        hypothesis = self._post_json(f"/api/v1/observations/{observation['id']}/promote", {}).get_json()["hypothesis"]
        self._post_json(f"/api/v1/hypotheses/{hypothesis['id']}/promote", {
            "target": "api.example.com", "status": "confirmed",
        })
        self._post_json(f"/api/v1/programs/{program['id']}/agent-session", {"total_cost_usd": 2})
        metrics = self._get("/api/v1/metrics/autonomy").get_json()
        self.assertEqual(metrics["signal_to_finding_rate"], 1)
        self.assertEqual(metrics["prioritization_hit_rate"], 1)
        self.assertEqual(metrics["cost_per_confirmed_finding_usd"], 2)

    def test_closing_observation_requires_rationale(self):
        program = self._post_json("/api/v1/programs", {"name": "Deadend Co"}).get_json()
        pid = program["id"]
        obs = self._post_json(
            f"/api/v1/programs/{pid}/observations", {"title": "Maybe SSRF"}
        ).get_json()

        # Closing without a reason is blocked — the loop must not silently drop signal.
        blocked = self._patch_json(
            f"/api/v1/observations/{obs['id']}", {"status": "closed"}
        )
        self.assertEqual(blocked.status_code, 400)

        # Closing WITH a reason works, and the reason persists.
        ok = self._patch_json(
            f"/api/v1/observations/{obs['id']}",
            {"status": "closed", "rationale": "endpoint 404s for all inputs; not reachable"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["status"], "closed")
        self.assertIn("not reachable", ok.get_json()["rationale"])

        # A non-close update still needs no rationale.
        fine = self._patch_json(
            f"/api/v1/observations/{obs['id']}", {"status": "testing"}
        )
        self.assertEqual(fine.status_code, 200)

    def test_agent_session_persists_for_resume(self):
        program = self._post_json("/api/v1/programs", {"name": "Runtime Co"}).get_json()
        pid = program["id"]

        # No session yet
        self.assertIsNone(self._get(f"/api/v1/programs/{pid}/agent-session").get_json())

        # Start: store the backend's resumable session id + running state
        started = self._post_json(
            f"/api/v1/programs/{pid}/agent-session",
            {"backend": "claude", "status": "running", "provider_session_id": "sess-abc", "model": "claude-opus-5"},
        ).get_json()
        self.assertEqual(started["provider_session_id"], "sess-abc")
        self.assertEqual(started["status"], "running")
        self.assertIsNotNone(started["started_at"])

        # Upsert accumulates cost + is idempotent on program (one row)
        self._post_json(f"/api/v1/programs/{pid}/agent-session", {"total_cost_usd": 1.25, "total_tokens": 4200})
        self._post_json(f"/api/v1/programs/{pid}/agent-session", {"cost_delta_usd": 0.50})
        self._post_json(f"/api/v1/programs/{pid}/agent-session", {"cost_delta_usd": 0.25, "token_delta": 50, "record_key": "r1"})
        self._post_json(f"/api/v1/programs/{pid}/agent-session", {"cost_delta_usd": 0.25, "token_delta": 50, "record_key": "r1"})
        again = self._get(f"/api/v1/programs/{pid}/agent-session").get_json()
        self.assertEqual(again["provider_session_id"], "sess-abc")  # survives → resumable
        self.assertEqual(again["total_cost_usd"], 2.0)
        self.assertEqual(again["total_tokens"], 4250)
        self.assertEqual(self._get("/api/v1/stats").get_json()["agent_cost_usd"], 2.0)

        # Bad backend / status rejected
        self.assertEqual(
            self._post_json(f"/api/v1/programs/{pid}/agent-session", {"backend": "bogus"}).status_code, 400
        )
        self.assertEqual(
            self._post_json(f"/api/v1/programs/{pid}/agent-session", {"status": "nope"}).status_code, 400
        )

    def test_runtime_events_ordered_replayable_and_redacted(self):
        program = self._post_json("/api/v1/programs", {"name": "Stream Co"}).get_json()
        pid = program["id"]

        # Append events → monotonic per-program seq starting at 1
        seqs = []
        for i in range(3):
            ev = self._post_json(
                f"/api/v1/programs/{pid}/events",
                {"type": "tool_call", "subtype": f"step{i}", "payload": {"i": i}},
            ).get_json()
            seqs.append(ev["seq"])
        self.assertEqual(seqs, [1, 2, 3])

        # Replay from a cursor returns only newer events, ordered, bounded
        after1 = self._get(f"/api/v1/programs/{pid}/events?after=1").get_json()
        self.assertEqual([e["seq"] for e in after1["events"]], [2, 3])
        self.assertEqual(after1["last_seq"], 3)
        bounded = self._get(f"/api/v1/programs/{pid}/events?after=0&limit=2").get_json()
        self.assertEqual([e["seq"] for e in bounded["events"]], [1, 2])

        # Type is required
        self.assertEqual(
            self._post_json(f"/api/v1/programs/{pid}/events", {"payload": {}}).status_code, 400
        )

        # Secrets in a payload are redacted before storage
        red = self._post_json(
            f"/api/v1/programs/{pid}/events",
            {"type": "result", "payload": {"cost": 0.5, "token": "SECRET123", "nested": {"cookie": "abc"}}},
        ).get_json()
        self.assertEqual(red["payload"]["token"], "[redacted]")
        self.assertEqual(red["payload"]["nested"]["cookie"], "[redacted]")
        self.assertEqual(red["payload"]["cost"], 0.5)  # non-secret preserved
        command = self._post_json(
            f"/api/v1/programs/{pid}/events",
            {"type": "tool_call", "payload": {"input": {"command": "curl -H 'Authorization: Bearer abc123' https://x"}}},
        ).get_json()
        self.assertNotIn("abc123", str(command["payload"]))

        history_path = os.path.join(
            self.app.config["PROGRAMS_ROOT"], program["workspace_slug"], ".bb-console-history.jsonl"
        )
        with open(history_path, encoding="utf-8") as history:
            persisted = [json.loads(line) for line in history]
        self.assertEqual([event["seq"] for event in persisted], [1, 2, 3, 4, 5])
        self.assertNotIn("abc123", str(persisted))
        self.assertEqual(persisted[-2]["payload"]["token"], "[redacted]")

    def test_console_page_and_controls(self):
        program = self._post_json("/api/v1/programs", {"name": "Console Co", "scope_in": "example.com"}).get_json()
        pid = program["id"]
        self._post_json("/api/v1/artifacts", {
            "program_id": pid, "filename": "evidence.txt", "content": "cHJvb2Y=",
        })
        self._login()

        page = self.client.get(f"/programs/{pid}/console")
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        self.assertIn("Console Co", body)
        self.assertIn("js/console.js", body)
        self.assertIn('id="cx-start"', body)
        self.assertIn('id="cx-artifacts"', body)
        self.assertIn("evidence.txt", body)

        # session-authed start reuses the shared spawn helper (subprocess mocked)
        class FakeProc:
            pid = 77
            def poll(self): return None
            def terminate(self): pass
            def wait(self, timeout=None): return 0
        with patch("app.routes.api.subprocess.Popen", return_value=FakeProc()):
            started = self.client.post(f"/programs/{pid}/console/start", json={"budget_usd": 3})
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.get_json()["outcome"], "started")

        # operator message is recorded as a 'you' activity event
        msg = self.client.post(f"/programs/{pid}/console/message", json={"text": "focus the admin API"})
        self.assertEqual(msg.status_code, 201)
        self.assertEqual(msg.get_json()["type"], "you")
        # it shows up in the ordered event log the console streams
        events = self._get(f"/api/v1/programs/{pid}/events?after=0").get_json()["events"]
        self.assertTrue(any(e["type"] == "you" for e in events))
        api_msg = self._post_json(f"/api/v1/programs/{pid}/hunt/message", {"text": "check authz"})
        self.assertEqual(api_msg.status_code, 201)
        self.assertEqual(api_msg.get_json()["payload"]["text"], "check authz")
        plan = self._get(f"/api/v1/programs/{pid}/hunt/plan")
        self.assertEqual(plan.status_code, 200)
        self.assertIn("options", plan.get_json())
        # empty message rejected
        self.assertEqual(self.client.post(f"/programs/{pid}/console/message", json={"text": "  "}).status_code, 400)

    def test_console_report_preview_save_and_session_reset(self):
        program = self._post_json("/api/v1/programs", {"name": "Report Console", "scope_in": "example.com"}).get_json()
        finding = self._post_json("/api/v1/findings", {
            "program_id": program["id"], "title": "Confirmed IDOR", "target": "api.example.com",
            "status": "confirmed", "description": "# Evidence\nproof", "poc": "GET /objects/2",
        }).get_json()
        self._post_json(f"/api/v1/programs/{program['id']}/agent-session", {
            "provider_session_id": "resume-me", "status": "idle",
        })
        self._login()
        page = self.client.get(f"/programs/{program['id']}/console")
        self.assertIn(b"Confirmed IDOR", page.data)
        preview = self.client.post(
            f"/programs/{program['id']}/console/report-preview",
            json={"source": "# Safe\n<script>alert(1)</script>"},
        ).get_json()["html"]
        self.assertNotIn("<script>", preview)
        saved = self.client.post(
            f"/programs/{program['id']}/console/report-save",
            json={"finding_id": finding["id"], "source": "# Updated"},
        )
        self.assertEqual(saved.status_code, 201)
        prepared = self.client.post(
            f"/programs/{program['id']}/console/report-prepare/{finding['id']}", json={}
        ).get_json()
        self.assertEqual(prepared["action"], "save_local")
        self.assertTrue(prepared["local_path"].endswith(".md"))
        reset = self.client.post(f"/programs/{program['id']}/console/reset", json={})
        self.assertEqual(reset.get_json()["outcome"], "reset")
        session = self._get(f"/api/v1/programs/{program['id']}/agent-session").get_json()
        self.assertIsNone(session["provider_session_id"])

    def test_console_stream_per_host_budget(self):
        program = self._post_json("/api/v1/programs", {"name": "Stream Budget"}).get_json()
        self._login()
        with patch.dict(os.environ, {"BB_HUGE_MAX_CONSOLE_STREAMS_PER_HOST": "1"}, clear=False):
            first = self.client.get(f"/programs/{program['id']}/stream", buffered=False)
            second = self.client.get(f"/programs/{program['id']}/stream")
            self.assertEqual(second.status_code, 429)
            first.close()

    def test_hunt_control_start_stop_status(self):
        program = self._post_json("/api/v1/programs", {"name": "Hunt Ctl", "scope_in": "example.com"}).get_json()
        pid = program["id"]

        # no worker yet
        st = self._get(f"/api/v1/programs/{pid}/hunt/status").get_json()
        self.assertFalse(st["process_running"])
        stop0 = self._post_json(f"/api/v1/programs/{pid}/hunt/stop", {})
        self.assertEqual(stop0.get_json()["outcome"], "already_stopped")
        # start spawns a worker subprocess (mocked)
        class FakeProc:
            def __init__(self): self.pid = 4242; self._done = None
            def poll(self): return self._done
            def terminate(self): self._done = 0
            def wait(self, timeout=None): return 0
        with patch("app.routes.api.subprocess.Popen", return_value=FakeProc()) as popen, \
             patch("app.routes.api.os.getpgid", return_value=4242), \
             patch("app.routes.api.os.killpg") as killpg:
            started = self._post_json(f"/api/v1/programs/{pid}/hunt/start", {"budget_usd": 3, "backend": "codex"})
            self.assertEqual(started.status_code, 200)
            self.assertEqual(started.get_json()["outcome"], "started")
            self.assertEqual(started.get_json()["pid"], 4242)
            # the worker command targets app.worker with the program id + budget
            cmd = popen.call_args[0][0]
            self.assertIn("app.worker", cmd)
            self.assertIn(str(pid), cmd)
            self.assertIn("--budget", cmd)
            self.assertIn("codex", cmd)

            other = self._post_json("/api/v1/programs", {"name": "Hunt Ctl 2", "scope_in": "other.example"}).get_json()
            with patch.dict(os.environ, {"BB_HUGE_MAX_CONCURRENT_HUNTS": "1"}, clear=False):
                limited = self._post_json(f"/api/v1/programs/{other['id']}/hunt/start", {})
            self.assertEqual(limited.status_code, 429)
            self.assertIn("concurrency", limited.get_json()["reason"])

            # Simulate a portal restart: the durable PID still blocks duplicate
            # starts and lets the new web process stop the existing worker.
            from app.routes.api import _WORKERS
            _WORKERS.clear()
            with patch("app.routes.api._saved_worker_pid", return_value=4242):
                dup = self._post_json(f"/api/v1/programs/{pid}/hunt/start", {})
                self.assertEqual(dup.status_code, 409)
                self.assertTrue(self._get(f"/api/v1/programs/{pid}/hunt/status").get_json()["process_running"])
                self._post_json(f"/api/v1/programs/{pid}/agent-session", {"status": "running"})
                stopped = self._post_json(f"/api/v1/programs/{pid}/hunt/stop", {})
                self.assertEqual(stopped.get_json()["outcome"], "stopped")
            killpg.assert_called_once_with(4242, signal.SIGTERM)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            session = self._get(f"/api/v1/programs/{pid}/agent-session").get_json()
            self.assertEqual(session["status"], "stopped")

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

    def test_restart_scripts_blocks_while_already_running(self):
        self._login()
        program = self._post_json("/api/v1/programs", {"name": "Busy Co"}).get_json()
        pid = program["id"]
        with self.app.app_context():
            db.session.add(ReconJob(program_id=pid, status="running", triggered_by="test"))
            db.session.commit()

        res = self.client.post(
            f"/programs/{pid}/scripts/restart",
            data={"confirm_key": self.app.config["DEV_KEY"]},
            follow_redirects=True,
        )
        self.assertIn(b"already running", res.data)
        with self.app.app_context():
            self.assertEqual(ReconJob.query.filter_by(program_id=pid).count(), 1)

    def test_restart_scripts_success_creates_running_job(self):
        self._login()
        program = self._post_json("/api/v1/programs", {"name": "Kickoff Co"}).get_json()
        pid = program["id"]

        with patch("app.routes.programs.run_recon_job"):
            res = self.client.post(
                f"/programs/{pid}/scripts/restart",
                data={"confirm_key": self.app.config["DEV_KEY"]},
                follow_redirects=True,
            )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"restarted", res.data)
        with self.app.app_context():
            job = ReconJob.query.filter_by(program_id=pid).first()
            self.assertIsNotNone(job)
            self.assertEqual(job.status, "running")

    def test_recon_job_tool_not_found_marks_job_failed(self):
        """Exercise the realistic path where a tool is missing:
        the job must fail cleanly with a clear error, never hang silently."""
        from app import recon_runner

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
        from app import recon_runner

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

    def test_coverage_is_resumable_blocks_repeats_and_defines_exhaustion(self):
        program = self._post_json("/api/v1/programs", {
            "name": "Coverage Co", "auth_egress": "https://sso.example.test/token",
        }).get_json()
        self.assertEqual(program["auth_egress"], "https://sso.example.test/token")
        pid = program["id"]
        asset = self._post_json(
            f"/api/v1/programs/{pid}/assets", {"kind": "api_host", "identifier": "api.example.test"}
        ).get_json()
        endpoint = self._post_json(
            f"/api/v1/assets/{asset['id']}/endpoints", {"method": "GET", "path": "/users/{id}", "auth_required": True}
        ).get_json()
        payload = {
            "vulnerability_class": "BOLA", "identity_label": "attacker",
            "request_variant": "victim-user-id", "agent": "codex",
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


if __name__ == "__main__":
    unittest.main()
