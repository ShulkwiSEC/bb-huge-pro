"""Deterministic, side-effect-free Pattern matching primitives."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic
from typing import Any


TRUE = "true"
FALSE = "false"
UNKNOWN = "unknown"
TRUSTED_ASSERTIONS = {"observed", "confirmed"}
MAX_GRAPH_STATES = 10_000


@dataclass(frozen=True)
class Fact:
    value: Any
    assertion: str = "observed"
    source_ref: str | None = None


@dataclass(frozen=True)
class TargetNode:
    key: str
    kind: str
    assertion: str = "observed"
    source_ref: str | None = None


@dataclass(frozen=True)
class TargetEdge:
    source: str
    relation: str
    target: str
    assertion: str = "observed"
    source_ref: str | None = None


@dataclass
class TargetView:
    signals: dict[str, list[Fact]] = field(default_factory=dict)
    fields: dict[str, Any] = field(default_factory=dict)
    nodes: dict[str, TargetNode] = field(default_factory=dict)
    edges: list[TargetEdge] = field(default_factory=list)

    def add_signal(self, signal: str, *, assertion: str = "observed", source_ref: str | None = None) -> None:
        self.signals.setdefault(signal, []).append(Fact(True, assertion, source_ref))

    def trusted_signal(self, signal: str) -> bool:
        return any(fact.assertion in TRUSTED_ASSERTIONS for fact in self.signals.get(signal, ()))

    def signal_sources(self, signal: str) -> list[str]:
        return sorted({fact.source_ref for fact in self.signals.get(signal, ()) if fact.source_ref})


def _truth_all(values: list[str]) -> str:
    if FALSE in values:
        return FALSE
    return UNKNOWN if UNKNOWN in values else TRUE


def _truth_any(values: list[str]) -> str:
    if TRUE in values:
        return TRUE
    return UNKNOWN if UNKNOWN in values else FALSE


def _field_value(fields: dict[str, Any], path: str) -> tuple[bool, Any]:
    value: Any = fields
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def _compare(value: Any, expression: dict[str, Any]) -> str:
    for operator in ("eq", "in", "contains", "prefix", "suffix", "gte", "lte"):
        if operator not in expression:
            continue
        expected = expression[operator]
        try:
            if operator == "eq":
                result = value == expected
            elif operator == "in":
                result = value in expected
            elif operator == "contains":
                result = expected in value
            elif operator == "prefix":
                result = isinstance(value, str) and value.startswith(expected)
            elif operator == "suffix":
                result = isinstance(value, str) and value.endswith(expected)
            elif operator == "gte":
                result = value >= expected
            else:
                result = value <= expected
        except (TypeError, ValueError):
            return UNKNOWN
        return TRUE if result else FALSE
    return TRUE if bool(value) else FALSE


def _path_expression(expression: dict[str, Any], operator: str) -> tuple[str | None, dict[str, Any]]:
    raw = expression.get(operator)
    if isinstance(raw, dict):
        return raw.get("path"), raw
    return raw if isinstance(raw, str) else None, expression


def evaluate_predicate(
    expression: dict[str, Any] | None,
    target: TargetView,
    bindings: dict[str, str] | None = None,
) -> str:
    """Evaluate the bounded data AST with Kleene three-valued logic."""
    if not expression:
        return TRUE
    if "all" in expression:
        return _truth_all([evaluate_predicate(item, target, bindings) for item in expression["all"]])
    if "any" in expression:
        return _truth_any([evaluate_predicate(item, target, bindings) for item in expression["any"]])
    if "not" in expression:
        value = evaluate_predicate(expression["not"], target, bindings)
        return {TRUE: FALSE, FALSE: TRUE}.get(value, UNKNOWN)
    if "signal" in expression:
        signal = expression["signal"]
        if target.trusted_signal(signal):
            return TRUE
        return UNKNOWN if signal not in target.signals else FALSE
    if "exists" in expression:
        exists, value = _field_value(target.fields, expression["exists"])
        return TRUE if exists and value is not None else FALSE
    if "field" in expression:
        path, comparison = _path_expression(expression, "field")
        exists, value = _field_value(target.fields, path) if path else (False, None)
        return _compare(value, comparison) if exists else UNKNOWN
    if "count" in expression:
        path, comparison = _path_expression(expression, "count")
        exists, value = _field_value(target.fields, path) if path else (False, None)
        if not exists:
            return UNKNOWN
        try:
            return _compare(len(value), comparison)
        except TypeError:
            return UNKNOWN
    if "edge" in expression:
        source, relation, destination = expression["edge"]
        if bindings and source in bindings and destination in bindings:
            source, destination = bindings.get(source), bindings.get(destination)
            matching = [
                edge for edge in target.edges
                if edge.source == source and edge.relation == relation and edge.target == destination
            ]
        else:
            matching = [
                edge for edge in target.edges
                if edge.relation == relation
                and target.nodes.get(edge.source)
                and target.nodes[edge.source].kind == source
                and target.nodes.get(edge.target)
                and target.nodes[edge.target].kind == destination
            ]
        if any(edge.assertion in TRUSTED_ASSERTIONS for edge in matching):
            return TRUE
        return UNKNOWN if not matching else FALSE
    return UNKNOWN


def _edge_exists(target: TargetView, source: str, relation: str, destination: str, required: bool) -> bool:
    allowed = TRUSTED_ASSERTIONS if required else TRUSTED_ASSERTIONS | {"inferred", "predicted"}
    return any(
        edge.source == source
        and edge.relation == relation
        and edge.target == destination
        and edge.assertion in allowed
        for edge in target.edges
    )


def bind_graph(
    graph: dict[str, Any] | None,
    target: TargetView,
    *,
    timeout_ms: int = 75,
    max_states: int = MAX_GRAPH_STATES,
) -> dict[str, Any]:
    """Bind a small typed Pattern graph to a target graph with bounded backtracking."""
    if not graph or not graph.get("nodes"):
        return {"status": "matched", "bindings": {}, "matched_edges": [], "missing": []}
    pattern_nodes = {node["key"]: node for node in graph.get("nodes", [])}
    pattern_edges = graph.get("edges", [])
    candidates: dict[str, list[str | None]] = {}
    for key, node in pattern_nodes.items():
        allowed_assertions = TRUSTED_ASSERTIONS if node.get("required", True) else TRUSTED_ASSERTIONS | {
            "inferred", "predicted"
        }
        choices = sorted(
            candidate.key for candidate in target.nodes.values()
            if candidate.kind == node["kind"] and candidate.assertion in allowed_assertions
        )
        if not node.get("required", True):
            choices.append(None)
        candidates[key] = choices

    order = sorted(
        pattern_nodes,
        key=lambda key: (
            not pattern_nodes[key].get("required", True),
            len(candidates[key]),
            -sum(edge["from"] == key or edge["to"] == key for edge in pattern_edges),
            key,
        ),
    )
    deadline = monotonic() + max(timeout_ms, 1) / 1000
    states = 0
    best: dict[str, str] | None = None

    def compatible(key: str, candidate: str | None, bindings: dict[str, str]) -> bool:
        if candidate is None:
            return not pattern_nodes[key].get("required", True)
        for edge in pattern_edges:
            if edge["from"] == key and edge["to"] in bindings:
                if edge.get("required", True) and not _edge_exists(
                    target, candidate, edge["relation"], bindings[edge["to"]], True
                ):
                    return False
            elif edge["to"] == key and edge["from"] in bindings:
                if edge.get("required", True) and not _edge_exists(
                    target, bindings[edge["from"]], edge["relation"], candidate, True
                ):
                    return False
        return True

    def search(index: int, bindings: dict[str, str], used: set[str]) -> None:
        nonlocal best, states
        if best is not None or monotonic() >= deadline or states >= max_states:
            return
        states += 1
        if index == len(order):
            best = dict(bindings)
            return
        key = order[index]
        for candidate in candidates[key]:
            if candidate is not None and candidate in used:
                continue
            if not compatible(key, candidate, bindings):
                continue
            if candidate is None:
                search(index + 1, bindings, used)
            else:
                bindings[key] = candidate
                used.add(candidate)
                search(index + 1, bindings, used)
                used.remove(candidate)
                del bindings[key]

    search(0, {}, set())
    if best is None and (monotonic() >= deadline or states >= max_states):
        return {"status": "deferred", "bindings": {}, "matched_edges": [], "missing": [], "states": states}
    if best is None:
        missing = [key for key in order if pattern_nodes[key].get("required", True)]
        return {"status": "partial", "bindings": {}, "matched_edges": [], "missing": missing, "states": states}

    matched_edges = []
    missing = []
    for edge in pattern_edges:
        source, destination = best.get(edge["from"]), best.get(edge["to"])
        if source and destination and _edge_exists(target, source, edge["relation"], destination, edge.get("required", True)):
            matched_edges.append([edge["from"], edge["relation"], edge["to"]])
        elif edge.get("required", True):
            missing.append([edge["from"], edge["relation"], edge["to"]])
    return {
        "status": "matched" if not missing else "partial",
        "bindings": best,
        "matched_edges": matched_edges,
        "missing": missing,
        "states": states,
    }


def _optional_signal(entry: str | dict[str, Any]) -> tuple[str, float]:
    return (entry, 1.0) if isinstance(entry, str) else (entry["id"], float(entry.get("weight", 1)))


def match_pattern(spec: dict[str, Any], target: TargetView, *, timeout_ms: int = 75) -> dict[str, Any]:
    """Return a deterministic match verdict and complete explanation trace."""
    started = monotonic()
    signals = spec.get("signals") or {}
    required = list(signals.get("required") or [])
    optional = [_optional_signal(item) for item in signals.get("optional") or []]
    negative = list(signals.get("negative") or [])
    matched_required = [signal for signal in required if target.trusted_signal(signal)]
    missing_required = [signal for signal in required if signal not in matched_required]
    matched_optional = [(signal, weight) for signal, weight in optional if target.trusted_signal(signal)]
    contradictory = [signal for signal in negative if target.trusted_signal(signal)]

    graph = bind_graph(spec.get("graph"), target, timeout_ms=timeout_ms)
    predicate = evaluate_predicate(spec.get("predicate"), target, graph.get("bindings"))
    if contradictory or predicate == FALSE:
        status = "rejected"
    elif graph["status"] == "deferred":
        status = "structural_match_deferred"
    elif missing_required or predicate == UNKNOWN or graph["status"] != "matched":
        status = "partial"
    else:
        status = "matched"

    optional_total = sum(weight for _, weight in optional)
    optional_hit = sum(weight for _, weight in matched_optional)
    required_ratio = len(matched_required) / len(required) if required else 1.0
    optional_ratio = optional_hit / optional_total if optional_total else 1.0
    graph_edges = spec.get("graph", {}).get("edges", []) if spec.get("graph") else []
    required_edges = sum(edge.get("required", True) for edge in graph_edges)
    graph_ratio = len([edge for edge in graph.get("matched_edges", [])]) / required_edges if required_edges else 1.0
    score = max(0, round((required_ratio * 60 + optional_ratio * 20 + min(graph_ratio, 1) * 20) - len(contradictory) * 25, 3))
    confidence = "high" if status == "matched" else "low"
    if status == "matched" and any(
        len(target.signal_sources(signal)) == 1 for signal in required
    ):
        confidence = "medium"

    return {
        "pattern_id": spec.get("pattern_id"),
        "pattern_version": spec.get("version"),
        "status": status,
        "score": score,
        "confidence": confidence,
        "matched_signals": sorted(matched_required + [signal for signal, _ in matched_optional]),
        "missing_signals": sorted(missing_required),
        "contradictory_signals": sorted(contradictory),
        "predicate": predicate,
        "graph": graph,
        "sources": {signal: target.signal_sources(signal) for signal in matched_required},
        "matcher_version": 1,
        "elapsed_ms": round((monotonic() - started) * 1000, 3),
    }


def normalize_target(data: dict[str, Any], allowed_signals: set[str]) -> TargetView:
    """Create signals only from typed portal fields; prose is never interpreted."""
    target = TargetView(fields=data.get("fields") or {})

    def emit(signal: str, source_ref: str) -> None:
        if signal in allowed_signals:
            target.add_signal(signal, source_ref=source_ref)

    program = data.get("program") or {}
    emit(f"field.{str(program.get('field', '')).lower()}", "program")
    for technology in program.get("tech_stack") or []:
        slug = str(technology).strip().lower().replace(" ", "_")
        emit(f"technology.{slug}", "program.tech_stack")
    for asset in data.get("assets") or []:
        emit(f"asset.{asset.get('kind')}", f"asset:{asset.get('id')}")
    for endpoint in data.get("endpoints") or []:
        emit(f"protocol.{endpoint.get('protocol')}", f"endpoint:{endpoint.get('id')}")
        if endpoint.get("auth_required") is True:
            emit("auth.required", f"endpoint:{endpoint.get('id')}")
        elif endpoint.get("auth_required") is False:
            emit("auth.not_required", f"endpoint:{endpoint.get('id')}")
    for observation in data.get("observations") or []:
        emit(f"observation.{observation.get('category')}", f"observation:{observation.get('id')}")
    return target
