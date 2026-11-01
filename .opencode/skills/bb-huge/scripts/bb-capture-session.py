"""
Capture an authenticated session from browser network requests and store it
in bb-huge — replacing the manual HAR-export step entirely.

The agent drives login via browser MCP, then calls browser_network_requests
to get the Cookie header from any authenticated request. This script parses
that output and calls bb_save_session. No file exports, no human steps.

Usage:

  # From a raw Cookie header string (copy from browser_network_requests output):
  python bb-capture-session.py --program-id 3 --label attacker \
      --base-url https://app.example.com \
      --cookie-header "session=abc123; csrf=xyz; remember=1"

  # From network requests JSON (full browser_network_requests output):
  python bb-capture-session.py --program-id 3 --label attacker \
      --base-url https://app.example.com \
      --network-requests-json '[{"url":"...","headers":{"Cookie":"..."},...}]'

  # From a JSON login response (API flow — bearer or custom header):
  python bb-capture-session.py --program-id 3 --label attacker \
      --base-url https://api.example.com \
      --bearer-token "eyJhbGciOiJIUzI1NiJ9..." \
      --source api_capture

  # With a Playwright storageState JSON for full persistent profile:
  python bb-capture-session.py --program-id 3 --label attacker \
      --base-url https://app.example.com \
      --cookie-header "session=abc123" \
      --browser-profile '{"cookies":[...],"origins":[...]}'
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _bbenv import load_env  # noqa: E402

load_env()

import requests  # noqa: E402

BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500")
DEV_KEY = os.environ.get("DEV_KEY", "")
HEADERS = {"X-Dev-Key": DEV_KEY, "Content-Type": "application/json"}

AUTH_HEADER_NAMES = {
    "authorization", "x-csrf-token", "x-xsrf-token", "csrf-token",
    "x-auth-token", "x-api-key", "x-session-token", "x-access-token",
}


def _parse_cookie_header(cookie_str: str) -> dict:
    """Parse a raw Cookie: header string into a name→value dict."""
    result = {}
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            name, _, value = part.partition("=")
            result[name.strip()] = value.strip()
    return result


def _extract_from_network_requests(requests_json: str, base_url: str) -> tuple[dict, dict]:
    """Extract cookies and auth headers from browser_network_requests JSON output.

    Scans requests to target_host, takes the freshest one carrying a Cookie header.
    Returns (cookies_dict, auth_headers_dict).
    """
    try:
        entries = json.loads(requests_json)
    except json.JSONDecodeError as e:
        print(f"[!] Could not parse network requests JSON: {e}")
        return {}, {}

    from urllib.parse import urlparse
    target_netloc = urlparse(base_url).netloc.lower() if base_url else None

    cookies = {}
    auth_headers = {}

    for entry in entries:
        # Handle both {url, headers} flat format and {request: {url, headers}} nested
        if "request" in entry:
            url = entry["request"].get("url", "")
            hdr_raw = entry["request"].get("headers", {})
        else:
            url = entry.get("url", "")
            hdr_raw = entry.get("headers", {}) or entry.get("requestHeaders", {})

        if target_netloc:
            entry_netloc = urlparse(url).netloc.lower()
            if entry_netloc != target_netloc:
                continue

        # Normalize headers to lowercase keys
        hdrs = {k.lower(): v for k, v in (hdr_raw.items() if isinstance(hdr_raw, dict) else
                ((h["name"], h["value"]) for h in hdr_raw if "name" in h))}

        if "cookie" in hdrs:
            cookies = _parse_cookie_header(hdrs["cookie"])  # freshest wins

        for name in AUTH_HEADER_NAMES:
            if name in hdrs:
                auth_headers[name] = hdrs[name]

    return cookies, auth_headers


def _infer_auth_type(cookies, auth_headers, bearer_token) -> str:
    if bearer_token:
        return "bearer"
    if cookies and auth_headers:
        return "mixed"
    if auth_headers:
        return "custom_header"
    return "cookie"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--program-id", type=int, required=True)
    p.add_argument("--label", default="default")
    p.add_argument("--base-url", default=None)
    p.add_argument("--source", default="browser_capture", help="browser_capture | api_capture | har_import")
    p.add_argument("--notes", default="")

    # Cookie extraction inputs (mutually exclusive paths)
    grp = p.add_mutually_exclusive_group()
    grp.add_argument("--cookie-header", default=None,
                     help="Raw Cookie header string: 'name=val; name2=val2'")
    grp.add_argument("--network-requests-json", default=None,
                     help="Full browser_network_requests JSON output (array)")
    grp.add_argument("--cookies-json", default=None,
                     help="Already-parsed cookie dict as JSON: '{\"name\":\"val\"}'")

    # Bearer / custom header path
    p.add_argument("--bearer-token", default=None, help="Bearer token from a JSON login response")
    p.add_argument("--header", action="append", default=[],
                   help="Extra auth header as name:value (repeatable)")

    # Persistent profile
    p.add_argument("--browser-profile", default=None,
                   help="Playwright storageState JSON for full context restore")

    args = p.parse_args()

    if not DEV_KEY or DEV_KEY == "bb-huge-dev-key-change-me":
        print("[!] DEV_KEY not set or is the default placeholder — aborting.")
        sys.exit(1)

    # Build cookies
    cookies: dict = {}
    if args.cookie_header:
        cookies = _parse_cookie_header(args.cookie_header)
        print(f"[*] Parsed {len(cookies)} cookie(s) from --cookie-header")
    elif args.network_requests_json:
        cookies, extra_headers = _extract_from_network_requests(args.network_requests_json, args.base_url)
        print(f"[*] Extracted {len(cookies)} cookie(s) and {len(extra_headers)} auth header(s) from network requests")
    elif args.cookies_json:
        cookies = json.loads(args.cookies_json)
        extra_headers = {}
        print(f"[*] Using {len(cookies)} cookie(s) from --cookies-json")
    else:
        extra_headers = {}

    if not cookies and not args.bearer_token and not args.header:
        print("[!] No cookies or auth credentials provided — nothing to save.")
        sys.exit(1)

    # Build auth headers
    auth_headers: dict = {}
    if "extra_headers" in dir():
        auth_headers.update(extra_headers)
    if args.bearer_token:
        auth_headers["authorization"] = f"Bearer {args.bearer_token}"
    for raw in args.header:
        if ":" in raw:
            name, _, val = raw.partition(":")
            auth_headers[name.strip().lower()] = val.strip()

    auth_type = _infer_auth_type(cookies, auth_headers, args.bearer_token)

    browser_profile = None
    if args.browser_profile:
        try:
            browser_profile = json.loads(args.browser_profile)
        except json.JSONDecodeError as e:
            print(f"[!] Could not parse --browser-profile JSON: {e} — skipping")

    payload = {
        "label": args.label,
        "auth_type": auth_type,
        "source": args.source,
        "captured_by": "bb-capture-session",
        "notes": args.notes,
    }
    if args.base_url:
        payload["base_url"] = args.base_url
    if cookies:
        payload["cookies"] = cookies
    if auth_headers:
        payload["headers"] = auth_headers
    if browser_profile:
        payload["browser_profile"] = browser_profile

    url = f"{BASE_URL}/api/v1/programs/{args.program_id}/sessions"
    r = requests.post(url, headers=HEADERS, json=payload, timeout=15)
    if r.status_code == 201:
        data = r.json()
        print(f"[+] Session saved: id={data['id']} label='{args.label}' auth_type={auth_type} "
              f"({len(cookies)} cookies, {len(auth_headers)} auth headers"
              + (", browser_profile=yes" if browser_profile else "") + ")")
        print(f"    → reuse with: bb_get_session(program_id={args.program_id}, label='{args.label}')")
    else:
        print(f"[!] Failed to save session (status {r.status_code}): {r.text}")
        sys.exit(1)


if __name__ == "__main__":
    main()
