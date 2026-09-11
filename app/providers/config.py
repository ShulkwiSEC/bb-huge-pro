"""Validated provider configuration with explicit precedence and provenance."""

from __future__ import annotations

import json
import os
from pathlib import Path

BACKENDS = {"claude", "codex", "opencode"}
DEFAULTS = {"backend": "claude", "model": None, "budget_usd": None}


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid provider configuration: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"provider configuration must be an object: {path}")
    return value


def resolve(workspace: str, overrides: dict | None = None, global_path: str | None = None) -> dict:
    layers = [
        ("default", DEFAULTS),
        ("global", _read(Path(global_path or os.environ.get(
            "BB_HUGE_PROVIDER_CONFIG", Path(__file__).resolve().parents[2] / "provider-settings.json"
        )))),
        ("program", _read(Path(workspace) / ".bb-provider.json")),
        ("runtime", {k: v for k, v in (overrides or {}).items() if v is not None}),
    ]
    values, sources = {}, {}
    for source, layer in layers:
        for key in DEFAULTS:
            if key in layer:
                values[key], sources[key] = layer[key], source
    if values["backend"] not in BACKENDS:
        raise ValueError(f"backend must be one of {sorted(BACKENDS)}")
    if values["model"] is not None and not isinstance(values["model"], str):
        raise ValueError("model must be a string or null")
    if values["budget_usd"] is not None:
        try:
            values["budget_usd"] = float(values["budget_usd"])
        except (TypeError, ValueError) as exc:
            raise ValueError("budget_usd must be a positive number or null") from exc
        if values["budget_usd"] <= 0:
            raise ValueError("budget_usd must be a positive number or null")
    return {"values": values, "sources": sources}
