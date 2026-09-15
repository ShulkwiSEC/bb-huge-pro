"""Deterministic Pattern dependency, action, and policy composition."""

from __future__ import annotations

from copy import deepcopy
from typing import Any


class CompositionError(ValueError):
    pass


def _relations(definition: dict[str, Any], relation: str) -> list[str]:
    return sorted(set((definition.get("relationships") or {}).get(relation) or []))


def _ordered_definitions(definitions: dict[str, dict[str, Any]], selected: list[str]) -> list[str]:
    ordered: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(pattern_id: str) -> None:
        if pattern_id in visiting:
            raise CompositionError(f"Pattern dependency cycle at {pattern_id}")
        if pattern_id in visited:
            return
        if pattern_id not in definitions:
            raise CompositionError(f"Unknown Pattern dependency: {pattern_id}")
        visiting.add(pattern_id)
        definition = definitions[pattern_id]
        for dependency in _relations(definition, "depends_on") + _relations(definition, "specializes"):
            visit(dependency)
        visiting.remove(pattern_id)
        visited.add(pattern_id)
        ordered.append(pattern_id)

    for pattern_id in sorted(set(selected)):
        visit(pattern_id)
    return ordered


def _order_actions(actions: dict[tuple[str, str], dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for action in actions.values():
        if action["key"] in by_key and by_key[action["key"]]["capability"] != action["capability"]:
            raise CompositionError(f"Ambiguous action key across capabilities: {action['key']}")
        by_key[action["key"]] = action
    ordered: list[dict[str, Any]] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(key: str) -> None:
        if key in visiting:
            raise CompositionError(f"Action dependency cycle at {key}")
        if key in visited:
            return
        visiting.add(key)
        for dependency in sorted(set(by_key[key].get("depends_on") or [])):
            if dependency not in by_key:
                raise CompositionError(f"Unknown action dependency: {dependency}")
            visit(dependency)
        visiting.remove(key)
        visited.add(key)
        ordered.append(by_key[key])

    for key in sorted(by_key):
        visit(key)
    return ordered


def compose_patterns(
    definitions: dict[str, dict[str, Any]],
    selected: list[str],
    *,
    capabilities: set[str] | None = None,
    scope_allowed: bool = True,
    risk_allowed: bool = True,
    operator_approved: bool = False,
) -> dict[str, Any]:
    """Compose a plan without executing it or weakening any policy gate."""
    capabilities = capabilities or set()
    order = _ordered_definitions(definitions, selected)
    selected_set = set(order)
    conflicts = sorted({
        tuple(sorted((pattern_id, other)))
        for pattern_id in order
        for other in _relations(definitions[pattern_id], "conflicts_with")
        if other in selected_set and other != pattern_id
    })

    actions: dict[tuple[str, str], dict[str, Any]] = {}
    for pattern_id in order:
        definition = definitions[pattern_id]
        default_automation = definition.get("automation", "operator_only")
        required = set(definition.get("required_capabilities") or [])
        for raw in definition.get("actions") or []:
            action = deepcopy(raw)
            action["key"] = action.get("key") or action.get("action_key")
            if not action["key"]:
                raise CompositionError(f"Pattern {pattern_id} has an action without a key")
            action["capability"] = action.get("capability") or "agent_reasoning"
            action["automation"] = action.get("automation") or default_automation
            action["pattern_id"] = pattern_id
            action_required = required | set(action.get("required_capabilities") or [])
            reasons = []
            if not scope_allowed:
                reasons.append("scope_denied")
            if not risk_allowed:
                reasons.append("risk_denied")
            missing = sorted(action_required - capabilities)
            if missing:
                reasons.append("missing_capabilities:" + ",".join(missing))
            if action["automation"] == "operator_only" and not operator_approved:
                reasons.append("operator_approval_required")
            action["eligible"] = not reasons
            action["eligibility_reasons"] = reasons
            actions[(action["capability"], action["key"])] = action

    return {
        "patterns": order,
        "conflicts": [list(pair) for pair in conflicts],
        "actions": _order_actions(actions),
        "executable": False,
    }
