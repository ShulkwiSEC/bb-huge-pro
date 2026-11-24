"""Stage — API surface discovery: OpenAPI/Swagger documents, GraphQL endpoints (+ introspection and engine fingerprint), actuator.

A short fixed path list per live host, policy-gated like content discovery (pseudo-tool `apiprobe`). A hit needs
content proof (a JSON document with `openapi`/`swagger` + `paths`, a real `{"data":{"__typename":..}}` GraphQL answer),
never just a 200: soft-404 pages return 200 for everything.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _utcnow
from .._common import fetch, live_hosts, rate_of

TOOLS = ("graphw00f",)
DOC_PATHS = ("/swagger.json", "/openapi.json", "/v2/api-docs", "/v3/api-docs", "/api-docs", "/api/swagger.json", "/api/openapi.json",
             "/swagger/v1/swagger.json", "/docs/openapi.json", "/api/v1/openapi.json")
UI_PATHS = ("/swagger-ui/", "/swagger-ui.html", "/swagger/", "/api/docs", "/redoc")
GRAPHQL_PATHS = ("/graphql", "/api/graphql", "/graphql/v1", "/v1/graphql", "/query", "/gql")
ACTUATOR_PATHS = ("/actuator", "/actuator/health")
_ENGINE = re.compile(r"Discovered GraphQL Engine:\s*\(?([^)\n]+)\)?", re.I)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    rows = [{"identifier": h["identifier"], "url": h["url"]} for h in live_hosts(run_dir, snapshot_guard)]
    return "inputs/api_discovery.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["api_discovery"], source="apiprobe")


def is_openapi(body: str) -> dict | None:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and ("openapi" in data or "swagger" in data) and isinstance(data.get("paths"), dict):
        return {"title": (data.get("info") or {}).get("title"), "paths": len(data["paths"])}
    return None


def is_graphql(body: str) -> bool:
    try:
        return "__typename" in ((json.loads(body) or {}).get("data") or {})
    except (json.JSONDecodeError, AttributeError, TypeError):
        return False


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "api_discovery", 5)
    rows, now = [], _utcnow()

    def get(url, **kwargs):
        time.sleep(1 / rate)
        return fetch(url, **kwargs)

    for item in items:
        parsed = urlparse(item["url"])
        base = f"{parsed.scheme}://{parsed.netloc}"
        row = {"identifier": item["identifier"], "checked_at": now}
        for path in DOC_PATHS:
            answer = get(base + path)
            if answer and answer[0] == 200 and (meta := is_openapi(answer[2])):
                rows.append({**row, "kind": "openapi", "url": base + path, **meta, "flags": ["openapi-exposed"]})
        for path in UI_PATHS:
            answer = get(base + path)
            if answer and answer[0] == 200 and "swagger-ui" in answer[2].lower() or answer and answer[0] == 200 and "redoc" in answer[2][:5000].lower() and path == "/redoc":
                rows.append({**row, "kind": "api_docs_ui", "url": base + path, "flags": ["api-docs-ui"]})
        for path in ACTUATOR_PATHS:
            answer = get(base + path)
            if answer and answer[0] == 200 and "_links" in answer[2] or answer and answer[0] == 200 and path.endswith("health") and '"status"' in answer[2]:
                rows.append({**row, "kind": "actuator", "url": base + path, "flags": ["actuator-exposed"]})
        for path in GRAPHQL_PATHS:
            answer = get(base + path, data=b'{"query":"{__typename}"}', headers={"Content-Type": "application/json"})
            if not (answer and answer[0] in (200, 400) and is_graphql(answer[2])):
                continue
            probe = get(base + path, data=b'{"query":"{__schema{queryType{name}}}"}', headers={"Content-Type": "application/json"})
            introspection = bool(probe and '"queryType"' in probe[2])
            engine = None
            if _binary("graphw00f"):
                try:
                    text = "\n".join(_run_command(state_path, "api_discovery", unit, [_binary("graphw00f"), "-d", "-t", base + path], timeout=120))
                    engine = (_ENGINE.search(text) or [None, None])[1]
                except UnitFailure:
                    pass
            rows.append({**row, "kind": "graphql", "url": base + path, "introspection": introspection, "engine": engine,
                         "flags": ["graphql", *(["graphql-introspection"] if introspection else [])]})
    return UnitResult(rows)
