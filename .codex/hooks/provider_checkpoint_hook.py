#!/usr/bin/env python3
"""Checkpoint provider lifecycle events and keep active Codex missions moving."""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.continuity import ConcurrentCheckpointError, checkpoint, read_checkpoint, read_ref, state_from_progress


TERMINAL_PHASES = {"completed", "awaiting_input", "stopped", "safety_stop"}


def _workspace(start: Path) -> Path | None:
    for path in (start, *start.parents):
        if (path / ".bb-continuity").is_dir():
            return path
    return None


def _mission_of(state: dict) -> dict:
    """Mission identity from a prior checkpoint, tolerating legacy/missing-mission states."""
    mission = state.get("mission")
    if isinstance(mission, dict) and mission.get("id") and mission.get("kind"):
        return mission
    program_id = state.get("program_id")
    return {
        "id": f"program-{program_id}" if program_id else "mission",
        "kind": "program" if program_id else "development",
        "program_id": program_id,
    }


def _codex_stop_output(state: dict, payload: dict) -> dict:
    """Codex Stop hooks require JSON; retry boundedly until state is terminal."""
    phase = str(state.get("phase") or state.get("status") or "").lower()
    next_action = str(state.get("next_action") or "").strip()
    attempt = int(state.get("stop_continuation_count") or 0)
    if phase not in TERMINAL_PHASES and next_action and attempt < 3:
        return {
            "decision": "block",
            "reason": (
                "The durable mission is still active. Continue now with its next action: "
                f"{next_action} Before answering, load the current continuity checkpoint, write and "
                "commit a complete state document whose phase is completed, awaiting_input, stopped, "
                "or safety_stop as the evidence warrants. Use the native goal for an explicit terminal "
                "objective when available. Do not claim completion while durable state remains active."
            ),
        }
    return {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("claude", "codex", "opencode"), required=True)
    parser.add_argument("--event", required=True)
    args = parser.parse_args()
    if args.provider == "opencode":
        payload = {}
    else:
        try:
            payload = json.load(sys.stdin)
        except (json.JSONDecodeError, TypeError):
            payload = {}
    root = _workspace(Path(payload.get("cwd") or os.getcwd()).resolve())
    if root is None:
        return 0
    metadata = root / ".bb-worktree.json"
    ref = json.loads(metadata.read_text(encoding="utf-8"))["continuity_ref"] if metadata.exists() else "HEAD"
    head = read_ref(root, ref)
    current = read_checkpoint(root, head)
    prior = (current or {}).get("state", {})
    progress = root / ".bb-hunt-progress"
    if progress.exists():
        mission = _mission_of(prior)
        state = state_from_progress(progress.read_text(encoding="utf-8"), mission_id=mission["id"],
                                    mission_kind=mission["kind"], program_id=mission.get("program_id"))
    else:
        state = dict(prior)
    state["last_lifecycle_event"] = args.event
    output = _codex_stop_output(state, payload) if args.provider == "codex" and args.event == "stop" else {}
    if output.get("decision") == "block":
        state["stop_continuation_count"] = int(state.get("stop_continuation_count") or 0) + 1
    try:
        checkpoint(root, state, actor=args.provider, reason=f"provider lifecycle: {args.event}",
                   expected_head=head, session_id=payload.get("session_id"), ref=ref)
    except ConcurrentCheckpointError as exc:
        print(f"continuity checkpoint skipped: {exc}", file=sys.stderr)
    if args.event == "stop":
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
