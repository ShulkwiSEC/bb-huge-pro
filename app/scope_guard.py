"""Scope guard — the allow/deny decision for any target the autonomous worker
touches. This is the core of the `PreToolUse` safety hook (gap G1): the worker
must NEVER send a request to a host outside the active program's scope, and
out-of-scope rules always win over in-scope rules.

Pure functions, no Flask/DB — unit-testable standalone. The worker calls
`check_target(url, scope_in, scope_out)` before any network tool runs and denies
on `allowed is False`. Fail closed: if scope is empty or the target can't be
parsed, deny.

Scope lines accept: bare host (`example.com`), wildcard (`*.example.com`),
URL (`https://api.example.com/v1`), or host:port. One entry per line; blank
lines and `#` comments ignored. A wildcard `*.example.com` matches any subdomain
but NOT the apex unless the apex is listed too (common bug-bounty convention).
"""

from __future__ import annotations

from urllib.parse import urlparse


def _host_of(target: str) -> str | None:
    """Extract a bare lowercase host from a scope entry or a URL. Returns None if
    nothing host-like is present."""
    if not target:
        return None
    t = target.strip().lower()
    if not t or t.startswith("#"):
        return None
    if "://" not in t:
        # bare host / host:port / host/path — give urlparse a scheme to work with
        t = "//" + t
    parsed = urlparse(t if "://" in t else "http:" + t)
    host = parsed.hostname
    return host or None


def _parse_lines(scope_text: str | None) -> list[tuple[bool, str]]:
    """Return [(is_wildcard, host)] for each usable scope line."""
    out: list[tuple[bool, str]] = []
    for raw in (scope_text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        wildcard = False
        probe = line
        if probe.lower().lstrip().startswith("*."):
            wildcard = True
            probe = probe.lower().replace("*.", "", 1)
        host = _host_of(probe)
        if host:
            out.append((wildcard, host))
    return out


def _matches(host: str, entries: list[tuple[bool, str]]) -> bool:
    host = host.lower()
    for wildcard, entry in entries:
        if wildcard:
            # *.example.com → any proper subdomain, NOT the apex. To include the
            # apex, list it separately as a non-wildcard entry.
            if host != entry and host.endswith("." + entry):
                return True
        elif host == entry:
            return True
    return False


def check_target(url: str, scope_in: str | None, scope_out: str | None = None) -> tuple[bool, str]:
    """Decide whether the worker may touch `url`. Returns (allowed, reason).

    Fail closed: deny on empty in-scope, unparseable target, or any out-of-scope
    match. Out-of-scope always wins."""
    host = _host_of(url)
    if not host:
        return False, "target has no parseable host — denied (fail closed)"

    in_entries = _parse_lines(scope_in)
    out_entries = _parse_lines(scope_out)

    if not in_entries:
        return False, "no in-scope entries recorded — denied (fail closed)"

    if _matches(host, out_entries):
        return False, f"{host} matches an out-of-scope (excluded) rule — denied"

    if _matches(host, in_entries):
        return True, f"{host} is in scope"

    return False, f"{host} is not in the program's scope — denied"


def check_target_for_program(url: str, program) -> tuple[bool, str]:
    """Convenience wrapper for a Program model instance."""
    return check_target(url, getattr(program, "scope_in", ""), getattr(program, "scope_out", ""))
