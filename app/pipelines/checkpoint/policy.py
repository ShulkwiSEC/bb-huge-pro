"""Program-policy gate for active recon tools.

scripts/tool_policy.py stays the single source of truth; this only asks it.
Passive stages (subfinder/dnsx/httpx/gau/katana) are not gated here. Active
ones are: no explicit scanning permission in the program rules = skipped.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
GATED = {"port_scan": "naabu", "dir_bruteforce": "dirb", "cve_verify": "nuclei", "misconfig_scan": "nuclei", "fuzz_bypass": "fuzzhttpbypass",
         "takeover_scan": "subzy", "content_fuzz": "ffuf", "source_leaks": "git-dumper", "api_discovery": "apiprobe", "vuln_probes": "dalfox", "static_files": "staticprobe"}
# requests/sec offered to tool_policy when the program explicitly permits scanning
GATE_RATE = {"port_scan": 25.0, "dir_bruteforce": 5.0, "cve_verify": 5.0, "misconfig_scan": 10.0, "fuzz_bypass": 3.0,
             "takeover_scan": 5.0, "content_fuzz": 5.0, "source_leaks": 3.0, "api_discovery": 3.0, "vuln_probes": 3.0, "static_files": 3.0}
# A stage that mixes passive and active units: it always runs, but the active tool only when the policy allows it.
ACTIVE_UNIT_TOOL = {"param_mining": "arjun"}
ACTIVE_UNIT_RATE = 2.0


def stage_verdict(state_path: str | Path, stage: str) -> dict | None:
    tool = GATED.get(stage)
    if tool is None:
        return None
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import tool_policy

    # state lives at programs/<slug>/pipelines/.state/<run>.json
    return tool_policy.evaluate(Path(state_path).parents[2].name, tool=tool, rate=GATE_RATE[stage])[0]


# Passive stages are never skipped, but a program that states an explicit rate limit
# ("2 requests/second") must be obeyed by the tools that talk to its hosts.
RATE_ONLY = {"liveness": "httpx", "tech_fingerprint": "whatweb", "historical_urls": "katana", "js_discovery": "subjs",
             "js_secret_mining": "httpx", "param_mining": "paramspider", "js_endpoints": "jsluice", "js_deep": "jsluice", "asset_intel": "wafw00f"}


def stage_rate(state_path: str | Path, stage: str) -> float | None:
    """Explicit program rate ceiling (rps) for a passive stage, else None (no stated limit)."""
    tool = RATE_ONLY.get(stage)
    if tool is None:
        return None
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import tool_policy

    verdict = tool_policy.evaluate(Path(state_path).parents[2].name, tool=tool)[0]
    if verdict["verdict"] == "ALLOW" and "explicit rate ceiling" in verdict["reason"]:
        return float(verdict["rate_ceiling"])
    return None


def unit_verdict(state_path: str | Path, stage: str) -> dict | None:
    """Verdict for the active tool of a mixed stage (Arjun in param_mining), else None."""
    tool = ACTIVE_UNIT_TOOL.get(stage)
    if tool is None:
        return None
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import tool_policy

    return tool_policy.evaluate(Path(state_path).parents[2].name, tool=tool, rate=ACTIVE_UNIT_RATE)[0]
