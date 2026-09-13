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


def _codex_stop_output(state: dict, payload: dict) -> dict:
    """Codex Stop hooks require JSON and may continue an unfinished turn once."""
    phase = str(state.get("phase") or state.get("status") or "").lower()
    next_action = str(state.get("next_action") or "").strip()
    if phase not in TERMINAL_PHASES and next_action and not payload.get("stop_hook_active"):
        return {
            "decision": "block",
            "reason": (
                "The durable mission is still active. Continue now with its next action: "
                f"{next_action} Use the native goal for an explicit terminal objective when available; "
                "yield only after persisting completed, awaiting_input, stopped, or safety_stop."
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
    progress = root / ".bb-hunt-progress"
    if progress.exists():
        mission = current["state"]["mission"]
        state = state_from_progress(progress.read_text(encoding="utf-8"), mission_id=mission["id"],
                                    mission_kind=mission["kind"], program_id=mission.get("program_id"))
    else:
        state = dict(current["state"])
    state["last_lifecycle_event"] = args.event
    try:
        checkpoint(root, state, actor=args.provider, reason=f"provider lifecycle: {args.event}",
                   expected_head=head, session_id=payload.get("session_id"), ref=ref)
    except ConcurrentCheckpointError as exc:
        print(f"continuity checkpoint skipped: {exc}", file=sys.stderr)
    if args.event == "stop":
        print(json.dumps(_codex_stop_output(state, payload) if args.provider == "codex" else {}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
