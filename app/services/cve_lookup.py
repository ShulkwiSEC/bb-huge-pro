import os
import re
import time

import requests

from .poc_index import poc_url_for
from .cvelist import cwe_for

NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
NVD_DETAIL_URL = "https://nvd.nist.gov/vuln/detail/{}"
_CACHE_TTL = 6 * 60 * 60
_QUERY_CACHE = {}

_GENERIC_TECHS = {
    "javascript", "jquery", "bootstrap", "react", "vue.js", "vue", "next.js",
    "nuxt.js", "tailwind css", "google analytics", "cloudflare", "hsts",
    "http/2", "httpapi", "open graph", "webpack", "core-js",
}

_ALIASES = {
    "apache": "apache http server",
    "apache httpd": "apache http server",
    "microsoft iis": "microsoft internet information services",
    "iis": "microsoft internet information services",
    "jira": "atlassian jira",
    "confluence": "atlassian confluence",
    "citrix": "citrix adc",
}

_VERSION_RE = re.compile(r"\b\d+(?:\.\d+){1,4}(?:[-._a-z0-9]+)?\b", re.I)
_STRIP_RE = re.compile(r"[\(\)\[\],;]+")


def _clean_tech_label(raw):
    clean = _STRIP_RE.sub(" ", str(raw or "").strip())
    return re.sub(r"\s+", " ", clean).strip()


def build_cve_queries(tech):
    clean = _clean_tech_label(tech)
    lowered = clean.lower()
    if not clean or lowered in _GENERIC_TECHS:
        return []

    version_match = _VERSION_RE.search(clean)
    version = version_match.group(0) if version_match else ""
    base = clean
    if version:
        base = (clean[: version_match.start()] + clean[version_match.end():]).strip(" -_/")
    base = re.sub(r"\s+", " ", base).strip()
    lowered_base = base.lower()
    if not lowered_base or lowered_base in _GENERIC_TECHS:
        return []

    alias = _ALIASES.get(lowered_base, base)
    queries = []
    if version:
        queries.append(f"{alias} {version}")
    queries.append(alias)
    return list(dict.fromkeys(q for q in queries if q.strip()))


def _extract_cvss(cve):
    metrics = cve.get("metrics") or {}
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries = metrics.get(key) or []
        if not entries:
            continue
        metric = entries[0] or {}
        cvss = metric.get("cvssData") or {}
        score = cvss.get("baseScore") or metric.get("baseScore") or 0.0
        severity = cvss.get("baseSeverity") or metric.get("baseSeverity") or "UNKNOWN"
        vector = cvss.get("vectorString") or ""
        try:
            score = float(score)
        except Exception:
            score = 0.0
        return score, str(severity).upper(), vector
    return 0.0, "UNKNOWN", ""


def _description(cve):
    for item in cve.get("descriptions") or []:
        if item.get("lang") == "en" and item.get("value"):
            return item["value"].strip()
    return ""


def _cpe_blob(cve):
    parts = []
    for config in cve.get("configurations") or []:
        for node in config.get("nodes") or []:
            for match in node.get("cpeMatch") or []:
                uri = match.get("criteria") or ""
                if uri:
                    parts.append(uri.lower())
    return " ".join(parts)


def _product_match(query, cve):
    desc = _description(cve).lower()
    cpes = _cpe_blob(cve)
    tokens = [t for t in re.split(r"[^a-z0-9]+", query.lower()) if len(t) > 2 and t not in {"http", "server", "services"}]
    if not tokens:
        return True
    haystack = f"{desc} {cpes}"
    return any(token in haystack for token in tokens)


def normalize_cve_entry(vuln, tech, query):
    cve = vuln.get("cve") or {}
    cve_id = cve.get("id") or ""
    if not cve_id:
        return None
    if not _product_match(query, cve):
        return None

    score, severity, vector = _extract_cvss(cve)
    if score < 7.0 and severity not in {"HIGH", "CRITICAL"}:
        return None

    return {
        "id": cve_id,
        "severity": severity,
        "score": score,
        "vector": vector,
        "summary": _description(cve)[:220],
        "published": cve.get("published") or "",
        "last_modified": cve.get("lastModified") or "",
        "tech": tech,
        "query": query,
        "nvd_url": NVD_DETAIL_URL.format(cve_id),
        "poc_url": _safe_poc_url(cve_id),
        "cwe": _safe_cwe(cve_id),
        "source": "NVD",
    }


def _safe_poc_url(cve_id):
    # Button-driven, interactive call: a GitHub hiccup must not break the lookup.
    try:
        return poc_url_for(cve_id)
    except Exception:
        return None


def _safe_cwe(cve_id):
    try:
        return cwe_for(cve_id)
    except Exception:
        return None


def _query_nvd(query):
    now = time.time()
    cached = _QUERY_CACHE.get(query)
    if cached and now - cached[0] < _CACHE_TTL:
        return list(cached[1])

    headers = {"User-Agent": "bb-huge-cve-lookup/1.0"}
    api_key = os.environ.get("NVD_API_KEY")
    if api_key:
        headers["apiKey"] = api_key

    try:
        resp = requests.get(
            NVD_API_URL,
            params={"keywordSearch": query, "resultsPerPage": 12},
            headers=headers,
            timeout=15,
        )
        if resp.status_code >= 400:
            return []
        data = resp.json()
    except Exception:
        return []

    vulns = data.get("vulnerabilities") or []
    _QUERY_CACHE[query] = (now, list(vulns))
    return list(vulns)


def lookup_cves(tech, version=""):
    label = f"{tech} {version}".strip() if version else tech
    matches = {}
    for query in build_cve_queries(label):
        for vuln in _query_nvd(query):
            entry = normalize_cve_entry(vuln, tech, query)
            if not entry:
                continue
            existing = matches.get(entry["id"])
            if existing and (existing.get("score") or 0) >= entry["score"]:
                continue
            matches[entry["id"]] = entry

    return sorted(
        matches.values(),
        key=lambda item: (item.get("score") or 0, item.get("published") or ""),
        reverse=True,
    )[:10]


if __name__ == "__main__":
    assert build_cve_queries("javascript") == []
    assert build_cve_queries("nginx 1.18.0") == ["nginx 1.18.0", "nginx"]
    assert build_cve_queries("Apache Httpd/2.4.49") == ["apache http server 2.4.49", "apache http server"]
    assert build_cve_queries("") == []

    sample_vuln = {
        "cve": {
            "id": "CVE-2021-41773",
            "descriptions": [{"lang": "en", "value": "Path traversal in nginx config"}],
            "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL", "vectorString": "AV:N"}}]},
            "configurations": [],
            "published": "2021-01-01T00:00:00",
        }
    }
    entry = normalize_cve_entry(sample_vuln, "nginx", "nginx")
    assert entry["id"] == "CVE-2021-41773"
    assert entry["severity"] == "CRITICAL"

    low_score_vuln = {
        "cve": {
            "id": "CVE-2020-00000",
            "descriptions": [{"lang": "en", "value": "nginx minor info leak"}],
            "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 3.1, "baseSeverity": "LOW"}}]},
        }
    }
    assert normalize_cve_entry(low_score_vuln, "nginx", "nginx") is None

    print("cve_lookup self-check OK")
