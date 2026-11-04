"""Tests for scripts/check_signal_hygiene.py (read-only signal hygiene checker)."""

import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_signal_hygiene.py"

OLD = (datetime.now(timezone.utc) - timedelta(days=40)).replace(tzinfo=None).isoformat(sep=" ")
FRESH = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(sep=" ")

SCHEMA = """
CREATE TABLE programs (id INTEGER PRIMARY KEY, workspace_slug TEXT NOT NULL);
CREATE TABLE observations (
    id INTEGER PRIMARY KEY, program_id INTEGER NOT NULL, title TEXT NOT NULL,
    status TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'warm',
    source_tool TEXT, rationale TEXT, updated_at TEXT
);
CREATE TABLE hypotheses (
    id INTEGER PRIMARY KEY, program_id INTEGER NOT NULL, title TEXT NOT NULL,
    status TEXT NOT NULL, severity_hint TEXT, report_path TEXT,
    attack_path TEXT, impact_hypothesis TEXT, updated_at TEXT
);
CREATE TABLE findings (id INTEGER PRIMARY KEY, hypothesis_id INTEGER);
CREATE TABLE artifacts (id INTEGER PRIMARY KEY, observation_id INTEGER);
CREATE TABLE vulnerability_evaluations (id INTEGER PRIMARY KEY, hypothesis_id INTEGER);
"""


def run(db, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db), *args],
        capture_output=True, text=True,
    )


def payload(result):
    assert result.returncode in (0, 1), result.stderr
    return json.loads(result.stdout)


def codes(data):
    return {item["code"] for item in data["findings"]}


def make_clean_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO programs VALUES (1, 'ezviz')")
    conn.execute("INSERT INTO observations VALUES (1, 1, 'clean', 'open', 'warm', 'nuclei', 'why', ?)", (FRESH,))
    conn.execute("INSERT INTO artifacts VALUES (1, 1)")
    conn.execute(
        "INSERT INTO hypotheses VALUES (1, 1, 'done', 'confirmed', 'high', 'reports/x.md', "
        "'path', 'impact', ?)", (FRESH,))
    conn.execute("INSERT INTO findings VALUES (1, 1)")
    conn.execute("INSERT INTO vulnerability_evaluations VALUES (1, 1)")
    conn.commit()
    conn.close()


def make_dirty_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO programs VALUES (?, ?)", [(1, "ezviz"), (2, "other")])
    conn.executemany(
        "INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)",
        [
            (1, 1, "hot stale no artifact", "open", "hot", None, "", OLD),
            (2, 1, "clean observation", "open", "warm", "nuclei", "seen", FRESH),
            (3, 1, "duplicate title", "open", "warm", "nuclei", "seen", FRESH),
            (4, 1, "duplicate title", "open", "warm", "nuclei", "seen", FRESH),
            (5, 1, "unparseable timestamp", "open", "warm", "nuclei", "seen", "not-a-date"),
            (6, 2, "other program observation", "open", "warm", "nuclei", "seen", FRESH),
        ],
    )
    conn.executemany(
        "INSERT INTO hypotheses VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (10, 1, "confirmed stuck", "confirmed", "critical", "", "a", "i", FRESH),
            (11, 1, "incomplete hypothesis", "open", None, "", "", "", FRESH),
            (12, 1, "healthy confirmed", "confirmed", "high", "reports/x.md", "a", "i", FRESH),
            (13, 1, "duplicate hypothesis", "open", "low", None, "a", "i", FRESH),
            (14, 1, "duplicate hypothesis", "open", "low", None, "a", "i", FRESH),
            (15, 1, "stale hypothesis", "open", "low", None, "a", "i", OLD),
        ],
    )
    conn.executemany("INSERT INTO artifacts VALUES (?, ?)", [(1, 2), (2, 3), (3, 4)])
    conn.execute("INSERT INTO findings VALUES (1, 12)")
    conn.execute("INSERT INTO vulnerability_evaluations VALUES (1, 12)")
    conn.commit()
    conn.close()


EXPECTED = {
    "CONFIRMED_NO_FINDING",
    "CONFIRMED_NO_EVALUATION",
    "CONFIRMED_NO_REPORT",
    "HYPOTHESIS_INCOMPLETE",
    "STALE_OPEN_OBSERVATION",
    "STALE_HOT_OBSERVATION",
    "NO_ARTIFACT_OBSERVATION",
    "MISSING_PROVENANCE",
    "DUPLICATE_OBSERVATION",
    "DUPLICATE_HYPOTHESIS",
    "STALE_OPEN_HYPOTHESIS",
}


def test_every_code_fires(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    data = payload(run(db, "--json"))
    assert EXPECTED <= codes(data)


def test_clean_database_exits_zero(tmp_path):
    db = tmp_path / "portal.db"
    make_clean_db(db)
    result = run(db, "--json")
    data = payload(result)
    assert result.returncode == 0
    assert data["summary"]["errors"] == 0
    assert not [f for f in data["findings"] if f["severity"] == "ERROR"]


def test_summary_error_count_matches_findings(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    data = payload(run(db, "--json"))
    errors = [f for f in data["findings"] if f["severity"] == "ERROR"]
    assert data["summary"]["errors"] == len(errors) == 4
    assert data["summary"]["warnings"] == len(data["findings"]) - len(errors)


def test_database_is_byte_identical(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    before = db.read_bytes()
    run(db, "--json")
    assert db.read_bytes() == before


def test_missing_database_exits_two(tmp_path):
    result = run(tmp_path / "absent.db")
    assert result.returncode == 2
    assert "not found" in result.stderr


def test_one_error_with_warnings_exits_one(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    result = run(db)
    assert result.returncode == 1
    assert "4 errors" in result.stdout


def test_duplicate_observation_reported_once_with_all_ids(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    data = payload(run(db, "--json"))
    dups = [f for f in data["findings"] if f["code"] == "DUPLICATE_OBSERVATION"]
    assert len(dups) == 1
    assert dups[0]["observation_ids"] == [3, 4]
    assert "#3" in dups[0]["detail"] and "#4" in dups[0]["detail"]


def test_program_filter_and_clean_object_produces_nothing(tmp_path):
    db = tmp_path / "portal.db"
    make_dirty_db(db)
    data = payload(run(db, "--json", "--program", "other"))
    assert {f["program_slug"] for f in data["findings"]} == {"other"}
    assert not [f for f in data["findings"] if f.get("observation_id") == 2]
