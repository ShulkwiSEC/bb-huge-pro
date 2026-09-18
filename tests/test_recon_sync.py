import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app, db
from app.recon_pipeline import execute_run, mutate_state
from app.recon_pipeline.sync import detect_dual_edit
from tests.test_api import TestConfig
from tests.test_recon_pipeline import FakeExecutor


class ReconPipelineSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = self.temp.name

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = f"{root}/.claude"
            MEMORY_VAULT_ROOT = f"{root}/vault"

        os.makedirs(Config.UPLOAD_FOLDER)
        os.makedirs(Config.HARNESS_ROOT)
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def post(self, path, payload):
        return self.client.post(path, json=payload, headers=self.headers)

    def test_push_pull_replay_and_generated_mirror_repair(self):
        program = self.post(
            "/api/v1/programs",
            {"name": "Pipeline Target", "scope_in": "example.test\n*.example.test"},
        ).get_json()
        pid = program["id"]
        with patch("app.routes.api._start_pipeline_thread"):
            started = self.post(
                f"/api/v1/programs/{pid}/recon/pipeline/start",
                {"target": "example.test"},
            )
        self.assertEqual(started.status_code, 202)
        run_id = started.get_json()["run_id"]
        workspace = Path(self.app.config["PROGRAMS_ROOT"]) / program["workspace_slug"]
        state_path = workspace / "recon" / ".pipeline" / f"{run_id}.json"
        execute_run(state_path, ["example.test", "*.example.test"], executor=FakeExecutor())

        first = self.post(
            f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/sync",
            {"direction": "both"},
        )
        self.assertEqual(first.status_code, 200)
        pushed = first.get_json()["push"]
        self.assertEqual(pushed["recon"]["created"], 2)
        self.assertEqual(pushed["assets"]["created"], 2)
        self.assertGreaterEqual(pushed["endpoints"]["created"], 3)

        second = self.post(
            f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/sync",
            {"direction": "both"},
        ).get_json()
        self.assertTrue(all(result["created"] == 0 for result in second["push"].values()))

        def lose_cursor(state):
            for cursor in state["sync"]["push"].values():
                cursor.update(chunk_seq=0, row_offset=0, last_batch_sha256=None)

        mutate_state(state_path, lose_cursor)
        replay = self.post(
            f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/sync",
            {"direction": "push"},
        ).get_json()
        self.assertTrue(all(result["created"] == 0 for result in replay["push"].values()))

        self.post(f"/api/v1/programs/{pid}/recon", {"category": "technology", "value": "portal-only"})
        mirror = workspace / "recon" / "portal-recon.generated.jsonl"
        mirror.write_text("tampered\n", encoding="utf-8")
        self.post(
            f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/sync",
            {"direction": "pull"},
        )
        rows = [json.loads(line) for line in mirror.read_text(encoding="utf-8").splitlines()]
        self.assertIn("portal-only", {row["value"] for row in rows})
        self.assertTrue((workspace / "recon" / "pipeline-status.generated.md").is_file())
        self.assertTrue((workspace / "scope.generated.yaml").is_file())
        self.client.post("/login", data={"dev_key": self.app.config["DEV_KEY"]})
        page = self.client.get(f"/programs/{pid}#pipeline")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Recon Pipeline", page.data)
        self.assertIn(run_id.encode(), page.data)
        self.assertIn(b"js secret mining", page.data)

    def test_dual_edit_detection_is_three_way(self):
        self.assertTrue(detect_dual_edit("base", "workspace", "portal"))
        self.assertFalse(detect_dual_edit("base", "base", "portal"))
        self.assertFalse(detect_dual_edit("base", "same", "same"))


if __name__ == "__main__":
    unittest.main()
