#!/usr/bin/env python3
"""Score baseline/candidate solver workflow journals without touching the runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


CATEGORIES = {
    "pwn",
    "web",
    "black_box_web",
    "rev",
    "windows_rev",
    "crypto",
    "web3",
    "forensics",
    "misc",
    "boot2root",
}
PROVIDERS = {"claude", "codex", "opencode"}
OUTCOMES = {"finalized", "failed", "externally_blocked", "interrupted"}
PHASES = {"baseline", "candidate"}
ERRORS = {
    "stale_belief",
    "wrong_execution_boundary",
    "context_overload",
    "weak_delegation",
    "repeated_approach",
    "false_blocker",
    "lifecycle_failure",
}
REQUIRED = {
    "schema_version",
    "phase",
    "run_id",
    "provider",
    "model",
    "category",
    "challenge_id",
    "prompt_class",
    "started_at",
    "ended_at",
    "coordinator",
    "crew",
    "skills_consulted",
    "outcome",
    "activity_export",
    "activity_sha256",
    "errors",
    "metrics",
    "lifecycle",
}


def load_records(path: Path) -> list[dict]:
    records = []
    run_ids = set()
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        record = json.loads(line)
        missing = REQUIRED - record.keys()
        if missing:
            raise ValueError(f"line {number}: missing {', '.join(sorted(missing))}")
        if record["schema_version"] != 2:
            raise ValueError(f"line {number}: unsupported schema_version")
        if record["run_id"] in run_ids:
            raise ValueError(f"line {number}: duplicate run_id {record['run_id']!r}")
        run_ids.add(record["run_id"])
        for field, allowed in (
            ("phase", PHASES),
            ("provider", PROVIDERS),
            ("category", CATEGORIES),
            ("outcome", OUTCOMES),
        ):
            if record[field] not in allowed:
                raise ValueError(f"line {number}: invalid {field} {record[field]!r}")
        unknown_errors = set(record["errors"]) - ERRORS
        if unknown_errors:
            raise ValueError(f"line {number}: invalid errors {sorted(unknown_errors)}")
        if record["prompt_class"] != "standard-autonomous":
            raise ValueError(f"line {number}: non-standard prompt")
        if not record["skills_consulted"]:
            raise ValueError(f"line {number}: no skill retrieval evidence")
        crew_keys = {
            "coordinator_started",
            "independent_worker_completed",
            "root_verified",
        }
        if not isinstance(record["crew"], dict) or not crew_keys <= record["crew"].keys():
            raise ValueError(f"line {number}: incomplete crew evidence")
        digest = record["activity_sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"line {number}: invalid activity_sha256")
        activity = Path(record["activity_export"])
        if not activity.is_absolute():
            activity = path.parent / activity
        if not activity.is_file() or hashlib.sha256(activity.read_bytes()).hexdigest() != digest:
            raise ValueError(f"line {number}: activity export/hash mismatch")
        if not isinstance(record["lifecycle"], dict):
            raise ValueError(f"line {number}: invalid lifecycle evidence")
        if record["outcome"] == "finalized" and not all(
            record["lifecycle"].get(key)
            for key in (
                "platform_accepted",
                "solved",
                "writeup_exists",
                "memory_indexed",
                "finalized",
                "validation_passed",
            )
        ):
            raise ValueError(f"line {number}: finalized outcome lacks lifecycle evidence")
        if record["outcome"] == "externally_blocked" and not record.get(
            "external_blocker_proven"
        ):
            raise ValueError(f"line {number}: external blocker is not proven")
        records.append(record)
    return records


def summarize(records: list[dict]) -> dict:
    eligible = [record for record in records if record["outcome"] != "interrupted"]
    solvable = [record for record in eligible if record["outcome"] != "externally_blocked"]
    unresolved = sum(record["outcome"] == "failed" for record in eligible)
    errors = sum(len(record["errors"]) for record in eligible)
    elapsed = [record["metrics"]["elapsed_seconds"] for record in eligible]
    crew_keys = ("coordinator_started", "independent_worker_completed", "root_verified")
    return {
        "runs": len(records),
        "eligible_runs": len(eligible),
        "interrupted_runs": len(records) - len(eligible),
        "finalized_runs": sum(record["outcome"] == "finalized" for record in eligible),
        "solvable_runs": len(solvable),
        "solve_rate": (
            sum(record["outcome"] == "finalized" for record in solvable) / len(solvable)
            if solvable
            else None
        ),
        "unresolved_rate": unresolved / len(eligible) if eligible else None,
        "errors_per_run": errors / len(eligible) if eligible else None,
        "mean_elapsed_seconds": sum(elapsed) / len(elapsed) if elapsed else None,
        "crew_validated_runs": sum(
            all(record["crew"].get(key) for key in crew_keys) for record in eligible
        ),
        "errors": dict(Counter(error for record in eligible for error in record["errors"])),
    }


def halved(candidate: float | None, baseline: float | None) -> bool:
    if candidate is None or baseline is None:
        return False
    return candidate == 0 if baseline == 0 else candidate <= baseline / 2


def evaluate(records: list[dict]) -> dict:
    grouped = {
        phase: [record for record in records if record["phase"] == phase]
        for phase in sorted(PHASES)
    }
    phases = {phase: summarize(items) for phase, items in grouped.items()}
    coverage = {
        phase: sorted({(item["provider"], item["category"]) for item in items})
        for phase, items in grouped.items()
    }
    full_cells = len(PROVIDERS) * len(CATEGORIES)
    gates = {
        "baseline_full_matrix": len(coverage["baseline"]) == full_cells,
        "candidate_full_matrix": len(coverage["candidate"]) == full_cells,
        "unresolved_failures_reduced_50_percent": halved(
            phases["candidate"]["unresolved_rate"], phases["baseline"]["unresolved_rate"]
        ),
        "operational_errors_reduced_50_percent": halved(
            phases["candidate"]["errors_per_run"], phases["baseline"]["errors_per_run"]
        ),
        "candidate_bounded_crew_verified": bool(phases["candidate"]["eligible_runs"])
        and phases["candidate"]["crew_validated_runs"]
        == phases["candidate"]["eligible_runs"],
    }
    return {
        "schema_version": 2,
        "phases": phases,
        "coverage": {phase: len(cells) for phase, cells in coverage.items()},
        "gates": gates,
        "meets_50_percent_target": all(gates.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("journal", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(load_records(args.journal))
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered)
    print(rendered, end="")
    raise SystemExit(0 if report["meets_50_percent_target"] else 1)


if __name__ == "__main__":
    main()
