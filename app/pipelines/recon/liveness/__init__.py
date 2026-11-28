"""Stage 2 — DNS resolution + live-host probing + fingerprinting (dnsx/httpx), zero AI tokens.

One row per candidate host, live or not, so "is it up?" is an explicit answer
(`live`) rather than the absence of a row. Live rows carry the server/tech/IP/
CDN/TLS fingerprint and a screenshot path; `flags` holds cheap deterministic
hints (takeover candidate, default page, interesting name...).
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urljoin

from ...checkpoint.state import UnitResult, _binary, _chunk_units, _normalize_host, _run_command, _run_dir, _utcnow, load_state
from .handoff import own_rows

TOOLS = ("dnsx", "httpx")
RESOLVERS = Path(__file__).parents[1] / "discovery" / "resolvers.txt"  # same trusted resolvers discovery uses; override with BB_RESOLVERS
HTTPX_TIMEOUT = 1800  # screenshots make a 500-host chunk far slower than plain probing

# CNAME suffix -> service whose unclaimed resources are takeover-prone.
TAKEOVER_SUFFIXES = {
    ".herokuapp.com": "heroku", ".herokudns.com": "heroku", ".github.io": "github-pages",
    ".s3.amazonaws.com": "aws-s3", ".azurewebsites.net": "azure-appservice",
    ".cloudapp.azure.com": "azure-vm", ".trafficmanager.net": "azure-traffic-manager",
    ".blob.core.windows.net": "azure-blob", ".ghost.io": "ghost", ".pantheonsite.io": "pantheon",
    ".surge.sh": "surge", ".bitbucket.io": "bitbucket", ".netlify.app": "netlify",
    ".zendesk.com": "zendesk", ".readme.io": "readme", ".helpjuice.com": "helpjuice",
    ".unbouncepages.com": "unbounce", ".cargocollective.com": "cargo", ".fly.dev": "fly",
}
_INTERESTING_NAME = re.compile(r"(^|[.-])(dev|stage|staging|test|uat|qa|admin|internal|vpn|jenkins|grafana|kibana|jira|git|gitlab|sso|old|beta|backup)([.-]|\d|$)")
_DEFAULT_PAGE = re.compile(r"welcome to nginx|apache2? .*default page|iis windows server|test page for|it works!?$|default web site page", re.I)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    discovery = own_rows(run_dir, "discovery")  # this run only; the engine blocks the stage when discovery did not complete
    rows = sorted({state["target"], *(
        row["value"] for row in discovery
        if row.get("category") == "subdomain" and snapshot_guard.allows(row["value"])
    )})
    relative = "inputs/liveness.txt"
    units = _chunk_units(rows, state["chunk_sizes"]["liveness"], source=state.get("selected_tool"))
    return relative, rows, units


def flags_for(row: dict) -> list[str]:
    """Deterministic hints from an already-built row. Pure, no I/O."""
    flags = []
    host = row.get("identifier", "")
    # judge only the labels left of the registrable domain (ponytail: sld.tld; co.uk-style suffixes over-trim)
    if _INTERESTING_NAME.search(".".join(host.split(".")[:-2])):
        flags.append("interesting-name")
    status = row.get("status_code")
    if status in (401, 407):
        flags.append("auth-required")
    elif status == 403:
        flags.append("forbidden")
    if row.get("title") and _DEFAULT_PAGE.search(row["title"]):
        flags.append("default-page")
    for cname in row.get("cname") or []:
        service = next((name for suffix, name in TAKEOVER_SUFFIXES.items() if cname.rstrip(".").lower().endswith(suffix)), None)
        if service and (not row.get("resolved") or status in (None, 404)):
            flags.append(f"takeover-candidate:{service}")
    if row.get("tls", {}).get("expired"):
        flags.append("expired-cert")
    return sorted(set(flags))


def _dns_rows(lines: list[str]) -> dict[str, dict]:
    """dnsx -j output -> {host: {ips, cname}}. Plain `host [A]` lines are tolerated."""
    found: dict[str, dict] = {}
    for line in lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            host = _normalize_host(line.split()[0]) if line.split() else ""
            if host:
                found.setdefault(host, {"ips": [], "cname": []})
            continue
        host = _normalize_host(data.get("host", ""))
        if host:
            entry = found.setdefault(host, {"ips": [], "cname": []})
            entry["ips"] = sorted({*entry["ips"], *data.get("a", []), *data.get("aaaa", [])})
            entry["cname"] = sorted({*entry["cname"], *data.get("cname", [])})
    return found


def _final_url(data: dict) -> str | None:
    """Where the first response sends the client (httpx `final_url` when it followed, else the Location of a 3xx)."""
    url = data.get("final_url") or (urljoin(data["url"], data["location"]) if data.get("url") and data.get("location") and 300 <= (data.get("status_code") or 0) < 400 else "")
    return url if url.startswith(("http://", "https://")) else None


def _http_row(data: dict, run_dir: Path, dns: dict) -> dict:
    tls = data.get("tls") or {}
    row = {
        "identifier": _normalize_host(data.get("host") or data.get("input") or data.get("url", "")),
        "kind": "subdomain",
        "live": not data.get("failed", False),
        "resolved": True,
        "url": data.get("url"),
        "final_url": _final_url(data),
        "status_code": data.get("status_code"),
        "title": data.get("title"),
        "tech": sorted(data.get("tech", [])),
        "server": data.get("webserver"),
        "ips": sorted({*dns.get("ips", []), *data.get("a", []), *([data["host_ip"]] if data.get("host_ip") else [])}),
        "cname": sorted({*dns.get("cname", []), *(data.get("cname") or [])}),
        "cdn": data.get("cdn_name") if data.get("cdn") else None,
        "asn": (data.get("asn") or {}).get("as_number") if isinstance(data.get("asn"), dict) else None,
        "content_length": data.get("content_length"),
        "response_ms": _ms(data.get("time")),
        "location": data.get("location"),
        "favicon": data.get("favicon"),
        "body_md5": (data.get("hash") or {}).get("body_md5"),
        "tls": {
            "version": tls.get("tls_version"), "issuer": tls.get("issuer_cn"),
            "not_after": tls.get("not_after"), "san": tls.get("subject_an") or [],
            "expired": bool(tls.get("expired")),
        } if tls else {},
        "screenshot": f"httpx/screenshot/{data['screenshot_path_rel']}" if data.get("screenshot_path_rel") else None,
        "checked_at": _utcnow(),
    }
    row["resolved"] = bool(row["ips"]) or row["live"]  # a host httpx could not reach and nobody resolved is not "resolved"
    row["flags"] = flags_for(row)
    return row


def _ms(value) -> int | None:
    match = re.fullmatch(r"([\d.]+)(ms|s|µs|us)", str(value or ""))
    if not match:
        return None
    return int(float(match.group(1)) * {"ms": 1, "s": 1000, "µs": 0.001, "us": 0.001}[match.group(2)])


def _dead_row(host: str, dns: dict, resolved: bool) -> dict:
    row = {"identifier": host, "kind": "subdomain", "live": False, "resolved": resolved, "ips": dns.get("ips", []),
           "cname": dns.get("cname", []), "tech": [], "checked_at": _utcnow()}
    row["flags"] = flags_for(row)
    return row


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    text = "\n".join(str(item) for item in items) + "\n"
    hosts = sorted({_normalize_host(str(item)) for item in items if _normalize_host(str(item))})
    rate = (load_state(state_path).get("policy", {}).get("liveness") or {}).get("rate")
    dns: dict[str, dict] = {}
    if unit.get("source") != "httpx":
        # trusted resolvers (BB_RESOLVERS, as discovery) and the program's rate ceiling, like the HTTP probe below
        command = [_binary("dnsx"), "-silent", "-j", "-a", "-aaaa", "-cname", "-resp", "-r", os.environ.get("BB_RESOLVERS", str(RESOLVERS))]
        if rate:
            command += ["-rl", str(max(int(rate), 1))]
        dns = _dns_rows(_run_command(state_path, "liveness", unit, command, input_text=text))
        if unit.get("source") == "dnsx":
            return UnitResult([{"identifier": host, "kind": "subdomain", "resolved": True, **dns[host], "checked_at": _utcnow()}
                               for host in sorted(dns) if dns[host]["ips"]])
        # CNAME-only hosts (dangling or answered only by httpx's own resolver) are probed too: the takeover case is exactly a CNAME with no A record
        probe = sorted(host for host in hosts if dns.get(host, {}).get("ips") or dns.get(host, {}).get("cname"))
    else:
        probe = hosts
    resolved = {host for host in hosts if dns.get(host, {}).get("ips")} if unit.get("source") != "httpx" else set(hosts)
    rows: list[dict] = []
    seen: set[str] = set()
    if probe:
        run_dir = _run_dir(state_path)
        probe_dir = run_dir / "httpx"
        command = [_binary("httpx"), "-silent", "-json", "-sc", "-title", "-td", "-server", "-ip", "-cname", "-cdn", "-cl", "-rt",
                   "-location", "-favicon", "-hash", "md5", "-tls-grab", "-threads", "1" if rate else "50", "-timeout", "10"]
        if rate:  # program states a request ceiling: one host at a time, globally limited
            command += ["-rl", str(max(int(rate), 1))]
        if os.getenv("BB_RECON_SCREENSHOTS", "1") != "0":
            command += ["-ss", "-system-chrome", "-srd", str(probe_dir)]
        try:
            lines = _run_command(state_path, "liveness", unit, command, input_text="\n".join(probe) + "\n",
                                 timeout=max(HTTPX_TIMEOUT, 12 * len(probe)) if rate else HTTPX_TIMEOUT)
        finally:
            shutil.rmtree(probe_dir / "response", ignore_errors=True)  # httpx stores raw responses next to screenshots; not needed
        for line in lines:
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            row = _http_row(data, run_dir, dns.get(_normalize_host(data.get("host") or data.get("input") or ""), {}))
            if row["identifier"] and row["identifier"] not in seen:
                seen.add(row["identifier"])
                rows.append(row)
    for host in hosts:
        if host not in seen:
            rows.append(_dead_row(host, dns.get(host, {}), resolved=host in resolved))
    return UnitResult(rows)
