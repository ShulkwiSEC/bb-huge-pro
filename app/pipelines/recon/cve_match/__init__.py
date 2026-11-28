"""Stage 3 — CVE candidates from fingerprinted product versions (NVD), zero AI tokens.

Passive: reads NVD only, never contacts the target, so it is not policy-gated.
Slow on purpose (NVD limit: 5 requests / 30 s without NVD_API_KEY). One row per
(host, product, CVE) with the nuclei template path when one is installed.
"""

from __future__ import annotations

from pathlib import Path

from app.services import cve_match

from ...checkpoint.state import UnitFailure, UnitResult, _chunk_units, _utcnow
from ..liveness.handoff import own_rows, stop_check, web_targets

TOOLS: tuple[str, ...] = ()  # no binary: NVD over HTTPS


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    """One row per host: products from tech_fingerprint's merged tech (WhatWeb + httpx, every URL incl. alt-port web services).

    Liveness/port_scan httpx tech is unioned in as well, so a host WhatWeb could not reach still contributes what httpx saw."""
    seen: dict[str, dict] = {}
    for target in web_targets(run_dir, snapshot_guard):
        entry = seen.setdefault(target["identifier"], {"url": target["url"], "tech": []})
        entry["tech"] += [*target["tech"], target["server"] or ""]
    for row in own_rows(run_dir, "tech_fingerprint"):
        if row.get("identifier") in seen:  # live, in-scope hosts only (web_targets already guarded them)
            seen[row["identifier"]]["tech"] += [*(row.get("tech") or []), row.get("server") or ""]
    rows = []
    for identifier in sorted(seen):
        products = cve_match.parse_products(seen[identifier]["tech"], None)  # a Server header ('nginx/1.18.0') parses like a tech name
        if products:
            rows.append({"identifier": identifier, "url": seen[identifier]["url"], "products": products})
    return "inputs/cve_match.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["cve_match"], source="nvd")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    templates = cve_match.template_index()
    rows = []
    for item in items:
        for product in item["products"]:
            stop_check(state_path)
            try:
                hits = cve_match.match_version(product["vendor"], product["product"], product["version"], check=lambda: stop_check(state_path))
            except cve_match.NvdError as exc:
                raise UnitFailure(str(exc), retryable=True, retry_after=exc.retry_after) from exc
            for hit in hits:
                rows.append({
                    "identifier": item["identifier"], "url": item.get("url"), "product": product["name"], "version": product["version"],
                    **hit, "template": templates.get(hit["cve"]), "checked_at": _utcnow(),
                })
    return UnitResult(rows)
