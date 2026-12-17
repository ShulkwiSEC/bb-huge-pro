import json
import tempfile
import unittest
from pathlib import Path

from app import create_app, db


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        root = Path(self.tmpdir.name)
        (root / ".opencode").mkdir()
        (root / ".agents").mkdir()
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
            HARNESS_ROOT = str(root / ".opencode")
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
        body = {"title": "Signal", "agent": "opencode", "idempotency_key": "signal-123"}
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
        self.assertEqual((workspace / ".opencode").resolve(), self.root / ".opencode")
        self.assertFalse((workspace / ".github").exists())
        self.assertEqual((workspace / ".agents").resolve(), self.root / ".agents")
        self.assertEqual((workspace / ".mcp.json").resolve(), self.root / ".mcp.json")
        self.assertEqual((workspace / "memory").resolve(), self.root / "memory")
        self.assertEqual((workspace / "memory" / "snippets").resolve(), self.root / "memory" / "snippets")
        self.assertEqual((workspace / "graphify-out").resolve(), self.root / "graphify-out")

        self.assertEqual((workspace / "opencode.md").read_text(), "@CONTEXT.md\n")
        context = (workspace / "CONTEXT.md").read_text()
        self.assertIn("https://acme.test", context)
        self.assertIn("lead orchestrator", context)
        self.assertIn("PROGRESS.md", context)
        self.assertIn("bb-context assemble", context)
        self.assertIn("# Hunting Core", context)
        self.assertIn("agent-modules/PORTAL.md", context)
        self.assertIn("agent-modules/MEMORY.md", context)
        self.assertIn("Persist decision-relevant attack surface", context)
        self.assertIn("bb-huge:managed-agent-bootstrap", (workspace / "AGENTS.md").read_text())
        self.assertFalse((workspace / "COPILOT.md").exists())
        self.assertTrue((workspace / "agent-modules").is_symlink())
        # Shared, not HARNESS_ROOT-relative — see app/workspace_context/README.md.
        self.assertEqual(
            (workspace / "agent-modules").resolve(),
            Path(__file__).resolve().parents[1] / "app" / "workspace_context",
        )
        manifest = json.loads((workspace / ".agent-context-manifest.json").read_text())
        self.assertEqual(manifest["version"], "3.0")
        self.assertIn("CONTEXT.md", manifest["files"])
        self.assertIn("agent-modules/PORTAL.md", manifest["files"])
        self.assertTrue((workspace / "PROGRESS.md").is_file())
        self.assertFalse((workspace / ".bb-continuity").exists())
        self.assertFalse((workspace / ".git").exists())
        self.assertEqual((workspace / "bb-context").resolve(), self.root / "scripts" / "bb-context")
        ignores = (workspace / ".gitignore").read_text()
        self.assertNotIn(".bb-continuity", ignores)
        self.assertIn("PROGRESS.md", ignores)
        self.assertIn("secrets.md", ignores)
        state = (workspace / "PROGRESS.md").read_text()
        for section in ("Current goal", "Completed work", "Important decisions", "Open questions",
                        "Blockers", "Next action", "Critical references"):
            self.assertIn(f"## {section}", state)

        local = workspace / "opencode.local.md"
        local.write_text("keep me")
        updated = self.client.patch(
            f"/api/v1/programs/{response.get_json()['id']}",
            json={"scope_in": "https://new.acme.test"},
            headers=self.headers,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(local.read_text(), "keep me")
        self.assertEqual((workspace / "opencode.md").read_text(), "@CONTEXT.md\n")
        self.assertIn("https://new.acme.test", (workspace / "CONTEXT.md").read_text())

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
        (workspace / "opencode.md").write_text("legacy managed prompt\n")

        response = self.client.patch(
            f"/api/v1/programs/{created['id']}",
            json={"scope_in": "https://legacy-new.test"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse((workspace / "CONTEXT.md").exists())
        self.assertFalse((workspace / ".agent-context-manifest.json").exists())
        self.assertIn("https://legacy-new.test", (workspace / "opencode.md").read_text())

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

    def test_concurrent_scan_children_can_prepare_the_same_workspace(self):
        """Several children of one program start together; workspace preparation must not race on shared .tmp files."""
        import threading

        from app.models import Program
        from app.workspaces import ensure_program_workspace

        with self.app.app_context():
            program = Program(name="Concurrent", workspace_slug="concurrent", scope_in="https://concurrent.test")
            db.session.add(program)
            db.session.commit()
            program_id = program.id

        errors, barrier = [], threading.Barrier(8)

        def prepare():
            from app import db as thread_db

            with self.app.app_context():
                target = thread_db.session.get(Program, program_id)
                try:
                    barrier.wait(timeout=10)
                    for _ in range(3):
                        ensure_program_workspace(target)
                except Exception as exc:  # the regression: FileNotFoundError on a replaced .tmp
                    errors.append(exc)
                finally:
                    thread_db.session.remove()

        threads = [threading.Thread(target=prepare) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual(errors, [])
        workspace = self.root / "programs" / "concurrent"
        self.assertIn("https://concurrent.test", (workspace / "CONTEXT.md").read_text())
        self.assertIn("CONTEXT.md", json.loads((workspace / ".agent-context-manifest.json").read_text())["files"])
        self.assertEqual(list(workspace.glob(".*.tmp")), [])

    def test_coordinator_registry_resolves_installed_agents(self):
        project = Path(__file__).resolve().parents[1]
        registry = json.loads((project / ".opencode/coordinators.json").read_text())
        definitions = "\n".join(path.read_text() for path in (project / ".opencode/agents").glob("*.md"))
        for coordinator in registry["coordinators"]:
            self.assertIn(f"name: {coordinator}\n", definitions)
            self.assertEqual(registry["coordinators"].count(coordinator), 1)


class ReportPathResolutionTests(unittest.TestCase):
    """resolve_report_path is a security boundary (it serves file content back
    through the API) — exercise every rejection path plus the happy path."""

    def setUp(self):
        from flask import Flask
        from types import SimpleNamespace

        self.tmpdir = tempfile.TemporaryDirectory()
        self.programs_root = Path(self.tmpdir.name) / "programs"
        self.programs_root.mkdir()

        self.app = Flask(__name__)
        self.app.config["PROGRAMS_ROOT"] = str(self.programs_root)
        self.ctx = self.app.app_context()
        self.ctx.push()

        self.program = SimpleNamespace(workspace_slug="acme")
        self.workspace = self.programs_root / "acme"
        (self.workspace / "findings").mkdir(parents=True)

    def tearDown(self):
        self.ctx.pop()
        self.tmpdir.cleanup()

    def _write(self, relative, content="x" * 250):
        path = self.workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_happy_path_resolves_to_the_file(self):
        from app.workspaces import resolve_report_path
        written = self._write("findings/28-finding.md")
        resolved = resolve_report_path(self.program, "findings/28-finding.md")
        self.assertEqual(resolved, written.resolve())

    def test_rejects_empty_and_non_string(self):
        from app.workspaces import resolve_report_path
        for bad in (None, "", 0, []):
            with self.assertRaises(ValueError):
                resolve_report_path(self.program, bad)

    def test_rejects_absolute_path(self):
        from app.workspaces import resolve_report_path
        self._write("findings/28-finding.md")
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, str(self.workspace / "findings/28-finding.md"))

    def test_rejects_traversal(self):
        from app.workspaces import resolve_report_path
        outside = Path(self.tmpdir.name) / "outside.md"
        outside.write_text("x" * 250, encoding="utf-8")
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, "../outside.md")

    def test_rejects_wrong_extension(self):
        from app.workspaces import resolve_report_path
        self._write("findings/28-finding.txt")
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, "findings/28-finding.txt")

    def test_rejects_missing_file(self):
        from app.workspaces import resolve_report_path
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, "findings/does-not-exist.md")

    def test_rejects_undersized_file(self):
        from app.workspaces import resolve_report_path
        self._write("findings/stub.md", content="tiny")
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, "findings/stub.md")

    def test_rejects_symlink_escape(self):
        from app.workspaces import resolve_report_path
        outside = Path(self.tmpdir.name) / "secret.md"
        outside.write_text("x" * 250, encoding="utf-8")
        link = self.workspace / "findings" / "escape.md"
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            resolve_report_path(self.program, "findings/escape.md")

    def test_read_report_content_never_raises(self):
        from app.workspaces import read_report_content
        content, error = read_report_content(self.program, "findings/does-not-exist.md")
        self.assertIsNone(content)
        self.assertIsNotNone(error)
        content, error = read_report_content(None, "findings/x.md")
        self.assertIsNone(content)
        self.assertIsNotNone(error)
        content, error = read_report_content(self.program, None)
        self.assertIsNone(content)
        self.assertIsNone(error)
        self._write("findings/28-finding.md", content="y" * 250)
        content, error = read_report_content(self.program, "findings/28-finding.md")
        self.assertEqual(content, "y" * 250)
        self.assertIsNone(error)


class AssetInventorySeedTest(unittest.TestCase):
    """`seed_assets_from_scope` + the `assets.generated.txt` DB mirror.

    Scope and asset inventory are deliberately separate files: this is the one-time
    "give a fresh program a starting inventory" seed, not a standing scope-to-asset
    sync (that pattern used to live in Inspectiv's portal sync and is why mixing the
    two caused confusion/conflicts).
    """

    setUp = WorkspaceTests.setUp
    tearDown = WorkspaceTests.tearDown

    def test_seed_is_hostname_validated_and_only_fires_once(self):
        from app.models import Asset, Program
        from app.routes.programs import seed_assets_from_scope
        from app.workspaces import ensure_program_workspace

        with self.app.app_context():
            program = Program(
                name="Seeded", workspace_slug="seeded",
                scope_in="1. **https://api.seeded.test** main\n2. **\\*.seeded.test** (wildcard)",
            )
            db.session.add(program)
            db.session.commit()
            workspace = ensure_program_workspace(program)

            created = seed_assets_from_scope(program, workspace)
            db.session.commit()
            self.assertEqual(created, 1)  # the wildcard root covers api.seeded.test
            identifiers = sorted(a.identifier for a in Asset.query.filter_by(program_id=program.id).all())
            self.assertEqual(identifiers, ["seeded.test"])

            # re-running (e.g. on edit_program) must not duplicate or re-derive
            again = seed_assets_from_scope(program, workspace)
            self.assertEqual(again, 0)
            self.assertEqual(Asset.query.filter_by(program_id=program.id).count(), 1)

    def test_mirror_is_db_authoritative_plain_text_separate_from_scope_files(self):
        from app.models import Asset, Program
        from app.pipelines.checkpoint import ASSETS_FILENAME, asset_targets
        from app.workspaces import ensure_program_workspace, sync_program_workspace

        with self.app.app_context():
            program = Program(name="Mirrored", workspace_slug="mirrored", scope_in="mirrored.test")
            db.session.add(program)
            db.session.commit()
            workspace = ensure_program_workspace(program)
            db.session.add(Asset(program_id=program.id, kind="subdomain", identifier="api.mirrored.test", active=True))
            db.session.add(Asset(program_id=program.id, kind="domain", identifier="old.mirrored.test", active=False))
            db.session.commit()

            sync_program_workspace(program)
            mirror = (workspace / ASSETS_FILENAME).read_text()
            self.assertIn("api.mirrored.test", mirror)
            self.assertNotIn("old.mirrored.test", mirror)  # deactivated assets drop out of the inventory
            self.assertEqual(asset_targets(workspace), ["api.mirrored.test"])
            # the vulnerability scope file is untouched by the asset mirror
            self.assertIn("mirrored.test", (workspace / "Scope.txt").read_text())
            self.assertNotIn("api.mirrored.test", (workspace / "Scope.txt").read_text())

    def test_hand_edit_of_the_mirror_is_imported_on_the_next_sync(self):
        """The file is a real two-way editing surface, not a dead end: a manually
        added line survives the next sync because it gets promoted into the DB
        before the mirror is rewritten — never silently discarded."""
        from app.models import Asset, Program
        from app.pipelines.checkpoint import ASSETS_FILENAME
        from app.workspaces import ensure_program_workspace, sync_program_workspace

        with self.app.app_context():
            program = Program(name="HandEdited", workspace_slug="hand-edited")
            db.session.add(program)
            db.session.commit()
            workspace = ensure_program_workspace(program)
            sync_program_workspace(program)  # materialize the (empty) mirror

            (workspace / ASSETS_FILENAME).write_text(
                "# comment\nhand-added.hand-edited.test\n\nhttps://scheme.hand-edited.test/x\n"
            )
            sync_program_workspace(program)

            identifiers = sorted(a.identifier for a in Asset.query.filter_by(program_id=program.id).all())
            self.assertEqual(identifiers, ["hand-added.hand-edited.test", "scheme.hand-edited.test"])
            mirror = (workspace / ASSETS_FILENAME).read_text()
            self.assertIn("hand-added.hand-edited.test", mirror)

            # re-syncing again must not duplicate the now-DB-backed rows
            sync_program_workspace(program)
            self.assertEqual(Asset.query.filter_by(program_id=program.id).count(), 2)

    def test_create_scope_runs_prefers_the_asset_inventory_over_scope_roots(self):
        from app.pipelines.checkpoint import ASSETS_FILENAME, create_scope_runs

        with self.app.app_context():
            workspace = self.root / "programs" / "pipeline-seed"
            workspace.mkdir(parents=True)
            (workspace / ASSETS_FILENAME).write_text("# header\nfound.pipeline-seed.test\n")
            runs = create_scope_runs(workspace, 1, "*.pipeline-seed.test")
            self.assertEqual([state["target"] for _, state, _ in runs], ["found.pipeline-seed.test"])

    def test_add_program_form_combines_scope_seed_with_the_manual_assets_field(self):
        """The add-program form's `assets` textarea is additive to the automatic
        scope-root seed — both land in the Asset table from one submission."""
        from app.models import Asset, Program

        self.client.post("/login", data={"dev_key": "test"})
        resp = self.client.post("/programs/add", data={
            "name": "Form Seeded Co",
            "scope_in": "*.formseeded.test",
            "assets": "extra.formseeded.test\n",
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        with self.app.app_context():
            program = Program.query.filter_by(name="Form Seeded Co").first()
            self.assertIsNotNone(program)
            identifiers = sorted(a.identifier for a in Asset.query.filter_by(program_id=program.id).all())
            self.assertEqual(identifiers, ["extra.formseeded.test", "formseeded.test"])


if __name__ == "__main__":
    unittest.main()
