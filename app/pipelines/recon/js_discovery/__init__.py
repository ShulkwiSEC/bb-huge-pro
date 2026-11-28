"""Stage 8 - JavaScript discovery with subjs: which script files do the live pages load?

subjs does one GET per page and prints the script URLs. It is run one page at a time (so every JS file is
attributed to the page that loads it), single worker, paced by the program's explicit rate ceiling.
Pages are the live web roots (liveness + port_scan alt ports) plus the pages historical_urls crawled; `.js` URLs that
historical_urls already knows on live hosts are passed through too (found_on = "historical_urls", no request made here).
Only in-scope JS hosts are kept (the executor drops the rest); js_endpoints and js_secret_mining read this file next.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _utcnow, load_state
from ..historical.handoff import check_stop, origin_of, pause, rows as upstream_rows, url_of, web_targets

TOOLS = ("subjs",)
PAGE_EXT = {"", ".html", ".htm", ".php", ".asp", ".aspx", ".jsp", ".jspx"}
CRAWLERS = {"katana", "gospider", "hakrawler"}


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    targets = web_targets(run_dir, snapshot_guard)
    live = {t["origin"] for t in targets}
    pages = [{"identifier": t["identifier"], "url": t["url"], "kind": "page"} for t in targets]
    seen = {origin_of(p["url"]) for p in pages}  # a root page is already covered
    crawled, archived, scripts = [], [], {}
    for row in upstream_rows(run_dir, "historical_urls"):
        url = url_of(row)
        parsed = urlparse(url)
        origin = origin_of(url)
        if origin not in live or not snapshot_guard.allows((parsed.hostname or "").lower()):
            continue  # stale archive hosts that are no longer live in this run
        path = parsed.path or "/"
        if path.lower().endswith(".js"):
            scripts.setdefault(url, {"identifier": (parsed.hostname or "").lower(), "url": url, "kind": "js"})
            continue
        ext = os.path.splitext(path)[1].lower()
        key = origin + path
        if ext in PAGE_EXT and key not in seen:
            seen.add(key)
            (crawled if row.get("discovered_by") in CRAWLERS else archived).append({"identifier": (parsed.hostname or "").lower(), "url": origin + path, "kind": "page"})
    pages += (crawled + archived)[: max(int(os.environ.get("BB_JS_PAGES_MAX", "150")) - len(pages), 0)]
    js = sorted(scripts.values(), key=lambda r: r["url"])[: int(os.environ.get("BB_JS_ARCHIVE_MAX", "500"))]
    units = _chunk_units(pages, state["chunk_sizes"]["js_discovery"], source="subjs")
    for unit in _chunk_units(js, state["chunk_sizes"]["js_discovery"], source="historical"):
        offset = len(pages)
        units.append({**unit, "seq": len(units) + 1, "id": f"historical:{unit['seq']}", "input_start": unit["input_start"] + offset, "input_end": unit["input_end"] + offset})
    return "inputs/js_discovery.jsonl", pages + js, units


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = (load_state(state_path).get("policy", {}).get("js_discovery") or {}).get("rate")
    rows, seen, warnings, last = [], set(), [], None

    def emit(line: str, found_on: str):
        parsed = urlparse(line)
        if parsed.scheme in {"http", "https"} and parsed.hostname and line not in seen:
            seen.add(line)
            # `identifier` is the JS host so scope filtering judges where the file lives, not the page that loads it
            rows.append({"identifier": parsed.hostname.lower(), "url": line, "found_on": found_on, "path": parsed.path, "protocol": parsed.scheme, "found_at": _utcnow()})

    if unit.get("source") == "historical":  # already-known script URLs: hand them over, js_secret_mining / js_endpoints fetch them
        check_stop(state_path)
        for item in items:
            emit(item["url"], "historical_urls")
        return UnitResult(rows)
    for index, item in enumerate(items):
        if rate and index:
            pause(state_path, 1 / rate)
        else:
            check_stop(state_path)
        try:
            # subjs reads page URLs from stdin and prints the script URLs they reference
            lines = _run_command(state_path, "js_discovery", unit, [_binary("subjs"), "-c", "1", "-t", "15"], input_text=item["url"] + "\n", timeout=120)
        except UnitFailure as failure:  # one bad page must not discard the scripts the other pages gave
            last = failure
            warnings.append(f"{item['url']}: {str(failure)[:160]}")
            continue
        for line in lines:
            emit(line, item["url"])
    if last and not rows and len(warnings) == len(items):
        raise last
    return UnitResult(rows, warnings=warnings)
