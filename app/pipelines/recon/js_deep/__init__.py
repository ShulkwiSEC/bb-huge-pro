"""Stage — deep JavaScript analysis: what is inside the bundles, not just which routes they call.

Each JS file is downloaded once per run (shared cache with js_endpoints), then:

  secrets    jsluice secrets: API keys/tokens with their surrounding config object. Values are stored masked.
             A Firebase/GCP config also becomes a `cloud_config` lead (project id, database URL); nothing is probed.
  libs       retire.js: outdated front-end libraries with known CVEs (jQuery, AngularJS, Bootstrap, lodash ...)
  sourcemap  sourcemapper: rebuilds the original source tree from an exposed `.map`, then gitleaks scans it (redacted)
  external   script hosts outside the program's scope that no longer resolve (dnsx): an abandoned domain that still
             serves <script src> to your in-scope pages is a registrable-domain supply-chain takeover

Everything but the downloads and one DNS lookup per external host is local. Nothing is exploited or verified against
a third party: keys stay unverified candidates.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _chunk_units, _run_command, _run_dir, _utcnow
from .._common import fetch_js, jsonl, rate_of
from ..param_mining.handoff import archive_url, balanced, keep_live, live_bases, own_rows, stop

TOOLS = ("jsluice", "retire", "sourcemapper", "gitleaks", "dnsx")
SOURCES = ("secrets", "libs", "sourcemap", "external")
MAX_JS_FILES = 300
MAX_MAPS = 10
MAX_EXTERNAL_HOSTS = 100


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live = live_bases(run_dir)  # only bundles on hosts liveness still sees; archive URLs ride the live scheme/port
    # bundles somebody already parsed (subjs, jsluice, JS mining) come before archive guesses
    seen = {r["url"] for r in own_rows(run_dir, "js_discovery") if r.get("url")}
    seen |= {r["bundle_url"] for stage in ("js_endpoints", "js_secret_mining") for r in own_rows(run_dir, stage) if r.get("bundle_url")}
    old = {u for r in own_rows(run_dir, "historical_urls") if (r.get("path") or "").lower().split("?")[0].endswith(".js") and (u := archive_url(r, live))}
    ordered = [u for u in [*sorted(seen), *sorted(old - seen)] if urlparse(u).hostname and keep_live(u, live) and snapshot_guard.allows(urlparse(u).hostname)]
    js = [{"kind": "js", "identifier": urlparse(u).hostname.lower(), "url": u} for u in balanced(ordered, lambda u: urlparse(u).hostname.lower(), MAX_JS_FILES)]
    found = {r["value"]: r for r in own_rows(run_dir, "js_endpoints") if r.get("kind") == "sourcemap" and r.get("value")}
    maps = [{"kind": "map", "identifier": r["identifier"], "url": u, "bundle_url": r.get("bundle_url")} for u, r in sorted(found.items())
            if snapshot_guard.allows(urlparse(u).hostname or "") and keep_live(u, live)]
    maps = balanced(maps, lambda m: m["identifier"], MAX_MAPS)
    pages: dict[str, str] = {}  # external script host -> an in-scope page that loads it
    for r in own_rows(run_dir, "js_discovery"):
        host = (urlparse(r.get("url") or "").hostname or "").lower()
        if host and not snapshot_guard.allows(host) and r.get("identifier") is not None and r.get("found_on"):
            pages.setdefault(host, r["found_on"])
    ext = [{"kind": "ext", "identifier": (urlparse(page).hostname or "").lower(), "host": host, "found_on": page}
           for host, page in sorted(pages.items())[:MAX_EXTERNAL_HOSTS] if snapshot_guard.allows(urlparse(page).hostname or "")]
    rows = js + maps + ext
    plan = {"secrets": (0, len(js)), "libs": (0, len(js)), "sourcemap": (len(js), len(js) + len(maps)), "external": (len(js) + len(maps), len(rows))}
    size, units = state["chunk_sizes"]["js_deep"], []
    for source in SOURCES:
        start, end = plan[source]
        for unit in _chunk_units(rows[start:end], size, source=source):
            units.append({**unit, "seq": len(units) + 1, "id": f"{source}:{unit['seq']}", "input_start": unit["input_start"] + start, "input_end": unit["input_end"] + start})
    return "inputs/js_deep.jsonl", rows, units


def mask(value: str) -> str:
    return f"{value[:4]}…({len(value)} chars)" if len(value) > 8 else "…"


def parse_secrets(lines: list[str], item: dict) -> list[dict]:
    rows, now = [], _utcnow()
    for data in jsonl(lines):
        kind, value = data.get("kind") or "secret", data.get("data") or {}
        secret = next((v for v in value.values() if isinstance(v, str)), "") if isinstance(value, dict) else str(value)
        rows.append({"identifier": item["identifier"], "kind": "secret_candidate", "bundle_url": item["url"], "rule": kind, "excerpt_redacted": mask(secret),
                     "severity": data.get("severity"), "validation_status": "unverified", "flags": [f"js-secret:{kind}"], "checked_at": now})
        context = data.get("context")
        if isinstance(context, dict) and (context.get("projectId") or context.get("databaseURL")):
            rows.append({"identifier": item["identifier"], "kind": "cloud_config", "bundle_url": item["url"], "project": context.get("projectId"),
                         "database_url": context.get("databaseURL"), "flags": ["firebase-config"], "checked_at": now})
    return rows


def parse_retire(data, item: dict) -> list[dict]:
    rows, now = [], _utcnow()
    for entry in (data or {}).get("data", []) if isinstance(data, dict) else []:
        for result in entry.get("results", []):
            vulns = result.get("vulnerabilities") or []
            if not vulns:
                continue
            order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
            cves = sorted({c for v in vulns for c in (v.get("identifiers") or {}).get("CVE", [])})
            rows.append({"identifier": item["identifier"], "kind": "vulnerable_library", "bundle_url": item["url"], "component": result.get("component"),
                         "version": result.get("version"), "severity": max((v.get("severity", "low") for v in vulns), key=lambda s: order.get(s, 0)),
                         "cves": cves, "summaries": sorted({(v.get("identifiers") or {}).get("summary", "")[:160] for v in vulns} - {""})[:5],
                         "flags": [f"outdated-lib:{result.get('component')}"], "checked_at": now})
    return rows


def parse_gitleaks(report, item: dict) -> list[dict]:
    return [{"identifier": item["identifier"], "kind": "secret_candidate", "bundle_url": item["url"], "rule": hit.get("RuleID"), "file": hit.get("File"),
             "excerpt_redacted": "REDACTED", "validation_status": "unverified", "flags": ["sourcemap-secret"], "checked_at": _utcnow()}
            for hit in report if isinstance(hit, dict)]


def dangling_hosts(lines: list[str], items: list[dict]) -> list[dict]:
    """dnsx -json output for the external hosts: a host with no A/AAAA/CNAME answer is abandoned."""
    answered = {str(d.get("host", "")).lower() for d in jsonl(lines) if d.get("a") or d.get("aaaa") or d.get("cname")}
    return [{"identifier": item["identifier"], "kind": "dangling_script_host", "value": item["host"], "found_on": item["found_on"],
             "flags": ["dangling-script-host"], "checked_at": _utcnow()} for item in items if item["host"] not in answered]


def _local(unit: dict, items: list, state_path: Path, rate: float) -> list[tuple[dict, Path]]:
    run_dir = _run_dir(state_path)
    out = []
    for item in items:
        stop(state_path)  # fetch_js is a raw urllib download (sleep + 10s timeout) with no pid to kill
        if path := fetch_js(run_dir, item["url"], rate):
            out.append((item, path))
    return out


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    source, rate, rows = unit["source"], rate_of(state_path, "js_deep", 5), []
    run_dir = _run_dir(state_path)
    if source == "external":
        lines = _run_command(state_path, "js_deep", unit, [_binary("dnsx"), "-silent", "-json", "-a", "-aaaa", "-cname", "-retry", "2"],
                             input_text="\n".join(i["host"] for i in items) + "\n", timeout=180)
        return UnitResult(dangling_hosts(lines, items))
    if source == "secrets":
        for item, path in _local(unit, items, state_path, rate):
            rows += parse_secrets(_run_command(state_path, "js_deep", unit, [_binary("jsluice"), "secrets", str(path)], timeout=120), item)
        return UnitResult(rows)
    if source == "libs":
        for item, path in _local(unit, items, state_path, rate):
            with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
                out = Path(temp) / "retire.json"
                try:  # retire exits non-zero when it finds vulnerabilities unless --exitwith 0
                    _run_command(state_path, "js_deep", unit, [_binary("retire"), "--jspath", str(path), "--outputformat", "json", "--outputpath", str(out), "--exitwith", "0"], timeout=180)
                except UnitFailure as failure:
                    stop(state_path)  # a kill surfaces as a plain failure until the executor notices: never carry on after it
                    if failure.retryable or not out.exists():
                        raise
                try:
                    rows += parse_retire(json.loads(out.read_text(encoding="utf-8")), item)
                except (OSError, json.JSONDecodeError):
                    pass
        return UnitResult(rows)
    for item in items:  # sourcemap
        stop(state_path)
        # one directory per map URL: same-named maps on a host must not mix, and a retried attempt must not count its leftovers
        name = Path(urlparse(item["url"]).path).name or "map"
        target = run_dir / "js_sources" / (urlparse(item["url"]).hostname or "map") / f"{hashlib.sha1(item['url'].encode()).hexdigest()[:10]}-{name}"
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        _run_command(state_path, "js_deep", unit, [_binary("sourcemapper"), "-url", item["url"], "-output", str(target)], timeout=300)
        files = sorted(str(p.relative_to(target)) for p in target.rglob("*") if p.is_file())
        if not files:
            continue
        rows.append({"identifier": item["identifier"], "kind": "sourcemap_sources", "bundle_url": item["bundle_url"], "value": item["url"], "count": len(files),
                     "files": [f for f in files if "node_modules" not in f][:40], "flags": ["sourcemap-sources-recovered"], "checked_at": _utcnow()})
        report = target.parent / f"{target.name}.gitleaks.json"
        if _binary("gitleaks"):
            try:
                _run_command(state_path, "js_deep", unit, [_binary("gitleaks"), "dir", "--no-banner", "--redact", "-f", "json", "-r", str(report), str(target)], timeout=300)
            except UnitFailure as failure:  # exit 1 = leaks found, which is the interesting case
                stop(state_path)
                if failure.retryable:
                    raise
            if report.exists():
                try:
                    rows += parse_gitleaks(json.loads(report.read_text(encoding="utf-8") or "[]"), item)
                except json.JSONDecodeError:
                    pass
    return UnitResult(rows)
