"""Probe an Endpoint's actual path (not just its parent host) for status code, liveness, and auth.

Same status-code convention the recon liveness stage already uses (401/407 = auth-required); this
just applies it per-path instead of per-host, since a hunter needs to know which specific endpoint
answers, with what, and whether it is gated — not only that the host is up.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)  # bbounty targets routinely run self-signed/expired certs

TIMEOUT = 10
MAX_WORKERS = 10  # ponytail: fixed small pool, bump or make per-program if a run ever needs more


def probe_endpoint(endpoint) -> None:
    """Mutate endpoint.status_code/live/auth_required/checked_at in place. Never raises."""
    url = f"{endpoint.protocol}://{endpoint.asset.identifier}{endpoint.path if endpoint.path.startswith('/') else '/' + endpoint.path}"
    try:
        response = requests.request(endpoint.method or "GET", url, timeout=TIMEOUT, allow_redirects=False, verify=False)
        endpoint.status_code = response.status_code
        endpoint.live = True
        endpoint.auth_required = response.status_code in (401, 407)
    except requests.RequestException:
        endpoint.status_code = None
        endpoint.live = False
        endpoint.auth_required = None
    endpoint.checked_at = datetime.now(timezone.utc)


def probe_endpoints(endpoints: list) -> None:
    """Probe many endpoints concurrently (bounded pool); caller commits afterward."""
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        list(pool.map(probe_endpoint, endpoints))


def maybe_probe_endpoint(endpoint) -> None:
    """Same as probe_endpoint, but a no-op in tests (current_app.testing) — no real network calls from the suite."""
    from flask import current_app

    if not current_app.testing:
        probe_endpoint(endpoint)


def maybe_probe_endpoints(endpoints: list) -> None:
    from flask import current_app

    if not current_app.testing:
        probe_endpoints(endpoints)
