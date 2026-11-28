"""What a hunter sees of the recon pipelines' newer stages: leads, per-host surface, program intel, change feed.

The stage files are tool output (one JSON row per fact). A hunter does not want files, they want:
  * leads    - things worth testing now, severity-ordered, each with the evidence and the obvious next step
  * surface  - per host: API docs, GraphQL, content hits, JS routes/params (the map you test from)
  * intel    - program-wide context: cloud buckets, ASN/CIDR, cert names, favicon clusters, WAFs
  * changes  - what is new since the previous run of the same target

Everything is derived from the committed JSONL of every run (cumulative, de-duplicated, newest wins), zero network.
Parsing is cached on file mtimes, so the host navigator can call this on every page/filter without re-reading disk.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

SEVERITIES = ("critical", "high", "medium", "low", "info")
SEV_RANK = {name: rank for rank, name in enumerate(SEVERITIES)}
SEV_POINTS = {"critical": 50, "high": 35, "medium": 15, "low": 5, "info": 0}
FILES = ("bypass.jsonl", "misconfig.jsonl", "takeover.jsonl", "leaks.jsonl", "static-files.jsonl", "probes.jsonl", "api.jsonl",
         "js-deep.jsonl", "js-endpoints.jsonl", "cloud.jsonl", "content.jsonl", "intel.jsonl", "changes.jsonl", "js-findings.jsonl", "cve-verified.jsonl")
# stage that writes each file, for lead provenance (the Logs tab is organised by run, the stage log by stage)
FILE_STAGE = {"bypass.jsonl": "fuzz_bypass", "misconfig.jsonl": "misconfig_scan", "takeover.jsonl": "takeover_scan", "leaks.jsonl": "source_leaks", "static-files.jsonl": "static_files",
              "probes.jsonl": "vuln_probes", "api.jsonl": "api_discovery", "js-deep.jsonl": "js_deep", "js-endpoints.jsonl": "js_endpoints", "cloud.jsonl": "cloud_assets",
              "content.jsonl": "content_fuzz", "intel.jsonl": "asset_intel", "changes.jsonl": "change_monitor", "js-findings.jsonl": "js_secret_mining", "cve-verified.jsonl": "cve_verify"}
STATIC_SEVERITY = {"private key": "critical", "sql dump": "high", "archive/db magic": "high", "config key=value": "high", "raw php source": "high",
                   "raw source code": "medium", "log with traces": "medium", "source map": "low"}
_CACHE: dict[str, tuple[tuple, dict]] = {}


def _read(path: Path):
    try:
        handle = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def _lead(row: dict, sev: str, title: str, evidence: str = "", *, url: str = "", next_step: str = "", host: str | None = None) -> dict:
    return {"host": (host or row.get("identifier") or "").lower(), "sev": sev, "kind": row.get("kind") or "finding", "title": title, "evidence": evidence[:300],
            "url": url or row.get("url") or "", "next": next_step, "at": row.get("checked_at") or row.get("discovered_at") or row.get("found_at") or ""}


def _from_row(name: str, row: dict) -> dict | None:
    """One lead for a row that is worth testing, or None for rows that are only surface/intel."""
    kind = row.get("kind")
    if name == "takeover.jsonl":
        return _lead({**row, "kind": "takeover"}, "high", f"Subdomain takeover candidate ({row.get('service')})", "CNAME → " + ", ".join(row.get("cname") or []), url=f"https://{row.get('identifier')}",
                     next_step="Confirm the CNAME target is unclaimed at the provider. Only claim it if the program allows, and prove control with a harmless page.")
    if name == "leaks.jsonl":
        if kind == "exposed_env":
            return _lead(row, "critical", "Exposed .env file", row.get("url", ""), next_step="Open it and note which variable names exist. Do not use the values; report with them redacted.")
        if kind in {"exposed_git", "exposed_svn"}:
            return _lead(row, "high", "Exposed " + (".git" if kind == "exposed_git" else ".svn") + " directory", row.get("url", ""),
                         next_step="The pipeline already dumped and scanned it when allowed; check the secret rows for this host and the commit history for credentials.")
        if kind == "secret_candidate":
            return _lead(row, "medium", f"Secret in repository history: {row.get('rule')}", f"{row.get('file')} @ {row.get('commit')}",
                         next_step="Read the file in the dumped repo under the run folder; check whether the key is live without exceeding program rules.")
    if name == "static-files.jsonl":
        return _lead(row, STATIC_SEVERITY.get(row.get("proof"), "medium"), f"Sensitive file served ({row.get('proof')})", f"{row.get('url')} · {row.get('content_type') or 'unknown type'}" + (f" · {row['size']} bytes" if row.get("size") else ""),
                     next_step="Download it and look for credentials, internal hostnames and personal data. Report what it contains, not a bulk copy.")
    if name == "probes.jsonl":
        if kind == "xss":
            return _lead(row, "high", f"Reflected XSS on ?{row.get('param')}", str(row.get("payload") or ""), next_step="Re-run the PoC in a real browser session; confirm it executes and name the affected user flow.")
        if kind == "open_redirect":
            return _lead(row, "low", f"Open redirect via ?{row.get('param')}", row.get("evidence", ""), next_step="Check whether it chains into login/OAuth (redirect_uri, next) for token theft, which is what makes it reportable.")
        if kind == "cors":
            return _lead(row, "medium" if row.get("credentials") else "low", "CORS reflects any Origin" + (" with credentials" if row.get("credentials") else ""), row.get("evidence", ""),
                         next_step="Prove impact: read a logged-in endpoint's response from a different origin.")
    if name == "api.jsonl":
        if kind == "openapi":
            return _lead(row, "low", f"OpenAPI document exposed ({row.get('paths')} paths)", row.get("title") or "", next_step="Import it into your proxy as the full route list, then test each route for missing auth and IDOR.")
        if kind == "graphql":
            return _lead(row, "low" if row.get("introspection") else "info", "GraphQL endpoint" + (" with introspection on" if row.get("introspection") else ""), row.get("engine") or "",
                         next_step="Dump the schema (introspection), then test queries/mutations for missing authorization.")
        if kind == "actuator":
            return _lead(row, "medium" if row["url"].rstrip("/").endswith("actuator") else "info", "Spring actuator exposed", row.get("url", ""),
                         next_step="Look at /actuator/env, /heapdump, /mappings; each sub-endpoint exposed is a separate, stronger finding.")
        if kind == "api_docs_ui":
            return _lead(row, "info", "API documentation UI", row.get("url", ""), next_step="Use it as the route list.")
    if name == "js-deep.jsonl":
        if kind == "vulnerable_library":
            return _lead(row, row.get("severity") if row.get("severity") in SEV_RANK else "low", f"{row.get('component')} {row.get('version')} has {len(row.get('cves') or [])} known CVEs",
                         ", ".join((row.get("cves") or [])[:4]), url=row.get("bundle_url", ""), next_step="Only report if the vulnerable function is reachable in this app; check how the library is used.")
        if kind == "secret_candidate":
            return _lead(row, "medium", f"Secret-like string in JavaScript: {row.get('rule')}", row.get("excerpt_redacted", ""), url=row.get("bundle_url", ""),
                         next_step="Open the bundle at the match. Public client keys (maps, analytics) are noise; cloud/server keys are the finding.")
        if kind == "cloud_config":
            return _lead(row, "medium", f"Firebase config in JavaScript ({row.get('project')})", row.get("database_url") or "", url=row.get("bundle_url", ""),
                         next_step="Check the project's database/storage rules for unauthenticated access, if the program allows that test.")
        if kind == "dangling_script_host":
            return _lead(row, "high", f"Abandoned script host still loaded: {row.get('value')}", f"loaded by {row.get('found_on')}", url=row.get("found_on", ""),
                         next_step="If the domain can be registered, whoever owns it runs script on your in-scope pages. Verify availability only; do not register it unless the program allows.")
        if kind == "sourcemap_sources":
            return _lead(row, "medium", f"Original source recovered from source map ({row.get('count')} files)", ", ".join((row.get("files") or [])[:3]), url=row.get("value", ""),
                         next_step="Read the recovered tree under the run folder for hidden routes, feature flags and hard-coded keys.")
    if name == "js-findings.jsonl" and kind == "secret_candidate":
        return _lead(row, "medium", f"Secret-like string in JavaScript: {row.get('pattern') or row.get('rule')}", row.get("excerpt_redacted", ""), url=row.get("bundle_url", ""),
                     next_step="Open the bundle at the match. Public client keys (maps, analytics) are noise; cloud/server keys are the finding.")
    if name == "cve-verified.jsonl" and row.get("verified"):
        sev = str(row.get("severity") or "medium").lower()
        return _lead({**row, "kind": "cve_verified"}, sev if sev in SEV_RANK else "medium", f"Verified {row.get('cve')}", str(row.get("name") or ""), url=f"https://{row.get('identifier')}",
                     next_step="nuclei matched the template: reproduce by hand against the exact version before you report.")
    if name == "js-endpoints.jsonl" and kind == "sourcemap":
        return _lead(row, "low", "Source map exposed", row.get("value", ""), url=row.get("value", ""), next_step="Unpacked automatically when allowed; see the recovered-source lead.")
    if name == "cloud.jsonl":
        return _lead(row, "high", f"Open {row.get('provider')} bucket {row.get('bucket')}", "ownership unverified: the name matches the program keyword", url=str(row.get("bucket") or ""),
                     next_step="Confirm the bucket belongs to the program (branding, linked from its sites) before reporting; list and read only what proves exposure.")
    if name == "content.jsonl" and kind == "vhost":
        return _lead(row, "medium", f"Virtual host responds: {row.get('vhost')}", f"status {row.get('status')}", next_step="Browse it with a Host header (or hosts entry); internal apps behind a shared front door are often unauthenticated.")
    if name == "bypass.jsonl":
        return _lead({**row, "kind": "bypass"}, "high" if row.get("classification") == "confirmed" else "medium", f"403/401 bypass: {row.get('name')}", f"{row.get('baseline_status')} → {row.get('status_code')}",
                     next_step="Replay the request with the recorded headers and compare the body with a missing sibling path.")
    if name == "misconfig.jsonl":
        info = row.get("info") or {}
        sev = str(info.get("severity") or "info").lower()
        return _lead({**row, "identifier": row.get("host") or "", "kind": "nuclei"}, sev if sev in SEV_RANK else "info", str(info.get("name") or row.get("template-id")), str(row.get("matched-at") or ""),
                     url=str(row.get("matched-at") or ""), host=_host(row.get("matched-at") or row.get("host")), next_step="Reproduce manually; template matches are leads, not proof.")
    return None


def _host(value) -> str:
    from urllib.parse import urlparse

    text = str(value or "")
    if "://" in text:
        return (urlparse(text).hostname or "").lower()
    return text.split("/")[0].split(":")[0].lower()


def _run_dirs(workspace: Path) -> list[tuple[Path, str]]:
    """(run dir, started_at) oldest first. Run ids are not guaranteed to sort chronologically, so order by the manifest's started_at."""
    out = []
    for run_dir in (p for p in (workspace / "pipelines").glob("*") if p.is_dir() and not p.name.startswith(".")):
        started = ""
        for state in (workspace / "pipelines" / ".state" / f"{run_dir.name}.json", workspace / "recon" / ".pipeline" / f"{run_dir.name}.json"):
            try:
                started = str(json.loads(state.read_text(encoding="utf-8")).get("started_at") or "")
                break
            except (OSError, ValueError, AttributeError):
                continue
        if not started:
            started = datetime.fromtimestamp(run_dir.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append((run_dir, started))
    return sorted(out, key=lambda item: (item[1], item[0].name))


def _build(workspace: Path) -> dict:
    leads: dict[tuple, dict] = {}
    surface: dict[str, dict] = defaultdict(lambda: {"api": [], "dirs": [], "vhosts": [], "js_endpoints": 0, "js_params": set(), "waf": [], "cert_names": [], "asn": [], "favicon_hosts": [], "shodan": []})
    intel = {"cloud": [], "asn": {}, "cert_names": {}, "favicon": {}, "waf": {}}
    changes: dict[tuple, dict] = {}
    for run_dir, started in _run_dirs(workspace):  # oldest run first, so a later run's copy of the same lead replaces the earlier one
        for name in FILES:
            for row in _read(run_dir / name):
                lead = _from_row(name, row)
                if lead and lead["host"]:
                    leads[(lead["host"], lead["kind"], lead["title"], lead["url"])] = {**lead, "at": lead["at"] or started, "run_id": run_dir.name, "stage": FILE_STAGE.get(name, "")}
                host, kind = (row.get("identifier") or "").lower(), row.get("kind")
                if name == "api.jsonl" and host:
                    surface[host]["api"].append({"kind": kind, "url": row.get("url"), "engine": row.get("engine"), "introspection": row.get("introspection")})
                elif name == "content.jsonl" and host:
                    (surface[host]["vhosts"] if kind == "vhost" else surface[host]["dirs"]).append({"url": row.get("url"), "status": row.get("status"), "size": row.get("size"), "vhost": row.get("vhost")})
                elif name == "js-endpoints.jsonl" and host and kind == "endpoint":
                    surface[host]["js_endpoints"] += 1
                    surface[host]["js_params"].update(row.get("params") or [])
                elif name == "intel.jsonl" and host:
                    value = row.get("value")
                    if kind == "waf":
                        surface[host]["waf"].append(value)
                        intel["waf"][host] = value
                    elif kind == "cert_name":
                        surface[host]["cert_names"].append(value)
                        intel["cert_names"].setdefault(value, set()).add(host)
                    elif kind == "asn":
                        surface[host]["asn"].append({"asn": value, "org": row.get("org"), "cidr": row.get("cidr")})
                        entry = intel["asn"].setdefault(value, {"asn": value, "org": row.get("org"), "cidrs": set(), "hosts": set()})
                        entry["cidrs"].add(row.get("cidr"))
                        entry["hosts"].add(host)
                    elif kind == "favicon_cluster":
                        intel["favicon"][value] = row.get("hosts") or []
                        for member in row.get("hosts") or []:
                            surface[member]["favicon_hosts"] = [h for h in row.get("hosts") or [] if h != member]
                    elif kind == "shodan":
                        surface[host]["shodan"] = row.get("summary") or []
                elif name == "changes.jsonl" and kind != "baseline" and host:
                    changes[(kind, row.get("value"))] = {"kind": kind, "value": row.get("value"), "host": host, "at": row.get("checked_at") or "", "run_id": run_dir.name}
                if name == "cloud.jsonl":
                    intel["cloud"].append({"provider": row.get("provider"), "bucket": row.get("bucket"), "access": row.get("access"), "ownership": row.get("ownership")})
    ordered = sorted(leads.values(), key=lambda l: (l["host"], l["title"]))
    ordered.sort(key=lambda l: l["at"], reverse=True)  # stable: newest first within a severity
    ordered.sort(key=lambda l: SEV_RANK[l["sev"]])
    by_host: dict[str, list] = defaultdict(list)
    for lead in ordered:
        by_host[lead["host"]].append(lead)
    for entry in surface.values():
        entry["js_params"] = sorted(entry["js_params"])[:20]
        entry["dirs"].sort(key=lambda d: ({200: 0, 401: 1, 403: 2}.get(d["status"], 3), str(d["url"])))
    intel["asn"] = sorted(({**e, "cidrs": sorted(c for c in e["cidrs"] if c), "hosts": sorted(e["hosts"])} for e in intel["asn"].values()), key=lambda e: e["asn"])
    intel["cert_names"] = {name: sorted(hosts) for name, hosts in sorted(intel["cert_names"].items())}
    return {"leads": ordered, "by_host": dict(by_host), "surface": {h: dict(v) for h, v in surface.items()}, "intel": intel,
            "changes": sorted(changes.values(), key=lambda c: c["at"], reverse=True)[:300]}


def _signature(workspace: Path) -> tuple:
    signature = []
    for run_dir in sorted(p for p in (workspace / "pipelines").glob("*") if p.is_dir() and not p.name.startswith(".")):
        for name in FILES:
            try:
                stat = (run_dir / name).stat()
            except OSError:
                continue
            signature.append((str(run_dir / name), stat.st_mtime_ns, stat.st_size))
    return tuple(signature)


def pipeline_findings_signature(workspace: str | Path) -> str:
    """Changes whenever any stage output file is written: fold it into a freshness version so open result tabs know to refresh."""
    return hashlib.sha1(repr(_signature(Path(workspace))).encode()).hexdigest()[:12]


def program_findings(workspace: str | Path) -> dict:
    """Cached on the mtimes of the stage files across every run, so repeated calls are free until a stage writes."""
    workspace = Path(workspace)
    signature = _signature(workspace)
    key = str(workspace)
    cached = _CACHE.get(key)
    if cached and cached[0] == signature:
        return cached[1]
    result = _build(workspace)
    _CACHE[key] = (signature, result)
    return result


def lead_points(leads: list[dict]) -> tuple[int, list[str]]:
    """Hunt-priority points and reasons for a host's leads: strongest lead in full, the rest capped, so one noisy host cannot drown the list."""
    ranked = sorted(leads or (), key=lambda l: SEV_RANK[l["sev"]])
    if not ranked:
        return 0, []
    points = SEV_POINTS[ranked[0]["sev"]] + min(20, sum(SEV_POINTS[l["sev"]] for l in ranked[1:4]) // 2)
    return points, [l["title"].split(":")[0][:48] for l in ranked[:2]]


def severity_counts(leads: list[dict]) -> dict:
    counts = {name: 0 for name in SEVERITIES}
    for lead in leads:
        counts[lead["sev"]] += 1
    return counts


def actionable(leads: list[dict]) -> list[dict]:
    """Leads that count as 'findings' on a card: everything above info."""
    return [lead for lead in leads or () if lead["sev"] != "info"]
