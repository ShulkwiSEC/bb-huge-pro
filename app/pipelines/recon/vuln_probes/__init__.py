"""Stage — targeted probes on the parameterised URLs earlier stages collected (policy-gated like any injection test).

Nuclei templates miss parameter-driven bugs, so candidates are routed by parameter name and deduplicated by
(host, path, parameter names) first (one URL stands for hundreds of `?id=N` variants):

  dalfox    reflected-XSS check on every candidate; only dalfox-*verified* findings are kept
  redirect  open-redirect check on redirect-looking parameters (url/next/return/...): kept only when the
            Location header really points at the marker host
  cors      reflected-Origin check on each candidate's host root and on its first real endpoint: kept when the marker Origin is echoed back

Candidates come from this run only: param_mining (Arjun rows get their parameters appended as a query), historical_urls with a query,
api_discovery and js_endpoints URLs with a query, all restricted to hosts liveness reports live and rebased onto the live scheme/port.

No SQL injection or credential tooling runs automatically: those stay a deliberate, manual call per target.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

from ...checkpoint.state import UnitFailure, UnitResult, _binary, _run_command, _utcnow
from .._common import dedup_urls, fetch, jsonl, rate_of, source_units
from ..param_mining.handoff import archive_url, balanced, keep_live, live_bases, own_rows, stop

TOOLS = ("dalfox",)
SOURCES = ("redirect", "cors", "dalfox")  # cheap request-only probes first: a slow dalfox phase must not hold them back
REDIRECT_PARAMS = {"url", "next", "redirect", "redirect_url", "redirect_uri", "return", "returnurl", "return_url", "continue", "dest", "destination", "go", "goto", "target", "to", "r", "u", "callback"}
MARKER_HOST = "bb-redirect-check.example.org"
MARKER_ORIGIN = "https://bb-cors-check.example.org"


def _with_params(row: dict) -> str | None:
    """A param_mining row's URL; Arjun rows carry names in `params` and a bare URL, so build `?a=1&b=1` for them (GET only)."""
    url = (row.get("url") or "").replace("FUZZ", "1")  # ParamSpider's FUZZ placeholder becomes a benign value
    if url and "?" not in url and row.get("params") and (row.get("method") or "GET").upper() == "GET":
        url += "?" + urlencode([(name, "1") for name in row["params"][:10]])
    return url if "?" in url else None  # nothing to inject into


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    live = live_bases(run_dir)
    urls = [u for r in own_rows(run_dir, "param_mining") if (u := _with_params(r))]
    urls += [u for r in own_rows(run_dir, "historical_urls") if "?" in (r.get("path") or "") and (u := archive_url(r, live))]
    urls += [r[key] for stage, key in (("api_discovery", "url"), ("js_endpoints", "value")) for r in own_rows(run_dir, stage) if "?" in str(r.get(key) or "") and str(r[key]).startswith("http")]
    cap = int(os.environ.get("BB_PROBE_MAX_URLS", "150"))
    kept = [u for u in dedup_urls(urls, cap * 20) if urlparse(u).hostname and keep_live(u, live) and snapshot_guard.allows(urlparse(u).hostname)]
    rows = [{"identifier": urlparse(u).hostname.lower(), "url": u} for u in balanced(kept, lambda u: urlparse(u).hostname.lower(), cap)]
    return "inputs/vuln_probes.jsonl", rows, source_units(rows, state["chunk_sizes"]["vuln_probes"], list(SOURCES)) if rows else []


def redirect_candidates(url: str) -> list[tuple[str, str]]:
    parsed = urlparse(url)
    pairs = parse_qsl(parsed.query, keep_blank_values=True)
    out = []
    for index, (name, _) in enumerate(pairs):
        if name.lower() in REDIRECT_PARAMS:
            mutated = [(n, f"https://{MARKER_HOST}/x" if i == index else v) for i, (n, v) in enumerate(pairs)]
            out.append((name, parsed._replace(query=urlencode(mutated)).geturl()))
    return out


def parse_dalfox(lines: list[str], item: dict) -> list[dict]:
    rows = []
    for data in jsonl(lines):
        if str(data.get("type", "")).upper() not in {"V", "VERIFIED"}:
            continue
        rows.append({"identifier": item["identifier"], "kind": "xss", "url": item["url"], "param": data.get("param"), "payload": data.get("payload"),
                     "poc": data.get("data") or data.get("poc"), "severity": data.get("severity") or "medium", "flags": ["xss-verified"], "checked_at": _utcnow()})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    rate = rate_of(state_path, "vuln_probes", 3)
    source, rows, now = unit["source"], [], _utcnow()
    if source == "dalfox":
        with tempfile.TemporaryDirectory(prefix="bbh-") as temp:
            for item in items:
                out = Path(temp) / "dalfox.jsonl"
                try:
                    _run_command(state_path, "vuln_probes", unit, [_binary("dalfox"), "url", item["url"], "--silence", "--skip-bav", "--format", "jsonl", "-o", str(out),
                                                                   "-w", "1", "--delay", str(max(int(1000 / rate), 1)), "--timeout", "10"], timeout=300)
                except UnitFailure as failure:
                    stop(state_path)  # a kill is not a skippable per-URL failure
                    if failure.retryable:
                        raise
                if out.exists():
                    rows += parse_dalfox(out.read_text(encoding="utf-8", errors="replace").splitlines(), item)
                    out.unlink()
        return UnitResult(rows)
    seen_hosts: set[str] = set()
    for item in items:
        if source == "redirect":
            for name, url in redirect_candidates(item["url"]):
                stop(state_path)
                time.sleep(1 / rate)
                answer = fetch(url, follow=False)
                if answer and 300 <= answer[0] < 400 and urlparse(answer[1].get("location", "")).hostname == MARKER_HOST:
                    rows.append({"identifier": item["identifier"], "kind": "open_redirect", "url": item["url"], "param": name, "evidence": answer[1]["location"],
                                 "flags": ["open-redirect"], "checked_at": now})
        else:
            parsed = urlparse(item["url"])
            if parsed.netloc in seen_hosts:
                continue
            seen_hosts.add(parsed.netloc)
            base = f"{parsed.scheme}://{parsed.netloc}"
            for url in dict.fromkeys([f"{base}/", f"{base}{parsed.path}" if parsed.path not in {"", "/"} else f"{base}/"]):  # the host root and the real endpoint
                stop(state_path)
                time.sleep(1 / rate)
                answer = fetch(url, headers={"Origin": MARKER_ORIGIN}, follow=False)
                if answer and answer[1].get("access-control-allow-origin") == MARKER_ORIGIN:
                    creds = answer[1].get("access-control-allow-credentials", "").lower() == "true"
                    rows.append({"identifier": item["identifier"], "kind": "cors", "url": url, "credentials": creds,
                                 "evidence": f"ACAO={MARKER_ORIGIN} ACAC={creds}", "flags": ["cors-reflect" + ("-credentials" if creds else "")], "checked_at": now})
    return UnitResult(rows)
