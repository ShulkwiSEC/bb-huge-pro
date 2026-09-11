import asyncio
import json

import pytest

from app.providers.config import resolve
from app.providers import runtime
from app.providers import opencode


def test_provider_config_precedence_and_validation(tmp_path):
    global_file = tmp_path / "global.json"
    global_file.write_text(json.dumps({"backend": "codex", "model": "global"}))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".bb-provider.json").write_text(json.dumps({"model": "program"}))
    result = resolve(str(workspace), {"model": "runtime"}, str(global_file))
    assert result["values"] == {"backend": "codex", "model": "runtime", "budget_usd": None}
    assert result["sources"] == {"backend": "global", "model": "runtime", "budget_usd": "default"}
    with pytest.raises(ValueError, match="backend"):
        resolve(str(workspace), {"backend": "bogus"}, str(global_file))


def test_runtime_dispatches_native_providers(monkeypatch):
    calls = []

    async def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return {"session_id": "native"}

    monkeypatch.setattr("app.providers.codex.run_hunt", fake)
    result = asyncio.run(runtime.run_hunt({}, "/tmp", "go", lambda _e: None, backend="codex"))
    assert result["session_id"] == "native"
    assert calls[0][1]["backend"] == "codex"


def test_opencode_event_normalization_deduplicates_completed_text():
    events, seen = [], set()
    raw = {"type": "message.part.updated", "properties": {"part": {
        "id": "part-1", "type": "text", "text": "done", "time": {"end": 1},
    }}}
    opencode._event(raw, events.append, seen)
    opencode._event(raw, events.append, seen)
    assert events == [{"type": "assistant", "payload": {"text": "done"}}]


def test_all_provider_availability_checks_are_real(monkeypatch):
    assert runtime.sdk_available("claude")
    assert runtime.sdk_available("codex")
    monkeypatch.setattr("app.providers.opencode.binary", lambda: "/missing")
    assert not runtime.sdk_available("opencode")
