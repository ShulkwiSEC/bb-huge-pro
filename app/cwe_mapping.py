"""CWE -> (OWASP Top 10 2021, MITRE ATT&CK technique, kill-chain stage).

Ported from NeuroSploit's attack_graph.rs map_cwe() table (same arm order and
comments, since first-match-wins semantics matter for the handful of CWEs
that appear in more than one arm there). Lets report-writer and risk-scorer
enrich a finding's bare CWE number instead of leaving it as an opaque string.

Pure lookup, no I/O: unknown/missing CWE falls back to a generic
initial-access/insecure-design guess rather than raising.
"""

from __future__ import annotations

import re

# Ordered (first match wins, mirroring the Rust `match` arms) list of
# (cwe_numbers, owasp, mitre_technique, kill_chain_stage).
_TABLE: list[tuple[set[int], str, str, str]] = [
    ({89, 943}, "A03:2021-Injection", "T1190", "initial-access"),
    ({77, 78, 94, 95, 917, 1336}, "A03:2021-Injection", "T1059", "execution"),
    ({79, 80}, "A03:2021-Injection", "T1059.007", "execution"),
    ({90}, "A03:2021-Injection", "T1190", "initial-access"),
    ({611, 776}, "A05:2021-Security-Misconfiguration", "T1190", "initial-access"),
    ({918}, "A10:2021-SSRF", "T1090", "lateral"),
    ({22, 23, 98, 73}, "A01:2021-Broken-Access-Control", "T1083", "execution"),
    ({639, 862, 863, 284, 285}, "A01:2021-Broken-Access-Control", "T1078", "privesc"),
    ({287, 384, 613, 620}, "A07:2021-Auth-Failures", "T1078", "initial-access"),
    ({798, 522, 321, 256, 257, 312, 319}, "A07:2021-Auth-Failures", "T1552", "credential-access"),
    ({502}, "A08:2021-Software-Data-Integrity", "T1059", "execution"),
    ({327, 328, 916, 326, 330}, "A02:2021-Cryptographic-Failures", "T1600", "credential-access"),
    ({200, 209, 538, 540, 532}, "A05:2021-Security-Misconfiguration", "T1592", "recon"),
    # Enumeration and side channels are DISCOVERY, not initial access.
    ({203, 204, 208}, "A01:2021-Broken-Access-Control", "T1589", "discovery"),
    # Missing throttling enables credential attacks; it is not access.
    ({307, 770, 799}, "A07:2021-Auth-Failures", "T1110", "credential-access"),
    # Password policy.
    ({521, 261, 262, 263}, "A07:2021-Auth-Failures", "T1110.001", "credential-access"),
    # Missing hardening headers are a configuration observation.
    ({693, 1021, 1018}, "A05:2021-Security-Misconfiguration", "T1592", "recon"),
    # Cookie flags expose session material.
    ({614, 1004, 1275}, "A05:2021-Security-Misconfiguration", "T1539", "credential-access"),
    # CORS reads across origins.
    ({942, 346, 1385}, "A05:2021-Security-Misconfiguration", "T1190", "initial-access"),
    # Mass assignment writes state.
    ({915, 913}, "A08:2021-Software-Data-Integrity", "T1565", "impact"),
    ({601}, "A01:2021-Broken-Access-Control", "T1566", "initial-access"),
    ({113, 93}, "A03:2021-Injection", "T1557", "initial-access"),
    ({644}, "A03:2021-Injection", "T1557", "initial-access"),
    ({564}, "A03:2021-Injection", "T1190", "execution"),
    ({352}, "A01:2021-Broken-Access-Control", "T1189", "execution"),
    ({434}, "A04:2021-Insecure-Design", "T1505.003", "execution"),
    ({1321}, "A08:2021-Software-Data-Integrity", "T1059", "execution"),
    ({400, 1333}, "A04:2021-Insecure-Design", "T1499", "impact"),
    # AD: capture-replay auth (NTLM relay/LLMNR/coercion), cert abuse (AD CS), default creds, privilege mgmt.
    ({294}, "A07:2021-Auth-Failures", "T1557", "credential-access"),
    ({295}, "A07:2021-Auth-Failures", "T1649", "credential-access"),
    ({1392}, "A07:2021-Auth-Failures", "T1078", "initial-access"),
    ({269}, "A01:2021-Broken-Access-Control", "T1068", "privesc"),
]

_DEFAULT = ("A04:2021-Insecure-Design", "T1190", "initial-access")

_LOOKUP: dict[int, tuple[str, str, str]] = {}
for _numbers, _owasp, _mitre, _stage in _TABLE:
    for _n in _numbers:
        _LOOKUP.setdefault(_n, (_owasp, _mitre, _stage))


def map_cwe(cwe: str | None) -> dict[str, str] | None:
    """Return {"owasp": ..., "mitre": ..., "kill_chain_stage": ...} for a CWE id.

    Accepts "CWE-89", "89", or similar; returns None for empty/unparseable input
    (nothing to enrich) rather than guessing from nothing.
    """
    if not cwe:
        return None
    match = re.search(r"\d+", str(cwe))
    if not match:
        return None
    owasp, mitre, stage = _LOOKUP.get(int(match.group()), _DEFAULT)
    return {"owasp": owasp, "mitre": mitre, "kill_chain_stage": stage}


def demo() -> None:
    """ponytail: smallest runnable check — not a test suite."""
    assert map_cwe(None) is None
    assert map_cwe("") is None
    assert map_cwe("not-a-cwe") is None
    assert map_cwe("CWE-89") == {
        "owasp": "A03:2021-Injection",
        "mitre": "T1190",
        "kill_chain_stage": "initial-access",
    }
    assert map_cwe("79") == {
        "owasp": "A03:2021-Injection",
        "mitre": "T1059.007",
        "kill_chain_stage": "execution",
    }
    # first-match-wins: 384 is in two arms, the earlier (287|384|613|620) wins.
    assert map_cwe("CWE-384")["mitre"] == "T1078"
    # unmapped CWE falls back to the generic default, not an exception.
    assert map_cwe("CWE-99999") == {
        "owasp": "A04:2021-Insecure-Design",
        "mitre": "T1190",
        "kill_chain_stage": "initial-access",
    }
    print("cwe_mapping: ok")


if __name__ == "__main__":
    demo()
