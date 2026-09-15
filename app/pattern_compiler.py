"""Atomic Pattern compiler and read queries.

Canonical `memory/patterns/*.md` notes are the source of truth. This module
validates the whole input, then replaces the derived rows in the portal database
in one transaction under an OS file lock, advancing a single registry generation.
On any failure the last good generation stays queryable and the error is recorded.

The compiler is a local operation (CLI / management call), never run implicitly at
portal startup. It resolves the same Flask `DATABASE_URL` as the portal, so the
lock sits beside the authoritative SQLite database following `app.continuity`.
"""

from __future__ import annotations

import fcntl
import glob
import hashlib
import os
import time
from contextlib import contextmanager

from flask import current_app

from . import db, pattern_schema as schema
from .models import (
    PatternDefinition,
    PatternEdge,
    PatternNode,
    PatternRegistryState,
    PatternRelation,
    PatternSource,
    PatternTerm,
)

_DERIVED_MODELS = (PatternTerm, PatternNode, PatternEdge, PatternRelation)


class PatternCompilerBusy(RuntimeError):
    """Another compiler holds the build lock beside the database."""


class PatternCompileError(RuntimeError):
    """Validation or the write transaction failed; the last good generation stands."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


# ── Location resolution ────────────────────────────────────────────────────────
def default_patterns_dir() -> str:
    override = os.environ.get("BB_PATTERNS_DIR")
    if override:
        return override
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(repo_root, "memory", "patterns")


def _lock_path() -> str:
    uri = current_app.config["SQLALCHEMY_DATABASE_URI"]
    if uri.startswith("sqlite:///"):
        db_file = uri[len("sqlite:///"):]
        if db_file:  # not the sqlite:// in-memory form
            os.makedirs(os.path.dirname(db_file) or ".", exist_ok=True)
            return db_file + ".patterns.lock"
    os.makedirs(current_app.instance_path, exist_ok=True)
    return os.path.join(current_app.instance_path, "patterns.compile.lock")


@contextmanager
def _compiler_lock(timeout: float = 10.0):
    """Fail-closed exclusive lock beside the authoritative DB (app.continuity
    pattern). Non-blocking with a bounded retry so a stuck holder cannot hang a
    build; raises PatternCompilerBusy on timeout."""
    path = _lock_path()
    handle = open(path, "a+b")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise PatternCompilerBusy(f"compiler lock held: {path}")
                time.sleep(0.05)
        yield
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        finally:
            handle.close()


# ── Parsing / validation (no DB write) ─────────────────────────────────────────
def discover(patterns_dir: str) -> list[str]:
    """Absolute paths of pattern-definition notes (files with a pattern_id
    frontmatter). Overview notes without frontmatter are skipped."""
    found = []
    for path in sorted(glob.glob(os.path.join(patterns_dir, "**", "*.md"), recursive=True)):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        if schema.looks_like_pattern(text):
            found.append(os.path.abspath(path))
    return found


def _parse_path(path: str) -> schema.ParsedPattern:
    with open(path, encoding="utf-8") as handle:
        return schema.parse_pattern(handle.read(), source_path=os.path.abspath(path))


def parse_corpus(patterns_dir: str) -> tuple[list[schema.ParsedPattern], list[str]]:
    """Parse every definition note. Collects per-file and corpus errors instead of
    stopping at the first, so one run reports everything wrong."""
    parsed: list[schema.ParsedPattern] = []
    errors: list[str] = []
    for path in discover(patterns_dir):
        try:
            parsed.append(_parse_path(path))
        except schema.PatternValidationError as exc:
            errors.append(str(exc))
    errors.extend(schema.validate_corpus(parsed))
    return parsed, errors


def check_version_bumps(parsed, existing: dict) -> list[str]:
    """Guard: a version never decreases, and a structured spec change requires a
    strictly higher version. `existing` maps pattern_id -> (version, spec_hash, ...)."""
    errors = []
    for pattern in parsed:
        prior = existing.get(pattern.pattern_id)
        if not prior:
            continue
        old_version, old_spec = prior[0], prior[1]
        if pattern.version < old_version:
            errors.append(
                f"{pattern.pattern_id}: version decreased from {old_version} to {pattern.version}"
            )
        elif pattern.spec_hash != old_spec and pattern.version == old_version:
            errors.append(
                f"{pattern.pattern_id}: structured spec changed without a version bump "
                f"(still version {pattern.version})"
            )
    return errors


def check_deletions(removed_ids, existing: dict) -> list[str]:
    """Guard: a source may disappear only for an already-deprecated definition.
    `existing` maps pattern_id -> (version, spec_hash, status, source_path)."""
    errors = []
    for pattern_id in sorted(removed_ids):
        _, _, status, source_path = existing[pattern_id]
        if status != "deprecated":
            errors.append(
                f"{pattern_id}: {status} definition removed ({source_path}); deprecate it first"
            )
    return errors


def validate(patterns_dir: str | None = None) -> dict:
    """Whole-corpus validation with no database write. Raises PatternCompileError
    if anything is wrong."""
    patterns_dir = patterns_dir or default_patterns_dir()
    if not os.path.isdir(patterns_dir):
        raise PatternCompileError([f"patterns directory not found: {patterns_dir}"])
    parsed, errors = parse_corpus(patterns_dir)
    existing = _existing_definitions()
    errors.extend(check_version_bumps(parsed, existing))
    errors.extend(check_deletions(set(existing) - {p.pattern_id for p in parsed}, existing))
    if errors:
        raise PatternCompileError(errors)
    warnings = [f"{p.source_path}: {w}" for p in parsed for w in p.warnings]
    return {"count": len(parsed), "patterns_dir": patterns_dir, "warnings": warnings}


# ── Registry state helpers ──────────────────────────────────────────────────────
def _get_state() -> PatternRegistryState:
    state = db.session.get(PatternRegistryState, 1)
    if state is None:
        state = PatternRegistryState(id=1, registry_generation=0)
        db.session.add(state)
    return state


def _existing_definitions() -> dict:
    rows = db.session.query(
        PatternDefinition.pattern_id, PatternDefinition.version, PatternDefinition.spec_hash,
        PatternDefinition.status, PatternDefinition.source_path,
    ).all()
    return {pid: (version, spec, status, path) for pid, version, spec, status, path in rows}


def _corpus_digest(pairs) -> str:
    joined = "\n".join(sorted(f"{pid}:{chash}" for pid, chash in pairs))
    return hashlib.sha256(joined.encode()).hexdigest()


def _record_failure(errors):
    """Persist the compile error on the singleton without advancing generation."""
    try:
        db.session.rollback()
        state = _get_state()
        state.last_error = "; ".join(errors)[:4000]
        db.session.commit()
    except Exception:  # noqa: BLE001 - never mask the original compile error
        db.session.rollback()


# ── Row writes ───────────────────────────────────────────────────────────────────
def _delete_pattern_rows(pattern_ids=None, source_paths=None):
    ids = set(pattern_ids or [])
    if source_paths:
        for source in db.session.query(PatternSource).filter(
            PatternSource.source_path.in_(list(source_paths))
        ):
            ids.add(source.pattern_id)
    if not ids:
        return
    id_list = list(ids)
    for model in _DERIVED_MODELS:
        db.session.query(model).filter(model.pattern_id.in_(id_list)).delete(synchronize_session=False)
    db.session.query(PatternDefinition).filter(
        PatternDefinition.pattern_id.in_(id_list)
    ).delete(synchronize_session=False)
    db.session.query(PatternSource).filter(
        PatternSource.pattern_id.in_(id_list)
    ).delete(synchronize_session=False)


def _insert_pattern(parsed: schema.ParsedPattern, generation: int):
    definition = PatternDefinition(
        pattern_id=parsed.pattern_id,
        source_path=parsed.source_path,
        name=parsed.name,
        version=parsed.version,
        status=parsed.status,
        maturity=parsed.maturity,
        automation=parsed.automation,
        summary=parsed.summary,
        body=parsed.body,
        spec_hash=parsed.spec_hash,
        content_hash=parsed.content_hash,
        schema_version=parsed.schema_version,
        generation=generation,
    )
    definition.facets = parsed.facets
    definition.aliases = parsed.aliases
    definition.tags = parsed.tags
    definition.predicate = parsed.predicate
    definition.provenance = parsed.provenance
    definition.review_after = parsed.review_after
    db.session.add(definition)

    for value in parsed.signals["required"]:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_SIGNAL_REQUIRED, value=value))
    for entry in parsed.signals["optional"]:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_SIGNAL_OPTIONAL,
                                   value=entry["id"], weight=entry["weight"]))
    for value in parsed.signals["negative"]:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_SIGNAL_NEGATIVE, value=value))
    for value in parsed.facets:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_FACET, value=value))
    for value in parsed.tags:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_TAG, value=value))
    for value in parsed.required_capabilities:
        db.session.add(PatternTerm(pattern_id=parsed.pattern_id, term_type=schema.TERM_CAPABILITY, value=value))

    for node in parsed.nodes:
        db.session.add(PatternNode(pattern_id=parsed.pattern_id, node_key=node["key"],
                                   kind=node["kind"], required=node["required"]))
    for edge in parsed.edges:
        db.session.add(PatternEdge(pattern_id=parsed.pattern_id, from_key=edge["from"], relation=edge["relation"],
                                   to_key=edge["to"], from_kind=edge["from_kind"], to_kind=edge["to_kind"],
                                   required=edge["required"]))
    for relation, targets in parsed.relationships.items():
        for target in targets:
            db.session.add(PatternRelation(pattern_id=parsed.pattern_id, relation=relation, related_id=target))

    db.session.add(PatternSource(
        source_path=parsed.source_path, pattern_id=parsed.pattern_id, content_hash=parsed.content_hash,
        spec_hash=parsed.spec_hash, schema_version=parsed.schema_version,
        compiler_version=schema.COMPILER_VERSION, generation=generation,
    ))


class _Shim:
    """Duck-typed stand-in for a DB definition during incremental corpus checks."""

    def __init__(self, pattern_id, source_path, relationships):
        self.pattern_id = pattern_id
        self.source_path = source_path
        self.relationships = relationships


def _db_corpus_shims(exclude_source_paths, changed_ids):
    """Compiled definitions not being recompiled. A row whose pattern_id is being
    recompiled from a new path and whose old source is gone is a move, so it is
    dropped; if the old file still exists it stays and surfaces as a duplicate."""
    exclude = set(exclude_source_paths)
    shims = []
    rel_by_id: dict[str, dict] = {}
    for relation in db.session.query(PatternRelation).all():
        rel_by_id.setdefault(relation.pattern_id, {}).setdefault(relation.relation, []).append(relation.related_id)
    for definition in db.session.query(PatternDefinition).all():
        if definition.source_path in exclude:
            continue
        if definition.pattern_id in changed_ids and not os.path.exists(definition.source_path):
            continue
        shims.append(_Shim(definition.pattern_id, definition.source_path, rel_by_id.get(definition.pattern_id, {})))
    return shims


# ── Build ───────────────────────────────────────────────────────────────────────
def build(paths=None, *, patterns_dir=None, full=None, lock_timeout=10.0) -> dict:
    """Compile the corpus into the registry atomically.

    Full build (default) validates and replaces every derived row. Incremental
    build (`paths=[...]`) re-compiles only the named files (a missing file is
    treated as a deletion) after validating the resulting corpus. Either way the
    write is one transaction and one generation advance; a failure keeps the last
    good generation.
    """
    patterns_dir = patterns_dir or default_patterns_dir()
    if not os.path.isdir(patterns_dir):
        raise PatternCompileError([f"patterns directory not found: {patterns_dir}"])
    full = (paths is None) if full is None else full

    with _compiler_lock(lock_timeout):
        existing = _existing_definitions()
        if full:
            changed, errors = parse_corpus(patterns_dir)
            delete_paths: list[str] = []
            removed_ids = set(existing) - {p.pattern_id for p in changed}
        else:
            abs_paths = [os.path.abspath(p) for p in paths]
            changed, delete_paths, errors = [], [], []
            for path in abs_paths:
                if os.path.exists(path):
                    try:
                        changed.append(_parse_path(path))
                    except schema.PatternValidationError as exc:
                        errors.append(str(exc))
                else:
                    delete_paths.append(path)
            changed_ids = {p.pattern_id for p in changed}
            touched = {p.source_path for p in changed} | set(delete_paths)
            removed_ids = {pid for pid, row in existing.items() if row[3] in touched} - changed_ids
            corpus = _db_corpus_shims(touched, changed_ids) + changed
            errors.extend(schema.validate_corpus(corpus))

        errors.extend(check_version_bumps(changed, existing))
        errors.extend(check_deletions(removed_ids, existing))
        if errors:
            _record_failure(errors)
            raise PatternCompileError(errors)

        try:
            generation, count, digest = _write_generation(changed, delete_paths, full)
        except Exception as exc:  # noqa: BLE001 - any write failure keeps the last good generation
            _record_failure([f"registry write failed: {exc}"])
            raise PatternCompileError([f"registry write failed: {exc}"]) from exc

    return {
        "generation": generation,
        "definition_count": count,
        "compiled": [p.pattern_id for p in changed],
        "deleted": len(removed_ids),
        "corpus_digest": digest,
        "full": full,
    }


def _begin_write_transaction():
    """End the read transaction validation used, then open the write transaction.

    pysqlite (legacy transaction control) otherwise issues a deferred BEGIN at the
    first DML, so the RESERVED lock would be taken mid-build. On SQLite we emit
    `BEGIN IMMEDIATE` on the session's connection first: the driver sees a
    transaction already open and adds no BEGIN of its own, and session.commit() /
    rollback() end it as usual. Parsing is already done, so the lock is held only
    for the row replacement. Other backends use the session's normal transaction.
    """
    db.session.rollback()
    connection = db.session.connection()
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def _write_generation(changed, delete_paths, full):
    _begin_write_transaction()
    state = _get_state()
    generation = state.registry_generation + 1

    if full:
        for model in (*_DERIVED_MODELS, PatternDefinition, PatternSource):
            db.session.query(model).delete(synchronize_session=False)
    else:
        _delete_pattern_rows(
            pattern_ids=[p.pattern_id for p in changed],
            source_paths={p.source_path for p in changed} | set(delete_paths),
        )
    db.session.flush()
    for pattern in changed:
        _insert_pattern(pattern, generation)
    db.session.flush()

    pairs = db.session.query(PatternSource.pattern_id, PatternSource.content_hash).all()
    digest = _corpus_digest(pairs)
    state.registry_generation = generation
    state.corpus_digest = digest
    state.compiler_version = schema.COMPILER_VERSION
    state.schema_version = schema.SCHEMA_VERSION
    state.definition_count = len(pairs)
    state.last_error = None
    db.session.commit()
    return generation, len(pairs), digest


# ── Read queries (serve the CLI; the service layer may wrap these later) ────────
def get_definition(pattern_id: str) -> dict | None:
    definition = db.session.get(PatternDefinition, pattern_id)
    if definition is None:
        return None
    data = definition.to_dict(include_body=True)
    signals = data["signals"] = {"required": [], "optional": [], "negative": []}
    capabilities = data["required_capabilities"] = []
    for term in sorted(definition.terms, key=lambda t: t.value):
        if term.term_type == schema.TERM_SIGNAL_REQUIRED:
            signals["required"].append(term.value)
        elif term.term_type == schema.TERM_SIGNAL_OPTIONAL:
            signals["optional"].append({"id": term.value, "weight": term.weight})
        elif term.term_type == schema.TERM_SIGNAL_NEGATIVE:
            signals["negative"].append(term.value)
        elif term.term_type == schema.TERM_CAPABILITY:
            capabilities.append(term.value)
    data["graph"] = {
        "nodes": [n.to_dict() for n in definition.nodes],
        "edges": [e.to_dict() for e in definition.edges],
    }
    data["relationships"] = {}
    for relation in db.session.query(PatternRelation).filter_by(pattern_id=pattern_id):
        data["relationships"].setdefault(relation.relation, []).append(relation.related_id)
    return data


def list_definitions(status=None, maturity=None, facet=None, tag=None, limit=50) -> list[dict]:
    query = db.session.query(PatternDefinition)
    if status:
        query = query.filter(PatternDefinition.status == status)
    if maturity:
        query = query.filter(PatternDefinition.maturity == maturity)
    for term_type, value in ((schema.TERM_FACET, facet), (schema.TERM_TAG, tag)):
        if value:
            query = query.filter(PatternDefinition.pattern_id.in_(
                db.session.query(PatternTerm.pattern_id).filter_by(term_type=term_type, value=value)
            ))
    query = query.order_by(PatternDefinition.name).limit(limit)
    return [definition.to_dict() for definition in query]


def candidates_by_signals(signals, limit=50) -> list[dict]:
    """Posting-list candidate retrieval: union the definitions carrying any of the
    given signals, then rank by required-signal count and weighted optional
    coverage. This is the cheap first stage; the deterministic matcher (owned by
    the service layer) applies predicates and graph binding to the small set."""
    signals = [s for s in signals if isinstance(s, str)]
    if not signals:
        return []
    rows = db.session.query(PatternTerm).filter(
        PatternTerm.value.in_(signals),
        PatternTerm.term_type.in_([
            schema.TERM_SIGNAL_REQUIRED, schema.TERM_SIGNAL_OPTIONAL, schema.TERM_SIGNAL_NEGATIVE
        ]),
    ).all()
    agg: dict[str, dict] = {}
    for term in rows:
        entry = agg.setdefault(term.pattern_id, {
            "pattern_id": term.pattern_id, "required": 0, "optional": 0,
            "optional_weight": 0, "negative": 0,
        })
        if term.term_type == schema.TERM_SIGNAL_REQUIRED:
            entry["required"] += 1
        elif term.term_type == schema.TERM_SIGNAL_OPTIONAL:
            entry["optional"] += 1
            entry["optional_weight"] += term.weight
        else:
            entry["negative"] += 1
    definitions = {
        d.pattern_id: d for d in db.session.query(PatternDefinition).filter(
            PatternDefinition.pattern_id.in_(list(agg))
        )
    } if agg else {}
    results = []
    for pattern_id, entry in agg.items():
        definition = definitions.get(pattern_id)
        if definition is None:
            continue
        entry["name"] = definition.name
        entry["score"] = entry["required"] * 100 + entry["optional_weight"] - entry["negative"] * 1000
        results.append(entry)
    results.sort(key=lambda e: (e["negative"] == 0, e["score"]), reverse=True)
    return results[:limit]


def expand_dependencies(pattern_ids, max_depth=10) -> list[str]:
    """Transitive depends_on closure (ordering/prerequisites). Bounded BFS; the
    corpus is guaranteed acyclic on depends_on by validation."""
    seen = list(pattern_ids)
    frontier = list(pattern_ids)
    for _ in range(max_depth):
        if not frontier:
            break
        rows = db.session.query(PatternRelation.related_id).filter(
            PatternRelation.pattern_id.in_(frontier),
            PatternRelation.relation == "depends_on",
        ).all()
        nxt = [rid for (rid,) in rows if rid not in seen]
        seen.extend(nxt)
        frontier = nxt
    return seen


# ── Doctor ────────────────────────────────────────────────────────────────────
def _disk_manifest(patterns_dir: str):
    """(pattern_id -> content_hash) from disk, plus any parse issues, without a
    full validate — used to detect staleness and manifest drift."""
    manifest, issues = {}, []
    for path in discover(patterns_dir):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            meta, _, _ = schema._split_frontmatter(text)
            pid = (meta or {}).get("pattern_id")
            if not isinstance(pid, str):
                issues.append(f"{path}: missing pattern_id")
                continue
            manifest[pid] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        except (OSError, schema.PatternValidationError) as exc:
            issues.append(f"{path}: {exc}")
    return manifest, issues


def doctor(patterns_dir: str | None = None) -> dict:
    patterns_dir = patterns_dir or default_patterns_dir()
    state = db.session.get(PatternRegistryState, 1)
    report = {
        "patterns_dir": patterns_dir,
        "memory_visible": os.path.isdir(patterns_dir),
        "database_uri": current_app.config["SQLALCHEMY_DATABASE_URI"],
        "registry_generation": state.registry_generation if state else 0,
        "stored_corpus_digest": state.corpus_digest if state else "",
        "compiler_version": state.compiler_version if state else 0,
        "schema_version": state.schema_version if state else 0,
        "definition_count": db.session.query(PatternDefinition).count(),
        "last_error": state.last_error if state else None,
        "issues": [],
    }
    counts = {"by_status": {}, "by_maturity": {}}
    for definition in db.session.query(PatternDefinition.status, PatternDefinition.maturity):
        counts["by_status"][definition.status] = counts["by_status"].get(definition.status, 0) + 1
        counts["by_maturity"][definition.maturity] = counts["by_maturity"].get(definition.maturity, 0) + 1
    report["counts"] = counts

    issues = report["issues"]
    if not report["memory_visible"]:
        issues.append(f"canonical patterns directory not found: {patterns_dir}")
    else:
        disk, disk_issues = _disk_manifest(patterns_dir)
        issues.extend(disk_issues)
        live_digest = _corpus_digest(disk.items())
        report["live_corpus_digest"] = live_digest
        report["digest_match"] = bool(state) and live_digest == state.corpus_digest
        if not report["digest_match"]:
            issues.append("canonical memory differs from compiled registry (run: bb-patterns build)")
        manifest_ids = {s.pattern_id for s in db.session.query(PatternSource.pattern_id)}
        added = set(disk) - manifest_ids
        removed = manifest_ids - set(disk)
        if added:
            issues.append(f"{len(added)} note(s) on disk not compiled: {sorted(added)[:5]}")
        if removed:
            issues.append(f"{len(removed)} compiled definition(s) missing from disk: {sorted(removed)[:5]}")

    # Broken relationship references in the compiled registry.
    known = {pid for (pid,) in db.session.query(PatternDefinition.pattern_id)}
    broken = [
        f"{r.pattern_id} {r.relation} {r.related_id}"
        for r in db.session.query(PatternRelation).all()
        if r.related_id not in known
    ]
    if broken:
        issues.append(f"broken relationship references: {broken[:5]}")

    if state and state.last_error:
        issues.append(f"last compile failed: {state.last_error[:200]}")

    report["ok"] = not issues
    return report
