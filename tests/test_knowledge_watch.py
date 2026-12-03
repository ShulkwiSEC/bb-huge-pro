from pathlib import Path
import runpy
import sys

import pytest


WATCHER = Path(__file__).resolve().parents[1] / "scripts/knowledge-watch"


def test_watcher_detects_replaced_approval_file(tmp_path, monkeypatch):
    watcher = runpy.run_path(str(WATCHER))["signature"]
    monkeypatch.setitem(watcher.__globals__, "ROOT", tmp_path)
    approval = tmp_path / "deployments/knowledge-browser-sources.json"
    approval.parent.mkdir()
    approval.write_text("first")
    before = watcher()
    replacement = approval.with_suffix(".tmp")
    replacement.write_text("other")
    replacement.replace(approval)
    assert watcher() != before


def test_watcher_retries_without_another_file_change(monkeypatch, tmp_path):
    main = runpy.run_path(str(WATCHER))["main"]
    clock = [0]
    attempts = []

    def sleep(_):
        clock[0] += 1
        if clock[0] > 8:
            raise StopIteration

    def sync():
        attempts.append(clock[0])
        return len(attempts) > 1

    monkeypatch.setattr(sys, "argv", [str(WATCHER)])
    monkeypatch.setattr("time.sleep", sleep)
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    for name, value in {"signature": lambda: (), "run_sync": sync, "POLL": 1, "QUIET": 2, "STATE": tmp_path, "timing": lambda: (1, 2)}.items():
        monkeypatch.setitem(main.__globals__, name, value)

    with pytest.raises(StopIteration):
        main()
    assert attempts == [3, 5]
    assert (tmp_path / "watch-synced.sha256").is_file()
    clock[0] = 0
    with pytest.raises(StopIteration):
        main()
    assert attempts == [3, 5]


def test_watcher_detects_approved_wal_rows_without_reacting_to_drafts(tmp_path, monkeypatch):
    import json
    import sqlite3

    watcher = runpy.run_path(str(WATCHER))["signature"]
    monkeypatch.setitem(watcher.__globals__, "ROOT", tmp_path)
    database = tmp_path / "instance/bb_huge.db"
    database.parent.mkdir()
    with sqlite3.connect(database) as db:
        db.execute("PRAGMA journal_mode=wal")
        db.executescript("""
            CREATE TABLE graph_rag_settings (id, retention_days, projection_limit);
            INSERT INTO graph_rag_settings VALUES (1, 0, 25);
            CREATE TABLE graph_rag_source (id, name, kind, content, graph, revision, created_at, state);
        """)
        before = watcher()
        graph = json.dumps({"nodes": [{"id": "doc", "type": "Policy", "label": "Archive"}], "edges": []})
        db.execute("INSERT INTO graph_rag_source VALUES (1, 'Archive', 'text', 'Policy', ?, 1, '', 'draft')",
                   (graph,))
        db.commit()
        assert watcher() == before

        db.execute("UPDATE graph_rag_source SET state='approved'")
        db.commit()
        approved = watcher()
        assert approved != before

        db.execute("UPDATE graph_rag_source SET content='Revised policy', revision=2")
        db.commit()
        assert watcher() != approved

        db.execute("UPDATE graph_rag_source SET state='revoked'")
        db.commit()
        assert watcher() == before
