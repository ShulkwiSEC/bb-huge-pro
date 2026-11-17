"""Program-policy gate for active recon tools.

scripts/tool_policy.py stays the single source of truth; this only asks it.
Passive stages (subfinder/dnsx/httpx/gau/katana) are not gated here. Active
ones are: no explicit scanning permission in the program rules = skipped.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
GATED = {"port_scan": "naabu", "cve_verify": "nuclei", "misconfig_scan": "nuclei"}
# requests/sec offered to tool_policy when the program explicitly permits scanning
GATE_RATE = {"port_scan": 25.0, "cve_verify": 5.0, "misconfig_scan": 25.0}


def stage_verdict(state_path: str | Path, stage: str) -> dict | None:
    tool = GATED.get(stage)
    if tool is None:
        return None
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))
    import tool_policy

    # state lives at programs/<slug>/pipelines/.state/<run>.json
    return tool_policy.evaluate(Path(state_path).parents[2].name, tool=tool, rate=GATE_RATE[stage])[0]
