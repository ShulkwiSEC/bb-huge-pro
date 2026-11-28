"""The scan queue: the portal only queues; a separate low-priority worker starts queued runs immediately (no run cap).

Everything here is mocked or local: no real tool, no real child process (the one real worker run was done by hand).
"""

import fcntl
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from app import create_app, db
from app.models import PipelineJob, Program
from app.pipelines import queue, resources, worker as worker_module
from app.pipelines.background import prepare_pipeline_jobs
from app.pipelines.checkpoint import load_state, mutate_state
from app.pipelines.checkpoint.state import _heavy_slot, _is_heavy
from tests.test_api import TestConfig


class QueueFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = self.temp.name

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MEMORY_VAULT_ROOT = f"{root}/vault"

        os.makedirs(Config.UPLOAD_FOLDER)
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY}
        self.addCleanup(self._dispose)

    def _dispose(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def make_job(self, name, status="pending"):
        """A program with one prepared run (its manifest is pending); returns (job_id, state_path)."""
        from app.workspaces import ensure_program_workspace
        pid = self.client.post("/api/v1/programs", json={"name": name, "scope_in": f"*.{name.lower()}.example.test"}, headers=self.headers).get_json()["id"]
        with self.app.app_context():
            program = db.session.get(Program, pid)
            (job, path, _, _), = prepare_pipeline_jobs(program, "test")
            job.status = status
            db.session.commit()
            return job.id, path


class EnqueueTest(QueueFixture):
    def test_enqueue_marks_queued_wakes_the_worker_once_and_never_starts_a_thread(self):
        job_id, _ = self.make_job("Alpha")
        with self.app.app_context(), patch("app.pipelines.queue.ensure_worker") as wake, patch("threading.Thread.start", side_effect=AssertionError("no thread in the web process")):
            self.assertTrue(queue.enqueue(job_id))
            self.assertFalse(queue.enqueue(job_id))  # already queued
            self.assertEqual(db.session.get(PipelineJob, job_id).status, "queued")
            self.assertEqual(wake.call_count, 1)

    def test_the_start_endpoints_queue_instead_of_running_in_the_web_process(self):
        pid = self.client.post("/api/v1/programs", json={"name": "Web", "scope_in": "*.web.example.test"}, headers=self.headers).get_json()["id"]
        with patch("app.pipelines.queue.ensure_worker"), patch("threading.Thread.start", side_effect=AssertionError("no thread in the web process")):
            self.assertIn(self.client.post(f"/api/v1/programs/{pid}/recon/pipeline/start", json={}, headers=self.headers).status_code, (200, 202))
        with self.app.app_context():
            self.assertEqual({job.status for job in PipelineJob.query.filter_by(program_id=pid)}, {"queued"})

    def test_ensure_worker_is_a_noop_under_test_and_when_disabled(self):
        with self.app.app_context(), patch("subprocess.Popen") as popen:
            self.assertFalse(queue.ensure_worker())
            popen.assert_not_called()

    def test_queue_position_counts_the_jobs_ahead(self):
        ids = [self.make_job(name, "queued")[0] for name in ("One", "Two", "Three")]
        with self.app.app_context():
            self.assertEqual([queue.queue_position(i) for i in ids], [1, 2, 3])


class LeaseAliveTest(unittest.TestCase):
    def test_reused_pid_is_not_the_lease_owner(self):
        me = {"host": socket.gethostname(), "pid": os.getpid()}
        self.assertTrue(queue.lease_alive({**me, "started_at": "2999-01-01T00:00:00Z"}))
        self.assertFalse(queue.lease_alive({**me, "started_at": "2000-01-01T00:00:00Z"}))  # process began after the lease: pid was reused
        self.assertFalse(queue.lease_alive({"host": "elsewhere", "pid": os.getpid()}))


class OrphanRecoveryTest(QueueFixture):
    def _running(self, name, pid):
        job_id, path = self.make_job(name, "running")
        mutate_state(path, lambda s: s.update(status="running", lease_owner={"host": socket.gethostname(), "pid": pid, "generation": 1}))
        return job_id, path

    def test_a_dead_runs_goes_back_in_the_queue_twice_then_waits_for_a_human(self):
        job_id, path = self._running("Dead", 999999)
        self.assertEqual(queue.requeue_orphans(self.app), 1)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            self.assertEqual((job.status, job.summary), ("queued", "attempts=1"))
            job.status = "running"
            db.session.commit()
        self.assertEqual(queue.requeue_orphans(self.app), 1)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            self.assertEqual((job.status, job.summary), ("queued", "attempts=2"))
            job.status = "running"
            db.session.commit()
        queue.requeue_orphans(self.app)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            self.assertEqual(job.status, "paused")  # crashed three times: stop looping, tell the human
            self.assertIn("press Run", job.error)
        self.assertEqual(load_state(path)["lease_owner"], None)

    def test_a_run_owned_by_a_live_process_is_left_alone(self):
        job_id, path = self._running("Alive", os.getppid())
        self.assertEqual(queue.requeue_orphans(self.app), 0)
        self.assertEqual(load_state(path)["status"], "running")

    def test_a_run_whose_state_file_is_gone_is_parked_for_a_human_not_left_running(self):
        job_id, path = self.make_job("Lost", "running")
        os.remove(path)
        self.assertEqual(queue.requeue_orphans(self.app), 1)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            self.assertEqual(job.status, "paused")
            self.assertIn("press Run", job.error)


class WorkerTest(QueueFixture):
    def _worker(self):
        return worker_module.Worker(self.app)

    def test_it_starts_queued_jobs_up_to_the_child_cap(self):
        self.make_job("Big", "queued")
        with self.app.app_context():
            program_id = PipelineJob.query.one().program_id
            for i in range(worker_module.MAX_CHILDREN + 2):  # more queued runs than the child cap
                db.session.add(PipelineJob(program_id=program_id, status="queued", run_id=f"extra-{i}", resumable=True))
            db.session.commit()
        spawned = []
        w = self._worker()

        def fake_spawn(job):
            job.status = "running"
            db.session.commit()
            spawned.append(job.id)

        with self.app.app_context(), patch.object(worker_module.Worker, "spawn", side_effect=fake_spawn), \
                patch.object(worker_module.Worker, "_running", return_value=[]):
            w.start_more()
        self.assertEqual(len(spawned), worker_module.MAX_CHILDREN)

    def test_one_bad_pass_does_not_kill_the_supervisor(self):
        w = self._worker()
        calls = []

        def reap():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("database is locked")
            w.stop = True

        with patch.object(worker_module.Worker, "reap", side_effect=reap), \
                patch.object(worker_module.Worker, "start_more", return_value=False), \
                patch.object(worker_module, "time") as clock:
            clock.sleep.return_value = None
            clock.monotonic.return_value = 0.0
            w.run()
        self.assertEqual(len(calls), 2)  # it retried after the failure instead of exiting

    def test_a_busy_machine_no_longer_delays_a_start(self):
        job_id, _ = self.make_job("Busy", "queued")
        w = self._worker()

        def fake_spawn(job):
            job.status = "running"
            db.session.commit()

        with self.app.app_context(), patch.object(worker_module.Worker, "spawn", side_effect=fake_spawn):
            w.start_more()
            self.assertEqual(db.session.get(PipelineJob, job_id).status, "running")

    def test_a_spawned_child_is_detached_niced_and_logged(self):
        job_id, _ = self.make_job("Spawn", "queued")
        w = self._worker()
        with self.app.app_context(), patch("app.pipelines.queue.LOG_DIR", self.app.config["PROGRAMS_ROOT"] and __import__("pathlib").Path(self.temp.name) / "logs"), \
                patch("subprocess.Popen") as popen, patch("subprocess.run") as run:
            popen.return_value = MagicMock(pid=4242)
            w.spawn(db.session.get(PipelineJob, job_id))
            args, kwargs = popen.call_args
            self.assertEqual(args[0][1:], ["-m", "app.pipelines.run_job", str(job_id)])
            self.assertTrue(kwargs["start_new_session"])  # a worker restart never kills a scan
            self.assertEqual(kwargs["env"]["BB_WORKER_CHILD"], "1")
            self.assertEqual(run.call_args.args[0][:3], ["ionice", "-c", "3"])
            self.assertEqual(db.session.get(PipelineJob, job_id).status, "running")

    def test_a_child_that_dies_without_a_result_is_requeued_then_parked(self):
        job_id, _ = self.make_job("Crash", "running")
        w = self._worker()
        for expected in ("queued", "queued", "paused"):
            w.children[job_id] = (MagicMock(poll=MagicMock(return_value=-9)), time.monotonic())
            with self.app.app_context():
                db.session.get(PipelineJob, job_id).status = "running"
                db.session.commit()
                w.reap()
                self.assertEqual(db.session.get(PipelineJob, job_id).status, expected)

    def test_a_child_that_finished_cleanly_keeps_the_status_it_recorded(self):
        job_id, _ = self.make_job("Done", "running")
        w = self._worker()
        with self.app.app_context():
            db.session.get(PipelineJob, job_id).status = "completed"
            db.session.commit()
            w.children[job_id] = (MagicMock(poll=MagicMock(return_value=0)), time.monotonic())
            w.reap()
            self.assertEqual(db.session.get(PipelineJob, job_id).status, "completed")


class ResourceLimitsTest(unittest.TestCase):
    def test_headroom_needs_both_load_and_memory(self):
        with patch("os.getloadavg", return_value=(1.0, 1, 1)), patch.object(resources, "mem_available_gb", return_value=8), patch("os.cpu_count", return_value=8):
            self.assertTrue(resources.headroom_ok())
        with patch("os.getloadavg", return_value=(7.0, 1, 1)), patch.object(resources, "mem_available_gb", return_value=8), patch("os.cpu_count", return_value=8):
            self.assertFalse(resources.headroom_ok())  # 7.0 >= 8 * 0.7
        with patch("os.getloadavg", return_value=(1.0, 1, 1)), patch.object(resources, "mem_available_gb", return_value=0.5), patch("os.cpu_count", return_value=8):
            self.assertFalse(resources.headroom_ok())

    def test_wait_for_headroom_gives_up_instead_of_starving_a_scan_forever(self):
        with patch.object(resources, "headroom_ok", return_value=False):
            self.assertFalse(resources.wait_for_headroom(max_wait=0.05, step=0.01))

    def test_only_the_expensive_tools_take_a_slot(self):
        self.assertTrue(all(_is_heavy([tool, "x"]) for tool in ("/bin/nuclei", "katana", "amass", "naabu", "dirb", "arjun", "theHarvester")))
        self.assertTrue(_is_heavy(["/bin/httpx", "-ss", "-json"]))   # Chromium screenshots
        self.assertFalse(_is_heavy(["/bin/httpx", "-json"]))          # plain probing is light
        self.assertFalse(any(_is_heavy([tool]) for tool in ("subfinder", "dnsx", "gau", "waybackurls", "whatweb", "subjs", "paramspider")))
        self.assertFalse(_is_heavy([None]))

    def test_heavy_slots_are_a_cross_process_semaphore(self):
        with tempfile.TemporaryDirectory() as slots, patch.dict(os.environ, {"BB_SLOTS_DIR": slots, "BB_SCAN_HEAVY": "1", "BB_SCAN_LOAD": "100", "BB_SCAN_MIN_MEM_GB": "0"}):
            second_in = threading.Event()

            def second():
                with _heavy_slot(["nuclei"]):
                    second_in.set()

            with _heavy_slot(["nuclei"]):
                thread = threading.Thread(target=second, daemon=True)
                thread.start()
                time.sleep(0.5)
                self.assertFalse(second_in.is_set())  # waits while the only slot is taken
            thread.join(timeout=5)
            self.assertTrue(second_in.is_set())        # and proceeds the moment it is released
            with _heavy_slot(["subfinder"]):           # light tools never wait
                pass

    def test_zero_heavy_slots_means_unlimited(self):
        with patch.dict(os.environ, {"BB_SCAN_HEAVY": "0"}):
            with _heavy_slot(["nuclei"]), _heavy_slot(["nuclei"]):
                pass


class ChildStartupTest(QueueFixture):
    def test_run_job_executes_one_pipeline_in_process_with_the_light_startup(self):
        from app.pipelines import run_job
        job_id, path = self.make_job("Child", "running")
        with patch("app.pipelines.background.run_pipeline_job") as run, patch("app.create_app", return_value=self.app):
            self.assertEqual(run_job.main(["run_job", str(job_id)]), 0)
        self.assertEqual(run.call_args.args[1], job_id)
        self.assertEqual(run.call_args.args[2], str(path))
        self.assertEqual(os.environ["BB_WORKER_CHILD"], "1")
        os.environ.pop("BB_WORKER_CHILD", None)
        self.assertEqual(run_job.main(["run_job", "999999"]), 2)  # unknown job

    def test_a_worker_child_skips_the_portal_only_startup_work(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"BB_WORKER_CHILD": "1"}):
            class Config(TestConfig):
                SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/c.db"
                UPLOAD_FOLDER = f"{root}/u"
                PROGRAMS_ROOT = f"{root}/p"
                HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
                MEMORY_VAULT_ROOT = f"{root}/v"
            os.makedirs(Config.UPLOAD_FOLDER)
            with patch("app.workspaces.ensure_program_workspace") as ensure, patch("app.pipelines.queue.recover_and_kick") as recover:
                app = create_app(Config)
                ensure.assert_not_called()
                recover.assert_not_called()
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


class PipelinePanelTest(QueueFixture):
    """The detail page's tool table must tell the truth about a full-flow run, whatever the worker's state."""

    def _rows(self, worker_up, lease=None, stage=None):
        from app.routes.programs import _pipeline_context

        job_id, path = self.make_job("Panel", "queued")
        if lease is not None:
            mutate_state(path, lambda s: s.update(status="running", lease_owner=lease))
        if stage:
            mutate_state(path, lambda s: s["stages"][stage].update(status="running"))
        with self.app.app_context(), patch("app.pipelines.queue.worker_running", return_value=worker_up):
            job = db.session.get(PipelineJob, job_id)
            return _pipeline_context(job.program, [job])

    @staticmethod
    def _tools(ctx):
        return [row for phase in ctx["structured_phases"] for row in phase["tools"]]

    def test_a_queued_full_flow_run_shows_on_every_tool_row(self):
        ctx = self._rows(worker_up=True)
        tools = self._tools(ctx)
        self.assertTrue(tools)
        self.assertEqual({row["status"] for row in tools}, {"queued"})
        self.assertTrue(all(row["runs"] for row in tools))
        self.assertFalse(ctx["pipe"]["worker_down"])

    def test_a_run_with_no_worker_still_shows_queued(self):
        ctx = self._rows(worker_up=False)
        self.assertEqual({row["status"] for row in self._tools(ctx)}, {"queued"})
        self.assertTrue(ctx["pipe"]["worker_down"])

    def test_a_live_lease_marks_only_the_stage_in_progress_as_running(self):
        ctx = self._rows(worker_up=False, lease={"host": socket.gethostname(), "pid": os.getpid()}, stage="discovery")
        by_stage = {}
        for row in self._tools(ctx):
            by_stage.setdefault(row["stage"], set()).add(row["status"])
        self.assertEqual(by_stage["discovery"], {"running"})
        self.assertEqual({st for stage, sts in by_stage.items() if stage != "discovery" for st in sts}, {"queued"})


if __name__ == "__main__":
    unittest.main()
