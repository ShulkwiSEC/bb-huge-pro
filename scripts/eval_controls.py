#!/usr/bin/env python3
"""Controlled experiments for the proof-based detectors (the numbers on the "Evaluation" slides).

    python scripts/eval_controls.py            # prints the results as JSON

E2a, negative control: a local server that answers 200 to every path and every method with an HTML page, and sets no
    redirect or CORS headers. A detector that trusts status codes would flag every probe. The content-proof detectors
    (api_discovery, source_leaks, static_files, vuln_probes) should flag none.
E2b, positive control: a local server serving eight seeded artifacts (exposed .env, .git/HEAD, OpenAPI, GraphQL, a SQL
    dump, a zip archive, an open redirect, a reflected-Origin CORS policy). Every one should be found, and nothing else.

Everything runs on 127.0.0.1 with the real stage code; no network, no scanner binaries.
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SOFT_404 = b"<html><body><h1>Sorry</h1><p>Nothing here, but we answer 200 to everything.</p></body></html>"
ARTIFACTS = {  # path -> (content type, body)
    "/.env": ("text/plain", b"APP_KEY=base64:abc\nDB_PASSWORD=hunter2\nAPP_ENV=prod\n"),
    "/.git/HEAD": ("text/plain", b"ref: refs/heads/main\n"),
    "/openapi.json": ("application/json", b'{"openapi":"3.0.0","info":{"title":"T"},"paths":{"/u":{}}}'),
    "/db.sql": ("text/plain", b"-- MySQL dump 10.13\nCREATE TABLE users (id int);\nINSERT INTO users VALUES (1);\n"),
    "/backup.zip": ("application/zip", b"PK\x03\x04\x14\x00\x00\x00" + b"\x00" * 64),
}
# The seeded .env is reported by two detectors (source_leaks as exposed_env, static_files as a config file): one artifact.
ALIASES = {"static_file:config key=value": "exposed_env"}
SEEDED = ["exposed_env", "exposed_git", "openapi", "graphql", "static_file:sql dump", "static_file:archive/db magic", "open_redirect", "cors"]


def _server(kind: str):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, ctype, body, headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _handle(self, method):
            seen.append((method, self.path))
            if method == "POST":
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if kind == "soft404":
                return self._send(200, "text/html", SOFT_404)
            path = self.path.split("?")[0]
            origin = self.headers.get("Origin")
            extra = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true"} if origin else {}
            if method == "POST" and path == "/graphql":
                return self._send(200, "application/json", b'{"data":{"__typename":"Query"}}', extra)
            if path == "/go":
                return self._send(302, "text/html", b"", {"Location": "https://bb-redirect-check.example.org/x", **extra})
            if path in ARTIFACTS:
                ctype, body = ARTIFACTS[path]
                return self._send(200, ctype, body, extra)
            return self._send(404, "text/html", b"not found", extra)

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


def _run_detectors(base: str) -> list[str]:
    """Run the four detector stages against `base`; return one label per hit."""
    from app.pipelines.recon import api_discovery, source_leaks, static_files, vuln_probes

    item = {"identifier": "127.0.0.1", "url": base + "/"}
    unit = {"seq": 1}
    hits: list[str] = []
    with patch.object(api_discovery, "rate_of", return_value=1e6), patch.object(api_discovery.time, "sleep"), patch.object(api_discovery, "_binary", return_value=None), \
         patch.object(source_leaks, "rate_of", return_value=1e6), patch.object(source_leaks.time, "sleep"), patch.object(source_leaks, "_binary", return_value=None), \
         patch.object(static_files, "rate_of", return_value=1e6), patch.object(static_files.time, "sleep"), \
         patch.object(vuln_probes, "rate_of", return_value=1e6), patch.object(vuln_probes.time, "sleep"):
        hits += [r["kind"] for r in api_discovery.execute(Path("/x"), unit, [item]).rows if r["kind"] in {"openapi", "graphql", "actuator"}]
        hits += [r["kind"] for r in source_leaks.execute(Path("/x"), unit, [item]).rows]
        urls = [base + p for p in ("/db.sql", "/backup.zip", "/.env", "/app.log", "/id_rsa.key", "/site.tar.gz", "/index.php", "/login.php", "/web.config", "/app.js.map", "/dump.sql.gz", "/config.yml")]
        items = [{"identifier": "127.0.0.1", "url": u} for u in static_files.candidates(urls, 200)]
        hits += [f"static_file:{r['proof']}" for r in static_files.execute(Path("/x"), unit, items).rows]
        probe_items = [{"identifier": "127.0.0.1", "url": base + "/go?next=/home&id=1"}]
        for source in ("redirect", "cors"):
            hits += [r["kind"] for r in vuln_probes.execute(Path("/x"), {"source": source}, probe_items).rows]
    return hits


def run() -> dict:
    soft, soft_seen = _server("soft404")
    hits = _run_detectors(f"http://127.0.0.1:{soft.server_address[1]}")
    soft.shutdown()
    negative = {"requests": len(soft_seen), "status_code_detector_flags": len(soft_seen), "content_proof_flags": len(hits)}

    pos, pos_seen = _server("positive")
    found = sorted({ALIASES.get(h, h) for h in _run_detectors(f"http://127.0.0.1:{pos.server_address[1]}")})
    pos.shutdown()
    positive = {"seeded": len(SEEDED), "found": len([s for s in SEEDED if s in found]), "extra": sorted(set(found) - set(SEEDED)), "requests": len(pos_seen)}
    return {"negative_control": negative, "positive_control": positive}


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
