import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app import create_app, db


class OpsSafetyTests(unittest.TestCase):
    """Operational safety checks for shared work and submissions."""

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
        with self.app.app_context():
            db.session.remove(); db.engine.dispose()
        self.tmp.cleanup()

    def _prog(self, name="Ops Co", scope="example.com"):
        return self.c.post("/api/v1/programs", json={"name": name, "scope_in": scope}, headers=self.h).get_json()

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

        invalid = self.c.post("/api/v1/work-queue/recover?older_than_minutes=0", headers=self.h)
        self.assertEqual(invalid.status_code, 400)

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
