"""Version-exact CVE matching from fingerprinted products (NVD, zero AI tokens).

Precision over recall: a CVE is reported only when the product is in the CPE map,
the observed version is a plain dotted number, and that version falls inside a
vulnerable `cpeMatch` range NVD publishes for the product. No version = no match.
This never touches the target; it only reads NVD, slowly, and caches on disk.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import time
from pathlib import Path

import requests

NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
NVD_DETAIL_URL = "https://nvd.nist.gov/vuln/detail/{}"
CACHE_DIR = Path(__file__).resolve().parents[2] / "instance" / "cve_cache"
CACHE_TTL = 24 * 60 * 60
MIN_SCORE = 7.0  # HIGH and CRITICAL only, same bar as the manual lookup button

# fingerprint name (lowercase) -> NVD (vendor, product). Deliberately small and exact:
# a wrong vendor silently yields zero or wrong CVEs. Extend by checking NVD's own CPE names.
CPE_MAP = {
    "nginx": ("f5", "nginx"),
    "apache": ("apache", "http_server"), "apache http server": ("apache", "http_server"), "apache httpd": ("apache", "http_server"),
    "apache tomcat": ("apache", "tomcat"), "tomcat": ("apache", "tomcat"),
    "php": ("php", "php"),
    "openssl": ("openssl", "openssl"),
    "microsoft-iis": ("microsoft", "internet_information_services"), "iis": ("microsoft", "internet_information_services"),
    "microsoft iis": ("microsoft", "internet_information_services"),
    "openssh": ("openbsd", "openssh"),
    "wordpress": ("wordpress", "wordpress"),
    "drupal": ("drupal", "drupal"),
    "jquery": ("jquery", "jquery"),
    "jenkins": ("jenkins", "jenkins"),
    "grafana": ("grafana", "grafana"),
    "gitlab": ("gitlab", "gitlab"),
    "confluence": ("atlassian", "confluence_server"), "jira": ("atlassian", "jira_server"),
    "spring framework": ("vmware", "spring_framework"),
    "lighttpd": ("lighttpd", "lighttpd"),
    "haproxy": ("haproxy", "haproxy"),
    "varnish": ("varnish-cache", "varnish_cache"),
    "node.js": ("nodejs", "node.js"),
    "laravel": ("laravel", "laravel"),
    "magento": ("magento", "magento"),
    "phpmyadmin": ("phpmyadmin", "phpmyadmin"),
    "exim": ("exim", "exim"),
    "proftpd": ("proftpd", "proftpd"),
}
_VERSION = re.compile(r"^\d+(?:\.\d+){1,3}$")
_NAME_VERSION = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 ._+-]*?)\s*[:/ ]\s*v?(\d+(?:\.\d+){1,3})\b")


class NvdError(RuntimeError):
    """NVD unreachable, throttled or malformed: the caller must retry, never record 'no CVEs'."""

    def __init__(self, message: str, *, retry_after: int = 60):
        super().__init__(message)
        self.retry_after = retry_after


def parse_products(tech: list[str] | None, server: str | None) -> list[dict]:
    """Unique {name, vendor, product, version} from httpx tech ('Nginx:1.18.0') and the Server header."""
    found: dict[tuple, dict] = {}
    for raw in [*(tech or []), server or ""]:
        match = _NAME_VERSION.match(raw or "")
        if not match:
            continue
        name, version = match.group(1).strip().lower(), match.group(2)
        mapped = CPE_MAP.get(name)
        if mapped and _VERSION.match(version):
            found[(mapped, version)] = {"name": name, "vendor": mapped[0], "product": mapped[1], "version": version}
    return sorted(found.values(), key=lambda item: (item["product"], item["version"]))


def _key(version: str) -> tuple[int, ...] | None:
    return tuple(int(part) for part in version.split(".")) if _VERSION.match(version or "") else None


def _cmp(a: tuple[int, ...], b: tuple[int, ...]) -> int:
    width = max(len(a), len(b))
    a, b = a + (0,) * (width - len(a)), b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def version_in_match(version: str, match: dict) -> bool:
    """True when `version` is covered by one NVD cpeMatch entry (exact version or start/end range)."""
    observed = _key(version)
    if observed is None or not match.get("vulnerable", True):
        return False
    start_in, start_ex = match.get("versionStartIncluding"), match.get("versionStartExcluding")
    end_in, end_ex = match.get("versionEndIncluding"), match.get("versionEndExcluding")
    if not any((start_in, start_ex, end_in, end_ex)):
        pinned = (match.get("criteria") or "").split(":")
        listed = _key(pinned[5]) if len(pinned) > 5 else None  # '*' / '-' / non-numeric => not a pinned version
        return listed is not None and _cmp(observed, listed) == 0
    for bound, ok in ((start_in, lambda c: c >= 0), (start_ex, lambda c: c > 0), (end_in, lambda c: c <= 0), (end_ex, lambda c: c < 0)):
        if bound:
            parsed = _key(bound)
            if parsed is None or not ok(_cmp(observed, parsed)):  # unparsable bound (e.g. 'r22'): refuse to guess
                return False
    return True


def _score(cve: dict) -> tuple[float, str]:
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV40", "cvssMetricV2"):
        for metric in (cve.get("metrics") or {}).get(key) or []:
            data = metric.get("cvssData") or {}
            try:
                return float(data.get("baseScore") or 0), str(data.get("baseSeverity") or metric.get("baseSeverity") or "UNKNOWN").upper()
            except (TypeError, ValueError):
                continue
    return 0.0, "UNKNOWN"


def _summary(cve: dict) -> str:
    return next((item["value"].strip() for item in cve.get("descriptions") or [] if item.get("lang") == "en" and item.get("value")), "")[:220]


def _trim(vuln: dict, vendor: str, product: str) -> dict | None:
    """Keep only what matching needs: id, score, summary and this product's cpeMatch entries."""
    cve = vuln.get("cve") or {}
    prefix = f"cpe:2.3:a:{vendor}:{product}:"
    matches = [
        {k: m[k] for k in ("vulnerable", "criteria", "versionStartIncluding", "versionStartExcluding", "versionEndIncluding", "versionEndExcluding") if k in m}
        for config in cve.get("configurations") or [] for node in config.get("nodes") or [] for m in node.get("cpeMatch") or []
        if (m.get("criteria") or "").lower().startswith(prefix)
    ]
    score, severity = _score(cve)
    if not cve.get("id") or not matches or score < MIN_SCORE:
        return None
    return {"id": cve["id"], "score": score, "severity": severity, "summary": _summary(cve), "published": cve.get("published", ""), "matches": matches}


def _delay() -> float:
    return 0.7 if os.environ.get("NVD_API_KEY") else 6.5  # NVD allows 5 requests / 30 s without a key


def _pace(cache_dir: Path, check=None) -> None:
    """Block until NVD's request spacing is honoured. The last-call time lives in a flock'd file, so parallel pipelines share ONE budget;
    the wait is sliced so `check` (the stage's kill/pause poll) runs about once a second."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    with open(cache_dir / ".nvd_pace", "a+") as pace:
        fcntl.flock(pace, fcntl.LOCK_EX)
        pace.seek(0)
        try:
            last = float(pace.read() or 0)
        except ValueError:
            last = 0.0
        wait = _delay() - (time.time() - last)
        while wait > 0:
            if check:
                check()
            time.sleep(min(wait, 1.0))
            wait -= 1.0
        pace.seek(0)
        pace.truncate()
        pace.write(str(time.time()))


def fetch_product(vendor: str, product: str, *, cache_dir: Path | None = None, now: float | None = None, check=None) -> list[dict]:
    """All HIGH/CRITICAL CVEs NVD lists for vendor:product (trimmed), cached on disk for 24 h. `check()` is called between NVD requests."""
    cache_dir = Path(cache_dir or CACHE_DIR)
    path = cache_dir / f"{re.sub(r'[^a-z0-9_.-]', '_', f'{vendor}_{product}'.lower())}.json"
    clock = now if now is not None else time.time()
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if clock - cached["fetched_at"] < CACHE_TTL:
            return cached["cves"]
    except (OSError, ValueError, KeyError):
        pass
    headers = {"User-Agent": "bb-huge-cve-match/1.0", **({"apiKey": os.environ["NVD_API_KEY"]} if os.environ.get("NVD_API_KEY") else {})}
    kept: list[dict] = []
    start = 0
    while True:
        _pace(cache_dir, check)
        if check:
            check()
        try:
            response = requests.get(NVD_API_URL, headers=headers, timeout=60, params={
                "virtualMatchString": f"cpe:2.3:a:{vendor}:{product}:*:*:*:*:*:*:*:*", "resultsPerPage": 2000, "startIndex": start})
        except requests.RequestException as exc:
            raise NvdError(f"NVD unreachable: {exc}") from exc
        if response.status_code in (403, 429, 503):
            raise NvdError(f"NVD throttled (HTTP {response.status_code})", retry_after=int(response.headers.get("Retry-After", "60") or 60))
        if response.status_code >= 400:
            raise NvdError(f"NVD HTTP {response.status_code}")
        try:
            data = response.json()
            vulns, total = data["vulnerabilities"], int(data["totalResults"])
        except (ValueError, KeyError, TypeError) as exc:
            raise NvdError("NVD returned an unexpected payload") from exc
        kept += [item for item in (_trim(v, vendor, product) for v in vulns) if item]
        start += len(vulns)
        if not vulns or start >= total:
            break
    cache_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": clock, "cves": kept}), encoding="utf-8")
    return kept


def match_version(vendor: str, product: str, version: str, *, cache_dir: Path | None = None, check=None) -> list[dict]:
    """CVEs whose published vulnerable ranges for vendor:product cover exactly this version, worst first."""
    hits = []
    for cve in fetch_product(vendor, product, cache_dir=cache_dir, check=check):
        if any(version_in_match(version, m) for m in cve["matches"]
               if (m.get("criteria") or "").lower().startswith(f"cpe:2.3:a:{vendor}:{product}:")):
            hits.append({"cve": cve["id"], "severity": cve["severity"], "score": cve["score"], "summary": cve["summary"],
                         "published": cve["published"], "nvd_url": NVD_DETAIL_URL.format(cve["id"])})
    return sorted(hits, key=lambda hit: (-hit["score"], hit["cve"]))


def template_index(root: str | Path | None = None) -> dict[str, str]:
    """{'CVE-2021-23017': '/path/to/CVE-2021-23017.yaml'} for the installed nuclei templates."""
    candidates = [root, os.environ.get("NUCLEI_TEMPLATES"), Path.home() / ".local" / "nuclei-templates", Path.home() / "nuclei-templates"]
    base = next((Path(c) for c in candidates if c and Path(c).is_dir()), None)
    return {path.stem.upper(): str(path) for path in base.glob("http/cves/*/CVE-*.yaml")} if base else {}
