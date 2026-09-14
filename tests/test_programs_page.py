"""Run with: .venv/bin/python -m unittest discover -s tests -p test_programs_page.py"""
import tempfile
import unittest
from pathlib import Path

from app import create_app, db
from app.models import Finding, Program


class ProgramsPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_DATABASE_URI = "sqlite://"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / "uploads")
            PROGRAMS_ROOT = str(root / "programs")
            HARNESS_ROOT = str(root / "harness")

        self.app = create_app(Config)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["authenticated"] = True

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def test_empty_and_populated_portfolio(self):
        empty = self.client.get("/programs")
        self.assertEqual(empty.status_code, 200)
        self.assertIn(b"Add your first program", empty.data)
        with self.app.app_context():
            ready = Program(name="Atlas <Cloud>", workspace_slug="atlas", platform="hackerone", summary="Cloud research", tech_stack=["Python", "GraphQL"], scope_in="*.atlas.test")
            paused = Program(name="Zenith", workspace_slug="zenith", active=False)
            fresh = Program(name="Beacon", workspace_slug="beacon")
            db.session.add_all([ready, paused, fresh])
            db.session.flush()
            db.session.add(Finding(program_id=ready.id, title="Example", target="atlas.test", severity="critical", status="confirmed"))
            db.session.commit()
        page = self.client.get("/programs")
        self.assertEqual(page.status_code, 200)
        for text in [b"Atlas &lt;Cloud&gt;", b"Python", b"1 confirmed \xc2\xb7 ready to report", b"Research paused", b"Add scope", b"3 of 3 programs", b"status=confirmed", b'data-confirmed="1"', b'data-heat="needs"', b'data-heat="paused"', b'data-heat="progress"', b">hackerone</span>"]:
            self.assertIn(text, page.data)
        self.assertNotIn(b"Atlas <Cloud>", page.data)
        self.assertEqual(page.data.count(b'<article class="program-row'), 3)

    def test_tech_stack_accepts_json_string(self):
        program = Program(name="Json", workspace_slug="json", tech_stack='["nginx", "PHP"]')
        self.assertEqual(program.tech_stack, ["nginx", "PHP"])
        program.tech_stack = "[]"
        self.assertEqual(program.tech_stack, [])
        program.tech_stack = "React, Go"
        self.assertEqual(program.tech_stack, ["React", "Go"])

    def test_toggle_active_pauses_and_resumes(self):
        with self.app.app_context():
            program = Program(name="Orbit", workspace_slug="orbit")
            db.session.add(program)
            db.session.commit()
            pid = program.id
        self.assertEqual(self.client.post(f"/programs/{pid}/active/toggle").status_code, 302)
        with self.app.app_context():
            self.assertFalse(db.session.get(Program, pid).active)
        self.client.post(f"/programs/{pid}/active/toggle")
        with self.app.app_context():
            self.assertTrue(db.session.get(Program, pid).active)

if __name__ == "__main__":
    unittest.main()
