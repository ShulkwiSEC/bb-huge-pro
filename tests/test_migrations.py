import os
import tempfile
import unittest

from sqlalchemy import create_engine, inspect, text

from app.migrations import (
    _migration_autonomous_vuln_eval,
    _migration_evaluation_columns_backfill,
    _migration_recon_pipeline,
)


class EvaluationColumnsBackfillTest(unittest.TestCase):
    """Guards the mutated-migration bug: 20260914_vulnerability_evaluations was recorded
    applied on a prod DB before its handler added the evaluation columns, so findings/
    hypotheses/artifacts were left without them. The backfill migration heals that.

    These run against a raw SQLite schema (not db.create_all) so they exercise the actual
    migration path — the ordinary API tests never do, which is how the gap shipped."""

    def _engine(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        engine = create_engine(f"sqlite:///{tmp.name}")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE findings (id INTEGER PRIMARY KEY, title TEXT)"))
            conn.execute(text("CREATE TABLE hypotheses (id INTEGER PRIMARY KEY, title TEXT)"))
            conn.execute(text("CREATE TABLE artifacts (id INTEGER PRIMARY KEY, filename TEXT)"))
        return engine

    def _columns(self, engine, table):
        with engine.begin() as conn:
            return {column["name"] for column in inspect(conn).get_columns(table)}

    def test_backfill_adds_missing_columns(self):
        engine = self._engine()
        with engine.begin() as conn:
            _migration_evaluation_columns_backfill(conn)
        self.assertLessEqual({"asset_id", "endpoint_id"}, self._columns(engine, "findings"))
        self.assertLessEqual({"asset_id", "endpoint_id"}, self._columns(engine, "hypotheses"))
        self.assertLessEqual({"sha256", "metadata_json"}, self._columns(engine, "artifacts"))

    def test_backfill_is_idempotent(self):
        engine = self._engine()
        with engine.begin() as conn:
            _migration_evaluation_columns_backfill(conn)
        # A second run (e.g. on an already-healed DB) must be a silent no-op.
        with engine.begin() as conn:
            _migration_evaluation_columns_backfill(conn)
        self.assertIn("asset_id", self._columns(engine, "findings"))


class AutonomousVulnerabilityEvaluationMigrationTest(unittest.TestCase):
    def test_additive_migration_backfills_legacy_state_and_outcome(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        engine = create_engine(f"sqlite:///{tmp.name}")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE findings (id INTEGER PRIMARY KEY, status VARCHAR(20))"))
            conn.execute(text("CREATE TABLE report_drafts (id INTEGER PRIMARY KEY)"))
            conn.execute(text("INSERT INTO findings (id, status) VALUES (1, 'reported'), (2, 'duplicate')"))
            _migration_autonomous_vuln_eval(conn)
            rows = conn.execute(text(
                "SELECT id, lifecycle_state, platform_status FROM findings ORDER BY id"
            )).fetchall()
        self.assertEqual(rows, [(1, "TRIAGED", "reported"), (2, "DUPLICATE", None)])


class ReconPipelineMigrationTest(unittest.TestCase):
    def test_adds_pipeline_and_asset_observability_columns_to_existing_database(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        engine = create_engine(f"sqlite:///{tmp.name}")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE recon_jobs (id INTEGER PRIMARY KEY, status VARCHAR(30))"))
            conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, identifier VARCHAR(500))"))
            _migration_recon_pipeline(conn)
            _migration_recon_pipeline(conn)
            recon_columns = {column["name"] for column in inspect(conn).get_columns("recon_jobs")}
            asset_columns = {column["name"] for column in inspect(conn).get_columns("assets")}
        self.assertLessEqual(
            {"run_id", "stage", "resumable", "state_seq", "state_sha256", "artifact_manifest_json"},
            recon_columns,
        )
        self.assertLessEqual(
            {"live", "last_status_code", "last_title", "technologies_json", "last_seen_at"},
            asset_columns,
        )


if __name__ == "__main__":
    unittest.main()


class ReportPathMigrationTest(unittest.TestCase):
    """Backfill must turn legacy inline description/poc into a workspace file and
    point report_path at it, without touching rows whose workspace doesn't exist."""

    def setUp(self):
        from flask import Flask

        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.programs_root = os.path.join(self.tmpdir.name, "programs")
        os.makedirs(self.programs_root)

        app = Flask(__name__)
        app.config["PROGRAMS_ROOT"] = self.programs_root
        self.ctx = app.app_context()
        self.ctx.push()
        self.addCleanup(self.ctx.pop)

        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.addCleanup(os.unlink, tmp.name)
        self.engine = create_engine(f"sqlite:///{tmp.name}")
        self.addCleanup(self.engine.dispose)
        with self.engine.begin() as conn:
            conn.execute(text(
                "CREATE TABLE programs (id INTEGER PRIMARY KEY, workspace_slug VARCHAR(100))"
            ))
            conn.execute(text(
                "CREATE TABLE findings (id INTEGER PRIMARY KEY, program_id INTEGER, title VARCHAR(300), "
                "description TEXT NOT NULL DEFAULT '', poc TEXT NOT NULL DEFAULT '')"
            ))

    def test_backfill_writes_a_workspace_file_and_sets_report_path(self):
        from app.migrations import _migration_report_path

        os.makedirs(os.path.join(self.programs_root, "acme"))
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO programs (id, workspace_slug) VALUES (1, 'acme')"))
            conn.execute(text(
                "INSERT INTO findings (id, program_id, title, description, poc) "
                "VALUES (7, 1, 'Legacy IDOR', 'Swap the id.', 'curl ...')"
            ))
            _migration_report_path(conn)
            row = conn.execute(text("SELECT report_path FROM findings WHERE id = 7")).fetchone()

        self.assertEqual(row[0], "findings/7-legacy-idor.md")
        written = os.path.join(self.programs_root, "acme", "findings", "7-legacy-idor.md")
        self.assertTrue(os.path.isfile(written))
        content = open(written, encoding="utf-8").read()
        self.assertIn("Swap the id.", content)
        self.assertIn("## Proof of Concept", content)
        self.assertIn("curl ...", content)

    def test_backfill_skips_rows_with_no_workspace_on_disk(self):
        from app.migrations import _migration_report_path

        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO programs (id, workspace_slug) VALUES (2, 'missing-ws')"))
            conn.execute(text(
                "INSERT INTO findings (id, program_id, title, description, poc) "
                "VALUES (9, 2, 'No workspace', 'text', '')"
            ))
            _migration_report_path(conn)
            row = conn.execute(text("SELECT report_path FROM findings WHERE id = 9")).fetchone()

        self.assertIsNone(row[0])

    def test_backfill_is_idempotent(self):
        from app.migrations import _migration_report_path

        os.makedirs(os.path.join(self.programs_root, "acme"))
        with self.engine.begin() as conn:
            conn.execute(text("INSERT INTO programs (id, workspace_slug) VALUES (1, 'acme')"))
            conn.execute(text(
                "INSERT INTO findings (id, program_id, title, description, poc) "
                "VALUES (7, 1, 'Legacy IDOR', 'Swap the id.', '')"
            ))
            _migration_report_path(conn)
            _migration_report_path(conn)
            columns = {c["name"] for c in inspect(conn).get_columns("findings")}
            row = conn.execute(text("SELECT report_path FROM findings WHERE id = 7")).fetchone()

        self.assertIn("report_path", columns)
        self.assertEqual(row[0], "findings/7-legacy-idor.md")


class PortalPerformanceMigrationTests(unittest.TestCase):
    def test_existing_observations_receive_idempotency_columns_and_unique_index(self):
        from app.migrations import _migration_portal_write_performance
        from sqlalchemy.exc import IntegrityError
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE observations (id INTEGER PRIMARY KEY, program_id INTEGER, updated_at DATETIME)"))
            conn.execute(text("INSERT INTO observations (id, program_id) VALUES (1, 7)"))
            _migration_portal_write_performance(conn)
            _migration_portal_write_performance(conn)
            self.assertIn("idempotency_key", {c["name"] for c in inspect(conn).get_columns("observations")})
            conn.execute(text("INSERT INTO observations (id, program_id, idempotency_key) VALUES (2, 7, 'retry')"))
            with self.assertRaises(IntegrityError):
                conn.execute(text("INSERT INTO observations (id, program_id, idempotency_key) VALUES (3, 7, 'retry')"))
            conn.execute(text("INSERT INTO observations (id, program_id, idempotency_key) VALUES (4, 8, 'retry')"))


class ReportRatingsMigrationTests(unittest.TestCase):
    def test_migration_creates_report_ratings_table_and_is_idempotent(self):
        from app.migrations import _migration_report_ratings
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE findings (id INTEGER PRIMARY KEY, title TEXT)"))
            _migration_report_ratings(conn)
            # Idempotency check: run again without failure
            _migration_report_ratings(conn)
            inspector = inspect(conn)
            self.assertIn("report_ratings", inspector.get_table_names())
            columns = {c["name"] for c in inspector.get_columns("report_ratings")}
            self.assertLessEqual(
                {"id", "finding_id", "stars", "reason", "tags", "section_ratings", "is_published_exemplar"},
                columns,
            )
            indexes = {idx["name"] for idx in inspector.get_indexes("report_ratings")}
            self.assertIn("ix_report_ratings_finding_id", indexes)
            self.assertIn("ix_report_ratings_stars", indexes)
