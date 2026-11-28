"""Stage 5 — misconfig/CVE template scanning (nuclei), exactly one pass, zero AI tokens.

Output is a raw lead list (`.opencode/rules/scriptkid.md`): the pipeline never
promotes these rows into Observation/Hypothesis/Finding records itself, and
never auto-escalates scan intensity on a rerun
(`.opencode/agent-memory/lead-orchestrator/feedback_recon_agent_scan_intensity.md`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from ...checkpoint.state import UnitResult, _binary, _chunk_units, _run_command, load_state
from ..param_mining.handoff import own_rows, stop

TOOLS = ("nuclei",)


def build_input(state: dict, run_dir: Path, snapshot_guard) -> tuple[str, list, list[dict]]:
    """Live in-scope hosts only. No liveness (or none live) means nothing to scan: the apex is never probed on a guess."""
    tech: dict[str, list] = {}  # WhatWeb's view widens the tag set; tech rows are per (host, url), so merge them
    for r in own_rows(run_dir, "tech_fingerprint"):
        tech.setdefault(r.get("identifier"), []).extend(r.get("tech") or [])
    by_host: dict[str, dict] = {}
    for row in sorted(own_rows(run_dir, "liveness"), key=lambda r: r.get("identifier", "")):
        if row.get("live", True) and row.get("url") and snapshot_guard.allows(row.get("identifier", "")):
            by_host.setdefault(row["identifier"], {**row, "tech": [*(row.get("tech") or []), *tech.get(row["identifier"], [])]})
    rows = list(by_host.values())
    return "inputs/misconfig_scan.jsonl", rows, _chunk_units(rows, state["chunk_sizes"]["misconfig_scan"])


BASE_TAGS = ("exposure", "misconfig", "default-login")  # takeovers belong to the takeover_scan stage
_TAG_OK = re.compile(r"^[a-z0-9][a-z0-9._-]{1,30}$")


def tags_for(items: list) -> list[str]:
    """Focus nuclei on what is actually there: a few generic classes plus the products fingerprinted on these hosts."""
    products = {re.split(r"[:/ ]", str(tech).lower())[0] for item in items for tech in (item.get("tech") or []) if isinstance(item, dict)}
    return [*BASE_TAGS, *sorted(tag for tag in products if _TAG_OK.match(tag) and tag not in BASE_TAGS)[:15]]


def parse_nuclei(lines: list[str], items: list) -> list[dict | str]:
    """Nuclei -jsonl lines as dict rows with an `identifier` (the host the finding is about) so the executor's scope filter can judge them.
    The tool's own fields (template-id, host, matched-at, info) stay as they are and the raw line rides along in `raw`."""
    known = {str(i.get("identifier", "")).lower() for i in items}
    rows: list[dict | str] = []
    for line in lines:
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            data = None
        if not isinstance(data, dict):
            rows.append(line)  # tool chatter that is not a finding: kept raw, as before
            continue
        for value in (data.get("matched-at"), data.get("host"), data.get("url")):
            text = str(value or "")
            host = (urlparse(text if "://" in text else f"//{text}").hostname or "").lower()
            if host:
                break
        else:
            host = ""
        if not host and len(known) == 1:
            host = next(iter(known))  # no host in the hit at all: it can only be about the one host scanned
        rows.append({**data, "identifier": host, "raw": line})
    return rows


def execute(state_path: Path, unit: dict, items: list) -> UnitResult:
    stop(state_path)
    targets = [item.get("url") or f"https://{item['identifier']}" for item in items]
    rate = int((load_state(state_path).get("policy", {}).get("misconfig_scan") or {}).get("rate") or 10)
    lines = _run_command(
        state_path, "misconfig_scan", unit,
        [_binary("nuclei"), "-jsonl", "-silent", "-duc", "-ni", "-severity", "critical,high,medium", "-tags", ",".join(tags_for(items)),
         "-c", "5", "-rl", str(max(rate, 1)), "-timeout", "10", "-retries", "1"],
        input_text="\n".join(targets) + "\n", timeout=max(1800, 120 * len(targets)),
    )
    return UnitResult(parse_nuclei(lines, items))
