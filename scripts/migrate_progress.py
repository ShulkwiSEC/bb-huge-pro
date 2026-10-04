#!/usr/bin/env python3
"""One-time conversion from checkpoint/progress files to PROGRESS.md."""

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SECTIONS = ("Current goal", "Completed work", "Important decisions", "Open questions",
            "Blockers", "Next action", "Critical references")
SECRET_LINE = re.compile(r"(?i)(password|token|cookie|authorization|secret)\s*[:=]")


def _clean(value, limit=1200) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = str(value).strip()
    text = "\n".join(line for line in text.splitlines() if not SECRET_LINE.search(line))
    return text[:limit].strip()


def _bullet(value, fallback="- None recorded.") -> str:
    text = _clean(value)
    if not text or text in {"-", "none", "None"}:
        return fallback
    return "\n".join(line if line.startswith(("- ", "* ")) else f"- {line}" for line in text.splitlines())


def _legacy_section(text: str, name: str) -> str:
    match = re.search(rf"(?ms)^## {re.escape(name)}\s*\n(.*?)(?=^## |\Z)", text)
    return match.group(1).strip() if match else ""


def _read_legacy_checkpoint(workspace: Path) -> dict:
    store = workspace / ".bb-continuity"
    head_path = store / "HEAD"
    if not head_path.is_file():
        return {}
    object_id = head_path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", object_id):
        raise ValueError(f"invalid legacy HEAD in {workspace}")
    path = store / "objects" / object_id[:2] / f"{object_id[2:]}.json"
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != object_id:
        raise ValueError(f"legacy checkpoint integrity failure in {workspace}")
    return json.loads(payload)


def from_legacy(workspace: Path) -> str:
    checkpoint = _read_legacy_checkpoint(workspace)
    state = checkpoint.get("state", {})
    progress_path = workspace / ".bb-hunt-progress"
    progress = progress_path.read_text(encoding="utf-8") if progress_path.is_file() else ""

    objective = _clean(state.get("objective") or _legacy_section(progress, "Objective"))
    completed = state.get("completed_task_keys") or _legacy_section(progress, "Completed task keys")
    decision = state.get("decisions") or state.get("current_hypothesis") or _legacy_section(progress, "Current hypothesis")
    questions = state.get("open_questions") or state.get("inbox") or _legacy_section(progress, "Inbox")
    blockers = state.get("blockers") or ""
    if not blockers and state.get("phase") in {"blocked", "awaiting_input"}:
        blockers = state.get("status_detail") or "A prior branch needs review."
    next_action = _clean(state.get("next_action") or _legacy_section(progress, "Next action"))
    evidence = state.get("evidence") or ""
    memory = state.get("memory") or ""
    refs = []
    if isinstance(evidence, list):
        refs.extend(_clean(item, 300) for item in evidence[:8])
    elif isinstance(evidence, str) and evidence and evidence not in {"-", "none"}:
        refs.append(_clean(evidence, 300))
    if memory:
        refs.append("Reusable knowledge references: " + _clean(memory, 400))
    program_id = state.get("mission", {}).get("program_id")
    if program_id:
        refs.append(f"Portal program ID: {program_id}")
    if not refs:
        refs.append("Review the current Portal program brief and linked evidence.")

    name = workspace.name if workspace != ROOT else "Repository"
    return f"""# Current Work State — {name}

## Current goal
{objective or "Resume the requested work for this workspace."}

## Completed work
{_bullet(completed)}

## Important decisions
{_bullet(decision)}

## Open questions
{_bullet(questions)}

## Blockers
{_bullet(blockers)}

## Next action
{next_action or "Read the relevant Portal state and choose one bounded next action."}

## Critical references
{_bullet(refs)}
"""


def workspaces() -> list[Path]:
    candidates = [ROOT]
    programs = ROOT / "programs"
    if programs.is_dir():
        candidates.extend(path for path in programs.iterdir() if path.is_dir())
    return [path for path in candidates
            if (path / ".bb-continuity").is_dir() or (path / ".bb-hunt-progress").is_file()]


def validate_state_text(text: str, path: Path) -> None:
    missing = [section for section in SECTIONS if f"## {section}" not in text]
    if missing:
        raise ValueError(f"{path} missing Current Work State sections: {', '.join(missing)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write missing Current Work State files")
    parser.add_argument("--remove-legacy", action="store_true",
                        help="after successful migration, delete old checkpoint/progress runtime data")
    args = parser.parse_args()
    paths = workspaces()
    failures = []
    for workspace in paths:
        state_path = workspace / "PROGRESS.md"
        try:
            state_text = state_path.read_text(encoding="utf-8") if state_path.exists() else from_legacy(workspace)
            if not state_path.exists():
                if args.apply or args.remove_legacy:
                    state_path.write_text(state_text, encoding="utf-8")
                else:
                    print(f"would create {state_path}")
            validate_state_text(state_text, state_path)
        except Exception as exc:  # migration must stop before removing unverified source data
            failures.append(f"{workspace}: {exc}")
            continue
        print(f"ready {workspace / 'PROGRESS.md'}")

    if failures:
        for failure in failures:
            print(f"ERROR {failure}", file=sys.stderr)
        return 1
    if not args.remove_legacy:
        return 0
    for workspace in paths:
        validate_state_text((workspace / "PROGRESS.md").read_text(encoding="utf-8"),
                            workspace / "PROGRESS.md")
    for workspace in paths:
        store = workspace / ".bb-continuity"
        if store.is_dir():
            shutil.rmtree(store)
        for name in (".bb-hunt-progress", ".bb-hunt-progress.jsonl", ".bb-worktree.json"):
            (workspace / name).unlink(missing_ok=True)
        link = workspace / "bb-continuity"
        if link.is_symlink():
            link.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
