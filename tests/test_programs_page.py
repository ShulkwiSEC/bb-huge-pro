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
        for text in [b"Atlas &lt;Cloud&gt;", b"python graphql", b"1 confirmed \xc2\xb7 ready to report", b"Research paused", b"Scope not set", b"3 of 3 programs", b'href="/programs/1"', b'data-confirmed="1"', b'class="program-row heat-needs"', b'data-state="paused"', b'class="program-row heat-progress"', b'id="prog-platform"', b'id="prog-sort"', b'data-platform-section="hackerone"', b'data-platform-section="private"', b">hackerone</span>"]:
            self.assertIn(text, page.data)
        self.assertNotIn(b"Atlas <Cloud>", page.data)
        self.assertEqual(page.data.count(b'<article class="program-row'), 3)
        self.assertEqual(page.data.count(b'<section class="programs-platform"'), 2)
        css = (Path(__file__).parents[1] / "app/static/css/programs.css").read_text()
        self.assertIn("padding-bottom: max(88px, env(safe-area-inset-bottom))", css)
        detail = self.client.get("/programs/1")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b'class="container program-detail-page"', detail.data)
        self.assertIn(b"scroll-snap-type: x proximity", detail.data)
        self.assertIn(b'<h1 class="prog-name">', detail.data)
        self.assertIn(b'class="prog-action-icon"', detail.data)

    def test_portfolio_query_count_does_not_grow_with_programs(self):
        from sqlalchemy import event
        with self.app.app_context():
            engine = db.engine
            db.session.add(Program(name="One", workspace_slug="one"))
            db.session.commit()
        statements = []
        def capture(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)
        event.listen(engine, "before_cursor_execute", capture)
        try:
            self.assertEqual(self.client.get("/programs").status_code, 200)
            small = len(statements)
            with self.app.app_context():
                db.session.add_all([Program(name=f"More {i}", workspace_slug=f"more-{i}") for i in range(15)])
                db.session.commit()
            statements.clear()
            self.assertEqual(self.client.get("/programs").status_code, 200)
            self.assertLessEqual(len(statements), small + 1)
        finally:
            event.remove(engine, "before_cursor_execute", capture)

    def test_dashboard_uses_aggregates_instead_of_individual_counts(self):
        from sqlalchemy import event
        with self.app.app_context():
            engine = db.engine
        statements = []
        def capture(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)
        event.listen(engine, "before_cursor_execute", capture)
        try:
            response = self.client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual(len(statements), 22)
        finally:
            event.remove(engine, "before_cursor_execute", capture)

    def test_dashboard_allows_mobile_page_scrolling(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"fonts.googleapis.com", page.data)
        self.assertIn(b'<script defer src="https://cdn.jsdelivr.net/npm/chart.js', page.data)
        self.assertIn(b"@media (max-width: 860px)", page.data)
        self.assertIn(b".dash-container-viewport", page.data)
        self.assertIn(b"overflow-y: auto !important", page.data)
        self.assertIn(b".dashboard-section-grid", page.data)
        self.assertIn(b".scrollable-list-container", page.data)
        self.assertIn(b'viewport-fit=cover', page.data)
        self.assertIn(b'aria-label="Search findings and targets"', page.data)
        self.assertIn(b'@media (max-width: 359px)', page.data)
        self.assertIn(b'.fab {', page.data)

    def test_templates_auto_reload_without_service_restart(self):
        self.assertTrue(self.app.config["TEMPLATES_AUTO_RELOAD"])
        self.assertTrue(self.app.jinja_env.auto_reload)
        self.assertEqual(self.app.config["SEND_FILE_MAX_AGE_DEFAULT"], 0)

        from run import app as served_app
        self.assertTrue(served_app.config["TEMPLATES_AUTO_RELOAD"])
        self.assertTrue(served_app.jinja_env.auto_reload)
        self.assertEqual(served_app.config["SEND_FILE_MAX_AGE_DEFAULT"], 0)

        static_response = self.client.get("/static/css/programs.css")
        self.assertEqual(static_response.status_code, 200)
        self.assertEqual(static_response.cache_control.max_age, 0)
        static_response.close()

    def test_shared_buttons_have_responsive_interaction_states(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b".btn:focus-visible", page.data)
        self.assertIn(b'.btn:disabled, .btn[aria-disabled="true"]', page.data)
        self.assertIn(b"@media (pointer: coarse)", page.data)
        self.assertIn(b".btn-sm { min-height: 40px; }", page.data)
        self.assertIn(b"@media (prefers-reduced-motion: reduce)", page.data)
        self.assertIn(b'class="btn btn-primary btn-new-finding"', page.data)
        self.assertNotIn(b"btn-cta-primary", page.data)

    def test_api_stats_aggregates_in_one_query_with_field_filter(self):
        from sqlalchemy import event
        with self.app.app_context():
            db.session.add_all([
                Finding(title="Web", target="fixture", field="web", severity="critical", status="confirmed", agent="opencode"),
                Finding(title="Mobile", target="fixture", field="mobile", severity="high", status="open", agent="manual"),
            ])
            db.session.commit()
            engine = db.engine
        statements = []
        def capture(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)
        event.listen(engine, "before_cursor_execute", capture)
        try:
            for path, total in [("/api/v1/stats", 2), ("/api/v1/stats?field=web", 1)]:
                statements.clear()
                response = self.client.get(path, headers={"X-Dev-Key": "test"})
                self.assertEqual(response.status_code, 200)
                data = response.get_json()
                self.assertEqual(data["total"], total)
                self.assertEqual(data["by_severity"]["critical"], 1)
                self.assertEqual(data["by_agent"]["opencode"], 1)
                self.assertEqual(data["by_field"]["web"]["total"], 1)
                self.assertLessEqual(len(statements), 2)
        finally:
            event.remove(engine, "before_cursor_execute", capture)

    def test_dashboard_only_checks_latest_evaluation_for_each_finding(self):
        from unittest.mock import patch
        from app.models import VulnerabilityEvaluation
        from app.routes.findings import _current_finding_evaluations
        with self.app.app_context():
            program = Program(name="Evaluated", workspace_slug="evaluated")
            finding = Finding(program=program, title="Signal", target="fixture", severity="high", status="open")
            db.session.add(finding)
            db.session.flush()
            for _ in range(4):
                db.session.add(VulnerabilityEvaluation(program_id=program.id, finding_id=finding.id,
                    phase="validation", decision="NEEDS_VALIDATION", subject_fingerprint="x",
                    evidence_fingerprint="x", policy_fingerprint="x"))
            db.session.commit()
            latest_id = VulnerabilityEvaluation.query.order_by(VulnerabilityEvaluation.id.desc()).first().id
            with patch("app.services.evaluation.evaluation_is_stale", return_value=False) as check:
                result = _current_finding_evaluations([finding])
            self.assertEqual(result[finding.id]["id"], latest_id)
            self.assertEqual(check.call_count, 1)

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
