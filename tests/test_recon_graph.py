import tempfile
import unittest
from pathlib import Path

from app.recon_pipeline.checkpoint import create_run, execute_run
from app.recon_pipeline.graph import write_run_summary
from tests.test_recon_pipeline import FakeExecutor


class ReconGraphSummaryTest(unittest.TestCase):
    def test_write_run_summary_is_deterministic_and_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            vault = Path(tmp) / "vault"
            scope = ["example.test", "*.example.test"]
            state_path, _, _ = create_run(
                workspace, 1, "example.test", scope,
                chunks={"liveness": 1, "historical_urls": 1, "js_secret_mining": 1, "misconfig_scan": 1},
            )
            state = execute_run(state_path, scope, executor=FakeExecutor())
            self.assertEqual(state["status"], "completed")

            note_path = write_run_summary(vault, "example-program", state_path)
            self.assertTrue(note_path.is_file())
            text = note_path.read_text(encoding="utf-8")
            self.assertIn(f'id: "recon-run:example-program:{state["run_id"]}"', text)
            self.assertIn("[[nginx]]", text)
            self.assertNotIn("AI", text)

            second_path = write_run_summary(vault, "example-program", state_path)
            self.assertEqual(note_path, second_path)
            self.assertEqual(note_path.read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()
