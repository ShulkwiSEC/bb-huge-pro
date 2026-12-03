import json
from pathlib import Path
import runpy
import sqlite3

import pytest


START = Path(__file__).resolve().parents[1] / "scripts/opencode-session-diagnostics"


@pytest.mark.parametrize("sessions,parts", [("session", "part"), ("session_v2", "session_part")])
def test_current_and_historical_administrative_tasks_are_distinguished(sessions, parts):
    tool = runpy.run_path(str(START))
    with sqlite3.connect(":memory:") as db:
        db.execute(f"CREATE TABLE {sessions} (id, project_id, parent_id)")
        db.execute(f"CREATE TABLE {parts} (session_id, time_updated, data)")
        db.executemany(f"INSERT INTO {sessions} VALUES (?,?,?)", [
            ("ses_now", "local-archive", None), ("ses_previous", "local-archive", None),
            ("ses_index_notes", "local-archive", "ses_now"),
            ("ses_relabel_notes", "local-archive", "ses_previous"),
            ("ses_other_archive", "other-archive", "ses_now"),
        ])
        for index, task in enumerate(("ses_index_notes", "ses_relabel_notes", "ses_other_archive", "ses_missing")):
            payload = {"tool": "task_status", "state": {"input": {"task_id": task}, "output": "private fixture"}}
            db.execute(f"INSERT INTO {parts} VALUES (?,?,?)", ("ses_now", index, json.dumps(payload)))
        result = tool["diagnostics"](db, "ses_now", "ses_relabel_notes")
        assert result["requested_task"] == "historical-or-other-session"
        assert result["task_ownership"] == {"current-session": 1, "historical-or-other-session": 1, "unavailable": 2}
        assert result["observed"] == {"task_check": 4}
        assert "private fixture" not in json.dumps(result)
        assert tool["diagnostics"](db, "ses_now", "ses_index_notes")["requested_task"] == "current-session"
        assert tool["diagnostics"](db, "ses_now", "ses_other_archive")["requested_task"] == "unavailable"
