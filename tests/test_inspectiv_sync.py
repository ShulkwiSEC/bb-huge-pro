"""Tests for the Inspectiv program sync (sync_inspectiv).

Covers: slug/name handling, scope fetch-failure protection, logo self-hosting
from existing art or listing image, and the hand-written workspace layer.
"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import create_app, db
from app.models import Program
from app.routes import programs as programs_mod


def _program_row(**kw):
    row = {
        "uuid": "u1",
        "title": "Acme Security (Updated 1.1.2026)",
        "company_name": "Acme",
        "short_description": "Short desc",
        "active": True,
        "frozen": False,
        "payout_range": "$100-$500",
    }
    row.update(kw)
    return row


def _detail(**kw):
    detail = {
        "domains": ["acme.com", "api.acme.com"],
        "payout_range": "$100-$500",
        "critical": 1000,
        "high": 500,
        "medium": 250,
        "low": 100,
    }
    detail.update(kw)
    return detail


class InspectivSyncTest(unittest.TestCase):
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

        self.root = root
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.client.post("/login", data={"dev_key": "test"})

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _run_sync(self, rows=None, detail=None):
        rows = rows if rows is not None else [_program_row()]
        detail = detail if detail is not None else _detail()
        # Patch the source API module: the route imports inspectiv inside the
        # function (`from .. import inspectiv as inspectiv_api`), so patching a
        # module attribute on the route module would be shadowed by that import.
        with mock.patch("app.inspectiv.iter_all_programs", return_value=rows), \
                mock.patch("app.inspectiv.get_program_detail", return_value=detail), \
                mock.patch("app.workspaces.ensure_program_workspace") as ensure_ws, \
                mock.patch.object(programs_mod, "_self_host_inspectiv_logo") as logo, \
                mock.patch.object(programs_mod, "_ensure_inspectiv_handwritten_layer") as hw:
            resp = self.client.post("/programs/sync/inspectiv", follow_redirects=True)
            return resp, logo, hw, ensure_ws

    def test_create_name_slug_and_scope(self):
        with self.app.app_context():
            resp, logo, hw, ensure_ws = self._run_sync()
            self.assertEqual(resp.status_code, 200)
            p = Program.query.filter_by(name="Acme Security").first()
            self.assertIsNotNone(p)
            self.assertEqual(p.workspace_slug, "acme-security")
            self.assertIn("acme.com", p.scope_in)
            self.assertIn("api.acme.com", p.scope_in)
            self.assertEqual((p.platform or "").lower(), "inspectiv")
            self.assertIn("Inspectiv UUID: u1", p.notes)
            # logo self-host + handwritten layer wired into the create path
            logo.assert_called()
            hw.assert_called()
            self.assertTrue(ensure_ws.called)

    def test_re_sync_keeps_scope_when_detail_fetch_fails(self):
        with self.app.app_context():
            self._run_sync()
            p = Program.query.filter_by(name="Acme Security").first()
            p.scope_in = "curated-domain.com\ncurated2.com"
            db.session.commit()

            from app.inspectiv import InspectivError
            with mock.patch("app.inspectiv.iter_all_programs", return_value=[_program_row()]), \
                    mock.patch("app.inspectiv.get_program_detail", side_effect=InspectivError("boom", 500)), \
                    mock.patch("app.workspaces.ensure_program_workspace"), \
                    mock.patch.object(programs_mod, "_self_host_inspectiv_logo"), \
                    mock.patch.object(programs_mod, "_ensure_inspectiv_handwritten_layer"):
                self.client.post("/programs/sync/inspectiv", follow_redirects=True)

            p = Program.query.filter_by(name="Acme Security").first()
            self.assertEqual(p.scope_in, "curated-domain.com\ncurated2.com")
            self.assertEqual(Program.query.count(), 1)  # upsert, not duplicate

    def test_self_host_logo_reuses_existing_art_without_download(self):
        dest = Path(self.app.root_path) / "static" / "logos"
        dest.mkdir(parents=True, exist_ok=True)
        art = dest / "acme-security.png"
        art.write_bytes(b"\x89PNG-fake")
        try:
            with self.app.app_context():
                p = Program(name="Acme Security", workspace_slug="acme-security", platform="inspectiv")
                db.session.add(p)
                db.session.commit()
                with mock.patch("requests.get") as get:
                    programs_mod._self_host_inspectiv_logo(p, "https://img.example/x.png")
                self.assertEqual(p.logo_url, "/static/logos/acme-security.png")
                get.assert_not_called()
        finally:
            art.unlink(missing_ok=True)

    def test_self_host_logo_downloads_listing_image(self):
        dest = Path(self.app.root_path) / "static" / "logos"
        dest.mkdir(parents=True, exist_ok=True)
        art = dest / "acme-security.png"
        art.unlink(missing_ok=True)
        try:
            with self.app.app_context():
                p = Program(name="Acme Security", workspace_slug="acme-security", platform="inspectiv")
                db.session.add(p)
                db.session.commit()
                fake = mock.Mock(content=b"\x89PNG-bytes", headers={"Content-Type": "image/png"})
                fake.raise_for_status = mock.Mock()
                with mock.patch("requests.get", return_value=fake) as get:
                    programs_mod._self_host_inspectiv_logo(p, "https://img.example/x.png")
                get.assert_called_once()
                self.assertEqual(p.logo_url, "/static/logos/acme-security.png")
                self.assertTrue(art.is_file())
        finally:
            art.unlink(missing_ok=True)

    def test_handwritten_layer_fills_missing_files_only(self):
        with self.app.app_context():
            p = Program(
                name="Acme Security", workspace_slug="acme-security", platform="inspectiv",
                scope_in="acme.com", scope_out="out.example",
            )
            db.session.add(p)
            db.session.commit()
            from app.workspaces import ensure_program_workspace
            ensure_program_workspace(p)
            ws = Path(self.app.config["PROGRAMS_ROOT"]) / p.workspace_slug
            self.assertTrue((ws / "CLAUDE.md").is_file())
            (ws / "notes.md").write_text("KEEP-ME\n")
            programs_mod._ensure_inspectiv_handwritten_layer(p)
            self.assertEqual((ws / "notes.md").read_text(), "KEEP-ME\n")
            self.assertTrue((ws / "Scope.txt").is_file())
            self.assertIn("acme.com", (ws / "Scope.txt").read_text())
            self.assertTrue((ws / "README.md").is_file())
            self.assertTrue((ws / "recon").is_dir())
