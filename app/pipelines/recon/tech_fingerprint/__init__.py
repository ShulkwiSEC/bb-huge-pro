"""Stage 4 - technology fingerprinting with WhatWeb (httpx already supplied its own tech list in liveness).

One request per live URL (`-a 1`, "stealthy"), one worker, paced by the program's explicit rate ceiling.
Rows carry versioned tech names (`Apache:2.4.49`) that cve_match reads next.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ...checkpoint.state import OUTPUT_FILES, UnitResult, _binary, _chunk_units, _read_snapshot, _run_command, _utcnow, load_state

TOOLS = ("whatweb",)
# plugins that describe the request/response rather than a technology
NOISE = {"Allow", "Cookies", "Country", "HTML5", "HTTPServer", "IP", "Script", "Title", "UncommonHeaders", "X-Frame-Options", "X-XSS-Protection",
         "Strict-Transport-Security", "HttpOnly", "Content-Language", "RedirectLocation", "Meta-Refresh-Redirect", "Email", "PasswordField", "Frame", "Open-Graph-Protocol"}


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["liveness"]
    liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
    rows = [{"identifier": r["identifier"], "url": r["url"]} for r in sorted(
        (r for r in liveness if isinstance(r, dict) and r.get("live", True) and r.get("url") and snapshot_guard.allows(r.get("identifier", ""))),
        key=lambda r: r["identifier"])]
    return "inputs/tech_fingerprint.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["tech_fingerprint"], source="whatweb")


def parse_whatweb(text: str, identifier_by_url: dict[str, str]) -> list[dict]:
    """WhatWeb `--log-json` (one JSON array) -> rows."""
    try:
        records = json.loads(text) if text.strip() else []
    except json.JSONDecodeError:
        return []
    rows = []
    for record in records if isinstance(records, list) else []:
        url = record.get("target", "")
        plugins = record.get("plugins") or {}
        tech = set()
        for name, detail in plugins.items():
            if name in NOISE:
                continue
            versions = (detail or {}).get("version") or []
            if versions:
                tech.update(f"{name}:{version}" for version in versions)
            else:
                tech.add(name)
        server = next(iter((plugins.get("HTTPServer") or {}).get("string") or []), None)
        identifier = identifier_by_url.get(url) or identifier_by_url.get(url.rstrip("/"))
        if identifier:
            rows.append({"identifier": identifier, "url": url, "status": record.get("http_status"), "tech": sorted(tech), "server": server, "checked_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = (load_state(state_path).get("policy", {}).get("tech_fingerprint") or {}).get("rate")
    identifier_by_url = {item["url"]: item["identifier"] for item in items}
    identifier_by_url.update({item["url"].rstrip("/"): item["identifier"] for item in items})
    with tempfile.TemporaryDirectory(prefix="bbh-") as temp:  # outside .parts: theHarvester writes nothing inside dot-directories
        urls, out = Path(temp) / "urls.txt", Path(temp) / "whatweb.json"
        urls.write_text("\n".join(item["url"] for item in items) + "\n", encoding="utf-8")
        command = [_binary("whatweb"), "-a", "1", "--no-errors", "--quiet", "--color=never", "--max-threads", "1",
                   "--open-timeout", "15", "--read-timeout", "30", f"--log-json={out}", "-i", str(urls)]
        if rate:
            command += ["--wait", f"{1 / rate:g}"]
        _run_command(state_path, "tech_fingerprint", unit, command, timeout=max(600, 90 * len(items)))
        return UnitResult(parse_whatweb(out.read_text(encoding="utf-8") if out.exists() else "", identifier_by_url))
