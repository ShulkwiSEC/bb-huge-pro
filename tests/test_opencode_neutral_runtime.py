"""Drive an actual OpenCode request through a scoped MCP and a loopback fixture."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Thread

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("opencode") is None, reason="OpenCode is not installed")
def test_open_code_advertises_and_calls_only_scoped_knowledge(tmp_path):
    observed = []
    initial = []
    answer = {"document_id": "gr-3", "revision": 2, "name": "Archive guide", "fact": "Keep the archive index."}

    class Server(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/v1/knowledge/builder-search":
                observed.append((self.headers.get("Authorization"), self.headers.get("X-Dev-Key"), request))
                data = json.dumps({"scope": "builder", "revision": 2, "evidence": [answer]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            names = [tool["function"]["name"] for tool in request.get("tools", [])]
            messages = request["messages"]
            is_first = not any(message["role"] == "tool" for message in messages)
            if is_first:
                initial.append((names, "Administrative archive fixture" in json.dumps(messages)))
            call = next((name for name in names if name.endswith("bb_knowledge_search")), None)
            if is_first and call:
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": "call_neutral", "type": "function",
                          "function": {"name": call, "arguments": json.dumps({"scope": "builder", "query": "archive"})}}]}
                finish = "tool_calls"
            else:
                delta = {"role": "assistant", "content": "Archive reference received."}
                finish = "stop"
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            common = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk", "created": 1, "model": "fixture"}
            frames = [{"choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
                      {"choices": [], "usage": {"prompt_tokens": 30, "completion_tokens": 5, "total_tokens": 35}}]
            for frame in frames:
                self.wfile.write(("data: " + json.dumps({**common, **frame}) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "opencode.json").write_text(json.dumps({
        "plugins": ["-opencode.tool.skill"],
        "permission": {"*": "deny", "archive*": "allow"},
        "agents": {"archive-review": {"mode": "primary", "steps": 3, "system": "Administrative archive fixture."}},
        "mcp": {"servers": {"archive": {"type": "local", "command": [sys.executable, str(ROOT / "mcp_server.py")]}}},
        "providers": {"local": {"package": "@opencode/ai/providers/openai-compatible",
                               "settings": {"baseURL": base + "/v1"},
                               "models": {"fixture": {"modelID": "fixture", "capabilities": {
                                   "tools": True, "input": ["text"], "output": ["text"]},
                                   "limit": {"context": 4096, "output": 128}}}}},
    }))
    try:
        result = subprocess.run(
            ["opencode", "--standalone", "run", "--archived", "--title", "Archive fixture", "--agent", "archive-review",
             "--model", "local/fixture", "--format", "json", "Look up the approved archive guide."],
            cwd=tmp_path, text=True, capture_output=True, timeout=35,
            env={"HOME": str(home), "PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": str(home),
                 "BB_KNOWLEDGE_TOKEN": "fixture-only", "BB_HUGE_URL": base, "OPENCODE_DISABLE_MODELS_FETCH": "1"},
        )
    finally:
        server.shutdown()
        server.server_close()
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(initial) == 1
    assert initial[0][1]
    assert initial[0][0] == ["archive_bb_knowledge_search"]
    assert observed == [("Bearer fixture-only", None, {"scope": "builder", "query": "archive"})]
    assert "Archive reference received." in result.stdout
