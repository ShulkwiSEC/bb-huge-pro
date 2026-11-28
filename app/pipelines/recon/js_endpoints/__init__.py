"""Stage — endpoints and parameters hidden in JavaScript (jsluice) plus exposed source maps.

js_secret_mining looks for secrets; this stage lists the API routes, URLs and query parameters the code itself calls,
which are the inputs for IDOR/auth testing. Each JS file is fetched once (rate-limited, size-capped) and parsed locally.
A `//# sourceMappingURL` is only reported when the map actually downloads as JSON with a `sources` list.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _utcnow
from ...checkpoint.state import _run_dir
from .._common import fetch, fetch_js, jsonl, rate_of
from ..historical.handoff import check_stop, js_candidates, pause

TOOLS = ("jsluice",)
MAX_JS_FILES = 300
_SOURCEMAP = re.compile(r"//[#@]\s*sourceMappingURL=(\S+)\s*$", re.M)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    # same script list as js_secret_mining: live-page scripts (js_discovery) first, then historical .js on live hosts, interleaved host by host under the cap
    rows = js_candidates(run_dir, snapshot_guard, int(os.environ.get("BB_JS_ENDPOINTS_MAX", str(MAX_JS_FILES))))
    return "inputs/js_endpoints.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["js_endpoints"], source="jsluice")


def parse_jsluice(lines: list[str], bundle: dict) -> list[dict]:
    """jsluice reports each URL once per matcher (fetch, stringLiteral, ...); merge them into one row per URL."""
    merged: dict[str, dict] = {}
    for data in jsonl(lines):
        url = data.get("url")
        if not url or len(url) > 500:
            continue
        row = merged.setdefault(url, {"identifier": bundle["identifier"], "kind": "endpoint", "bundle_url": bundle["url"], "value": url,
                                      "method": "", "params": [], "flags": [], "checked_at": _utcnow()})
        row["method"] = row["method"] or data.get("method") or ""
        row["params"] = sorted({*row["params"], *(data.get("queryParams") or []), *(data.get("bodyParams") or [])})
    return [{**row, "method": row["method"] or "GET"} for row in merged.values()]


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "js_endpoints", 5)
    rows, warnings = [], []
    for index, item in enumerate(items):
        if index:
            pause(state_path, 1 / rate)
        else:
            check_stop(state_path)
        cached = fetch_js(_run_dir(state_path), item["url"])  # shared per-run cache: the bundle is downloaded once for every JS stage
        if not cached:
            continue
        body = cached.read_text(encoding="utf-8")
        try:
            rows += parse_jsluice(_run_command(state_path, "js_endpoints", unit, [_binary("jsluice"), "urls", str(cached)], timeout=120), item)
        except UnitFailure as failure:  # one unparsable bundle must not discard the others (an operator stop is OperatorStop and propagates)
            warnings.append(f"jsluice failed on {item['url']}: {str(failure)[:160]}")
        match = _SOURCEMAP.search(body[-2000:])
        if match and not match.group(1).startswith("data:"):
            map_url = urljoin(item["url"], match.group(1))
            if urlparse(map_url).hostname == urlparse(item["url"]).hostname:  # same host only: never follow a map onto a third party
                pause(state_path, 1 / rate)
                mapped = fetch(map_url, limit=500_000)
                if mapped and mapped[0] == 200 and '"sources"' in mapped[2][:200000] and mapped[2].lstrip().startswith("{"):
                    rows.append({"identifier": item["identifier"], "kind": "sourcemap", "bundle_url": item["url"], "value": map_url,
                                 "flags": ["sourcemap-exposed"], "checked_at": _utcnow()})
    return UnitResult(rows, warnings=warnings)
