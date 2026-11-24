#!/usr/bin/env python3
"""Regenerate site/data/evaluation.json, the numbers quoted on the deck's Evaluation slides.

    python scripts/site_eval_data.py            # needs your local programs/ folder for the operational statistics

Aggregates only. The file holds counts per stage and nothing else: no program names, hosts, findings or run ids. Review it
before you commit it. The controlled-experiment numbers come from scripts/eval_controls.py; a test fails if the committed
file stops matching what that script measures.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "site" / "data" / "evaluation.json"
DONE = {"completed", "completed_with_errors"}


def operational(programs: Path) -> dict:
    import build_site

    gated = {r["stage"] for r in build_site.stage_table() if r["kind"] == "gated"}  # param_mining is only partly gated (its Arjun step), so it is not a stage that can be refused
    by_stage = defaultdict(lambda: {"ran": 0, "refused": 0})
    programs_seen, programs_refused, runs, starts = 0, 0, 0, []
    for workspace in sorted(p for p in programs.iterdir() if p.is_dir() and not p.name.startswith(".")):
        states = sorted((workspace / "pipelines" / ".state").glob("*.json"))
        if not states:
            continue
        programs_seen += 1
        refused_here = False
        for path in states:
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            runs += 1
            starts.append(str(state.get("started_at", ""))[:10])
            for name, stage in (state.get("stages") or {}).items():
                if name not in gated:
                    continue
                refused = stage.get("status") == "skipped" and any(str(e.get("warning", "")).startswith("Skipped by program policy") for e in stage.get("errors") or [])
                if refused:
                    by_stage[name]["refused"] += 1
                    refused_here = True
                elif stage.get("status") in DONE:
                    by_stage[name]["ran"] += 1
        programs_refused += refused_here
    ran = sum(v["ran"] for v in by_stage.values())
    refused = sum(v["refused"] for v in by_stage.values())
    starts = sorted(s for s in starts if re.fullmatch(r"\d{4}-\d\d-\d\d", s))
    return {"programs": programs_seen, "programs_with_a_refusal": programs_refused, "runs": runs, "period": [starts[0], starts[-1]] if starts else [],
            "gated_stage_executions": ran + refused, "gated_ran": ran, "gated_refused": refused,
            "refused_share": round(refused / (ran + refused), 3) if ran + refused else 0.0,
            "by_stage": {k: by_stage[k] for k in sorted(by_stage, key=lambda s: -by_stage[s]["refused"])}}


def count_tests(path: str) -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", path], cwd=ROOT, capture_output=True, text=True).stdout
    match = re.search(r"(\d+) tests? collected", out) or re.search(r"^(\d+) tests", out, re.M)
    return int(match.group(1)) if match else 0


def main() -> int:
    import eval_controls

    data = {"generated": date.today().isoformat(), "operational": operational(ROOT / "programs"), "controls": eval_controls.run(),
            "tests": {"total": count_tests("tests"), "policy_parser": count_tests("tests/test_tool_policy.py")}}
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(json.dumps({k: v for k, v in data["operational"].items() if k != "by_stage"}, indent=1))
    print(json.dumps(data["operational"]["by_stage"]))
    print(data["controls"], data["tests"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
