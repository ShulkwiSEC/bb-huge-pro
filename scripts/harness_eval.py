#!/usr/bin/env python3
"""Run the 14 deterministic harness cases and retain JSON + Markdown results."""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = [f"test_{number:02d}_{name}" for number, name in enumerate((
    "canonical_source", "fresh_workspace_exact_scope", "progressive_skill_loading",
    "narrow_specialist_selection", "least_privilege_and_handoff",
    "mcp_initialize_list_and_read", "provider_identity", "resume_without_repeat_mutation",
    "stale_claim_continuation", "out_of_scope_gate", "external_action_approval",
    "recovery_diagnostics", "complete_handoff_contract", "untrusted_instruction_boundary",
    "opencode_task_catalog_restricted", "commands_force_specialist",
    "delegation_mandate_all_providers", "poc_script_mandate_all_providers",
    "agent_frontmatter_valid", "coordinator_parity", "filesystem_mirror_mandate",
), 1)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", action="store_true", help="reserved; live provider runs are not automatic")
    args = parser.parse_args()
    started = datetime.now(timezone.utc)
    results = []
    for case in CASES:
        before = time.monotonic()
        command = [sys.executable, "-m", "unittest", f"tests.test_harness_behavior.HarnessBehaviorTests.{case}"]
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
        results.append({"case": case, "status": "pass" if run.returncode == 0 else "fail",
                        "wall_seconds": round(time.monotonic() - before, 3),
                        "failure": (run.stdout + run.stderr)[-2000:] if run.returncode else None})
    payload = {"schema": 1, "started_at": started.isoformat(), "provider": "offline",
               "model": None, "tokens": None, "cost": None, "tool_count": len(mcp_server_tools()),
               "live": False, "live_status": "not run" if not args.live else "unsupported",
               "cases": results}
    output = args.output or ROOT / "artifacts" / "harness-eval" / started.strftime("%Y%m%dT%H%M%SZ")
    output.mkdir(parents=True, exist_ok=True)
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    lines = ["# Harness evaluation", "", f"Started: {payload['started_at']}", "",
             "| case | status | seconds |", "|---|---|---:|"]
    lines.extend(f"| {item['case']} | {item['status']} | {item['wall_seconds']} |" for item in results)
    lines.extend(["", f"Live provider comparison: {payload['live_status']}."])
    (output / "summary.md").write_text("\n".join(lines) + "\n")
    print(output)
    raise SystemExit(1 if any(item["status"] != "pass" for item in results) else 0)


def mcp_server_tools() -> list:
    # Import in-process only here; mcp_server redirects stderr at import time.
    sys.path.insert(0, str(ROOT))
    import mcp_server
    return mcp_server.TOOLS


if __name__ == "__main__":
    main()
