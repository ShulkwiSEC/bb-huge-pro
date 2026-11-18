"""Stage 3 — CVE candidates from fingerprinted product versions (NVD), zero AI tokens.

Passive: reads NVD only, never contacts the target, so it is not policy-gated.
Slow on purpose (NVD limit: 5 requests / 30 s without NVD_API_KEY). One row per
(host, product, CVE) with the nuclei template path when one is installed.
"""

from __future__ import annotations

from pathlib import Path

from app.services import cve_match

from ...checkpoint.state import OUTPUT_FILES, UnitFailure, UnitResult, _chunk_units, _read_snapshot, _utcnow

TOOLS: tuple[str, ...] = ()  # no binary: NVD over HTTPS


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    path = run_dir / OUTPUT_FILES["liveness"]
    liveness = _read_snapshot(run_dir, OUTPUT_FILES["liveness"]) if path.exists() else []
    # WhatWeb (stage tech_fingerprint) often names versions httpx did not; judge each host on both
    whatweb_path = run_dir / OUTPUT_FILES["tech_fingerprint"]
    extra = {r["identifier"]: r for r in (_read_snapshot(run_dir, OUTPUT_FILES["tech_fingerprint"]) if whatweb_path.exists() else []) if isinstance(r, dict)}
    rows = []
    for row in sorted((r for r in liveness if isinstance(r, dict) and r.get("live", True)), key=lambda r: r.get("identifier", "")):
        more = extra.get(row.get("identifier"), {})
        products = cve_match.parse_products([*(row.get("tech") or []), *(more.get("tech") or [])], row.get("server") or more.get("server"))
        if products and snapshot_guard.allows(row["identifier"]):
            rows.append({"identifier": row["identifier"], "url": row.get("url"), "products": products})
    return "inputs/cve_match.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["cve_match"], source="nvd")


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    templates = cve_match.template_index()
    rows = []
    for item in items:
        for product in item["products"]:
            try:
                hits = cve_match.match_version(product["vendor"], product["product"], product["version"])
            except cve_match.NvdError as exc:
                raise UnitFailure(str(exc), retryable=True, retry_after=exc.retry_after) from exc
            for hit in hits:
                rows.append({
                    "identifier": item["identifier"], "url": item.get("url"), "product": product["name"], "version": product["version"],
                    **hit, "template": templates.get(hit["cve"]), "checked_at": _utcnow(),
                })
    return UnitResult(rows)
