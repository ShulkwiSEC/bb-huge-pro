"""Scoped, evidence-first retrieval over approved documents and authoritative portal rows."""

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from .. import db
from ..models import Artifact, Finding, HuntLearningEvent, Hypothesis, Observation, Program, TargetEntity, TargetRelationship
from .graph_ontology import validate_edge
from .knowledge_identity import RELATION
from .recon_graph import graph_entity_dict

CONCEPT = re.compile(r"[a-z][a-z0-9_-]{0,31}:[a-z0-9][a-z0-9._-]{0,95}\Z")
DOCUMENT_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,95}\Z")
RECORDS = {
    "observation": Observation, "hypothesis": Hypothesis, "finding": Finding,
    "artifact": Artifact, "learning_event": HuntLearningEvent,
}
RELATIONS = ("BACKS", "EVIDENCES", "supports", "cites", "reviews", "suggests", "confirmed_by")
MAX_DOCUMENT = 256 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _json_file(path):
    with Path(path).open("rb") as stream:
        return json.load(stream)


def grants(token):
    """Reload the operator-owned allowlist on each request so revocation applies to citations."""
    path = current_app.config.get("KNOWLEDGE_GRANTS_FILE")
    if not path or not token or len(token) > 256:
        raise PermissionError
    try:
        mapping = _json_file(path)
        scope = mapping[digest(token.encode())]
    except (OSError, ValueError, KeyError, TypeError):
        raise PermissionError from None
    if scope != "shared" and (type(scope) is not int or scope < 1):
        raise PermissionError
    return scope


def _approved_file(root, relative):
    path = Path(relative)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError("Document paths must be relative to the approved root")
    with ExitStack() as stack:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        for part in path.parts[:-1]:
            try:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as error:
                raise ValueError("Document directories must exist and contain no symlinks") from error
            stack.callback(os.close, fd)
        try:
            document = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except OSError as error:
            raise ValueError("Document must exist and contain no symlinks") from error
        with os.fdopen(document, "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise ValueError("Document must be a regular, independently owned file")
            data = stream.read(MAX_DOCUMENT + 1)
    if len(data) > MAX_DOCUMENT:
        raise ValueError("Approved document exceeds the size limit")
    return data


def _shared_inputs():
    config = current_app.config
    root = Path(config["KNOWLEDGE_SHARED_ROOT"]).resolve(strict=True)
    programs = Path(config["PROGRAMS_ROOT"]).resolve()
    if root.is_relative_to(programs) or programs.is_relative_to(root):
        raise ValueError("Approved source root must be separate from program workspaces")
    with Path(config["KNOWLEDGE_SHARED_MANIFEST"]).open("rb") as stream:
        manifest = stream.read(1024 * 1024 + 1)
    if len(manifest) > 1024 * 1024:
        raise ValueError("Approved manifest exceeds the size limit")
    entries = json.loads(manifest)
    if not isinstance(entries, list) or len(entries) > 5000:
        raise ValueError("Expected a manifest containing at most 5000 approved documents")
    return root, manifest, entries


def publish_shared():
    root, manifest, entries = _shared_inputs()
    documents = {}
    total_bytes = 0
    for entry in entries:
        doc_id, relative = entry["id"], entry["path"]
        concepts = sorted(set(entry["concepts"]))
        if not isinstance(entry["attribution"], str) or not entry["attribution"].strip():
            raise ValueError("Each approved document requires source attribution")
        if (not DOCUMENT_ID.fullmatch(doc_id) or doc_id in documents
                or any(not CONCEPT.fullmatch(key) for key in concepts)):
            raise ValueError("Invalid or duplicate document or concept identity")
        data = _approved_file(root, relative)
        if not data.strip():
            raise ValueError("Approved documents must contain text")
        total_bytes += len(data)
        if total_bytes > 20 * 1024 * 1024:
            raise ValueError("Approved corpus exceeds the 20 MiB snapshot limit")
        documents[doc_id] = {
            "path": relative, "revision": digest(data), "concepts": concepts,
            "attribution": entry["attribution"], "text": data.decode("utf-8"),
            "references": sorted(set(entry.get("references", []))),
        }
        relations, entities = entry.get("relations", []), entry.get("entities", {})
        if relations:   # typed relationships between this document's concepts (reviewed by a human before approval)
            if (not isinstance(relations, list) or len(relations) > 300 or any(
                    not isinstance(r, list) or len(r) != 3 or r[0] not in concepts or r[2] not in concepts
                    or not isinstance(r[1], str) or not RELATION.fullmatch(r[1]) for r in relations)):
                raise ValueError("Invalid concept relations")
            documents[doc_id]["relations"] = sorted(set(map(tuple, relations)))
            documents[doc_id]["relations"] = [list(r) for r in documents[doc_id]["relations"]]
        if entities:    # display label and entity type per concept
            if (not isinstance(entities, dict) or any(
                    key not in concepts or not isinstance(v, dict) or set(v) - {"label", "type"}
                    or any(not isinstance(x, str) or len(x) > 120 for x in v.values()) for key, v in entities.items())):
                raise ValueError("Invalid concept entities")
            documents[doc_id]["entities"] = dict(sorted(entities.items()))
    for document in documents.values():
        if any(reference not in documents for reference in document["references"]):
            raise ValueError("Document reference is outside the approved manifest")
    snapshot = {"manifest": digest(manifest), "documents": documents}
    snapshot["generation"] = digest(json.dumps(snapshot, sort_keys=True).encode())
    config = current_app.config
    destination = Path(config["KNOWLEDGE_SHARED_SNAPSHOT"])
    resolved = destination.resolve()
    if (resolved.is_relative_to(root) or resolved.is_relative_to(Path(config["PROGRAMS_ROOT"]).resolve())
            or resolved == Path(config["KNOWLEDGE_SHARED_MANIFEST"]).resolve()
            or (config.get("KNOWLEDGE_GRANTS_FILE")
                and resolved == Path(config["KNOWLEDGE_GRANTS_FILE"]).resolve())):
        raise ValueError("Choose an independent destination for the approved snapshot")
    with tempfile.NamedTemporaryFile(dir=destination.parent, mode="w", encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(snapshot, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    return snapshot["generation"]


def refresh_shared_projection():
    from .knowledge_falkor import refresh

    config = current_app.config
    if not config.get("KNOWLEDGE_FALKOR_ENABLED"):
        raise ValueError("The optional FalkorDB projection is disabled")
    root, manifest, _ = _shared_inputs()
    snapshot = _json_file(config["KNOWLEDGE_SHARED_SNAPSHOT"])
    if snapshot["manifest"] != digest(manifest):
        raise ValueError("Publish the current approved snapshot first")
    for document in snapshot["documents"].values():
        if digest(_approved_file(root, document["path"])) != document["revision"]:
            raise ValueError("Publish the current approved snapshot first")
    refresh(config, snapshot)


def _shared_results(query, concepts, limit, citation=None, line_number=None):
    try:
        root, manifest, _ = _shared_inputs()
        snapshot = _json_file(current_app.config["KNOWLEDGE_SHARED_SNAPSHOT"])
        if snapshot["manifest"] != digest(manifest):
            return [], {"status": "stale"}
        documents = snapshot["documents"]
    except (OSError, ValueError, KeyError, TypeError):
        return [], {"status": "unavailable"}

    status = {"status": "current", "generation": snapshot["generation"]}
    order = sorted(documents)
    if current_app.config.get("KNOWLEDGE_FALKOR_ENABLED") and not citation:
        from .knowledge_falkor import verified_order

        try:
            order = verified_order(current_app.config, snapshot)
            status["projection"] = "current"
        except Exception:  # optional network/client errors cannot hide canonical evidence
            current_app.logger.warning("Approved knowledge projection unavailable or out of date")
            status["projection"] = "fallback"
    results = []
    for doc_id in order:
        document = documents[doc_id]
        if citation and (doc_id, document["revision"]) != citation:
            continue
        text = document["text"]
        matched = (query == doc_id or query in document["concepts"]
                   or bool(concepts.intersection(document["concepts"]))
                   or query.casefold() in text.casefold())
        if not citation and not matched:
            continue
        try:
            live = _approved_file(root, document["path"])
        except (OSError, ValueError):
            status["status"] = "stale"
            continue
        if digest(live) != document["revision"]:
            status["status"] = "stale"
            continue
        lines = text.splitlines()
        if line_number is not None and line_number > len(lines):
            continue
        index = (line_number - 1) if line_number is not None else next(
            (i for i, line in enumerate(lines) if query.casefold() in line.casefold()), 0
        )
        title = next((line[2:].strip() for line in lines[:30]
                      if line.startswith("# ") and line[2:].strip()), doc_id)
        results.append({
            "scope": "shared", "id": doc_id, "title": title[:160], "revision": document["revision"],
            "attribution": document["attribution"][:240], "concepts": document["concepts"][:12],
            "locator": f"L{index + 1}", "text": lines[index][:600] if lines else "",
        })
        if len(results) >= limit:
            break
    try:
        _, latest_manifest, _ = _shared_inputs()
        latest_snapshot = _json_file(current_app.config["KNOWLEDGE_SHARED_SNAPSHOT"])
        if digest(latest_manifest) != snapshot["manifest"] or latest_snapshot["generation"] != snapshot["generation"]:
            return [], {"status": "stale"}
    except (OSError, ValueError, KeyError, TypeError):
        return [], {"status": "unavailable"}
    return results, status


def _live_ref(session, scope, ref):
    kind, _, identifier = ref.partition(":")
    model = RECORDS.get(kind)
    return model is not None and session.scalar(select(model.id).where(
        model.program_id == scope, cast(model.id, String) == identifier
    )) is not None


def _source_info(session, program, ref):
    if ref.startswith("recon/"):
        match = re.fullmatch(r"recon/([^:#]+)(?::([1-9][0-9]*)|#record=([1-9][0-9]*))?", ref)
        if not match or not DOCUMENT_ID.fullmatch(program.workspace_slug):
            return None
        relative, line, record = match.groups()
        if Path(relative).suffix.lower() not in {".md", ".txt", ".json", ".jsonl", ".ndjson", ".csv", ".tsv"}:
            return None
        try:
            root = Path(current_app.config["PROGRAMS_ROOT"]).resolve(strict=True)
            data = _approved_file(root, f"{program.workspace_slug}/recon/{relative}")
            if line and int(line) > len(data.splitlines()):
                return None
            if record:
                if Path(relative).suffix.lower() != ".json":
                    return None
                values = json.loads(data)
                if int(record) > (len(values) if isinstance(values, list) else 1):
                    return None
        except (OSError, ValueError):
            return None
        return {"scope": program.id, "locator": ref, "revision": digest(data)}

    portal_ref = ref.removeprefix("portal:")
    kind, _, identifier = portal_ref.partition(":")
    identifier = identifier.split(":", 1)[0]
    model = RECORDS.get(kind)
    if model is None:
        return None
    row = session.scalar(select(model).where(model.program_id == program.id, cast(model.id, String) == identifier))
    if row is None:
        return None
    title = getattr(row, "title", None) or kind.replace("_", " ")
    modified = getattr(row, "updated_at", None) or getattr(row, "created_at", None)
    info = {"scope": program.id, "locator": ref, "label": title[:240],
            "updated_at": modified.isoformat() if modified else None}
    info["revision"] = digest(json.dumps(row.to_dict(), sort_keys=True, default=str).encode())
    return info


def private_citation(scope, edge_id, locator, revision=None):
    if scope == "shared":
        raise PermissionError
    program = db.session.get(Program, scope)
    row = db.session.get(TargetRelationship, edge_id)
    if not program or not row or row.program_id != scope:
        return None
    if not all(_live_ref(db.session, scope, ref) for ref in (row.source_ref, row.target_ref)):
        return None
    if locator != row.evidence_ref and locator not in row.details.get("evidence_refs", []):
        return None
    source = _source_info(db.session, program, locator)
    return source if source and (revision is None or source["revision"] == revision) else None


def _private(session, scope, query, as_of, limit):
    node = TargetEntity
    relation = TargetRelationship
    available = session.get(Program, scope)
    if available is None:
        raise PermissionError
    live = or_(*(and_(node.kind == kind, select(model.id).where(
        model.program_id == scope, cast(model.id, String) == node.canonical_key
    ).exists()) for kind, model in RECORDS.items()))
    base = select(node).where(node.program_id == scope, live)
    exact = or_(node.id == query, node.canonical_key == query,
                node.kind + ":" + node.canonical_key == query)
    candidates = base.order_by(node.id) if query is None else base.where(
        or_(exact, node.label.icontains(query, autoescape=True))
    ).order_by(exact.desc(), node.id)
    nodes = session.scalars(candidates.limit(limit)).all()
    refs = [f"{item.kind}:{item.canonical_key}" for item in nodes]
    edges = []
    if refs:
        visibility = and_(relation.invalid_at.is_(None), relation.expired_at.is_(None))
        if as_of is not None:
            visibility = and_(or_(relation.valid_at.is_(None), relation.valid_at <= as_of),
                              or_(relation.invalid_at.is_(None), relation.invalid_at > as_of))
        edges = session.scalars(select(relation).where(
            relation.program_id == scope, relation.relation.in_(RELATIONS),
            True if query is None else visibility,
            or_(relation.source_ref.in_(refs), relation.target_ref.in_(refs))
        ).order_by(relation.id).limit(limit)).all()
    if query is None and (len(nodes) == limit or len(edges) == limit):
        raise ValueError("Synthetic projection exceeds the record or relationship bound")

    # Explicit links live in the operator-approved private map, keyed by existing entity IDs.
    concepts = set()
    path = current_app.config.get("KNOWLEDGE_PRIVATE_LINKS_DIR")
    links_current = True
    links_by_node = {}
    if path and nodes:
        try:
            links = _json_file(Path(path) / f"{scope}.json")
        except FileNotFoundError:
            links = {}
        except (OSError, ValueError):
            links, links_current = {}, False
        if not isinstance(links, dict):
            links, links_current = {}, False
        for item in nodes:
            keys = links.get(item.id, [])
            if not isinstance(keys, list):
                links_current = False
                continue
            keys = sorted({key for key in keys if isinstance(key, str) and CONCEPT.fullmatch(key)})[:12]
            links_by_node[item.id] = keys
            concepts.update(keys)
    safe_nodes = []
    for item in nodes:
        portal = graph_entity_dict(item)
        safe_nodes.append({
            "scope": scope, "id": item.id, "ref": portal["ref"],
            "kind": item.kind, "label": item.label[:240], "assertion": item.assertion,
            "recorded_at": portal["created_at"], "shared_concepts": links_by_node.get(item.id, []),
        })
    safe_edges = []
    for row in edges:
        if not all(_live_ref(session, scope, ref) for ref in (row.source_ref, row.target_ref)):
            continue
        entry = row.to_dict()
        if entry["details"].get("schema_violation") or validate_edge(
            row.relation, row.source_ref.partition(":")[0], row.target_ref.partition(":")[0], entry["props"]
        ):
            continue
        citations = []
        for ref in dict.fromkeys(filter(None, [row.evidence_ref, *entry["details"].get("evidence_refs", [])])):
            source = _source_info(session, available, ref)
            if source:
                citations.append(source)
            if len(citations) >= 6:
                break
        safe_edges.append({
            "id": row.id, "scope": scope, "predicate": entry["predicate"],
            "source_ref": row.source_ref, "target_ref": row.target_ref,
            "assertion": row.assertion, "confidence": entry["confidence"],
            "review_status": entry["details"].get("review_status"), "props": entry["props"],
            "evidence_refs": [source["locator"] for source in citations],
            "citations": citations,
            "valid_at": entry["valid_at"], "invalid_at": entry["invalid_at"],
            "expired_at": entry["expired_at"],
        })
    subjects = [f"relationship:{edge['id']}" for edge in safe_edges]
    review = HuntLearningEvent
    review_query = select(review.subject_ref, review.outcome).where(
        review.program_id == scope, review.event_type == "relation_review",
        review.subject_ref.in_(subjects), review.outcome.in_(("correct", "incorrect", "corrected"))
    ).distinct()
    if as_of is not None:
        review_query = review_query.where(review.created_at <= as_of)
    outcomes = {}
    for ref, outcome in session.execute(review_query) if subjects else ():
        outcomes.setdefault(ref, set()).add(outcome)
    for edge in safe_edges:
        votes = outcomes.get(f"relationship:{edge['id']}", set())
        edge["contradicted"] = "correct" in votes and bool(votes & {"incorrect", "corrected"})
    generated = session.scalar(select(func.max(node.created_at)).where(node.program_id == scope))
    state = "current" if generated else "unavailable"
    if generated:
        for model, updated in ((Observation, Observation.updated_at), (Hypothesis, Hypothesis.updated_at),
                               (Finding, Finding.updated_at), (Artifact, Artifact.uploaded_at),
                               (HuntLearningEvent, HuntLearningEvent.created_at)):
            if session.scalar(select(model.id).where(
                model.program_id == scope, updated > generated
            ).limit(1)) is not None:
                state = "stale"
                break
        if not links_current:
            state = "stale"
    return safe_nodes, safe_edges, concepts, generated, state


def _program_read(scope, query, as_of, limit):
    with db.engine.connect() as conn:
        sqlite = conn.dialect.name == "sqlite"
        version = conn.exec_driver_sql("PRAGMA data_version").scalar_one() if sqlite else None
        if sqlite:
            conn.exec_driver_sql("BEGIN")
        with Session(bind=conn) as session:
            result = _private(session, scope, query, as_of, limit)
            projection = None
            if (current_app.testing and current_app.config.get("KNOWLEDGE_FALKOR_ENABLED")
                    and current_app.config.get("KNOWLEDGE_PRIVATE_LAB") is True):
                from .knowledge_falkor import verify_private

                try:
                    snapshot = _private_snapshot(session, scope)
                    verify_private(current_app.config, scope, snapshot)
                    projection = "current"
                except Exception:
                    current_app.logger.warning("Synthetic program projection unavailable or stale")
                    projection = "fallback"
            shared, freshness = _shared_results(query, result[2], limit)
        conn.rollback()
        if sqlite and version != conn.exec_driver_sql("PRAGMA data_version").scalar_one():
            # The backing database changed during federation. Discard both
            # private rows and their shared hits, and retry via a new request.
            result = ([], [], set(), None, "stale")
            shared, freshness = [], {"status": "stale"}
            projection = "fallback" if projection is not None else None
        return (*result, projection, shared, freshness)


def _private_snapshot(session, scope):
    nodes, edges, _, _, _ = _private(session, scope, None, None, 97)
    graph = {"scope": scope, "nodes": nodes, "edges": edges}
    payload = json.dumps(graph, sort_keys=True).encode()
    if len(payload) > 256 * 1024:
        raise ValueError("Synthetic projection exceeds the 256 KiB bound")
    return {"generation": digest(payload), **graph}


def refresh_private_lab(scope):
    """Explicit synthetic-only projection, with no startup or operational import path."""
    config = current_app.config
    if not (current_app.testing and config.get("KNOWLEDGE_PRIVATE_LAB") is True
            and config.get("KNOWLEDGE_FALKOR_ENABLED")):
        raise PermissionError("Private projection is restricted to the synthetic test app")
    from .knowledge_falkor import refresh_private

    with db.engine.connect() as conn:
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("BEGIN")
        with Session(bind=conn) as session:
            snapshot = _private_snapshot(session, scope)
    refresh_private(config, scope, snapshot)
    return snapshot["generation"]


def search(scope, query, limit=10, as_of=None):
    query = query.strip()
    if not query or len(query) > 200 or not 1 <= limit <= 25:
        raise ValueError("Provide a query up to 200 characters and a limit from 1 to 25")
    if as_of:
        as_of = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        if as_of.tzinfo:
            as_of = as_of.astimezone(timezone.utc).replace(tzinfo=None)
    private, edges, generation, program_state = [], [], None, None
    projection = None
    if scope == "shared":
        shared, freshness = _shared_results(query, set(), limit)
    else:
        private, edges, _, generation, program_state, projection, shared, freshness = _program_read(
            scope, query, as_of, limit
        )
    partial = freshness["status"] != "current" or (scope != "shared" and program_state != "current")
    result = {
        "scope": scope, "state": "partial" if partial else
        ("results" if shared or private else "no_evidence"),
        "shared": shared, "records": private, "relationships": edges,
        "shared_freshness": freshness, "program_generation": generation.isoformat() if generation else None,
        "program_freshness": program_state,
        "reviewed_conflicts": [edge["id"] for edge in edges if edge["contradicted"]],
        "enrichment": "disabled",
    }
    if projection is not None:
        result["program_projection"] = projection
    # Keep even worst-case Unicode and JSON expansion within a predictable byte budget.
    while len(json.dumps(result, ensure_ascii=True)) > 16000:
        largest = max((shared, private, edges), key=lambda group: len(json.dumps(group, ensure_ascii=True)))
        if not largest:
            break
        largest.pop()
        result["truncated"] = True
    result["reviewed_conflicts"] = [edge["id"] for edge in edges if edge["contradicted"]]
    return result


def shared_citation(doc_id, revision, locator):
    if not re.fullmatch(r"L[1-9][0-9]{0,5}", locator):
        return None
    rows, _ = _shared_results("", set(), 1, citation=(doc_id, revision), line_number=int(locator[1:]))
    return rows[0] if rows else None


def graphify_view(result):
    """Export the already-authorized result as a bounded Graphify node-link view."""
    nodes = [{"id": f"shared:{row['id']}@{row['revision']}", "label": row["id"],
              "source_location": row["locator"], "file_type": "document"} for row in result["shared"]]
    refs = set()
    for row in result["records"]:
        refs.add(row["ref"])
        nodes.append({"id": row["ref"], "label": row["label"], "file_type": row["kind"]})
    links = []
    for edge in result["relationships"]:
        for ref in (edge["source_ref"], edge["target_ref"]):
            if ref not in refs:
                nodes.append({"id": ref, "label": ref, "file_type": "evidence"})
                refs.add(ref)
        links.append({"source": edge["source_ref"], "target": edge["target_ref"],
                      "relation": edge["predicate"], "weight": 1.0,
                      "confidence": "INFERRED" if edge["assertion"] == "inferred" else "EXTRACTED"})
    by_concept = {}
    for item in result["shared"]:
        doc_id = f"shared:{item['id']}@{item['revision']}"
        for concept in item["concepts"]:
            by_concept.setdefault(concept, []).append(doc_id)
    for item in result["records"]:
        targets = {doc for key in item["shared_concepts"] for doc in by_concept.get(key, [])}
        for target in sorted(targets):
            links.append({"source": item["ref"], "target": target, "relation": "references_shared",
                          "weight": 1.0, "confidence": "EXTRACTED"})
    return {"directed": True, "multigraph": False, "nodes": nodes, "links": links,
            "graph": {"scope": result["scope"], "state": result["state"],
                      "program_generation": result["program_generation"],
                      "shared_freshness": result["shared_freshness"]}}
