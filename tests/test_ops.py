import os
import signal
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import create_app, db


class OpsSafetyTests(unittest.TestCase):
    """Phase S: global kill switch, stale-claim recovery, event retention."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        os.makedirs(os.path.join(root, ".claude"), exist_ok=True)
        os.makedirs(os.path.join(root, "up"), exist_ok=True)

        class C:
            TESTING = True; SECRET_KEY = "t"; DEV_KEY = "t"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/t.db"
            UPLOAD_FOLDER = f"{root}/up"; PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = f"{root}/.claude"; MAX_CONTENT_LENGTH = 999999
            ALLOWED_EXTENSIONS = {"txt"}
            SESSION_COOKIE_NAME = "s"; SESSION_COOKIE_HTTPONLY = True
            SESSION_COOKIE_SAMESITE = "Lax"; SESSION_COOKIE_SECURE = False

        self.app = create_app(C)
        self.c = self.app.test_client()
        self.h = {"X-Dev-Key": "t", "Content-Type": "application/json"}

    def tearDown(self):
        from app.routes.api import _WORKERS
        _WORKERS.clear()
        with self.app.app_context():
            db.session.remove(); db.engine.dispose()
        self.tmp.cleanup()

    def _prog(self, name="Ops Co", scope="example.com"):
        return self.c.post("/api/v1/programs", json={"name": name, "scope_in": scope}, headers=self.h).get_json()

    def test_global_kill_switch_stops_all_workers(self):
        pid = self._prog()["id"]

        class FakeProc:
            pid = 1
            def __init__(self): self._done = None
            def poll(self): return self._done
            def terminate(self): self._done = 0
            def wait(self, timeout=None): return 0
        with patch("app.routes.api.subprocess.Popen", return_value=FakeProc()), \
             patch("app.routes.api.os.getpgid", return_value=1), \
             patch("app.routes.api.os.killpg") as killpg:
            self.c.post(f"/api/v1/programs/{pid}/hunt/start", json={}, headers=self.h)
            self.c.post(f"/api/v1/programs/{pid}/agent-session", json={"status": "running"}, headers=self.h)
            res = self.c.post("/api/v1/hunt/stop-all", headers=self.h).get_json()
            self.assertEqual(res["outcome"], "stopped_all")
            self.assertIn(pid, res["programs"])
            killpg.assert_called_once_with(1, signal.SIGTERM)
        # session marked stopped
        sess = self.c.get(f"/api/v1/programs/{pid}/agent-session", headers=self.h).get_json()
        self.assertEqual(sess["status"], "stopped")

    def test_recover_stale_claims(self):
        pid = self._prog()["id"]
        obs = self.c.post(f"/api/v1/programs/{pid}/observations", json={"title": "x"}, headers=self.h).get_json()
        # claim it, then backdate the claim to look stale
        self.c.post("/api/v1/work-queue/claim", json={"kind": "triage", "id": obs["id"], "claimed_by": "dead"}, headers=self.h)
        from app.models import Observation
        with self.app.app_context():
            o = db.session.get(Observation, obs["id"])
            o.claimed_at = datetime.now(timezone.utc) - timedelta(minutes=120)
            db.session.commit()
        res = self.c.post("/api/v1/work-queue/recover?older_than_minutes=30", headers=self.h).get_json()
        self.assertEqual(res["released"]["triage"], 1)
        # now reclaimable
        nxt = self.c.get(f"/api/v1/work-queue/next?kind=triage&program_id={pid}", headers=self.h).get_json()
        self.assertEqual(nxt["item"]["id"], obs["id"])

    def test_startup_recovery_marks_orphan_session_stopped(self):
        pid = self._prog()["id"]
        self.c.post(f"/api/v1/programs/{pid}/agent-session", json={"status": "running"}, headers=self.h)
        from app.routes.api import recover_stale_state
        with self.app.app_context():
            first = recover_stale_state()
            second = recover_stale_state()
        self.assertEqual(first["stopped_sessions"], 1)
        self.assertEqual(second["stopped_sessions"], 0)
        session = self.c.get(f"/api/v1/programs/{pid}/agent-session", headers=self.h).get_json()
        self.assertEqual(session["status"], "stopped")

    def test_event_prune_keeps_recent_window(self):
        pid = self._prog()["id"]
        for i in range(10):
            self.c.post(f"/api/v1/programs/{pid}/events", json={"type": "tool_call", "payload": {"i": i}}, headers=self.h)
        res = self.c.post(f"/api/v1/programs/{pid}/events/prune?keep=3", headers=self.h).get_json()
        self.assertEqual(res["outcome"], "pruned")
        self.assertEqual(res["deleted"], 7)
        remaining = self.c.get(f"/api/v1/programs/{pid}/events?after=0", headers=self.h).get_json()["events"]
        self.assertEqual([e["seq"] for e in remaining], [8, 9, 10])

    def test_event_retention_is_automatic(self):
        pid = self._prog()["id"]
        with patch.dict(os.environ, {"BB_HUGE_RUNTIME_EVENT_RETENTION": "100"}):
            for i in range(105):
                self.c.post(f"/api/v1/programs/{pid}/events", json={"type": "system", "payload": {"i": i}}, headers=self.h)
        remaining = self.c.get(f"/api/v1/programs/{pid}/events?after=0", headers=self.h).get_json()["events"]
        self.assertEqual(len(remaining), 100)
        self.assertEqual([remaining[0]["seq"], remaining[-1]["seq"]], [6, 105])


    def test_console_page_renders_with_events_present(self):
        pid = self._prog()["id"]
        # events present is the case that 500'd (RuntimeEvent not subscriptable)
        self.c.post(f"/api/v1/programs/{pid}/events", json={"type": "system", "payload": {}}, headers=self.h)
        self.c.post("/login", data={"dev_key": "t"}, follow_redirects=True)
        page = self.c.get(f"/programs/{pid}/console")
        self.assertEqual(page.status_code, 200)


    def test_prepare_submission_snapshots_draft_and_gates(self):
        prog = self._prog(name="Submit Co")
        pid = prog["id"]
        f = self.c.post("/api/v1/findings", json={
            "title": "IDOR on /api/orders", "target": "api.example.com",
            "severity": "high", "program_id": pid, "platform": "HackerOne",
            "description": "d", "poc": "p",
        }, headers=self.h).get_json()
        fid = f["id"]
        r1 = self.c.post(f"/api/v1/findings/{fid}/prepare-submission", json={}, headers=self.h).get_json()
        self.assertEqual(r1["action"], "save_local")
        self.assertEqual(r1["draft_version"], 1)
        self.assertEqual(r1["content_type"], "text/markdown")
        self.assertTrue(os.path.exists(os.path.join(self.app.config["PROGRAMS_ROOT"], r1["local_path"])))
        self.assertIn("## Steps to reproduce", r1["report"])
        drafts = self.c.get(f"/api/v1/findings/{fid}/drafts", headers=self.h).get_json()
        self.assertEqual(len(drafts), 1)
        r2 = self.c.post(f"/api/v1/findings/{fid}/prepare-submission",
                         json={"operator_approved": True, "platform": "HackerOne"}, headers=self.h).get_json()
        self.assertEqual(r2["action"], "submit")
        self.assertEqual(r2["draft_version"], 2)
        r3 = self.c.post(f"/api/v1/findings/{fid}/prepare-submission",
                         json={"operator_approved": True, "platform": "Bugbounty.sa", "agree": True}, headers=self.h).get_json()
        self.assertEqual(r3["action"], "blocked")

        quill = self.c.post(f"/api/v1/findings/{fid}/prepare-submission",
                            json={"platform": "Bugbounty.sa"}, headers=self.h).get_json()
        self.assertEqual(quill["content_type"], "text/html")
        self.assertIn("<h2>Steps to reproduce</h2>", quill["report"])


if __name__ == "__main__":
    unittest.main()
