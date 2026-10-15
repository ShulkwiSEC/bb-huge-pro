#!/usr/bin/env python3
"""Read Pi's public catalog. No package execution or dependency installation.

The full catalog crawl was NOT completed in the authoring environment. This
script reports collection completeness separately from security review coverage.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlparse, unquote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser

BASE = "https://pi.dev/packages"
AGENT = "PiBBHugeCatalogReader/0.1 (+read-only package research)"

def allowed(url: str) -> bool:
    p = urlparse(url)
    return p.scheme == "https" and p.netloc == "pi.dev" and (
        p.path == "/robots.txt" or p.path.rstrip("/") == "/packages" or p.path.startswith("/packages/")
    )

class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise ValueError("Refusing redirect outside the public Pi catalog")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class CatalogParser(HTMLParser):
    def __init__(self, url=BASE):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.text = []
        self.links = []
        self.anchor = None
        self.h3 = 0
        self.items = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h3": self.h3 += 1
        if tag == "a": self.anchor = {"href": urljoin(self.url, attrs.get("href", "")), "parts": [], "heading": bool(self.h3), "rel": attrs.get("rel", "")}
    def handle_data(self, data):
        self.text.append(data)
        if self.anchor is not None: self.anchor["parts"].append(data)
    def handle_endtag(self, tag):
        if tag == "h3": self.h3 = max(0, self.h3 - 1)
        if tag == "a" and self.anchor is not None:
            a = self.anchor; self.anchor = None
            a["text"] = " ".join("".join(a.pop("parts")).split())
            self.links.append(a)
            p = urlparse(a["href"])
            if a["heading"] and allowed(a["href"]) and p.path.startswith("/packages/"):
                self.items.append({"name": a["text"] or unquote(p.path[len("/packages/"):]), "catalogUrl": a["href"], "sourcePage": self.url})

def parse_page(html: str, url=BASE) -> dict:
    p = CatalogParser(url); p.feed(html)
    text = " ".join(" ".join(p.text).split())
    count = re.search(r"\b\d[\d,]*\s*[-\u2013]\s*\d[\d,]*\s*/\s*([\d,]+)\b", text)
    nxt = next((a["href"] for a in p.links if ("next" in a["text"].lower() or a["rel"] == "next") and allowed(a["href"]) and urlparse(a["href"]).path.rstrip("/") == "/packages"), None)
    return {"items": p.items, "next": nxt, "reportedTotal": int(count.group(1).replace(",", "")) if count else None, "links": p.links, "text": text}

def parse_detail(html: str, url: str) -> dict:
    p = parse_page(html, url)
    links = p["links"]
    version = re.search(r"\bVersion\s+(\d+\.\d+\.\d+(?:[-+][\w.-]+)?)", p["text"])
    # Read metadata only; never visit arbitrary repository/download links.
    return {"version": version.group(1) if version else None,
            "repository": next((a["href"] for a in links if a["text"].lower() == "repo" and urlparse(a["href"]).hostname == "github.com"), None),
            "npm": next((a["href"] for a in links if a["text"].lower() == "npm" and urlparse(a["href"]).hostname == "www.npmjs.com"), None),
            "metadataExcerpt": p["text"][:2000], "sourceAudited": False}

class Fetcher:
    def __init__(self, delay=1.0, retries=2):
        self.delay = delay; self.retries = retries; self.last = 0.0
        self.opener = build_opener(SameOriginRedirect())
    def __call__(self, url: str) -> str:
        if not allowed(url): raise ValueError("URL outside Pi catalog")
        for attempt in range(self.retries + 1):
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
            try:
                self.last = time.monotonic()
                with self.opener.open(Request(url, headers={"User-Agent": AGENT}), timeout=30) as response:
                    body = response.read(10 * 1024 * 1024 + 1)
                    if len(body) > 10 * 1024 * 1024: raise ValueError("Page exceeds 10 MiB")
                    return body.decode("utf-8")
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == self.retries: raise
                retry = exc.headers.get("Retry-After", "")
                time.sleep(min(120, int(retry) if retry.isdigit() else 2 ** (attempt + 1)))
        raise RuntimeError("Unreachable fetch state")

def collect(fetch, out: Path, max_pages=500, robots=None) -> dict:
    out.mkdir(parents=True, exist_ok=True); snapshots = out / "pages"; snapshots.mkdir(exist_ok=True)
    url = BASE; seen = set(); items = {}; pages = []; failures = []; totals = set()
    while url and url not in seen and len(pages) < max_pages:
        seen.add(url)
        try:
            if robots and not robots.can_fetch(AGENT, url): raise PermissionError("robots.txt disallows this page")
            html = fetch(url); digest = hashlib.sha256(html.encode()).hexdigest(); number = len(pages) + 1
            (snapshots / f"{number:04d}.html").write_text(html, encoding="utf-8")
            parsed = parse_page(html, url)
            if not parsed["items"]: raise ValueError("No catalog cards found; parser or page layout changed")
            if parsed["reportedTotal"] is not None: totals.add(parsed["reportedTotal"])
            for item in parsed["items"]: items[item["name"]] = item
            pages.append({"url": url, "sha256": digest, "cards": len(parsed["items"]), "snapshot": f"pages/{number:04d}.html"})
            url = parsed["next"]
        except Exception as exc:
            failures.append({"url": url, "error": str(exc)}); break
    if not failures and url and url in seen:
        failures.append({"url": url, "error": "Pagination cycle or repeated page"})
    expected = next(iter(totals)) if len(totals) == 1 else None
    complete = not url and not failures and expected is not None and len(items) == expected
    return {"generatedAt": datetime.now(timezone.utc).isoformat(), "catalog": BASE,
            "catalogComplete": complete, "securityAuditComplete": False,
            "reportedTotals": sorted(totals), "uniquePackages": len(items), "pages": pages,
            "failures": failures, "remainingPage": url, "packages": list(items.values()),
            "coverageNote": "Inventory completeness is not source review or security assurance. A changing catalog or parser mismatch leaves catalogComplete=false."}

def save(data: dict, out: Path):
    (out / "catalog.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (out / "catalog.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["name", "catalogUrl", "sourcePage"]); writer.writeheader()
        for item in data["packages"]: writer.writerow({k: item.get(k, "") for k in writer.fieldnames})

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(".pi/bb/research/catalog"))
    parser.add_argument("--max-pages", type=int, default=500)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--details", action="store_true", help="Also read each catalog detail page; never execute packages")
    args = parser.parse_args()
    if args.delay < 0.5 or not 1 <= args.max_pages <= 500: parser.error("delay must be >=0.5 seconds and max-pages 1..500")
    args.out.mkdir(parents=True, exist_ok=True); fetch = Fetcher(args.delay)
    robots = RobotFileParser("https://pi.dev/robots.txt")
    try:
        robots.parse(fetch("https://pi.dev/robots.txt").splitlines())
    except HTTPError as exc:
        if exc.code == 404: robots.parse([])
        else: raise
    except Exception as exc:
        failure = {"generatedAt": datetime.now(timezone.utc).isoformat(), "catalogComplete": False, "securityAuditComplete": False, "packages": [], "uniquePackages": 0, "failures": [{"url": "https://pi.dev/robots.txt", "error": str(exc)}]}
        save(failure, args.out); print(json.dumps(failure, indent=2)); return 2
    result = collect(fetch, args.out, args.max_pages, robots)
    result["detailsComplete"] = False
    if args.details:
        count = 0
        for item in result["packages"]:
            try:
                if not robots.can_fetch(AGENT, item["catalogUrl"]): raise PermissionError("robots.txt disallows detail")
                html = fetch(item["catalogUrl"]); item.update(parse_detail(html, item["catalogUrl"])); count += 1
            except Exception as exc: result["failures"].append({"url": item["catalogUrl"], "error": str(exc)})
            if count % 25 == 0: save(result, args.out)
        result["detailsComplete"] = result["catalogComplete"] and count == len(result["packages"])
    save(result, args.out)
    print(json.dumps({k: result.get(k) for k in ["catalogComplete", "detailsComplete", "securityAuditComplete", "uniquePackages", "failures"]}, indent=2))
    return 0 if result["catalogComplete"] and (not args.details or result["detailsComplete"]) else 2
if __name__ == "__main__": sys.exit(main())
