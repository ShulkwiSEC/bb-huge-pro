"""Plain TXT outputs of the recon flow: programs/<slug>/recon/<folder>/*.txt plus recon/report.txt.

Rebuilt from every run's stage files (cumulative, de-duplicated, sorted), so they are always consistent with what the
portal holds and re-running a scan never duplicates a line. Zero AI, zero network.

  subdomains/subdomains.txt   dns/resolved.txt        http/live.txt, http/screenshots.txt
  ports/ports.txt             tech/tech.txt           urls/urls.txt, urls/dirs.txt
  js/js.txt                   params/params.txt, params/param-names.txt
  vulns/cves.txt, vulns/nuclei.txt                    report.txt (every file above, one page)
"""

from __future__ import annotations

import json
from pathlib import Path

from app.workspaces import _atomic_write

# stage -> the folders whose files depend on it
AFFECTS = {
    "discovery": ("subdomains",), "liveness": ("dns", "http", "tech"), "port_scan": ("ports",), "tech_fingerprint": ("tech",),
    "historical_urls": ("urls", "subdomains", "js"), "dir_bruteforce": ("urls",), "js_discovery": ("js",), "js_secret_mining": ("js",),
    "param_mining": ("params",), "cve_match": ("vulns",), "cve_verify": ("vulns",), "misconfig_scan": ("vulns",), "fuzz_bypass": ("vulns",),
    "takeover_scan": ("vulns",), "source_leaks": ("vulns",), "vuln_probes": ("vulns",), "content_fuzz": ("urls",), "js_endpoints": ("js",), "js_deep": ("js", "vulns"), "static_files": ("vulns",),
    "asset_intel": ("intel",), "cloud_assets": ("intel",), "api_discovery": ("intel",), "change_monitor": ("intel",),
}
FOLDERS = ("subdomains", "dns", "http", "ports", "tech", "urls", "js", "params", "vulns", "intel")


def _rows(path: Path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _runs(workspace: Path) -> list[Path]:
    return sorted(p for p in (workspace / "pipelines").glob("*") if p.is_dir() and not p.name.startswith("."))


def _all(workspace: Path, name: str):
    for run_dir in _runs(workspace):
        for row in _rows(run_dir / name):
            yield run_dir, row


def _newest_by_host(workspace: Path, name: str) -> dict[str, tuple[Path, dict]]:
    newest: dict[str, tuple[Path, dict]] = {}
    for run_dir, row in _all(workspace, name):
        host = row.get("identifier")
        if host and row.get("checked_at", "") >= newest.get(host, (None, {}))[1].get("checked_at", ""):
            newest[host] = (run_dir, row)
    return newest


def _url(row: dict) -> str:
    return row.get("url") or f"{row.get('protocol', 'https')}://{row['identifier']}{row.get('path') or '/'}"


def _lines(values) -> str:
    unique = sorted({v for v in values if v})
    return "\n".join(unique) + ("\n" if unique else "")


def build(workspace: Path, folder: str) -> dict[str, str]:
    """{relative file name: content} for one folder."""
    if folder == "subdomains":
        hosts = {row["value"] for _, row in _all(workspace, "discovery.jsonl") if row.get("category") == "subdomain"}
        hosts |= {row["identifier"] for _, row in _all(workspace, "urls.jsonl") if row.get("discovered_by") == "theHarvester"}
        return {"subdomains/subdomains.txt": _lines(hosts)}
    if folder == "dns":
        live = _newest_by_host(workspace, "liveness.jsonl")
        return {"dns/resolved.txt": _lines(f"{host} {','.join(row.get('ips') or [])}".strip() for host, (_, row) in live.items() if row.get("resolved") and row.get("ips"))}
    if folder == "http":
        live = _newest_by_host(workspace, "liveness.jsonl")
        up = [row for _, row in live.values() if row.get("live", True) and row.get("url")]
        shots = [f"{row['identifier']} pipelines/{run_dir.name}/{row['screenshot']}" for run_dir, row in live.values() if row.get("screenshot")]
        return {
            "http/live.txt": _lines(" ".join(filter(None, [row["url"], f"[{row.get('status_code')}]" if row.get("status_code") else "", f"[{row['title']}]" if row.get("title") else "",
                                                       f"[{row['server']}]" if row.get("server") else "", f"[{', '.join(row.get('tech') or [])}]" if row.get("tech") else ""])) for row in up),
            "http/screenshots.txt": _lines(shots),
        }
    if folder == "ports":
        return {"ports/ports.txt": _lines(f"{row['identifier']}:{row['port']}" + (f" {row['web']['url']} [{row['web'].get('status_code')}]" if row.get("web") else "")
                                          for _, row in _all(workspace, "ports.jsonl"))}
    if folder == "tech":
        merged: dict[str, set[str]] = {}
        for _, (_, row) in _newest_by_host(workspace, "liveness.jsonl").items():
            merged.setdefault(row["identifier"], set()).update(row.get("tech") or [])
            if row.get("server"):
                merged[row["identifier"]].add(f"server:{row['server']}")
        for _, row in _all(workspace, "tech.jsonl"):
            merged.setdefault(row["identifier"], set()).update(row.get("tech") or [])
        return {"tech/tech.txt": _lines(f"{host}: {', '.join(sorted(tech))}" for host, tech in merged.items() if tech)}
    if folder == "urls":
        dir_rows = [row for name in ("dirs.jsonl", "content.jsonl") for _, row in _all(workspace, name) if row.get("url")]
        urls = {_url(row) for _, row in _all(workspace, "urls.jsonl")} | {row["url"] for row in dir_rows}
        dirs = {f"{row.get('status') or '---'} {row['url']}" + (f" [vhost {row['vhost']}]" if row.get("vhost") else "") for row in dir_rows}
        return {"urls/urls.txt": _lines(urls), "urls/dirs.txt": _lines(dirs)}
    if folder == "js":
        js = {row["url"] for _, row in _all(workspace, "js-urls.jsonl") if row.get("url")}
        js |= {_url(row) for _, row in _all(workspace, "urls.jsonl") if (row.get("path") or "").lower().split("?")[0].endswith(".js")}
        endpoints = [row for _, row in _all(workspace, "js-endpoints.jsonl")]
        return {"js/js.txt": _lines(js),
                "js/js-endpoints.txt": _lines(f"{row['value']} <- {row['bundle_url']}" + (f" [{', '.join(row['params'])}]" if row.get("params") else "")
                                              for row in endpoints if row.get("kind") == "endpoint"),
                "js/sourcemaps.txt": _lines(row["value"] for row in endpoints if row.get("kind") == "sourcemap"),
                "js/js-libraries.txt": _lines(f"[{row.get('severity')}] {row['component']} {row.get('version')} {','.join(row.get('cves') or [])} <- {row['bundle_url']}"
                                              for _, row in _all(workspace, "js-deep.jsonl") if row.get("kind") == "vulnerable_library"),
                "js/js-external-hosts.txt": _lines(f"{row['value']} (abandoned, loaded by {row['found_on']})" for _, row in _all(workspace, "js-deep.jsonl")
                                                   if row.get("kind") == "dangling_script_host"),
                "js/js-secrets.txt": _lines(f"{row.get('rule')} {row.get('excerpt_redacted')} <- {row['bundle_url']}" for _, row in _all(workspace, "js-deep.jsonl")
                                            if row.get("kind") == "secret_candidate"),
                "js/js-cloud-config.txt": _lines(f"{row.get('project')} {row.get('database_url') or ''} <- {row['bundle_url']}".strip() for _, row in _all(workspace, "js-deep.jsonl")
                                                 if row.get("kind") == "cloud_config")}
    if folder == "params":
        rows = [row for _, row in _all(workspace, "params.jsonl")]
        return {"params/params.txt": _lines(f"{row['url']} [{', '.join(row.get('params') or [])}]" for row in rows),
                "params/param-names.txt": _lines(name for row in rows for name in row.get("params") or [])}
    if folder == "vulns":
        verified = {(row["identifier"], row["cve"]): row for _, row in _all(workspace, "cve-verified.jsonl")}
        cves = _lines(f"{row['identifier']} {row.get('product')} {row.get('version')} {row['cve']} CVSS {row.get('score')}"
                      + (" CONFIRMED" if verified.get((row["identifier"], row["cve"]), {}).get("verified") else "")
                      for _, row in _all(workspace, "cves.jsonl"))
        nuclei = []
        for run_dir in _runs(workspace):
            path = run_dir / "misconfig.jsonl"
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []:
                try:
                    hit = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(hit, dict):
                    nuclei.append(f"[{(hit.get('info') or {}).get('severity', '?')}] {hit.get('template-id', '?')} {hit.get('matched-at') or hit.get('host', '')}")
        bypass = _lines(f"[{row['classification']}] {row['identifier']} {row.get('method', 'GET')} {row['url']} "
                       f"({row.get('baseline_status')} -> {row.get('status_code')}, {row.get('category')}: {row.get('name')})"
                       for _, row in _all(workspace, "bypass.jsonl"))
        takeover = _lines(f"{row['identifier']} [{row.get('service')}] cname={','.join(row.get('cname') or [])}" for _, row in _all(workspace, "takeover.jsonl"))
        leaks = _lines(f"[{row['kind']}] {row['identifier']} {row.get('url')}" + (f" rule={row['rule']} file={row.get('file')}" if row.get("rule") else "")
                       for _, row in _all(workspace, "leaks.jsonl"))
        probes = _lines(f"[{row['kind']}] {row['identifier']} {row['url']}" + (f" param={row['param']}" if row.get("param") else "") + (f" {row['evidence']}" if row.get("evidence") else "")
                        for _, row in _all(workspace, "probes.jsonl"))
        return {"vulns/cves.txt": cves, "vulns/nuclei.txt": _lines(nuclei), "vulns/bypass.txt": bypass,
                "vulns/takeover.txt": takeover,
                "vulns/static-files.txt": _lines(f"[{row['proof']}] {row['identifier']} {row['url']}" for _, row in _all(workspace, "static-files.jsonl")), "vulns/leaks.txt": leaks, "vulns/probes.txt": probes}
    if folder == "intel":
        intel = [row for _, row in _all(workspace, "intel.jsonl")]
        by_kind = lambda kind: [row for row in intel if row.get("kind") == kind]  # noqa: E731
        return {
            "intel/waf.txt": _lines(f"{row['identifier']} {row['value']}" for row in by_kind("waf")),
            "intel/cert-names.txt": _lines(f"{row['value']} <- {row['identifier']}" for row in by_kind("cert_name")),
            "intel/asn.txt": _lines(f"{row['value']} {row.get('cidr') or ''} {row.get('org') or ''} <- {row['identifier']}".strip() for row in by_kind("asn")),
            "intel/favicon-clusters.txt": _lines(f"{row['value']}: {', '.join(row['hosts'])}" for row in by_kind("favicon_cluster")),
            "intel/cloud.txt": _lines(f"[{row.get('provider')}] {row.get('bucket')} ({row.get('access')}, ownership {row.get('ownership')})" for _, row in _all(workspace, "cloud.jsonl")),
            "intel/api.txt": _lines(f"[{row['kind']}] {row['url']}" + (f" engine={row['engine']}" if row.get("engine") else "") + (" introspection" if row.get("introspection") else "")
                                    for _, row in _all(workspace, "api.jsonl")),
            "intel/changes.txt": _lines(f"[{row['kind']}] {row['value']}" for _, row in _all(workspace, "changes.jsonl") if row.get("kind") != "baseline"),
        }
    raise ValueError(folder)


def write(workspace: Path, stage: str | None = None) -> list[str]:
    """Rewrite the TXT files a stage can change (all of them when `stage` is None); returns the files written."""
    recon = Path(workspace) / "recon"
    folders = FOLDERS if stage is None else AFFECTS.get(stage, ())
    written = []
    for folder in folders:
        for relative, content in build(Path(workspace), folder).items():
            _atomic_write(recon / relative, content)
            written.append(relative)
    _atomic_write(recon / "report.txt", report(recon))
    return written


def report(recon: Path) -> str:
    """One page with every TXT output, like ReconX's report.txt but with counts."""
    sections = []
    for folder in FOLDERS:
        for path in sorted((recon / folder).glob("*.txt")) if (recon / folder).is_dir() else []:
            body = path.read_text(encoding="utf-8").splitlines()
            sections.append(f"===== {folder}/{path.name}  ({len(body)} lines) =====\n" + "\n".join(body[:200]) + (f"\n... {len(body) - 200} more in the file" if len(body) > 200 else ""))
    return "\n\n".join(sections) + ("\n" if sections else "")
