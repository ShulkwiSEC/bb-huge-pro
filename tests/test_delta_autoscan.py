import json
from unittest.mock import patch

from app import db
from app.models import PipelineJob, Program
from app.pipelines.background import spawn_delta_runs
from app.pipelines.checkpoint import _run_dir, load_state
from tests.test_scan_queue import QueueFixture


class DeltaAutoscanTest(QueueFixture):
    def _seed(self, hosts):
        job_id, path = self.make_job("Delta")
        state = load_state(path)
        run_dir = _run_dir(path, state)
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "urls.jsonl").write_text("\n".join(json.dumps({"identifier": h}) for h in hosts))
        return job_id, path, state

    def test_spawns_only_fresh_in_scope_hosts(self):
        _, path, state = self._seed(["new.delta.example.test", "other.evil.test"])
        with self.app.app_context(), patch("app.pipelines.queue.enqueue_job") as enq:
            program = Program.query.first()
            self.assertEqual(len(spawn_delta_runs(program, path)), 1)
            self.assertEqual(enq.call_count, 1)
            self.assertIsNotNone(PipelineJob.query.filter_by(program_id=program.id, triggered_by="auto-delta").first())
            self.assertEqual(spawn_delta_runs(program, path), [])  # now covered by the new run's target

    def test_failure_never_raises_and_kill_switch(self):
        _, path, _ = self._seed(["new.delta.example.test"])
        with self.app.app_context():
            program = Program.query.first()
            with patch("app.pipelines.background.delta_hosts", side_effect=RuntimeError("boom")):
                self.assertEqual(spawn_delta_runs(program, path), [])
            with patch.dict("os.environ", {"BB_AUTO_SCAN_DELTA": "0"}):
                self.assertEqual(spawn_delta_runs(program, path), [])
