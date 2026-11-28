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

SKIP_DIRS = {".parts", "js_cache", "js_sources", "source_leaks", "httpx", "fuzz_bypass"}  # recovered repos/sources can hold any file name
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
    kind = row.get("kind")
    if kind and kind != "fake":  # newer stages: "static_file: https://…", "vulnerable_library: jquery 1.8.1"
        detail = row.get("url") or row.get("value") or row.get("bundle_url") or row.get("bucket") or row.get("component")
        if row.get("component"):
            detail = f"{row['component']} {row.get('version') or ''}".strip()
        if detail:
            return f"{kind}: {detail}"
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


HUNT_NAMES = ("admin", "internal", "intranet", "staging", "stage", "uat", "dev", "test", "beta", "sandbox", "preprod", "jenkins",
              "grafana", "kibana", "gitlab", "git", "vpn", "sso", "auth", "login", "portal", "console", "debug", "backup", "old", "api")
EXPOSED_PORTS = {21: "ftp", 23: "telnet", 445: "smb", 1433: "mssql", 2375: "docker", 3306: "mysql", 3389: "rdp", 5432: "postgres",
                 5900: "vnc", 6379: "redis", 9200: "elasticsearch", 11211: "memcached", 27017: "mongodb"}
RISKY_STACK = ("wordpress", "jenkins", "phpmyadmin", "tomcat", "struts", "drupal", "joomla", "weblogic", "jboss", "confluence", "jira")


def endpoint_page(program_id: int, limit: int = ENDPOINT_RENDER_CAP):
    """(rows, total) for the Endpoints tab straight from SQL. Never touch `Asset.endpoints`: one program holds 300k+
    rows, and loading them as ORM objects cost ~18 s and hundreds of MB on every refresh."""
    from sqlalchemy.orm import joinedload
    from .. import db
    from ..models import Asset, Endpoint

    total = db.session.query(db.func.count(Endpoint.id)).join(Asset).filter(Asset.program_id == program_id).scalar() or 0
    rows = (Endpoint.query.join(Asset).filter(Asset.program_id == program_id)
            .options(joinedload(Endpoint.asset)).order_by(Asset.identifier, Endpoint.path).limit(limit).all())
    return rows, total


HOST_PAGE = 50
WEB_KINDS = {"subdomain", "domain", "api_host"}


def _odd_ports(asset) -> list:
    return [p["port"] for p in (asset.probe or {}).get("ports") or [] if isinstance(p, dict) and p.get("port") not in (80, 443)]


def _search_blob(asset, cves) -> str:
    probe = asset.probe or {}
    ports = [str(p.get("port")) for p in probe.get("ports") or [] if isinstance(p, dict)]
    ids = [c.get("cve", "") for c in cves or () if isinstance(c, dict)]
    parts = [asset.identifier, asset.last_title or "", " ".join(map(str, asset.technologies or [])), " ".join(ports),
             " ".join(ids), " ".join(map(str, probe.get("flags") or []))]
    return " ".join(parts).lower()


def host_facets(assets, cves_by_host, leads_by_host=None) -> dict:
    """Counts for the chips / summary line; cheap enough to compute over every asset."""
    from .pipeline_findings import actionable

    cves_by_host, leads_by_host = cves_by_host or {}, leads_by_host or {}
    return {"all": len(assets), "live": sum(1 for a in assets if a.live), "cve": sum(1 for a in assets if cves_by_host.get(a.identifier)),
            "leads": sum(1 for a in assets if actionable(leads_by_host.get(a.identifier))),
            "previews": sum(1 for a in assets if (a.probe or {}).get("screenshot"))}


def host_list(assets, cves_by_host, spec: dict, leads_by_host=None) -> dict:
    """Server-side filter + sort + search + page of the host navigator, so the browser only ever holds one page.

    spec: sort, filters[], q, hide[], starred[], offset, limit. Triage (star / status) lives in the browser, so the
    client sends the hostnames that matter for it instead of the server knowing about them."""
    from .pipeline_findings import actionable

    cves_by_host, leads_by_host = cves_by_host or {}, leads_by_host or {}
    starred, hide = set(spec.get("starred") or ()), set(spec.get("hide") or ())
    filters = [f for f in spec.get("filters") or () if f in HOST_FILTERS or f == "leads"]
    terms = str(spec.get("q") or "").lower().split()
    prio = {a.identifier: priority(a, cves_by_host.get(a.identifier, []), leads_by_host.get(a.identifier, [])) for a in assets}
    rows = []
    for a in assets:
        if a.identifier in hide:
            continue
        if not all((bool(actionable(leads_by_host.get(a.identifier))) if f == "leads" else HOST_FILTERS[f](a, cves_by_host.get(a.identifier), starred)) for f in filters):
            continue
        if terms:
            blob = _search_blob(a, cves_by_host.get(a.identifier)) + " " + " ".join(f"{l['title']} {l['kind']} {l['sev']}" for l in leads_by_host.get(a.identifier, [])).lower()
            if not all(t in blob for t in terms):
                continue
        rows.append(a)
    keys = {
        "priority": lambda a: (a.identifier not in starred, -prio[a.identifier]["score"], a.identifier),
        "name": lambda a: a.identifier,
        "status": lambda a: (a.last_status_code or 999, a.identifier),
        "ports": lambda a: (-len((a.probe or {}).get("ports") or []), a.identifier),
        "cves": lambda a: (-len(cves_by_host.get(a.identifier) or []), a.identifier),
        "leads": lambda a: (-len(actionable(leads_by_host.get(a.identifier))), a.identifier),
        "newest": lambda a: (-(a.created_at.timestamp() if a.created_at else 0), a.identifier),
    }
    rows.sort(key=keys.get(spec.get("sort"), keys["priority"]))
    offset = max(0, int(spec.get("offset") or 0))
    limit = max(0, min(int(spec.get("limit") or HOST_PAGE), 200))
    page = rows[offset:offset + limit]
    return {"rows": page, "total": len(rows), "next": offset + len(page) if offset + len(page) < len(rows) else None,
            "prio": {a.identifier: prio[a.identifier] for a in page}}


def host_start(assets, cves_by_host, exclude, leads_by_host=None) -> str | None:
    """Hottest host that is not dead and not already triaged (the client sends the hosts it has touched)."""
    skip = set(exclude or ())
    best = [(priority(a, (cves_by_host or {}).get(a.identifier, []), (leads_by_host or {}).get(a.identifier, [])), a) for a in assets if a.live is not False and a.identifier not in skip]
    return max(best, key=lambda t: (t[0]["score"], t[1].identifier), default=(None, None))[1].identifier if best else None


def hosts_version(program_id: int, workspace=None) -> str:
    """Change marker for the host list: asset count/last update, plus (given the workspace) any new pipeline stage output, so new leads raise the refresh banner."""
    from .. import db
    from ..models import Asset
    from .pipeline_findings import pipeline_findings_signature

    n, last = db.session.query(db.func.count(Asset.id), db.func.max(Asset.updated_at)).filter(Asset.program_id == program_id).one()
    return f"{n}:{last.isoformat() if last else ''}" + (f":{pipeline_findings_signature(workspace)}" if workspace else "")


def priority(asset, cves=(), leads=()) -> dict:
    """Explainable 0-100 hunt score: {score, tier 1-4, reasons}. Reasons are shown to the hunter, so every point has a label."""
    probe = asset.probe or {}
    pts, why = 0, []

    def add(n, reason):
        nonlocal pts
        pts += n
        why.append(reason)

    flags = [str(f) for f in (probe.get("flags") or [])]
    if any(f.startswith("takeover") for f in flags):
        add(50, "takeover candidate")
    for f in flags:
        if f.startswith(("auth", "interesting", "exposed")):
            add(12, f)
    verified = [c for c in cves or () if isinstance(c, dict) and c.get("verified")]
    unverified = len(cves or ()) - len(verified)
    if verified:
        add(min(60, 30 * len(verified)), f"{len(verified)} verified CVE{'s' if len(verified) != 1 else ''}")
    if unverified > 0:
        add(min(24, 12 * unverified), f"{unverified} CVE candidate{'s' if unverified != 1 else ''}")
    ports = [p.get("port") for p in probe.get("ports") or [] if isinstance(p, dict)]
    for port in ports:
        if port in EXPOSED_PORTS:
            add(20, f"exposed {EXPOSED_PORTS[port]} ({port})")
    extra = [p for p in ports if p not in (80, 443) and p not in EXPOSED_PORTS]
    if extra:
        add(min(12, 3 * len(extra)), "extra ports: " + ", ".join(str(p) for p in extra[:4]))
    label = (asset.identifier or "").lower().split(".")[0]
    word = next((w for w in HUNT_NAMES if w in label), None)
    if word:
        add(12, f"interesting name: {word}")
    status = asset.last_status_code or probe.get("status")
    if status in (401, 403):
        add(12, f"auth-gated ({status})")
    elif isinstance(status, int) and status >= 500:
        add(10, f"server error ({status})")
    tech = " ".join(str(t) for t in (asset.technologies or [])).lower()
    stack = next((t for t in RISKY_STACK if t in tech), None)
    if stack:
        add(8, f"risky stack: {stack}")
    from .pipeline_findings import lead_points

    lead_pts, lead_why = lead_points(leads)
    if lead_pts:
        add(lead_pts, " + ".join(lead_why))
    if asset.live:
        add(10, "live")
    elif asset.live is False:
        add(-30, "not live")
    else:
        why.append("not probed yet")
    score = max(0, min(100, pts))
    return {"score": score, "tier": 1 if score >= 60 else 2 if score >= 35 else 3 if score >= 15 else 4, "reasons": why}


HOST_FILTERS = {
    "live": lambda a, cves, starred: a.live is True,
    "cve": lambda a, cves, starred: bool(cves),
    "flagged": lambda a, cves, starred: bool((a.probe or {}).get("flags")),
    "auth": lambda a, cves, starred: a.last_status_code in (401, 403),
    "ports": lambda a, cves, starred: bool(_odd_ports(a)),
    "web": lambda a, cves, starred: a.kind in WEB_KINDS,
    "unprobed": lambda a, cves, starred: a.live is None,
    "starred": lambda a, cves, starred: a.identifier in starred,
}


def sort_by_promise(assets, cves_by_host: dict | None):
    return sorted(assets, key=lambda a: promise_key(a, (cves_by_host or {}).get(a.identifier, [])))


def asset_context(program, host: str) -> dict:
    from ..models import Asset, Endpoint, PipelineJob

    host = (host or "").strip().lower()
    if not host:
        return {"host": "", "stages": [], "rows": [], "tree": {"folders": {}, "items": {}}, "endpoints": [], "dossier": {}, "leads": [], "lead_counts": {}, "surface": None, "changes": []}
    workspace = ensure_program_workspace(program)
    stages = []
    jobs = (PipelineJob.query.filter_by(program_id=program.id)
            .order_by(PipelineJob.started_at.desc()).limit(MAX_RUNS).all())
    for job in jobs:
        run_dir = workspace / "pipelines" / job.run_id
        if not run_dir.is_dir():
            continue
        files = []
        for path in sorted(entry for entry in run_dir.rglob("*.jsonl") if not SKIP_DIRS.intersection(entry.relative_to(run_dir).parts)):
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
    from .pipeline_findings import program_findings, severity_counts

    findings = program_findings(workspace)
    leads = findings["by_host"].get(host, [])
    return {"host": host, "stages": stages, "rows": flat_rows, "tree": _site_tree(flat_rows), "endpoints": endpoints,
            "dossier": _dossier_entry(workspace, host), "leads": leads, "lead_counts": severity_counts(leads),
            "surface": findings["surface"].get(host), "changes": [c for c in findings["changes"] if c["host"] == host]}
