"""Git-inspired, filesystem-backed execution checkpoints."""

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = 1
PHASES = {"ready", "active", "hunting", "paused", "awaiting_input", "blocked", "completed", "stopped", "safety_stop"}
REF_RE = re.compile(r"^(?:HEAD|refs/[a-z0-9._-]+(?:/[a-z0-9._-]+)*)$")


class ConcurrentCheckpointError(RuntimeError):
    """HEAD changed after the caller loaded it."""


def _canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def _atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


@contextmanager
def _locked(store: Path):
    lock = store / "HEAD.lock"
    with lock.open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def ensure_store(root: Path) -> Path:
    store = root / ".bb-continuity"
    (store / "objects").mkdir(parents=True, exist_ok=True)
    (store / "logs").mkdir(exist_ok=True)
    (store / "refs" / "tasks").mkdir(parents=True, exist_ok=True)
    version = store / "VERSION"
    if not version.exists():
        _atomic_write(version, f"{SCHEMA}\n".encode())
    return store


def _ref_path(root: Path, ref: str) -> Path:
    if not REF_RE.fullmatch(ref) or ".." in ref.split("/"):
        raise ValueError(f"invalid continuity ref: {ref}")
    return root / ".bb-continuity" / ref


def read_ref(root: Path, ref: str = "HEAD") -> str | None:
    path = _ref_path(root, ref)
    return path.read_text(encoding="utf-8").strip() or None if path.exists() else None


def read_head(root: Path) -> str | None:
    return read_ref(root)


def read_checkpoint(root: Path, object_id: str | None = None) -> dict | None:
    object_id = object_id or read_head(root)
    if not object_id:
        return None
    if len(object_id) != 64 or any(c not in "0123456789abcdef" for c in object_id):
        raise ValueError("invalid checkpoint id")
    path = root / ".bb-continuity" / "objects" / object_id[:2] / f"{object_id[2:]}.json"
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != object_id:
        raise ValueError(f"checkpoint integrity failure: {object_id}")
    return json.loads(payload)


def checkpoint(
    root: Path,
    state: dict,
    *,
    actor: str,
    reason: str,
    expected_head: str | None,
    session_id: str | None = None,
    ref: str = "HEAD",
) -> str:
    store = ensure_store(root)
    ref_path = _ref_path(root, ref)
    with _locked(store):
        current = read_ref(root, ref)
        if current != expected_head:
            raise ConcurrentCheckpointError(f"{ref} moved: expected {expected_head or 'empty'}, found {current or 'empty'}")
        parent = read_checkpoint(root, current) if current else None
        document = {
            "schema": SCHEMA,
            "parent": current,
            "sequence": (parent["sequence"] + 1) if parent else 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor": actor,
            "session_id": session_id,
            "reason": reason,
            "state": state,
        }
        payload = _canonical(document)
        object_id = hashlib.sha256(payload).hexdigest()
        object_path = store / "objects" / object_id[:2] / f"{object_id[2:]}.json"
        object_path.parent.mkdir(exist_ok=True)
        if not object_path.exists():
            _atomic_write(object_path, payload)
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(ref_path, f"{object_id}\n".encode())
        log_path = store / "logs" / f"{ref}.jsonl"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("ab") as log:
            log.write(_canonical({
                "ref": ref,
                "old": current,
                "new": object_id,
                "sequence": document["sequence"],
                "timestamp": document["timestamp"],
                "actor": actor,
                "session_id": session_id,
                "reason": reason,
            }))
        return object_id


def initialize(root: Path, state: dict, *, actor: str = "system", reason: str = "initialized") -> str:
    ensure_store(root)
    current = read_head(root)
    return current or checkpoint(root, state, actor=actor, reason=reason, expected_head=None)


def initialize_ref(root: Path, ref: str, state: dict, *, actor: str, reason: str) -> str:
    ensure_store(root)
    current = read_ref(root, ref)
    return current or checkpoint(root, state, actor=actor, reason=reason, expected_head=None, ref=ref)


def history(root: Path, ref: str = "HEAD") -> list[dict]:
    _ref_path(root, ref)
    path = root / ".bb-continuity" / "logs" / f"{ref}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def state_from_progress(text: str, *, mission_id: str, mission_kind: str, program_id: int | None = None) -> dict:
    fields = dict(re.findall(r"(?m)^(Status|Session ID|Updated at):\s*(.*)$", text))
    parts = re.split(r"(?m)^## (.+)\n", text)
    sections = {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts), 2)}
    status = fields.get("Status", "ready").strip()
    phase = status.lower().split(" ", 1)[0].rstrip(":")
    if phase not in PHASES:
        phase = "active"

    claim = {"task_key": None, "owner": None, "claimed_at": None}
    for key, value in re.findall(r"(?m)^(Task key|Owner|Claimed at):\s*(.*)$", sections.get("Active claim", "")):
        claim[{"Task key": "task_key", "Owner": "owner", "Claimed at": "claimed_at"}[key]] = None if value == "none" else value

    completed = [line[2:].strip() for line in sections.get("Completed task keys", "").splitlines()
                 if line.startswith("- ") and line[2:].strip()]
    return {
        "mission": {"kind": mission_kind, "id": mission_id, "program_id": program_id},
        "phase": phase,
        "status_detail": status,
        "session_id": None if fields.get("Session ID") in (None, "none") else fields["Session ID"],
        "objective": sections.get("Objective", ""),
        "current_hypothesis": sections.get("Current hypothesis", ""),
        "active_claim": claim,
        "completed_task_keys": completed,
        "evidence": sections.get("Evidence", ""),
        "attempts": sections.get("Attempts", ""),
        "dead_ends": sections.get("Dead ends (do not retry)", ""),
        "memory": sections.get("Memory and Graph", ""),
        "inbox": sections.get("Inbox", ""),
        "next_action": sections.get("Next action", ""),
        "legacy_progress_sha256": hashlib.sha256(text.encode()).hexdigest(),
    }


def update_task_ref(root: Path, task_key: str, value: dict | None, *, expected: dict | None) -> None:
    store = ensure_store(root)
    name = hashlib.sha256(task_key.encode()).hexdigest()
    path = store / "refs" / "tasks" / f"{name}.json"
    with _locked(store):
        current = json.loads(path.read_text()) if path.exists() else None
        if current != expected:
            raise ConcurrentCheckpointError(f"task ref changed: {task_key}")
        if value is None:
            path.unlink(missing_ok=True)
        else:
            _atomic_write(path, _canonical({"task_key": task_key, **value}))


def read_task_ref(root: Path, task_key: str) -> dict | None:
    path = root / ".bb-continuity" / "refs" / "tasks" / f"{hashlib.sha256(task_key.encode()).hexdigest()}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def task_refs(root: Path) -> list[dict]:
    directory = root / ".bb-continuity" / "refs" / "tasks"
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))]
