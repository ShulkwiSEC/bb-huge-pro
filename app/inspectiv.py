"""Portal-side client for the Inspectiv researcher API.

Used by the finding-detail "Submit to Inspectiv" flow: lists programs for the
picker and submits reports via POST /api/submissions/new/. The token is read
from INSPECTIV_API_TOKEN in the repo .env (never rendered into templates).

Endpoint contract mapped from app.inspectiv.com and verified live:
  GET  /api/programs/short-list/?page=&search=&all=&private=&favorites=
  POST /api/submissions/new/   (program_uuid + title required)
"""

import os

import requests

API_BASE = os.environ.get("INSPECTIV_API_BASE", "https://api.bounty.inspectiv.com/api")
SUBMISSION_FIELDS = (
    "description",
    "details",
    "steps_to_reproduce",
    "remediation",
    "references",
    "vulnerable_location",
    "domain",
    "vulnerability_types",
)


class InspectivError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def _headers(token):
    return {"Authorization": f"Token {token}", "Content-Type": "application/json"}


def get_token():
    return os.environ.get("INSPECTIV_API_TOKEN", "").strip()


def _request(method, path, *, params=None, timeout=20):
    """Authenticated request to the Inspectiv API. Raises InspectivError."""
    token = get_token()
    if not token:
        raise InspectivError("INSPECTIV_API_TOKEN is not configured for the portal (.env).", 503)
    try:
        res = requests.request(
            method, f"{API_BASE}/{path.lstrip('/')}",
            headers=_headers(token), params=params, timeout=timeout,
        )
    except requests.RequestException as e:
        raise InspectivError(f"Inspectiv API unreachable: {e}", 502)
    if res.status_code == 401:
        raise InspectivError("Inspectiv rejected the API token (401).", 401)
    if res.status_code != 200:
        raise InspectivError(f"Inspectiv request to {path} failed ({res.status_code}).", 502)
    return res.json()


def iter_all_programs(search=""):
    """Walk every short-list page, yielding raw program summary rows."""
    page = 1
    while True:
        data = _request(
            "GET", "programs/short-list/",
            params={"page": page, "search": search, "all": "true",
                    "private": "false", "favorites": "false"},
        )
        yield from data.get("results", [])
        if not data.get("next"):
            return
        page += 1


def get_program_detail(program_uuid):
    """Full program detail incl. domains[] and the bounty table."""
    return _request("GET", f"programs/{program_uuid}/")


def list_programs(search="", page=1):
    """One page of the program short-list, simplified for the picker UI."""
    token = get_token()
    if not token:
        raise InspectivError("INSPECTIV_API_TOKEN is not configured for the portal (.env).", 503)
    try:
        res = requests.get(
            f"{API_BASE}/programs/short-list/",
            headers=_headers(token),
            params={"page": page, "search": search, "all": "true",
                    "private": "false", "favorites": "false"},
            timeout=20,
        )
    except requests.RequestException as e:
        raise InspectivError(f"Inspectiv API unreachable: {e}", 502)
    if res.status_code == 401:
        raise InspectivError("Inspectiv rejected the API token (401).", 401)
    if res.status_code != 200:
        raise InspectivError(f"Inspectiv program list failed ({res.status_code}).", 502)
    data = res.json()
    return [
        {
            "uuid": row.get("uuid"),
            "company_name": row.get("company_name"),
            "title": row.get("title"),
            "status": row.get("status"),
            "payout_range": row.get("payout_range"),
        }
        for row in data.get("results", [])
        ], {
        "count": data.get("count"),
        "total_pages": data.get("total_pages"),
    }


def submit_report(payload, dry_run):
    """Submit a report. Dry-run builds and validates the payload without sending."""
    token = get_token()
    if not token:
        raise InspectivError("INSPECTIV_API_TOKEN is not configured for the portal (.env).", 503)

    body = {"program_uuid": payload["program_uuid"], "title": payload["title"]}
    for name in SUBMISSION_FIELDS:
        value = payload.get(name)
        if value not in (None, "", []):
            body[name] = value

    if dry_run:
        return {"dry_run": True, "endpoint": f"{API_BASE}/submissions/new/", "payload": body}

    try:
        res = requests.post(
            f"{API_BASE}/submissions/new/", headers=_headers(token), json=body, timeout=30
        )
    except requests.RequestException as e:
        raise InspectivError(f"Inspectiv API unreachable: {e}", 502)
    if res.status_code in (200, 201):
        data = res.json() if res.content else {}
        return {
            "dry_run": False,
            "submission_uuid": data.get("uuid") or data.get("submission_uuid") or data.get("id"),
            "raw": data,
        }
    if res.status_code == 401:
        raise InspectivError("Inspectiv rejected the API token (401).", 401)
    detail = ""
    try:
        detail = res.json().get("error", "")
    except ValueError:
        pass
    raise InspectivError(
        f"Inspectiv rejected the submission ({res.status_code}): {detail or res.text[:200]}", 502
    )
