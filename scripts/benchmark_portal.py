#!/usr/bin/env python3
"""Measure local query counts and mirror I/O in an isolated, disposable portal."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import event
from app import create_app, db
from app.models import Finding, Observation, Program, ReconEntry
from app.workspaces import sync_program_workspace


def main():
    with tempfile.TemporaryDirectory(prefix="bb-performance-") as temporary:
        root = Path(temporary)

        class Config:
            TESTING = True
            SECRET_KEY = "synthetic-fixture"
            DEV_KEY = "synthetic-fixture"
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root / 'fixture.db'}"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / "uploads")
            PROGRAMS_ROOT = str(root / "programs")
            HARNESS_ROOT = str(ROOT / ".opencode")

        app = create_app(Config)
        client = app.test_client()
        headers = {"X-Dev-Key": Config.DEV_KEY}
        with client.session_transaction() as session:
            session["authenticated"] = True
        try:
            pid = client.post("/api/v1/programs", json={"name": "Bench"}, headers=headers).get_json()["id"]
            with app.app_context():
                programs = [db.session.get(Program, pid)] + [
                    Program(name=f"Bench {i}", workspace_slug=f"bench-{i}") for i in range(15)
                ]
                db.session.add_all(programs)
                db.session.flush()
                for program in programs:
                    db.session.add_all([
                        Finding(program_id=program.id, title=f"Finding {i}", target="fixture.invalid",
                                severity="high", status="open") for i in range(20)
                    ])
                    db.session.add_all([
                        ReconEntry(program_id=program.id, category="subdomain", value=f"fixture-{i}.invalid")
                        for i in range(20)
                    ])
                db.session.add_all([Observation(program_id=pid, title=f"Signal {i}") for i in range(100)])
                db.session.commit()
                engine = db.engine
            results, statements = {}, []

            def capture(conn, cursor, statement, parameters, context, executemany):
                if statement.lstrip().upper().startswith("SELECT"):
                    statements.append(statement)

            event.listen(engine, "before_cursor_execute", capture)
            try:
                for path in ("/programs", "/", "/api/v1/stats"):
                    statements.clear()
                    started = time.perf_counter()
                    response = client.get(path, headers=headers)
                    results[path] = {"status": response.status_code, "selects": len(statements),
                                     "ms": round((time.perf_counter() - started) * 1000, 1)}
                    if response.status_code != 200:
                        raise RuntimeError(f"Fixture request failed: {path}")
            finally:
                event.remove(engine, "before_cursor_execute", capture)
            with app.app_context():
                program = db.session.get(Program, pid)
                sync_program_workspace(program)
                with patch("app.workspaces.os.fsync", wraps=os.fsync) as fsync:
                    started = time.perf_counter()
                    sync_program_workspace(program)
                    results["unchanged_export"] = {"fsyncs": fsync.call_count,
                        "ms": round((time.perf_counter() - started) * 1000, 1)}
            print(json.dumps(results, indent=2))
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    main()
