"""One host's own results: the newest runs' stage files filtered to that identifier.

The asset tab answers "what did the scan actually learn about THIS host", so it reads committed
run artefacts instead of the rolled-up dashboard numbers. Filtering is per row host, which the
stage schemas spell differently (identifier / host / matched-at / bundle_url / found_on), so the
matcher checks the known keys and falls back to any URL-shaped field.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from ..workspaces import ensure_program_workspace

MAX_RUNS = 3  # newest runs only: older rows are usually superseded
MAX_ROWS = 2000  # per file: enough to be truthful, bounded so the tab stays fast
PREVIEW = 20  # rows shown per file; the rest stay in the run dir
HOST_KEYS = ("identifier", "host", "matched-at", "matched_at", "found_on", "subdomain", "domain", "asset")
URL_KEYS = ("url", "bundle_url", "endpoint", "matched_url")


def _value_host(value) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if "://" in text:
        try:
            return (urlparse(text).hostname or "").lower()
        except ValueError:
            return ""
    return text.split("/")[0].split(":")[0]


def _row_host(row: dict) -> str:
    for key in HOST_KEYS + URL_KEYS:
        host = _value_host(row.get(key))
        if host:
            return host
    return ""


def _funnel(path: Path, host: str) -> list[dict]:
    rows: list[dict] = []
    try:
        handle = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return rows
    with handle:
        for line in handle:
            if len(rows) >= MAX_ROWS:
                break
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and _row_host(row) == host:
                rows.append(row)
    return rows


def _dossier_entry(workspace: Path, host: str) -> dict:
    try:
        entries = json.loads((workspace / "recon" / "dossier.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return next((entry for entry in entries if isinstance(entry, dict) and entry.get("host") == host), {}) if isinstance(entries, list) else {}


PROMISING = {200, 201, 204, 301, 302, 401, 403, 500}  # a refused or erroring host is still worth a look
ENDPOINT_RENDER_CAP = 400  # some programs hold 100k+ endpoints; rendering them all made the tab 48 MB
HEADLINE_KEYS = ("value", "cve", "path", "bundle_url", "found_on", "matched_at", "matched-at", "identifier", "url", "param")
TIMESTAMP_KEYS = ("discovered_at", "found_at", "checked_at", "created_at")
STATUS_KEYS = ("status_code", "status")
SIZE_KEYS = ("response_length", "content_length", "size")
# A row with none of these is host-level or value-level data (a CVE id, a discovered subdomain, a
# parameter name) — real information, but not a request Sites-tree node can hang off a URL path.
PATH_KEYS = ("path",)
PATH_URL_KEYS = ("matched_at", "matched-at", "bundle_url", "url")


def _headline(row: dict) -> str:
    for key in HEADLINE_KEYS:
        value = row.get(key)
        if value:
            return str(value)
    return next((str(v) for v in row.values() if isinstance(v, (str, int)) and str(v)), "—")


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name)


def _row_path(row: dict) -> str | None:
    """The URL path this row hangs a Sites-tree node from, or None when the row is not URL-shaped."""
    for key in PATH_KEYS:
        if row.get(key):
            return str(row[key])
    for key in PATH_URL_KEYS:
        value = row.get(key)
        if value:
            try:
                return urlparse(str(value)).path or "/"
            except ValueError:
                continue
    return None


def _row_record(run_id: str, file_name: str, idx: int, row: dict) -> dict:
    """One row's full shape: id (shared by the tree view, the history table, and its <script> JSON
    blob, so any click target resolves the same detail panel data), headline, and derived columns."""
    return {
        "id": f"{_slug(run_id)}-{_slug(file_name)}-{idx}",
        "run_id": run_id,
        "file": file_name,
        "headline": _headline(row),
        "method": str(row.get("method") or "GET").upper(),
        "status": next((row[k] for k in STATUS_KEYS if row.get(k) is not None), None),
        "size": next((row[k] for k in SIZE_KEYS if row.get(k) is not None), None),
        "flags": row.get("flags") or [],
        "timestamp": next((row[k] for k in TIMESTAMP_KEYS if row.get(k)), None),
        "path": _row_path(row),
        "raw": row,
    }


def _endpoint_record(endpoint) -> dict:
    """A portal-tracked Endpoint, reshaped to the same record contract so it sits in the same
    Sites tree and history table as scan-run rows — one unified site map, like a proxy's."""
    raw = {
        "method": endpoint.method, "path": endpoint.path, "protocol": endpoint.protocol,
        "status_code": endpoint.status_code, "live": endpoint.live, "auth_required": endpoint.auth_required,
        "discovered_by": endpoint.discovered_by, "notes": endpoint.notes, "source": "portal endpoint record",
    }
    return {
        "id": f"ep-{endpoint.id}", "run_id": "portal", "file": "endpoints",
        "headline": endpoint.path, "method": (endpoint.method or "GET").upper(),
        "status": endpoint.status_code, "size": None,
        "flags": (["authenticated"] if endpoint.auth_required else (["open"] if endpoint.auth_required is False else [])),
        "timestamp": endpoint.checked_at.isoformat() if endpoint.checked_at else None,
        "path": endpoint.path, "raw": raw,
    }


def _site_tree(records: list[dict]) -> dict:
    """Host-rooted folder tree from every URL-path-shaped record, ZAP Sites-tree style: plain
    segment names as folders, `METHOD:segment` as the leaf. A record with no path (a CVE id, a bare
    discovered subdomain) is not droppable here — it only ever shows up in the history table."""
    root = {"folders": {}, "items": {}}
    for record in records:
        if not record["path"]:
            continue
        parts = [p for p in record["path"].split("/") if p]
        node = root
        for part in parts[:-1]:
            node = node["folders"].setdefault(part, {"folders": {}, "items": {}})
        leaf = f"{record['method']}:{parts[-1] if parts else '/'}"
        node["items"].setdefault(leaf, []).append(record["id"])
    return root


def promise_key(asset, cves: list) -> tuple:
    """Sort by what is most likely to carry a bug: live and answering, then CVEs, then interesting flags."""
    probe = asset.probe or {}
    flags = probe.get("flags") or []
    return (
        0 if asset.live else 1,                      # live hosts first
        0 if probe.get("status") in PROMISING else 1,
        -len(cves or ()),                            # a version-matched CVE is the strongest lead
        -len([f for f in flags if f.startswith(("takeover", "auth", "interesting", "exposed"))]),
        asset.identifier or "",
    )


def sort_by_promise(assets, cves_by_host: dict | None):
    return sorted(assets, key=lambda a: promise_key(a, (cves_by_host or {}).get(a.identifier, [])))


def asset_context(program, host: str) -> dict:
    from ..models import Asset, Endpoint, PipelineJob

    host = (host or "").strip().lower()
    if not host:
        return {"host": "", "stages": [], "rows": [], "tree": {"folders": {}, "items": {}}, "endpoints": [], "dossier": {}}
    workspace = ensure_program_workspace(program)
    stages = []
    jobs = (PipelineJob.query.filter_by(program_id=program.id)
            .order_by(PipelineJob.started_at.desc()).limit(MAX_RUNS).all())
    for job in jobs:
        run_dir = workspace / "pipelines" / job.run_id
        if not run_dir.is_dir():
            continue
        files = []
        for path in sorted(entry for entry in run_dir.rglob("*.jsonl") if ".parts" not in entry.parts):
            rows = _funnel(path, host)
            if rows:
                name = str(path.relative_to(run_dir))
                records = [_row_record(job.run_id, name, idx, row) for idx, row in enumerate(rows[:PREVIEW])]
                files.append({"name": name, "count": len(rows), "records": records, "more": max(0, len(rows) - PREVIEW)})
        if files:
            stages.append({"run_id": job.run_id, "status": job.status, "started_at": job.started_at, "files": files})
    endpoints = (Endpoint.query.join(Asset).filter(Asset.program_id == program.id, Asset.identifier == host)
                 .order_by(Endpoint.path).all())
    flat_rows = [record for stage in stages for file in stage["files"] for record in file["records"]]
    flat_rows += [_endpoint_record(endpoint) for endpoint in endpoints]
    return {"host": host, "stages": stages, "rows": flat_rows, "tree": _site_tree(flat_rows), "endpoints": endpoints,
            "dossier": _dossier_entry(workspace, host)}
