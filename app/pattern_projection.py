"""Compact, bounded agent views for Pattern definitions and match traces."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any


VIEW_TOKENS = {"recognition": 250, "planning": 500, "execution": 700}


def _clip(value: Any, length: int = 180) -> Any:
    if isinstance(value, str):
        return value if len(value) <= length else value[: length - 1] + "…"
    if isinstance(value, list):
        return [_clip(item, length) for item in value[:10]]
    if isinstance(value, dict):
        return {key: _clip(item, length) for key, item in value.items()}
    return value


def _encoded_size(value: dict[str, Any]) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _fit(value: dict[str, Any], char_limit: int) -> dict[str, Any]:
    """Deterministically prune optional detail until the serialized view fits."""
    if _encoded_size(value) <= char_limit:
        return value
    value["truncated"] = True
    optional = ["actions", "investigation_questions", "implications", "relationships"]
    signal_keys = ["contradictory_signals", "missing_signals", "matched_signals"]
    for key in optional + signal_keys:
        while isinstance(value.get(key), list) and value[key] and _encoded_size(value) > char_limit:
            value[key].pop()
        if _encoded_size(value) <= char_limit:
            return value
    while _encoded_size(value) > char_limit:
        strings = [(len(item), key) for key, item in value.items() if isinstance(item, str) and len(item) > 16]
        if not strings:
            break
        _, key = max(strings)
        value[key] = value[key][: max(16, len(value[key]) // 2)] + "…"
    return value


def render_projection(
    definition: dict[str, Any],
    *,
    view: str = "recognition",
    trace: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if view not in VIEW_TOKENS:
        raise ValueError(f"view must be one of {sorted(VIEW_TOKENS)}")
    trace = trace or {}
    result: dict[str, Any] = {
        "pattern_id": definition.get("pattern_id"),
        "version": definition.get("version"),
        "name": _clip(definition.get("name", ""), 120),
        "summary": _clip(definition.get("summary") or definition.get("meaning") or "", 220),
        "status": definition.get("status"),
        "maturity": definition.get("maturity"),
        "facets": _clip(definition.get("facets") or [], 48),
        "match_status": trace.get("status"),
        "score": trace.get("score"),
        "confidence": trace.get("confidence"),
        "matched_signals": _clip(trace.get("matched_signals") or [], 64),
        "missing_signals": _clip(trace.get("missing_signals") or [], 64),
        "contradictory_signals": _clip(trace.get("contradictory_signals") or [], 64),
    }
    if view in {"planning", "execution"}:
        result.update({
            "relationships": _clip(deepcopy(definition.get("relationships") or {}), 80),
            "implications": _clip(definition.get("implications") or [], 180),
            "investigation_questions": _clip(definition.get("investigation_questions") or [], 180),
        })
    if view == "execution":
        result.update({
            "required_capabilities": _clip(definition.get("required_capabilities") or [], 64),
            "automation": definition.get("automation"),
            "actions": _clip(deepcopy(definition.get("actions") or []), 180),
        })
    result = {key: value for key, value in result.items() if value not in (None, "", [], {})}
    return _fit(result, VIEW_TOKENS[view] * 4)


def estimated_tokens(projection: dict[str, Any]) -> int:
    return (_encoded_size(projection) + 3) // 4
