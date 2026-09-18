"""Smart Tips: pattern-match the agent-facing recon mirror files into concrete,
policy-gated "recommended next actions". A short fixed list of detectors, not
a rule engine — grow this list only when a new pattern is as cheap as these.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_API_ROUTE_RE = re.compile(r"^/api/", re.IGNORECASE)
_SSRF_PARAM_RE = re.compile(r"[?&](?:url|redirect)=", re.IGNORECASE)


def _rows(path: Path):
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            yield json.loads(line)


def _gate(policy: dict | None, category: str, automated_text: str, manual_text: str) -> str:
    """Fail closed like the scope guard: no stored policy at all, or the
    category is explicitly prohibited, both fall back to the manual-
    equivalent phrasing instead of naming an automated tool."""
    if not policy:
        return manual_text
    if category in (policy.get("prohibited_testing_methods") or []):
        return manual_text
    return automated_text


def generate_tips(recon_dir: Path, policy: dict | None) -> list[dict]:
    """Parse the six agent recon mirror files under recon_dir and return
    Smart Tips as [{"category", "source", "matches", "tip"}, ...]. Every tip
    is gated against policy["prohibited_testing_methods"] — never dropped,
    only reworded to a manual equivalent when the automated variant is banned.
    """
    tips = []

    api_paths = sorted({
        row["path"] for row in _rows(recon_dir / "js_miner" / "endpoints.jsonl")
        if row.get("path") and _API_ROUTE_RE.match(row["path"])
    })
    if api_paths:
        segments = api_paths[0].split("/")
        base_path = "/" + "/".join(segments[1:3]) if len(segments) > 2 else "/api"
        tips.append({
            "category": "content_discovery",
            "source": "js_miner/endpoints.jsonl",
            "matches": api_paths[:5],
            "tip": _gate(
                policy, "automated_scanners",
                f"API route(s) identified ({', '.join(api_paths[:3])}). Use ffuf with "
                f"SecLists/Discovery/Web-Content/api/api-seen-in-wild.txt against {base_path}.",
                f"API route(s) identified ({', '.join(api_paths[:3])}). This program prohibits "
                "automated scanners: manually probe a small curated set of likely sibling paths "
                f"one at a time with curl/browser against {base_path}, respecting rate limits.",
            ),
        })

    ssrf_paths = sorted({
        row["path"] for row in _rows(recon_dir / "historical" / "urls.jsonl")
        if row.get("path") and _SSRF_PARAM_RE.search(row["path"])
    })
    if ssrf_paths:
        tips.append({
            "category": "ssrf_open_redirect",
            "source": "historical/urls.jsonl",
            "matches": ssrf_paths[:5],
            "tip": _gate(
                policy, "automated_scanners",
                f"Potential SSRF/open-redirect parameter in historical URLs ({ssrf_paths[0]}). "
                "Sweep it with an automated fuzzer (ffuf/wfuzz) and an SSRF payload list "
                "targeting internal metadata services (e.g. 169.254.169.254).",
                f"Potential SSRF/open-redirect parameter in historical URLs ({ssrf_paths[0]}). "
                "This program prohibits automated scanners: manually test a curated set of "
                "payloads one request at a time, targeting internal metadata services "
                "(e.g. 169.254.169.254), respecting rate limits.",
            ),
        })

    secret_rows = list(_rows(recon_dir / "js_miner" / "secrets.jsonl"))
    if secret_rows:
        row = secret_rows[0]
        tips.append({
            "category": "exposed_secret",
            "source": "js_miner/secrets.jsonl",
            "matches": [row.get("pattern")],
            "tip": _gate(
                policy, "automated_scanners",
                f"Candidate secret ({row.get('pattern')}) found in {row.get('bundle_url')}. "
                "Verify liveness in bulk with an automated key-checker (e.g. trufflehog "
                "--only-verified or a keyhacks script).",
                f"Candidate secret ({row.get('pattern')}) found in {row.get('bundle_url')}. "
                "This program prohibits automated scanners: manually verify liveness with one "
                "read-only request, never a bulk automated key-checker.",
            ),
        })

    misconfig_rows = list(_rows(recon_dir / "misconfigs" / "cloud_assets.jsonl"))
    if misconfig_rows:
        row = misconfig_rows[0]
        tips.append({
            "category": "cloud_misconfig",
            "source": "misconfigs/cloud_assets.jsonl",
            "matches": [row.get("template-id")],
            "tip": _gate(
                policy, "automated_scanners",
                f"Config-exposure scan flagged {row.get('template-id')} on {row.get('host')}. "
                "Rerun the full template set for confirmation and coverage.",
                f"Config-exposure scan flagged {row.get('template-id')} on {row.get('host')}. "
                "This program prohibits automated scanners: manually confirm with one read-only "
                "request, do not rerun bulk scanners.",
            ),
        })

    return tips
