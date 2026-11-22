"""Which CVEs have a runnable PoC in github.com/fankh/vulnerability-poc.

One repo tree listing (5000+ CVE folders, `<year>/<CVE-ID>/poc.py` +
README), disk-cached like cve_match.py's NVD cache so every CVE chip on
the asset page doesn't cost a network round-trip. The index only proves
a folder exists — poc_url_for() builds the link from the id's own year,
same scheme the repo uses, so a false positive would require the repo
renaming its layout, not a wrong guess per CVE.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

REPO = "fankh/vulnerability-poc"
TREE_API = f"https://api.github.com/repos/{REPO}/git/trees/main"
REPO_TREE_URL = f"https://github.com/{REPO}/tree/main/{{year}}/{{cve}}"
CACHE_DIR = Path(__file__).resolve().parents[2] / "instance" / "cve_cache"
CACHE_PATH = CACHE_DIR / "poc_index.json"
CACHE_TTL = 7 * 24 * 60 * 60  # the repo's CVE coverage doesn't churn daily

_CVE_RE = re.compile(r"^CVE-(\d{4})-\d+$", re.I)


def _fetch_index() -> set[str]:
    """Every CVE-id folder in the repo, found by walking its year directories
    (the API's `recursive=1` tree for this repo is large enough to 404/timeout,
    one request per year directory stays small and cacheable)."""
    headers = {"User-Agent": "bb-huge-poc-index/1.0", "Accept": "application/vnd.github+json"}
    root = requests.get(TREE_API, headers=headers, timeout=30)
    root.raise_for_status()
    year_shas = [e["sha"] for e in root.json().get("tree", []) if e["type"] == "tree" and e["path"].isdigit()]
    found: set[str] = set()
    for sha in year_shas:
        resp = requests.get(f"https://api.github.com/repos/{REPO}/git/trees/{sha}", headers=headers, timeout=30)
        if resp.status_code != 200:
            continue
        found.update(e["path"] for e in resp.json().get("tree", []) if e["type"] == "tree" and _CVE_RE.match(e["path"]))
    return found


def load_index(*, cache_path: Path | None = None, now: float | None = None, force: bool = False) -> set[str]:
    """The cached CVE-id set, refetched when the cache is missing/stale/forced."""
    cache_path = Path(cache_path or CACHE_PATH)
    clock = now if now is not None else time.time()
    if not force:
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if clock - cached["fetched_at"] < CACHE_TTL:
                return set(cached["cves"])
        except (OSError, ValueError, KeyError):
            pass
    try:
        cves = _fetch_index()
    except requests.RequestException:
        # Network/rate-limit hiccup: serve the stale cache rather than nothing.
        try:
            return set(json.loads(cache_path.read_text(encoding="utf-8"))["cves"])
        except (OSError, ValueError, KeyError):
            return set()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps({"fetched_at": clock, "cves": sorted(cves)}), encoding="utf-8")
    return cves


def poc_url_for(cve: str, *, index: set[str] | None = None) -> str | None:
    """The repo URL for this CVE's PoC folder, or None when it isn't covered."""
    cve_id = str(cve or "").strip().upper()
    match = _CVE_RE.match(cve_id)
    if not match:
        return None
    cves = index if index is not None else load_index()
    if cve_id not in cves:
        return None
    return REPO_TREE_URL.format(year=match.group(1), cve=cve_id)


def demo() -> None:
    """ponytail: smallest runnable check — not a test suite. Hits the network once."""
    index = load_index()
    assert isinstance(index, set) and index, "expected a non-empty cached/fetched CVE index"
    assert "CVE-2021-44228" in index, "Log4Shell should be in this repo's index"
    assert poc_url_for("CVE-2021-44228", index=index) == "https://github.com/fankh/vulnerability-poc/tree/main/2021/CVE-2021-44228"
    assert poc_url_for("CVE-1999-0000000-not-real", index=index) is None
    assert poc_url_for("", index=index) is None
    print(f"poc_index: ok ({len(index)} CVEs cached)")


if __name__ == "__main__":
    demo()
