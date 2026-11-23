import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.exc import OperationalError

from app import create_app, db
from app.models import Asset, Endpoint, Program, ReconEntry, ReconJob
from app.pipelines import execute_run, mutate_state
from app.pipelines.background import prepare_pipeline_jobs, run_pipeline_job
from app.pipelines.checkpoint import SimulatedInterruption
from app.pipelines.recon.sync import AGENT_MIRROR_FILES, detect_dual_edit, push_pipeline, write_agent_mirror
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
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MEMORY_VAULT_ROOT = f"{root}/vault"

        os.makedirs(Config.UPLOAD_FOLDER)
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def post(self, path, payload):
        return self.client.post(path, json=payload, headers=self.headers)

    def _start_run(self, name="Auto Sync Target"):
        program = self.post(
            "/api/v1/programs",
            {"name": name, "scope_in": "example.test\n*.example.test"},
        ).get_json()
        pid = program["id"]
        with patch("app.routes.api._start_pipeline_thread"):
            started = self.post(f"/api/v1/programs/{pid}/recon/pipeline/start", {})
        run_id = started.get_json()["run_id"]
        workspace = Path(self.app.config["PROGRAMS_ROOT"]) / program["workspace_slug"]
        state_path = workspace / "pipelines" / ".state" / f"{run_id}.json"
        return pid, workspace, state_path

    def _on_progress(self, program, state_path):
        def on_progress(stage, event):
            push_pipeline(program, state_path)
            if event == "materialize":
                write_agent_mirror(program, state_path, stage)
        return on_progress

    def test_push_pull_replay_and_generated_mirror_repair(self):
        program = self.post(
            "/api/v1/programs",
            {"name": "Pipeline Target", "scope_in": "example.test\n*.example.test"},
        ).get_json()
        pid = program["id"]
        with patch("app.routes.api._start_pipeline_thread"):
            started = self.post(
                f"/api/v1/programs/{pid}/recon/pipeline/start",
                {},
            )
        self.assertEqual(started.status_code, 202)
        run_id = started.get_json()["run_id"]
        workspace = Path(self.app.config["PROGRAMS_ROOT"]) / program["workspace_slug"]
        state_path = workspace / "pipelines" / ".state" / f"{run_id}.json"
        paused = self.post(f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/pause", {})
        self.assertEqual(paused.status_code, 202)
        self.assertTrue(paused.get_json()["state"]["pause_requested"])
        with patch("app.routes.api._start_pipeline_thread"):
            resumed = self.post(f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/resume", {})
        self.assertFalse(resumed.get_json()["state"]["pause_requested"])
        execute_run(state_path, ["example.test", "*.example.test"], executor=FakeExecutor())

        first = self.post(
            f"/api/v1/programs/{pid}/recon/pipeline/{run_id}/sync",
            {"direction": "both"},
        )
        self.assertEqual(first.status_code, 200)
        pushed = first.get_json()["push"]
        self.assertEqual(pushed["recon"]["created"], 2)
        self.assertEqual(pushed["assets"]["created"], 3)  # seed host plus two discovered subdomains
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
        self.assertIn(b'id="pipeline-panel"', page.data)
        self.assertIn(b'id="target-host-list"', page.data)  # the Target tab's host navigator
        self.assertIn(b'id="tab-domains"', page.data)       # Domains & Recon panel (opened from the asset tab row)
        self.assertNotIn(b'In-scope target', page.data)
        self.assertIn(b'id="tab-domains"', page.data)
        self.assertIn(b'id="tab-assets"', page.data)
        self.assertIn(run_id.encode(), page.data)

    def test_auto_sync_reaches_db_and_mirrors_without_a_manual_sync_call(self):
        pid, workspace, state_path = self._start_run()
        for relative in AGENT_MIRROR_FILES:
            mirror_path = workspace / "recon" / relative
            self.assertTrue(mirror_path.is_file(), f"{relative} not scaffolded at run start")
            self.assertEqual(mirror_path.read_text(), "")

        with self.app.app_context():
            program = db.session.get(Program, pid)
            execute_run(
                state_path, ["example.test", "*.example.test"],
                executor=FakeExecutor(), on_progress=self._on_progress(program, state_path),
            )
            # No POST .../sync anywhere in this test -- the callback alone must land these rows.
            self.assertEqual(ReconEntry.query.filter_by(program_id=pid).count(), 2)
            self.assertEqual({asset.identifier for asset in Asset.query.filter_by(program_id=pid)},
                             {"example.test", "api.example.test", "static.example.test"})
            self.assertGreaterEqual(Endpoint.query.count(), 3)

        subdomains = (workspace / "recon" / "discovery" / "subdomains.jsonl").read_text().splitlines()
        self.assertEqual({json.loads(line)["value"] for line in subdomains}, {"api.example.test", "static.example.test"})
        secrets = (workspace / "recon" / "js_miner" / "secrets.jsonl").read_text().splitlines()
        self.assertTrue(secrets)
        endpoints = (workspace / "recon" / "js_miner" / "endpoints.jsonl").read_text().splitlines()
        self.assertTrue(endpoints)

    def test_worker_retries_busy_progress_sync_without_failing_scan(self):
        pid, _, state_path = self._start_run()
        with self.app.app_context():
            job = ReconJob.query.filter_by(program_id=pid).first()
            job_id = job.id

        attempts = []
        busy = OperationalError("UPDATE recon_jobs", {}, sqlite3.OperationalError("database is locked"))

        def sync_once_busy(program, path):
            attempts.append(path)
            if len(attempts) == 1:
                raise busy

        def complete(path, scope, on_progress, **_):
            on_progress("discovery", "commit")
            state = json.loads(path.read_text())
            state["status"] = "completed"
            for stage in state["stages"].values():
                stage["status"] = "completed"
            return state

        with patch("app.pipelines.recon.sync.push_pipeline", side_effect=sync_once_busy), \
             patch("app.pipelines.background.execute_run", side_effect=complete):
            run_pipeline_job(self.app, job_id, str(state_path))

        with self.app.app_context():
            job = db.session.get(ReconJob, job_id)
            self.assertEqual(job.status, "completed")
            self.assertIsNone(job.error)
        self.assertEqual(len(attempts), 2)

    def test_mirror_tree_dedups_across_a_resumed_run(self):
        pid, workspace, state_path = self._start_run()
        with self.app.app_context():
            program = db.session.get(Program, pid)
            on_progress = self._on_progress(program, state_path)
            executor = FakeExecutor()
            executor.arm("discovery")
            with self.assertRaises(SimulatedInterruption):
                execute_run(state_path, ["example.test", "*.example.test"], executor=executor, on_progress=on_progress)
            executor.crash_stage = None
            execute_run(state_path, ["example.test", "*.example.test"], executor=executor, on_progress=on_progress)

            # A redundant materialize firing (e.g. a retried callback) must not duplicate lines.
            write_agent_mirror(program, state_path, "discovery")
            write_agent_mirror(program, state_path, "discovery")

        subdomains = (workspace / "recon" / "discovery" / "subdomains.jsonl").read_text().splitlines()
        values = [json.loads(line)["value"] for line in subdomains]
        self.assertEqual(sorted(values), sorted(set(values)))
        self.assertEqual(len(values), 2)

    def test_kill_mid_auto_sync_callback_then_resume_produces_no_duplicates(self):
        pid, workspace, state_path = self._start_run()
        scope = ["example.test", "*.example.test"]
        with self.app.app_context():
            program = db.session.get(Program, pid)
            calls = {"n": 0}

            def flaky_on_progress(stage, event):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("simulated auto-sync crash mid-callback")
                push_pipeline(program, state_path)
                if event == "materialize":
                    write_agent_mirror(program, state_path, stage)

            with self.assertRaises(RuntimeError):
                execute_run(state_path, scope, executor=FakeExecutor(), on_progress=flaky_on_progress)

            execute_run(state_path, scope, executor=FakeExecutor(), on_progress=self._on_progress(program, state_path))

            self.assertEqual(ReconEntry.query.filter_by(program_id=pid).count(), 2)
            self.assertEqual({asset.identifier for asset in Asset.query.filter_by(program_id=pid)},
                             {"example.test", "api.example.test", "static.example.test"})

    def test_dual_edit_detection_is_three_way(self):
        self.assertTrue(detect_dual_edit("base", "workspace", "portal"))
        self.assertFalse(detect_dual_edit("base", "base", "portal"))
        self.assertFalse(detect_dual_edit("base", "same", "same"))

    def test_generated_index_md_gives_each_subdomain_a_heading_node(self):
        # graphify's own .json/.jsonl extractor skips data-shaped rows (see
        # the _INDEX_GROUP_KEY comment in app/pipelines/recon/sync), so the
        # only thing that can make `bb recon query <host>` find anything is a
        # Markdown heading with that exact host as its text. This test fails
        # if that mirror regresses to jsonl-only.
        pid, workspace, state_path = self._start_run()
        with self.app.app_context():
            program = db.session.get(Program, pid)
            execute_run(
                state_path, ["example.test", "*.example.test"],
                executor=FakeExecutor(), on_progress=self._on_progress(program, state_path),
            )
        recon_dir = workspace / "recon"
        index_path = recon_dir / "RECON_INDEX.generated.md"
        self.assertTrue(index_path.is_file())
        text = index_path.read_text(encoding="utf-8")
        self.assertIn("### api.example.test", text)

        graphify = shutil.which("graphify")
        if not graphify:
            self.skipTest("graphify is not installed")
        # workspace/graphify-out is a symlink to the shared repo-wide graph
        # (app/workspaces.py ensure_program_workspace); the auto-reindex must
        # target recon/graphify-out instead, which has no such symlink, or it
        # would silently overwrite shared, all-programs graph data.
        self.assertFalse((workspace / "graphify-out" / "graph.json").is_file())
        result = subprocess.run(
            [graphify, "update", str(recon_dir), "--no-cluster", "--force"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        graph = json.loads((recon_dir / "graphify-out" / "graph.json").read_text())
        labels = {node.get("label") for node in graph["nodes"]}
        self.assertIn("api.example.test", labels)


class ReconPipelineJobRaceTest(unittest.TestCase):
    """A double-click on "Start Pipeline" runs `prepare_pipeline_jobs` twice for
    the same run_id; the second request's INSERT used to raise an unhandled
    sqlite3.IntegrityError instead of attaching to the job the first request
    just committed."""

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
        self.db_path = f"{root}/test.db"
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_concurrent_prepare_attaches_instead_of_raising(self):
        program = self.client.post(
            "/api/v1/programs", json={"name": "Race Target", "scope_in": "example.test\n*.example.test"},
            headers=self.headers,
        ).get_json()
        pid = program["id"]

        with self.app.app_context():
            prog = db.session.get(Program, pid)
            original_add = db.session.add
            raced = {"fired": False}

            def racing_add(instance):
                if isinstance(instance, ReconJob) and not raced["fired"]:
                    raced["fired"] = True
                    conn = sqlite3.connect(self.db_path)
                    conn.execute(
                        "INSERT INTO recon_jobs (program_id, status, summary, run_id, resumable, state_seq) "
                        "VALUES (?, ?, '', ?, 0, 0)",
                        (instance.program_id, instance.status, instance.run_id),
                    )
                    conn.commit()
                    conn.close()
                return original_add(instance)

            with patch.object(db.session, "add", side_effect=racing_add):
                prepared = prepare_pipeline_jobs(prog, "web-ui")

            self.assertTrue(raced["fired"])
            self.assertEqual(len(prepared), 1)
            job, _, state, _ = prepared[0]
            self.assertIsNotNone(job.id)
            self.assertEqual(job.run_id, state["run_id"])
            self.assertEqual(ReconJob.query.filter_by(program_id=pid, run_id=state["run_id"]).count(), 1)


if __name__ == "__main__":
    unittest.main()
