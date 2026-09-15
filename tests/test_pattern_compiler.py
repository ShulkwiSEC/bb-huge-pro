"""Compiler tests: atomic build, rollback, incremental, lock, doctor, and a
direct migration-path check. Each test uses its own temp database and files."""

import datetime
import fcntl
import os
import sqlite3
import tempfile
import unittest
import warnings
from unittest import mock

import yaml
from sqlalchemy import create_engine, inspect

from app import create_app, db
from app import pattern_compiler as compiler
from app.migrations import _migration_pattern_registry
from app.models import PatternDefinition, PatternRegistryState, PatternTerm
from sqlalchemy.exc import LegacyAPIWarning

warnings.filterwarnings("ignore", category=LegacyAPIWarning)

PID_A = "pat_" + "a" * 32
PID_B = "pat_" + "b" * 32
PID_C = "pat_" + "c" * 32


def meta(pattern_id, required, version=1, **extra):
    base = {
        "schema_version": 1,
        "pattern_id": pattern_id,
        "version": version,
        "name": f"Pattern {pattern_id[-4:]}",
        "facets": ["structural"],
        "status": "active",
        "maturity": "candidate",
        "signals": {"required": required, "optional": [], "negative": []},
    }
    base.update(extra)
    return base


def note(m, body="# P\n\nmeaning.\n"):
    return "---\n" + yaml.safe_dump(m, sort_keys=False) + "---\n\n" + body


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    DEV_KEY = "test-dev-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"md"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_NAME = "bb_huge_test"


class CompilerTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        base = self.tmpdir.name
        self.db_path = os.path.join(base, "test.db")
        self.patterns_dir = os.path.join(base, "patterns")
        os.makedirs(self.patterns_dir, exist_ok=True)
        os.makedirs(os.path.join(base, "uploads"), exist_ok=True)

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{self.db_path}"
            UPLOAD_FOLDER = os.path.join(base, "uploads")
            PROGRAMS_ROOT = os.path.join(base, "programs")
            HARNESS_ROOT = os.path.join(base, ".claude")

        self.app = create_app(Config)
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"])
        self._write(PID_B, "b.md", ["platform.android"])

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _write(self, pattern_id, filename, required, **extra):
        path = os.path.join(self.patterns_dir, filename)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(note(meta(pattern_id, required, **extra)))
        return path

    def _build(self, **kwargs):
        with self.app.app_context():
            return compiler.build(patterns_dir=self.patterns_dir, **kwargs)

    # ── build ────────────────────────────────────────────────────────────────
    def test_full_build_populates_registry(self):
        result = self._build(full=True)
        self.assertEqual(result["generation"], 1)
        self.assertEqual(result["definition_count"], 2)
        with self.app.app_context():
            self.assertEqual(db.session.query(PatternDefinition).count(), 2)
            self.assertTrue(db.session.query(PatternTerm).count() >= 3)
            state = db.session.get(PatternRegistryState, 1)
            self.assertEqual(state.registry_generation, 1)
            self.assertIsNone(state.last_error)
            self.assertEqual(len(state.corpus_digest), 64)

    def test_build_is_idempotent(self):
        self._build(full=True)
        with self.app.app_context():
            terms_before = db.session.query(PatternTerm).count()
        result = self._build(full=True)
        self.assertEqual(result["generation"], 2)
        self.assertEqual(result["definition_count"], 2)
        with self.app.app_context():
            self.assertEqual(db.session.query(PatternTerm).count(), terms_before)

    def test_failed_rebuild_keeps_last_good_generation(self):
        self._build(full=True)
        # Corrupt one note; a full rebuild must fail and change nothing.
        with open(os.path.join(self.patterns_dir, "a.md"), "w", encoding="utf-8") as handle:
            handle.write(note(meta(PID_A, ["Bad Signal"])))
        with self.assertRaises(compiler.PatternCompileError):
            self._build(full=True)
        with self.app.app_context():
            state = db.session.get(PatternRegistryState, 1)
            self.assertEqual(state.registry_generation, 1)
            self.assertEqual(db.session.query(PatternDefinition).count(), 2)
            self.assertIsNotNone(state.last_error)

    def _generation(self):
        with self.app.app_context():
            return db.session.get(PatternRegistryState, 1).registry_generation

    def test_incremental_add_modify_and_deprecated_delete(self):
        self._build(full=True)
        path = self._write(PID_C, "c.md", ["protocol.graphql"])
        result = self._build(paths=[path])
        self.assertEqual(result["compiled"], [PID_C])
        with self.app.app_context():
            self.assertEqual(db.session.query(PatternDefinition).count(), 3)
        # prose-only change is a valid incremental recompile without a version bump
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(note(meta(PID_C, ["protocol.graphql"]), body="# P\n\nnew prose.\n"))
        self._build(paths=[path])
        # deprecating is a lifecycle edit (no version bump), after which deletion is allowed
        self._write(PID_C, "c.md", ["protocol.graphql"], status="deprecated")
        self._build(paths=[path])
        os.remove(path)
        result = self._build(paths=[path])
        self.assertEqual(result["deleted"], 1)
        with self.app.app_context():
            self.assertEqual(db.session.query(PatternDefinition).count(), 2)
            self.assertIsNone(db.session.get(PatternDefinition, PID_C))

    def test_full_build_deletes_deprecated_definition(self):
        self._write(PID_C, "c.md", ["protocol.graphql"], status="deprecated")
        self._build(full=True)
        os.remove(os.path.join(self.patterns_dir, "c.md"))
        result = self._build(full=True)
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["definition_count"], 2)

    def test_active_and_draft_deletion_rejected(self):
        self._write(PID_C, "c.md", ["protocol.graphql"], status="draft")
        self._build(full=True)
        a_path = os.path.join(self.patterns_dir, "a.md")
        c_path = os.path.join(self.patterns_dir, "c.md")
        os.remove(a_path)
        os.remove(c_path)
        for kwargs in ({"full": True}, {"paths": [a_path]}, {"paths": [c_path]}):
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                with self.assertRaises(compiler.PatternCompileError) as ctx:
                    self._build(**kwargs)
                self.assertTrue(any("deprecate it first" in e for e in ctx.exception.errors))
                self.assertEqual(self._generation(), 1)
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(PatternDefinition, PID_A))
            self.assertIsNotNone(db.session.get(PatternDefinition, PID_C))
            with self.assertRaises(compiler.PatternCompileError):
                compiler.validate(self.patterns_dir)

    def test_rename_keeps_pattern_id(self):
        self._build(full=True)
        old = os.path.join(self.patterns_dir, "a.md")
        moved = os.path.join(self.patterns_dir, "nested", "a-renamed.md")
        os.makedirs(os.path.dirname(moved))
        os.rename(old, moved)
        self._build(full=True)
        with self.app.app_context():
            self.assertEqual(db.session.get(PatternDefinition, PID_A).source_path, moved)
        # incremental move naming only the new path
        again = os.path.join(self.patterns_dir, "a-again.md")
        os.rename(moved, again)
        result = self._build(paths=[again])
        self.assertEqual(result["deleted"], 0)
        with self.app.app_context():
            self.assertEqual(db.session.get(PatternDefinition, PID_A).source_path, again)
            self.assertEqual(db.session.query(PatternDefinition).count(), 2)

    def test_incremental_copy_with_existing_old_source_is_duplicate(self):
        self._build(full=True)
        copy_path = self._write(PID_A, "copy.md", ["content.user_controlled", "sink.persistent"])
        with self.assertRaises(compiler.PatternCompileError) as ctx:
            self._build(paths=[copy_path])
        self.assertTrue(any("duplicate pattern_id" in e for e in ctx.exception.errors))

    def test_duplicate_id_rejected(self):
        self._write(PID_A, "dup.md", ["x.y"])  # second file, same id as a.md
        with self.assertRaises(compiler.PatternCompileError) as ctx:
            self._build(full=True)
        self.assertTrue(any("duplicate" in e for e in ctx.exception.errors))

    def test_broken_reference_rejected(self):
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"],
                    relationships={"depends_on": ["pat_" + "9" * 32]})
        with self.assertRaises(compiler.PatternCompileError) as ctx:
            self._build(full=True)
        self.assertTrue(any("unknown pattern" in e for e in ctx.exception.errors))

    def test_dependency_cycle_rejected(self):
        self._write(PID_A, "a.md", ["content.user_controlled"], relationships={"depends_on": [PID_B]})
        self._write(PID_B, "b.md", ["platform.android"], relationships={"depends_on": [PID_A]})
        with self.assertRaises(compiler.PatternCompileError) as ctx:
            self._build(full=True)
        self.assertTrue(any("cycle" in e for e in ctx.exception.errors))

    def test_spec_change_without_version_bump_rejected(self):
        self._build(full=True)
        # change A's required signals but keep version=1
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent", "new.signal"])
        with self.assertRaises(compiler.PatternCompileError) as ctx:
            self._build(full=True)
        self.assertTrue(any("without a version bump" in e for e in ctx.exception.errors))
        # bumping the version resolves it
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent", "new.signal"], version=2)
        result = self._build(full=True)
        self.assertEqual(result["definition_count"], 2)

    def test_version_decrease_rejected_even_with_same_spec(self):
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"], version=3)
        self._build(full=True)
        path = self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"], version=2)
        for kwargs in ({"full": True}, {"paths": [path]}):
            with self.assertRaises(compiler.PatternCompileError) as ctx:
                self._build(**kwargs)
            self.assertTrue(any("version decreased from 3 to 2" in e for e in ctx.exception.errors))
        # same version + same spec is fine; higher version with a spec change is fine
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"], version=3)
        self._build(full=True)
        self._write(PID_A, "a.md", ["content.user_controlled"], version=4)
        self.assertEqual(self._build(full=True)["generation"], 3)

    # ── write transaction ──────────────────────────────────────────────────────
    def test_write_failure_rolls_back_and_keeps_last_good_generation(self):
        self._build(full=True)
        with self.app.app_context():
            old_hash = db.session.get(PatternDefinition, PID_A).content_hash
        self._write(PID_A, "a.md", ["content.user_controlled", "sink.persistent"], maturity="validated")
        real_insert = compiler._insert_pattern

        def insert_then_violate(parsed, generation):
            real_insert(parsed, generation)
            # a real UNIQUE(pattern_id, term_type, value) violation at flush time
            db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type="tag", value="dup"))
            db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type="tag", value="dup"))

        with mock.patch.object(compiler, "_insert_pattern", insert_then_violate):
            with self.assertRaises(compiler.PatternCompileError) as ctx:
                self._build(full=True)
        self.assertTrue(any("registry write failed" in e for e in ctx.exception.errors))
        with self.app.app_context():
            state = db.session.get(PatternRegistryState, 1)
            self.assertEqual(state.registry_generation, 1)
            self.assertIn("registry write failed", state.last_error)
            self.assertEqual(db.session.query(PatternDefinition).count(), 2)
            self.assertEqual(db.session.get(PatternDefinition, PID_A).content_hash, old_hash)
            self.assertIsNotNone(compiler.get_definition(PID_B))
        result = self._build(full=True)
        self.assertEqual(result["generation"], 2)
        with self.app.app_context():
            self.assertIsNone(db.session.get(PatternRegistryState, 1).last_error)
            self.assertEqual(db.session.get(PatternDefinition, PID_A).maturity, "validated")

    def test_write_is_one_transaction_invisible_until_commit(self):
        self._build(full=True)
        self._write(PID_C, "c.md", ["protocol.graphql"])
        observed = {}
        real_insert = compiler._insert_pattern

        def observe_mid_write(parsed, generation):
            if not observed:
                # old rows are already deleted inside the build's transaction
                reader = sqlite3.connect(self.db_path, timeout=0)
                observed["generation"] = reader.execute(
                    "SELECT registry_generation FROM pattern_registry_state").fetchone()[0]
                observed["definitions"] = reader.execute(
                    "SELECT COUNT(*) FROM pattern_definitions").fetchone()[0]
                try:
                    reader.execute("BEGIN IMMEDIATE")
                    observed["writer_blocked"] = False
                    reader.rollback()
                except sqlite3.OperationalError:
                    observed["writer_blocked"] = True
                reader.close()
            real_insert(parsed, generation)

        with mock.patch.object(compiler, "_insert_pattern", observe_mid_write):
            result = self._build(full=True)
        self.assertEqual(observed, {"generation": 1, "definitions": 2, "writer_blocked": True})
        self.assertEqual(result["generation"], 2)
        reader = sqlite3.connect(self.db_path)
        self.assertEqual(reader.execute("SELECT COUNT(*) FROM pattern_definitions").fetchone()[0], 3)
        reader.close()

    # ── queries ────────────────────────────────────────────────────────────────
    def test_candidate_retrieval_ranks_by_signal_overlap(self):
        self._build(full=True)
        with self.app.app_context():
            results = compiler.candidates_by_signals(["content.user_controlled", "sink.persistent"])
            self.assertEqual(results[0]["pattern_id"], PID_A)
            self.assertEqual(results[0]["required"], 2)
            definition = compiler.get_definition(PID_A)
            self.assertEqual(definition["signals"]["required"], ["content.user_controlled", "sink.persistent"])

    def test_get_definition_shape_and_review_after(self):
        self._write(PID_A, "a.md", ["content.user_controlled"], tags=["content-flow"],
                    required_capabilities=["passive_inspection"], review_after="2027-03-01",
                    signals={"required": ["content.user_controlled"],
                             "optional": [{"id": "render.html", "weight": 2}],
                             "negative": ["render.text_only"]})
        self._build(full=True)
        with self.app.app_context():
            definition = compiler.get_definition(PID_A)
            self.assertEqual(definition["signals"], {
                "required": ["content.user_controlled"],
                "optional": [{"id": "render.html", "weight": 2}],
                "negative": ["render.text_only"],
            })
            self.assertEqual(definition["required_capabilities"], ["passive_inspection"])
            self.assertEqual(definition["facets"], ["structural"])
            self.assertEqual(definition["tags"], ["content-flow"])
            self.assertEqual(definition["review_after"], "2027-03-01")
            self.assertEqual(db.session.get(PatternDefinition, PID_A).review_after, datetime.date(2027, 3, 1))
            self.assertIsNone(compiler.get_definition(PID_B)["review_after"])

    # ── lock ─────────────────────────────────────────────────────────────────
    def test_compiler_lock_is_exclusive(self):
        with self.app.app_context():
            lock_path = compiler._lock_path()
        holder = open(lock_path, "a+b")
        fcntl.flock(holder, fcntl.LOCK_EX)
        try:
            with self.assertRaises(compiler.PatternCompilerBusy):
                self._build(full=True, lock_timeout=0.2)
        finally:
            fcntl.flock(holder, fcntl.LOCK_UN)
            holder.close()

    # ── doctor ────────────────────────────────────────────────────────────────
    def test_doctor_reports_clean_then_stale(self):
        self._build(full=True)
        with self.app.app_context():
            report = compiler.doctor(self.patterns_dir)
            self.assertTrue(report["ok"])
            self.assertTrue(report["digest_match"])
        # edit a note on disk without recompiling -> stale
        with open(os.path.join(self.patterns_dir, "a.md"), "w", encoding="utf-8") as handle:
            handle.write(note(meta(PID_A, ["content.user_controlled", "sink.persistent"]),
                              body="# P\n\nedited.\n"))
        with self.app.app_context():
            report = compiler.doctor(self.patterns_dir)
            self.assertFalse(report["ok"])
            self.assertFalse(report["digest_match"])


class MigrationPathTests(unittest.TestCase):
    """API tests use create_all and skip migration SQL; exercise it directly."""

    def test_fresh_migration_creates_all_pattern_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine(f"sqlite:///{os.path.join(tmp, 'm.db')}")
            with engine.begin() as conn:
                _migration_pattern_registry(conn)
            inspector = inspect(engine)
            tables = set(inspector.get_table_names())
            definition_columns = {c["name"] for c in inspector.get_columns("pattern_definitions")}
            engine.dispose()
        self.assertIn("review_after", definition_columns)
        for table in (
            "pattern_registry_state", "pattern_definitions", "pattern_terms",
            "pattern_nodes", "pattern_edges", "pattern_relations", "pattern_sources",
        ):
            self.assertIn(table, tables)


if __name__ == "__main__":
    unittest.main()
