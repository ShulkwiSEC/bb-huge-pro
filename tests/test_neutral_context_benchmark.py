import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/knowledge-skills"


def test_ranked_locator_uses_published_heading_and_bounds_excerpt():
    tool = runpy.run_path(str(SCRIPT))
    lines = ["# Obsidian", "## Creating an Obsidian Note", "Create an ordinary note.", "## Callouts",
             "> [!faq]-", "## Embeds", "Embed a document."]
    card = "Sections: Obsidian (L1); Creating an Obsidian Note (L2); Callouts (L4); Embeds (L6)"
    assert tool["neutral_locator"]("Which syntax marks an Obsidian callout?", card, lines) == (
        4, ["4: ## Callouts", "5: > [!faq]-"],
    )
    with pytest.raises(ValueError, match="No approved heading"):
        tool["neutral_locator"]("Callouts", "Sections: Callouts (L2)", lines)


def test_benchmark_uses_reported_model_usage_and_checks_citation(monkeypatch):
    tool = runpy.run_path(str(SCRIPT))["measured_open_code"]
    reported = {"input": 101, "output": 12, "cache": {"read": 42, "write": 0}}
    events = [
        {"type": "step_finish", "part": {"tokens": reported}},
        {"type": "text", "part": {"text": '{"answer":"aliases","line":2}'}},
    ]
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="\n".join(json.dumps(event) for event in events),
    ))
    lines = ["## Properties", "aliases: Alternative names"]
    args = (Path("."), {}, "fixture", "prompt", "aliases", "aliases", lines)
    assert tool(*args, range(1, 3))["usage"] == [reported]
    assert tool(*args, range(1, 3))["completed"]
    assert not tool(*args, range(1, 2))["completed"]


def test_benchmark_keeps_usage_when_a_model_step_hits_the_output_limit(monkeypatch):
    tool = runpy.run_path(str(SCRIPT))["measured_open_code"]
    reported = {"input": 300, "output": 96, "cache": {"read": 0, "write": 0}}
    events = [
        {"type": "step_finish", "part": {"tokens": reported}},
        {"type": "error", "error": {"type": "output-limit"}},
    ]
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="\n".join(json.dumps(event) for event in events),
    ))
    result = tool(Path("."), {}, "fixture", "prompt", "aliases", "aliases", ["aliases"], range(1, 2))
    assert result["usage"] == [reported]
    assert result["errors"] == ["output-limit"]
    assert not result["completed"]


def test_event_parser_sanitizes_provider_data_and_survives_incomplete_json():
    parse = runpy.run_path(str(SCRIPT))["benchmark_events"]
    events = [
        {"type": "step_finish", "part": {"tokens": {"input": 30, "output": 4,
         "cache": {"read": 1, "write": 0}, "unexpected": "SECRET"}}},
        {"type": "text", "part": {"messageID": "draft", "text": "ungraded SECRET"}},
        {"type": "text", "part": {"messageID": "final", "text": '{"answer":"aliases","line":1}'}},
    ]
    raw = "\n".join(json.dumps(event) for event in events).encode()
    args = (0, "aliases", "aliases", ["aliases"], range(1, 2))
    assert parse(raw, *args)["completed"]
    interrupted = parse(raw + b'\n{"type":', *args, timed_out=True)
    assert interrupted["usage"] == [{"input": 30, "output": 4, "cache": {"read": 1, "write": 0}}]
    assert interrupted["errors"] == ["timeout", "invalid-event"]
    assert "SECRET" not in json.dumps(interrupted)
    assert not interrupted["completed"]


def test_report_is_one_json_document_and_unmeasured_results_cannot_pass(tmp_path, capsys):
    tool = runpy.run_path(str(SCRIPT))
    rows = [{"full": {"usage": [], "completed": True, "seconds": 1},
             "progressive": {"usage": [], "completed": True, "seconds": 1}}] * 3
    summary = tool["benchmark_summary"](rows)
    assert summary["variants"]["full"]["tokens"]["input"] is None
    assert not summary["accepted"]
    report = {"run_id": "fixture", "summary": summary}
    tool["save_benchmark_report"](report, tmp_path)
    persisted = tmp_path / "fixture.json"
    assert capsys.readouterr().out == persisted.read_text()
    assert json.loads(persisted.read_text()) == report
    assert (persisted.stat().st_mode & 0o777) == 0o600


@pytest.mark.skipif(__import__("shutil").which("opencode") is None, reason="OpenCode is not installed")
def test_neutral_acceptance_command_uses_real_opencode_and_loopback_usage_fixture(tmp_path):
    import hashlib
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import os
    import re
    import subprocess
    import sys
    from threading import Thread

    from app.services.reference_cards import outline

    original = ".opencode/skills/obsidian-markdown/SKILL.md"
    text = (SCRIPT.parents[1] / original).read_text()
    attribution = f"BB-HUGE skill library {original} sha256:{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    state = tmp_path / "reviewed"
    state.mkdir()
    card = "Sections: " + "; ".join(outline(text))
    manifest = json.dumps([{"id": "archive", "attribution": attribution}]).encode()
    (state / "approved-manifest.json").write_bytes(manifest)
    (state / "approved-snapshot.json").write_text(json.dumps({
        "manifest": hashlib.sha256(manifest).hexdigest(),
        "documents": {"archive": {"attribution": attribution, "text": card,
                                  "revision": hashlib.sha256(card.encode()).hexdigest()}},
    }))
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            messages = data["messages"]
            prompt = json.dumps(messages)
            source = "\n".join(line for message in messages if message["role"] == "user"
                              for line in (message["content"] if isinstance(message["content"], str)
                                          else "".join(x.get("text", "") for x in message["content"])).splitlines())
            if "FAQ callout" in source:
                answer, pattern = "> [!faq]-", r"(?m)^([0-9]+): .*\[!faq\]-"
            elif "displayed as Plan" in source:
                answer, pattern = "[[Project Alpha|Plan]]", r"(?m)^([0-9]+): .*\[\[[^\]]+\|[^\]]+\]\]"
            else:
                answer, pattern = "aliases", r"(?m)^([0-9]+): aliases:"
            line = int(re.search(pattern, source)[1])
            requests.append(([m["role"] for m in messages], data.get("tools"), len(prompt)))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            common = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk", "created": 1, "model": "fixture"}
            for choices, usage in [
                ([{"index": 0, "delta": {"role": "assistant", "content": json.dumps({"answer": answer, "line": line})},
                   "finish_reason": None}], None),
                ([{"index": 0, "delta": {}, "finish_reason": "stop"}], None),
                ([], {"prompt_tokens": len(prompt), "completion_tokens": 8, "total_tokens": len(prompt) + 8,
                      "prompt_tokens_details": {"cached_tokens": 0}}),
            ]:
                frame = {**common, "choices": choices}
                if usage is not None:
                    frame["usage"] = usage
                self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run(
            [sys.executable, SCRIPT, "benchmark-neutral", "--accept", "--model", "local/fixture",
             "--local-url", f"http://127.0.0.1:{server.server_port}/v1", "--results-dir", tmp_path / "reports",
             "--runtime-label", "synthetic counters"],
            env={**os.environ, "BB_BROWSER_STATE_DIR": str(state)}, text=True, capture_output=True, timeout=60,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert Path(report["report_path"]).read_text() == result.stdout
    assert report["summary"]["accepted"]
    assert len(requests) == 6
    assert all(roles == ["system", "user"] and not tools for roles, tools, _ in requests)


def test_neutral_visibility_preview_guards_rollback_and_preserves_existing_rules():
    plan = runpy.run_path(str(SCRIPT))["neutral_visibility_patch"]
    current = {"permission": {"skill": {"*": "ask", "obsidian-markdown": "allow", "example": "deny"}}}
    before = json.dumps(current)
    result = plan(current)
    assert json.dumps(current) == before
    assert result["forward"] == [
        {"op": "test", "path": "/permission/skill/obsidian-markdown", "value": "allow"},
        {"op": "replace", "path": "/permission/skill/obsidian-markdown", "value": "deny"},
    ]
    assert result["rollback"][-1]["value"] == "allow"
    assert plan({"permission": {"skill": "ask"}})["forward"] == []
    empty = plan({})
    assert empty["forward"][0]["value"] == {"skill": {"obsidian-markdown": "deny"}}
    assert empty["rollback"][0]["op"] == "test"


def test_quota_error_stops_the_pair_without_retry(monkeypatch):
    run = runpy.run_path(str(SCRIPT))["run_benchmark_neutral"]
    globals_ = run.__globals__
    calls = []

    def exhausted(*_):
        calls.append(1)
        return {"status": "no-usage", "usage": [], "errors": ["provider.quota"], "completed": False, "seconds": 1}

    monkeypatch.setitem(globals_, "neutral_reference", lambda: ("fixture", "revision", ["aliases"], "card"))
    monkeypatch.setitem(globals_, "neutral_locator", lambda *_: (1, ["1: aliases"]))
    monkeypatch.setitem(globals_, "measured_open_code", exhausted)
    args = SimpleNamespace(accept=True, steps=2, task=None, local_url=None, model="fixture", configured_auth=False)
    report = {"results": []}
    run(args, report)
    assert calls == [1]
    assert report["results"][0]["full"]["errors"] == ["provider.quota"]
    assert "progressive" not in report["results"][0]
