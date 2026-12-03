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


def test_watcher_retries_without_another_file_change(monkeypatch):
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
    for name, value in {"signature": lambda: (), "run_sync": sync, "POLL": 1, "QUIET": 2}.items():
        monkeypatch.setitem(main.__globals__, name, value)

    with pytest.raises(StopIteration):
        main()
    assert attempts == [2, 4]
