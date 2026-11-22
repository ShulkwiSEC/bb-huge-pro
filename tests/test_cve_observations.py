"""CVE candidates in recon/dossier.json get backed by an Observation, once each."""

import json
import os
import tempfile
import unittest

from app import create_app, db
from app.models import Observation, Program


class CveObservationSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        os.makedirs(os.path.join(root, ".opencode"), exist_ok=True)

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
            ALLOWED_EXTENSIONS = {"txt"}
            SESSION_COOKIE_NAME = "session"
            SESSION_COOKIE_HTTPONLY = True
            SESSION_COOKIE_SAMESITE = "Lax"
            SESSION_COOKIE_SECURE = False

        self.app = create_app(Config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.program = Program(name="acme", workspace_slug="acme", scope_in="acme.example")
        db.session.add(self.program)
        db.session.commit()
        from app.workspaces import ensure_program_workspace
        self.workspace = ensure_program_workspace(self.program)

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()
        self.tmp.cleanup()

    def _write_dossier(self, entries):
        recon = self.workspace / "recon"
        recon.mkdir(parents=True, exist_ok=True)
        (recon / "dossier.json").write_text(json.dumps(entries), encoding="utf-8")

    def test_creates_one_observation_per_live_host_cve_and_is_idempotent(self):
        from app.pipelines.background import sync_cve_observations

        self._write_dossier([
            {"host": "a.acme.example", "live": True, "cves": [
                {"cve": "CVE-2021-44228", "score": 10.0, "severity": "CRITICAL", "product": "log4j", "version": "2.14.0",
                 "verified": True, "nvd_url": "https://nvd.nist.gov/vuln/detail/CVE-2021-44228",
                 "poc_url": "https://github.com/fankh/vulnerability-poc/tree/main/2021/CVE-2021-44228",
                 "cwe": "CWE-502"},
            ]},
            {"host": "b.acme.example", "live": False, "cves": [
                {"cve": "CVE-2000-0001", "score": 7.5, "severity": "HIGH", "product": "x", "version": "1.0", "verified": None},
            ]},
        ])

        created = sync_cve_observations(self.program, self.workspace)
        self.assertEqual(created, 1)  # the dead host's CVE is not backed

        obs = Observation.query.filter_by(program_id=self.program.id).all()
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0].idempotency_key, "cve:a.acme.example:CVE-2021-44228")
        self.assertEqual(obs[0].priority, "hot")  # score 10.0
        self.assertEqual(obs[0].category, "recon")
        self.assertIn("PoC:", obs[0].rationale)
        self.assertIn("nuclei-confirmed", obs[0].rationale)
        self.assertIn("CWE-502", obs[0].rationale)
        self.assertIn("A08:2021-Software-Data-Integrity", obs[0].rationale)  # cwe_mapping enrichment

        # Rerunning the same dossier (e.g. the next pipeline run) must not duplicate it.
        created_again = sync_cve_observations(self.program, self.workspace)
        self.assertEqual(created_again, 0)
        self.assertEqual(Observation.query.filter_by(program_id=self.program.id).count(), 1)

    def test_missing_dossier_is_a_noop(self):
        from app.pipelines.background import sync_cve_observations
        self.assertEqual(sync_cve_observations(self.program, self.workspace), 0)


if __name__ == "__main__":
    unittest.main()
