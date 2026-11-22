"""Host dossier: one compact, deterministic record per host (zero AI tokens).

Merges the newest liveness probe and port scan of every run of a program into
`recon/dossier.json` + `recon/DOSSIER.md`, and diffs against the previous
dossier so new/dead hosts, new ports and new flags are reported once.
Humans read the table; agents read this instead of curl-ing every host.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.workspaces import _atomic_write
from app.services.poc_index import load_index as load_poc_index, poc_url_for
from app.services.cvelist import cwe_for

MD_ROW_CAP = 500
_TABLE_COLUMNS = ("host", "live", "status", "server", "tech", "ip / cdn", "ports", "cves", "flags", "screenshot")


def _read_jsonl(path: Path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def _poc_index() -> set[str]:
    """Best-effort PoC-repo index; a stale/unreachable cache never fails a dossier rebuild."""
    try:
        return load_poc_index()
    except Exception:
        return set()


def build(workspace: Path) -> list[dict]:
    """Newest probe per host across all runs, with that host's open ports attached."""
    hosts: dict[str, dict] = {}
    ports: dict[str, dict[int, dict]] = {}
    cves: dict[str, dict[str, dict]] = {}
    whatweb: dict[str, set[str]] = {}
    tested: dict[tuple[str, str], bool] = {}
    poc_index = _poc_index()
    for run_dir in sorted(p for p in (workspace / "pipelines").glob("*") if p.is_dir() and not p.name.startswith(".")):
        for row in _read_jsonl(run_dir / "liveness.jsonl"):
            host = row.get("identifier")
            if host and row.get("checked_at", "") >= hosts.get(host, {}).get("checked_at", ""):
                shot = row.get("screenshot")
                hosts[host] = {**row, "screenshot": str((run_dir / shot).relative_to(workspace)) if shot else None}
        for row in _read_jsonl(run_dir / "ports.jsonl"):
            ports.setdefault(row["identifier"], {})[row["port"]] = row
        for row in _read_jsonl(run_dir / "tech.jsonl"):
            whatweb.setdefault(row["identifier"], set()).update(row.get("tech") or [])
        for row in _read_jsonl(run_dir / "cves.jsonl"):
            cves.setdefault(row["identifier"], {})[row["cve"]] = row
        for row in _read_jsonl(run_dir / "cve-verified.jsonl"):
            tested[(row["identifier"], row["cve"])] = bool(row.get("verified"))
    dossier = []
    for host, row in hosts.items():
        open_ports = [{"port": port, **({"web": item["web"]} if item.get("web") else {})} for port, item in sorted(ports.get(host, {}).items())]
        dossier.append({
            "host": host, "live": bool(row.get("live", True)), "resolved": row.get("resolved", True),
            "url": row.get("url"), "status": row.get("status_code"), "title": row.get("title"), "server": row.get("server"),
            "tech": sorted({*row.get("tech", []), *whatweb.get(host, ())}), "ips": row.get("ips", []), "cdn": row.get("cdn"), "cname": row.get("cname", []),
            "ports": open_ports, "cves": _cves(host, row, cves, tested, poc_index), "flags": row.get("flags", []), "screenshot": row.get("screenshot"),
            "tls": row.get("tls") or {}, "checked_at": row.get("checked_at"),
        })
    return sorted(dossier, key=lambda d: (not d["live"], -len(d["flags"]), d["host"]))


def _safe_cwe(cve: str) -> str | None:
    try:
        return cwe_for(cve)
    except Exception:
        return None


def _cves(host: str, row: dict, cves: dict, tested: dict, poc_index: set[str] | None = None) -> list[dict]:
    """Candidate CVEs for the host's current versions; `verified` is True/False once nuclei tested it, else None.
    `poc_url` is set when fankh/vulnerability-poc has a runnable PoC for this CVE. `cwe` comes from the
    official CVE Project record (cvelistV5), feeding app/cwe_mapping.py's OWASP/MITRE/kill-chain lookup."""
    out = [{"cve": c["cve"], "score": c["score"], "severity": c["severity"], "product": c["product"], "version": c["version"],
            "verified": tested.get((host, c["cve"])), "has_template": bool(c.get("template")), "nvd_url": c.get("nvd_url"),
            "poc_url": poc_url_for(c["cve"], index=poc_index) if poc_index else None,
            "cwe": _safe_cwe(c["cve"])}
           for c in cves.get(host, {}).values()] if row.get("live", True) else []
    return sorted(out, key=lambda item: (item["verified"] is not True, -item["score"], item["cve"]))


def diff(old: list[dict], new: list[dict]) -> dict:
    before = {d["host"]: d for d in old}
    changes = {"new_live": [], "went_down": [], "new_ports": [], "new_flags": [], "new_cves": [], "newly_verified": []}
    for entry in new:
        prev = before.get(entry["host"])
        if entry["live"] and not (prev and prev["live"]):
            changes["new_live"].append(entry["host"])
        if prev and prev["live"] and not entry["live"]:
            changes["went_down"].append(entry["host"])
        added_ports = {p["port"] for p in entry["ports"]} - {p["port"] for p in (prev or {}).get("ports", [])}
        if prev and added_ports:
            changes["new_ports"].append({"host": entry["host"], "ports": sorted(added_ports)})
        known = {c["cve"] for c in (prev or {}).get("cves", [])}
        if prev and (fresh := sorted(c["cve"] for c in entry["cves"] if c["cve"] not in known)):
            changes["new_cves"].append({"host": entry["host"], "cves": fresh})
        was_verified = {c["cve"] for c in (prev or {}).get("cves", []) if c["verified"]}
        if confirmed := sorted(c["cve"] for c in entry["cves"] if c["verified"] and c["cve"] not in was_verified):
            changes["newly_verified"].append({"host": entry["host"], "cves": confirmed})
        added_flags = set(entry["flags"]) - set((prev or {}).get("flags", []))
        if added_flags:
            changes["new_flags"].append({"host": entry["host"], "flags": sorted(added_flags)})
    return changes


def _cell(entry: dict) -> list[str]:
    ports = ", ".join(str(p["port"]) + ("*" if p.get("web") else "") for p in entry["ports"]) or "-"
    where = " / ".join(filter(None, [", ".join(entry["ips"][:2]), entry["cdn"]])) or "-"
    shot = f"[img]({entry['screenshot']})" if entry["screenshot"] else "-"
    cves = ", ".join(f"{c['cve']} ({c['score']:g}){'✓' if c['verified'] else ''}" for c in entry["cves"][:4]) or "-"
    status = entry["status"] if entry["status"] is not None else ("no-http" if entry["resolved"] else "no-dns")
    return [entry["host"], "yes" if entry["live"] else "no", str(status), entry["server"] or "-",
            ", ".join(entry["tech"][:4]) or "-", where, ports, cves, ", ".join(entry["flags"]) or "-", shot]


def render_markdown(dossier: list[dict], changes: dict | None = None) -> str:
    live = [d for d in dossier if d["live"]]
    lines = ["# Host dossier", "", "<!-- Generated by the recon pipeline. Changes will be overwritten. -->", "",
             f"{len(live)} live / {len(dossier)} known hosts. Ports marked * answer HTTP; CVEs are version-matched candidates, ✓ = confirmed by their nuclei template. Screenshots are relative to this program's workspace.", ""]
    if changes and any(changes.values()):
        lines += ["## Changes since the previous dossier", ""]
        for key, value in changes.items():
            if value:
                lines.append(f"- **{key}**: {json.dumps(value, ensure_ascii=False)}")
        lines.append("")
    lines += ["| " + " | ".join(_TABLE_COLUMNS) + " |", "|" + "---|" * len(_TABLE_COLUMNS)]
    lines += ["| " + " | ".join(c.replace("|", "\\|") for c in _cell(d)) + " |" for d in dossier[:MD_ROW_CAP]]
    if len(dossier) > MD_ROW_CAP:
        lines.append(f"\n(+{len(dossier) - MD_ROW_CAP} more in dossier.json)")
    return "\n".join(lines) + "\n"


def write(workspace: Path) -> dict:
    """Rebuild dossier.json/DOSSIER.md under <workspace>/recon and return the change set."""
    recon = workspace / "recon"
    recon.mkdir(parents=True, exist_ok=True)
    old_path = recon / "dossier.json"
    try:
        old = json.loads(old_path.read_text(encoding="utf-8")) if old_path.is_file() else []
    except json.JSONDecodeError:
        old = []
    new = build(workspace)
    changes = diff(old, new) if old else {key: [] for key in ("new_live", "went_down", "new_ports", "new_flags", "new_cves", "newly_verified")}
    _atomic_write(old_path, json.dumps(new, sort_keys=True, ensure_ascii=False) + "\n")
    _atomic_write(recon / "DOSSIER.md", render_markdown(new, changes))
    return changes
