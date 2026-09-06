"""Identity subsystem: self-registration gate, provisioning, inbox, lifecycle.

Follows the repo pattern (fresh create_app + tempdir per test). The disposable
email network is stubbed on app.mailclient so tests run fully offline.
"""

import os
import tempfile
import unittest

from app import create_app, db
import app.mailclient as mailclient
from app.models import Program


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    DEV_KEY = "test-dev-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


class IdentityTests(unittest.TestCase):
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
        self.h = {"X-Dev-Key": "test-dev-key"}

        # stub the disposable-email network
        self._orig = (mailclient.provision, mailclient.list_messages)
        mailclient.provision = lambda provider="mailtm", address=None, password=None: {
            "provider": provider, "address": "abc123@example.tm",
            "password": "pw", "account_id": "x", "token": "tok",
        }
        mailclient.list_messages = lambda *a, **k: {
            "provider": "mailtm", "address": "abc123@example.tm", "count": 1,
            "messages": [{"id": "1", "from": "noreply@target.com", "subject": "Verify",
                          "intro": "code 483920", "codes": ["483920"], "links": []}],
        }

        with self.app.app_context():
            p = Program(name="Acme", workspace_slug="acme")
            db.session.add(p)
            db.session.commit()
            self.pid = p.id

    def tearDown(self):
        mailclient.provision, mailclient.list_messages = self._orig
        self.tmpdir.cleanup()

    def _enable_gate(self):
        self.client.patch(f"/api/v1/programs/{self.pid}",
                          json={"self_registration_allowed": True}, headers=self.h)

    def test_gate_blocks_provision_by_default(self):
        r = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                             json={"label": "attacker"}, headers=self.h)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()["gate"], "self_registration_allowed")

    def test_provision_and_multiple_identities_per_program(self):
        self._enable_gate()
        r = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                             json={"label": "attacker"}, headers=self.h)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["email_address"], "abc123@example.tm")
        self.assertEqual(r.get_json()["status"], "email_ready")

        # same label rejected, different label accepted (victim account)
        dup = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                               json={"label": "attacker"}, headers=self.h)
        self.assertEqual(dup.status_code, 409)
        victim = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                                  json={"label": "victim"}, headers=self.h)
        self.assertEqual(victim.status_code, 201)

        listing = self.client.get(f"/api/v1/programs/{self.pid}/identities", headers=self.h)
        self.assertEqual(len(listing.get_json()), 2)

    def test_inbox_extracts_otp(self):
        self._enable_gate()
        iid = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                               json={"label": "u"}, headers=self.h).get_json()["id"]
        r = self.client.get(f"/api/v1/identities/{iid}/inbox?extract=1", headers=self.h)
        self.assertEqual(r.get_json()["messages"][0]["codes"], ["483920"])

    def test_secret_gating_and_lifecycle(self):
        self._enable_gate()
        iid = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                               json={"label": "u"}, headers=self.h).get_json()["id"]
        self.client.patch(f"/api/v1/identities/{iid}",
                          json={"login_secret": "hunter2", "status": "active"}, headers=self.h)

        # list must NOT leak secrets; single-get returns them
        row = self.client.get(f"/api/v1/programs/{self.pid}/identities", headers=self.h).get_json()[0]
        self.assertIsNone(row.get("login_secret"))
        self.assertEqual(row["status"], "active")
        full = self.client.get(f"/api/v1/identities/{iid}", headers=self.h).get_json()
        self.assertEqual(full["login_secret"], "hunter2")

    def test_invalid_status_rejected(self):
        self._enable_gate()
        iid = self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                               json={"label": "u"}, headers=self.h).get_json()["id"]
        r = self.client.patch(f"/api/v1/identities/{iid}",
                              json={"status": "pwned"}, headers=self.h)
        self.assertEqual(r.status_code, 400)

    def test_manual_add_identity_not_gated(self):
        # recording an operator-supplied account needs no gate
        r = self.client.post(f"/api/v1/programs/{self.pid}/identities",
                             json={"label": "given", "email_provider": "manual",
                                   "login_username": "bob", "login_secret": "s", "status": "active"},
                             headers=self.h)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["status"], "active")

    def test_brief_surfaces_identities_and_gate(self):
        self._enable_gate()
        self.client.post(f"/api/v1/programs/{self.pid}/identities/provision",
                         json={"label": "u"}, headers=self.h)
        brief = self.client.get(f"/api/v1/programs/{self.pid}/brief", headers=self.h).get_json()
        self.assertTrue(brief["self_registration_allowed"])
        self.assertEqual(brief["counts"]["identities"], 1)
        self.assertEqual(len(brief["identities"]), 1)


if __name__ == "__main__":
    unittest.main()
