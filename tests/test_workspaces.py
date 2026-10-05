import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app import create_app, db


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        (root / ".claude").mkdir()
        project = Path(__file__).resolve().parents[1]
        shutil.copytree(
            project / ".claude" / "skills" / "bb-huge" / "context",
            root / ".claude" / "skills" / "bb-huge" / "context",
            dirs_exist_ok=True,
        )
        shutil.copytree(
            project / ".claude" / "provider-contexts",
            root / ".claude" / "provider-contexts",
            dirs_exist_ok=True,
        )
        (root / ".codex").mkdir()
        (root / ".opencode").mkdir()
        (root / ".github" / "agents").mkdir(parents=True)
        (root / ".github" / "agents" / "bb-huge-lead.agent.md").write_text("profile\n")
        (root / ".github" / "hooks").mkdir()
        (root / ".github" / "hooks" / "write-guard.json").write_text("{}\n")
        for name in ("copilot-instructions.md", "mcp.json", "bb-huge-mcp.py"):
            (root / ".github" / name).write_text("generated\n")
        (root / ".mcp.json").write_text("{}")
        (root / "memory" / "snippets").mkdir(parents=True)
        (root / "scripts").mkdir()
        (root / "scripts" / "bb-context").write_text("#!/bin/sh\n")

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root / 'test.db'}"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / "uploads")
            PROGRAMS_ROOT = str(root / "programs")
            HARNESS_ROOT = str(root / ".claude")
            MAX_CONTENT_LENGTH = 1024
            ALLOWED_EXTENSIONS = {"txt"}

        self.root = root
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": "test"}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def test_async_mirror_does_not_hold_write_response(self):
        import threading
        from unittest.mock import patch
        pid = self.client.post("/api/v1/programs", json={"name": "Async"},
                               headers=self.headers).get_json()["id"]
        self.app.config["WORKSPACE_SYNC_ASYNC"] = True
        entered, release = threading.Event(), threading.Event()
        def slow_sync(program):
            entered.set()
            release.wait(5)
        try:
            with patch("app.workspaces.sync_program_workspace", side_effect=slow_sync):
                response = self.client.post(f"/api/v1/programs/{pid}/observations",
                                            json={"title": "Signal"}, headers=self.headers)
                self.assertEqual(response.status_code, 201)
                self.assertTrue(entered.wait(2))
                self.assertFalse(release.is_set())
                self.assertEqual(response.headers.get("X-Workspace-Sync"), "queued")
                worker = self.app.extensions["workspace_sync_queue"].thread
                release.set()
                worker.join(2)
                self.assertFalse(worker.is_alive())
        finally:
            release.set()

    def test_observation_retry_reuses_key_and_rejects_changed_payload(self):
        from app.models import Observation
        pid = self.client.post("/api/v1/programs", json={"name": "Retry"},
                               headers=self.headers).get_json()["id"]
        url = f"/api/v1/programs/{pid}/observations"
        body = {"title": "Signal", "agent": "codex", "idempotency_key": "signal-123"}
        first = self.client.post(url, json=body, headers=self.headers)
        retry = self.client.post(url, json=body, headers=self.headers)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.get_json()["id"], retry.get_json()["id"])
        conflict = self.client.post(url, json={**body, "title": "Different"}, headers=self.headers)
        self.assertEqual(conflict.status_code, 409)
        with self.app.app_context():
            self.assertEqual(Observation.query.filter_by(program_id=pid).count(), 1)

    def test_database_contention_returns_retryable_error_and_does_not_duplicate(self):
        import sqlite3
        import time
        pid = self.client.post("/api/v1/programs", json={"name": "Busy"},
                               headers=self.headers).get_json()["id"]
        connection = sqlite3.connect(self.root / "test.db")
        connection.execute("BEGIN IMMEDIATE")
        try:
            started = time.monotonic()
            response = self.client.post(f"/api/v1/programs/{pid}/observations",
                                        json={"title": "Signal", "idempotency_key": "busy-1"}, headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.get_json()["error"], "database_busy")
            self.assertEqual(response.headers.get("Retry-After"), "1")
            self.assertLess(time.monotonic() - started, 3)
        finally:
            connection.rollback()
            connection.close()
        retry = self.client.post(f"/api/v1/programs/{pid}/observations",
                                 json={"title": "Signal", "idempotency_key": "busy-1"}, headers=self.headers)
        self.assertEqual(retry.status_code, 201)

    def test_async_burst_is_coalesced_and_exports_latest_committed_data(self):
        import threading
        from unittest.mock import patch
        from app.workspaces import sync_program_workspace
        pid = self.client.post("/api/v1/programs", json={"name": "Burst"},
                               headers=self.headers).get_json()["id"]
        self.app.config["WORKSPACE_SYNC_ASYNC"] = True
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        calls = []
        def export(program):
            calls.append(program.id)
            if len(calls) == 1:
                entered.set()
                release.wait(5)
            result = sync_program_workspace(program)
            if len(calls) == 2:
                finished.set()
            return result
        try:
            with patch("app.workspaces.sync_program_workspace", side_effect=export):
                url = f"/api/v1/programs/{pid}/observations"
                self.assertEqual(self.client.post(url, json={"title": "First"}, headers=self.headers).status_code, 201)
                self.assertTrue(entered.wait(2))
                for i in range(8):
                    self.assertEqual(self.client.post(url, json={"title": f"Burst {i}"}, headers=self.headers).status_code, 201)
                worker = self.app.extensions["workspace_sync_queue"].thread
                release.set()
                self.assertTrue(finished.wait(5))
                worker.join(2)
                self.assertEqual(len(calls), 2)
                mirrors = list((self.root / "programs" / "burst" / "observations").glob("*.generated.md"))
                self.assertEqual(len(mirrors), 9)
        finally:
            release.set()

    def test_observation_idempotency_handles_concurrent_requests(self):
        import threading
        from app.models import Observation
        pid = self.client.post("/api/v1/programs", json={"name": "Concurrent"},
                               headers=self.headers).get_json()["id"]
        barrier = threading.Barrier(2)
        responses = []
        def write():
            barrier.wait()
            responses.append(self.app.test_client().post(f"/api/v1/programs/{pid}/observations",
                json={"title": "Signal", "idempotency_key": "same"}, headers=self.headers))
        threads = [threading.Thread(target=write) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive())
        self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
        self.assertEqual(responses[0].get_json()["id"], responses[1].get_json()["id"])
        with self.app.app_context():
            self.assertEqual(Observation.query.filter_by(program_id=pid).count(), 1)

    def test_restart_repairs_a_mirror_missing_after_a_committed_write(self):
        import threading
        from unittest.mock import patch
        from app.workspaces import sync_program_workspace
        pid = self.client.post("/api/v1/programs", json={"name": "Recovery"},
                               headers=self.headers).get_json()["id"]
        observation = self.client.post(f"/api/v1/programs/{pid}/observations",
            json={"title": "Committed"}, headers=self.headers).get_json()
        mirror = self.root / "programs" / "recovery" / "observations" / f"observation-{observation['id']}.generated.md"
        mirror.unlink()
        finished = threading.Event()
        def export(program):
            result = sync_program_workspace(program)
            finished.set()
            return result
        config = type("RestartConfig", (), {**dict(self.app.config), "WORKSPACE_SYNC_ASYNC": True})
        restarted = None
        try:
            with patch("app.workspaces.sync_program_workspace", side_effect=export):
                restarted = create_app(config)
                self.assertTrue(finished.wait(5))
                worker = restarted.extensions["workspace_sync_queue"].thread
                if worker:
                    worker.join(2)
                self.assertIn("Committed", mirror.read_text())
        finally:
            if restarted:
                with restarted.app_context():
                    db.session.remove()
                    db.engine.dispose()

    def test_mutation_exports_workspace_once(self):
        from unittest.mock import patch
        response = self.client.post("/api/v1/programs", json={"name": "Perf"}, headers=self.headers)
        pid = response.get_json()["id"]
        with patch("app.workspaces.sync_program_workspace") as sync:
            response = self.client.post(f"/api/v1/programs/{pid}/observations",
                                        json={"title": "Signal"}, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(sync.call_count, 1)

    def test_unchanged_atomic_mirror_does_not_fsync(self):
        from unittest.mock import patch
        from app.workspaces import _atomic_write
        path = self.root / "mirror.json"
        _atomic_write(path, "same")
        before = path.stat().st_mtime_ns
        with patch("app.workspaces.os.fsync") as fsync:
            _atomic_write(path, "same")
        fsync.assert_not_called()
        self.assertEqual(path.stat().st_mtime_ns, before)
        _atomic_write(path, "changed")
        self.assertEqual(path.read_text(), "changed")

    def test_program_creation_materializes_durable_workspace(self):
        response = self.client.post(
            "/api/v1/programs",
            json={"name": "Acme Corp", "scope_in": "https://acme.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["workspace_slug"], "acme-corp")

        workspace = self.root / "programs" / "acme-corp"
        self.assertEqual((workspace / ".claude").resolve(), self.root / ".claude")
        self.assertEqual((workspace / ".codex").resolve(), self.root / ".codex")
        self.assertEqual((workspace / ".opencode").resolve(), self.root / ".opencode")
        self.assertEqual(
            (workspace / ".github" / "agents" / "bb-huge-lead.agent.md").resolve(),
            self.root / ".github" / "agents" / "bb-huge-lead.agent.md",
        )
        self.assertEqual(
            (workspace / ".github" / "hooks" / "bb-huge-write-guard.json").resolve(),
            self.root / ".github" / "hooks" / "bb-huge-write-guard.json",
        )
        self.assertEqual((workspace / ".github" / "copilot-instructions.md").resolve(),
                         self.root / ".github" / "copilot-instructions.md")
        self.assertEqual((workspace / ".github" / "mcp.json").resolve(), self.root / ".github" / "mcp.json")
        self.assertEqual((workspace / ".github" / "bb-huge-mcp.py").resolve(),
                         self.root / ".github" / "bb-huge-mcp.py")
        self.assertFalse((workspace / ".agents").exists())
        self.assertEqual((workspace / ".mcp.json").resolve(), self.root / ".mcp.json")
        self.assertEqual((workspace / "memory").resolve(), self.root / "memory")
        self.assertEqual((workspace / "memory" / "snippets").resolve(), self.root / "memory" / "snippets")
        self.assertEqual((workspace / "graphify-out").resolve(), self.root / "graphify-out")

        self.assertEqual((workspace / "CLAUDE.md").read_text(), "@CONTEXT.md\n")
        context = (workspace / "CONTEXT.md").read_text()
        self.assertIn("https://acme.test", context)
        self.assertIn("lead orchestrator", context)
        self.assertIn("PROGRESS.md", context)
        self.assertIn("bb-context assemble", context)
        self.assertIn("# Hunting Core", context)
        self.assertIn("agent-modules/PORTAL.md", context)
        self.assertIn("agent-modules/MEMORY.md", context)
        self.assertIn("bb-huge:copilot-provider:start", context)
        self.assertIn("Persist decision-relevant attack surface", context)
        self.assertIn("bb-huge:managed-agent-bootstrap", (workspace / "AGENTS.md").read_text())
        copilot_context = (workspace / "COPILOT.md").read_text()
        self.assertIn("Copilot program workspace bootstrap", copilot_context)
        self.assertIn("canonical execution context", copilot_context)
        self.assertIn("bb-huge:copilot-provider:start", (workspace / "AGENTS.md").read_text())
        self.assertTrue((workspace / "agent-modules").is_symlink())
        self.assertEqual(
            (workspace / "agent-modules").resolve(),
            self.root / ".claude" / "skills" / "bb-huge" / "context",
        )
        manifest = json.loads((workspace / ".agent-context-manifest.json").read_text())
        self.assertEqual(manifest["version"], "3.0")
        self.assertIn("CONTEXT.md", manifest["files"])
        self.assertIn("COPILOT.md", manifest["files"])
        self.assertIn("agent-modules/PORTAL.md", manifest["files"])
        self.assertTrue((workspace / "PROGRESS.md").is_file())
        self.assertFalse((workspace / ".bb-continuity").exists())
        self.assertTrue((workspace / ".git").is_dir())
        self.assertEqual((workspace / "bb-context").resolve(), self.root / "scripts" / "bb-context")
        ignores = (workspace / ".gitignore").read_text()
        self.assertNotIn(".bb-continuity", ignores)
        self.assertIn("PROGRESS.md", ignores)
        self.assertIn("secrets.md", ignores)
        state = (workspace / "PROGRESS.md").read_text()
        for section in ("Current goal", "Completed work", "Important decisions", "Open questions",
                        "Blockers", "Next action", "Critical references"):
            self.assertIn(f"## {section}", state)

        local = workspace / "CLAUDE.local.md"
        local.write_text("keep me")
        updated = self.client.patch(
            f"/api/v1/programs/{response.get_json()['id']}",
            json={"scope_in": "https://new.acme.test"},
            headers=self.headers,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(local.read_text(), "keep me")
        self.assertEqual((workspace / "CLAUDE.md").read_text(), "@CONTEXT.md\n")
        self.assertIn("https://new.acme.test", (workspace / "CONTEXT.md").read_text())

    def test_copilot_workspace_overlay_preserves_existing_github_files(self):
        workspace = self.root / "programs" / "copilot-overlay"
        custom = workspace / ".github" / "workflows" / "custom.yml"
        custom.parent.mkdir(parents=True)
        custom.write_text("name: User workflow\n")
        (self.root / ".mcp.json").unlink()

        response = self.client.post(
            "/api/v1/programs",
            json={"name": "Copilot Overlay", "scope_in": "app.example.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(custom.read_text(), "name: User workflow\n")
        self.assertTrue((workspace / ".github" / "agents").is_symlink())
        self.assertTrue((workspace / ".github" / "mcp.json").is_symlink())
        self.assertFalse((workspace / ".mcp.json").is_symlink())
        ignored = (workspace / ".gitignore").read_text()
        self.assertIn(".github/agents/", ignored)
        self.assertIn(".github/mcp.json", ignored)

    def test_copilot_workspace_bootstrap_preserves_operator_owned_file(self):
        workspace = self.root / "programs" / "custom-copilot"
        workspace.mkdir(parents=True)
        custom = workspace / "COPILOT.md"
        custom.write_text("# Local Copilot notes\n\nKeep this content.\n")
        response = self.client.post(
            "/api/v1/programs",
            json={"name": "Custom Copilot", "workspace_slug": "custom-copilot",
                  "scope_in": "app.example.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 201)
        updated = custom.read_text()
        self.assertIn("Keep this content.", updated)
        self.assertIn("bb-huge:copilot-workspace:start", updated)

    def test_existing_legacy_workspace_is_not_auto_migrated(self):
        created = self.client.post(
            "/api/v1/programs",
            json={"name": "Legacy Keep", "scope_in": "https://legacy.test"},
            headers=self.headers,
        ).get_json()
        workspace = self.root / "programs" / "legacy-keep"

        # Simulate a pre-v2 workspace before the general harness upgrade.
        (workspace / ".agent-context-manifest.json").unlink()
        (workspace / "CONTEXT.md").unlink()
        (workspace / "AGENTS.md").unlink()
        (workspace / "agent-modules").unlink()
        (workspace / "CLAUDE.md").write_text("legacy managed prompt\n")

        response = self.client.patch(
            f"/api/v1/programs/{created['id']}",
            json={"scope_in": "https://legacy-new.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse((workspace / "CONTEXT.md").exists())
        self.assertFalse((workspace / ".agent-context-manifest.json").exists())
        self.assertIn("https://legacy-new.test", (workspace / "CLAUDE.md").read_text())

    def test_workspace_slug_is_valid_unique_and_immutable(self):
        invalid = self.client.post(
            "/api/v1/programs",
            json={"name": "Bad", "workspace_slug": "../bad"},
            headers=self.headers,
        )
        self.assertEqual(invalid.status_code, 400)

        first = self.client.post(
            "/api/v1/programs",
            json={"name": "One", "workspace_slug": "same"},
            headers=self.headers,
        )
        duplicate = self.client.post(
            "/api/v1/programs",
            json={"name": "Two", "workspace_slug": "same"},
            headers=self.headers,
        )
        self.assertEqual(duplicate.status_code, 400)
        immutable = self.client.patch(
            f"/api/v1/programs/{first.get_json()['id']}",
            json={"workspace_slug": "changed"},
            headers=self.headers,
        )
        self.assertEqual(immutable.status_code, 400)

    def test_current_work_state_survives_workspace_refresh(self):
        created = self.client.post(
            "/api/v1/programs",
            json={"name": "Legacy", "scope_in": "https://legacy.test"},
            headers=self.headers,
        ).get_json()
        workspace = self.root / "programs" / "legacy"
        current_work = workspace / "PROGRESS.md"
        current_work.write_text(
            "# Current Work State\n\n## Current goal\nKeep this objective.\n\n"
            "## Completed work\n- None\n\n## Important decisions\n- None\n\n"
            "## Open questions\n- None\n\n## Blockers\n- None\n\n"
            "## Next action\nCheck the saved claim.\n\n## Critical references\n- Program 1\n",
            encoding="utf-8",
        )

        response = self.client.patch(
            f"/api/v1/programs/{created['id']}",
            json={"notes": "refresh managed files"},
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 200)
        text = current_work.read_text()
        self.assertIn("Keep this objective.", text)
        self.assertIn("Check the saved claim.", text)
        self.assertFalse((workspace / ".bb-hunt-progress").exists())

    def test_coordinator_registry_resolves_installed_agents(self):
        project = Path(__file__).resolve().parents[1]
        registry = json.loads((project / ".claude/coordinators.json").read_text())
        definitions = "\n".join(path.read_text() for path in (project / ".claude/agents").glob("*.md"))
        for coordinator in registry["coordinators"]:
            self.assertIn(f"name: {coordinator}\n", definitions)
            self.assertEqual(registry["coordinators"].count(coordinator), 1)


if __name__ == "__main__":
    unittest.main()
