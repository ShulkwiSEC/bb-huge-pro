"""Per-CVE CWE lookup from the official CVE Project mirror (CVE JSON 5 records).

No API key, no rate limit (raw.githubusercontent.com git blobs), one predictable
path per CVE: cves/{year}/{num // 1000}xxx/CVE-{year}-{num}.json — fetched
directly, never cloned (the repo itself is 3+ GB). Disk-cached per CVE like
cve_match.py/poc_index.py; a published CVE's CWE assignment rarely changes.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

RAW_URL = "https://raw.githubusercontent.com/CVEProject/cvelistV5/main/cves/{year}/{bucket}xxx/{cve}.json"
CACHE_DIR = Path(__file__).resolve().parents[2] / "instance" / "cve_cache" / "cvelist"
CACHE_TTL = 30 * 24 * 60 * 60

_CVE_RE = re.compile(r"^CVE-(\d{4})-(\d+)$", re.I)
_CWE_RE = re.compile(r"^CWE-\d+$", re.I)


def _record_url(cve_id: str) -> str | None:
    match = _CVE_RE.match(cve_id)
    if not match:
        return None
    year, num = match.group(1), int(match.group(2))
    return RAW_URL.format(year=year, bucket=num // 1000, cve=cve_id.upper())


def _first_cwe(record: dict) -> str | None:
    """First concrete CWE id across CNA then ADP containers (first-assigned wins;
    "NVD-CWE-Other"/"NVD-CWE-noinfo" placeholders don't count as concrete)."""
    containers = record.get("containers") or {}
    for container in (containers.get("cna") or {}, *(containers.get("adp") or [])):
        for problem_type in container.get("problemTypes") or []:
            for desc in problem_type.get("descriptions") or []:
                cwe_id = desc.get("cweId")
                if cwe_id and _CWE_RE.match(cwe_id):
                    return cwe_id.upper()
    return None


def cwe_for(cve_id: str, *, cache_dir: Path | None = None, now: float | None = None) -> str | None:
    """The CVE's assigned CWE id (e.g. "CWE-502"), or None if unassigned/unreachable."""
    cve_id = str(cve_id or "").strip().upper()
    url = _record_url(cve_id)
    if not url:
        return None
    cache_dir = Path(cache_dir or CACHE_DIR)
    path = cache_dir / f"{cve_id}.json"
    clock = now if now is not None else time.time()
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if clock - cached["fetched_at"] < CACHE_TTL:
            return cached["cwe"]
    except (OSError, ValueError, KeyError):
        pass
    try:
        response = requests.get(url, timeout=15)
        cwe = _first_cwe(response.json()) if response.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None  # network/parse hiccup: no cache write, retry next call
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": clock, "cwe": cwe}), encoding="utf-8")
    return cwe


def demo() -> None:
    """ponytail: smallest runnable check — not a test suite. Hits the network."""
    assert cwe_for("not-a-cve") is None
    assert cwe_for("") is None
    cwe = cwe_for("CVE-2021-44228")
    assert cwe == "CWE-502", cwe  # Log4Shell: deserialization of untrusted data
    print(f"cvelist: ok (CVE-2021-44228 -> {cwe})")


if __name__ == "__main__":
    demo()
