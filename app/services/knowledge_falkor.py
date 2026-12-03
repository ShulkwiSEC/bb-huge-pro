"""Optional FalkorDB index of approved shared document identities.

The authoritative excerpt and approval checks remain in knowledge.py.
"""

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from .knowledge_identity import document_title

GRAPH = "bb_approved_shared"
METADATA_VERSION = 1


@lru_cache(maxsize=2)
def _client(socket, username, password, version, timeout=2):
    from falkordb import FalkorDB

    return FalkorDB.from_url(f"unix://{quote(socket)}", username=username, password=password,
                             socket_timeout=timeout, socket_connect_timeout=2, max_connections=4)


def _graph(config, writer=False, graph=GRAPH, timeout=2):
    mode = "WRITER" if writer else "READER"
    socket = Path(config["KNOWLEDGE_FALKOR_SOCKET"])
    username = config[f"KNOWLEDGE_FALKOR_{mode}"]
    secret = Path(config[f"KNOWLEDGE_FALKOR_{mode}_SECRET"])
    if not socket.is_absolute() or not username or secret.stat().st_mode & 0o077:
        raise ValueError("FalkorDB requires a local socket and a restricted credential file")
    password = secret.read_text().strip()
    if not password:
        raise ValueError("FalkorDB credential file is empty")
    return _client(str(socket), username, password, secret.stat().st_mtime_ns, timeout).select_graph(graph)


def refresh(config, snapshot):
    """Publish a complete generation in one database query. Canonical data is never written here."""
    rows = [{
        "id": doc_id, "revision": document["revision"], "concepts": document["concepts"],
        "title": document_title(doc_id, document["text"].splitlines()),
        "path": document.get("path", ""), "attribution": document.get("attribution", ""),
        "labels": {k: v["label"] for k, v in document.get("entities", {}).items()},
        "kinds": {k: v["type"] for k, v in document.get("entities", {}).items()},
    } for doc_id, document in sorted(snapshot["documents"].items())]
    relations = [{"doc": doc_id, "a": a, "kind": kind, "b": b}
                 for doc_id, document in sorted(snapshot["documents"].items())
                 for a, kind, b in document.get("relations", [])]
    references = [{"source": doc_id, "target": target}
                  for doc_id, document in sorted(snapshot["documents"].items())
                  for target in document.get("references", [])]
    _graph(config, writer=True, timeout=60).query(   # a full-generation replace can wait for a busy database
        "OPTIONAL MATCH (old) WITH collect(old) AS prior "
        "FOREACH (node IN prior | DETACH DELETE node) "
        "CREATE (g:KnowledgeGeneration {id:$generation, name:'generation', metadata_version:$metadata_version}) "
        "FOREACH (row IN $rows | "
        "CREATE (g)-[:CONTAINS]->(d:KnowledgeDocument {id:row.id, name:row.title, revision:row.revision, "
        "source_path:row.path, attribution:row.attribution}) "
        "FOREACH (key IN row.concepts | MERGE (c:KnowledgeConcept {id:key}) "
        "ON CREATE SET c.name=coalesce(row.labels[key], key), c.kind=row.kinds[key] "
        "ON MATCH SET c.name=coalesce(row.labels[key], c.name), c.kind=coalesce(row.kinds[key], c.kind) "
        "CREATE (d)-[:ABOUT]->(c))) "
        "FOREACH (rel IN $relations | MERGE (a:KnowledgeConcept {id:rel.a}) MERGE (b:KnowledgeConcept {id:rel.b}) "
        "CREATE (a)-[:RELATES {kind:rel.kind, via:rel.doc, assertion:'human', review:'approved'}]->(b)) "
        "WITH g UNWIND $references AS link "
        "MATCH (a:KnowledgeDocument {id:link.source}),(b:KnowledgeDocument {id:link.target}) "
        "CREATE (a)-[:REFERENCES_DOCUMENT]->(b)",
        {"generation": snapshot["generation"], "metadata_version": METADATA_VERSION,
         "rows": rows, "references": references, "relations": relations},
        timeout=45000,
    )


def verified_order(config, snapshot, *, check_metadata=True):
    result = _graph(config).ro_query(
        "MATCH (g:KnowledgeGeneration) WHERE g.id=$generation "
        "OPTIONAL MATCH (g)-[:CONTAINS]->(d:KnowledgeDocument) "
        "RETURN g.metadata_version,d.id,d.revision,d.name,d.source_path,d.attribution ORDER BY d.id",
        {"generation": snapshot["generation"]}, timeout=1500,
    ).result_set
    expected = [
        (key, doc["revision"], document_title(key, doc["text"].splitlines()),
         doc.get("path", ""), doc.get("attribution", ""))
        for key, doc in sorted(snapshot["documents"].items())
    ]
    projected = [tuple(row[1:]) for row in result if row[1] is not None]
    if not result or [r[:2] for r in projected] != [r[:2] for r in expected]:
        raise ValueError("FalkorDB generation differs from the approved snapshot")
    if check_metadata and (result[0][0] != METADATA_VERSION or projected != expected):
        raise ValueError("FalkorDB document metadata differs from the approved snapshot")
    return [row[0] for row in projected]


def reconcile_metadata(config, snapshot):
    """Update only derived titles and metadata version on the exact approved graph."""
    try:
        return len(verified_order(config, snapshot))
    except ValueError:
        verified_order(config, snapshot, check_metadata=False)
    rows = [
        {"id": key, "revision": doc["revision"], "title": document_title(key, doc["text"].splitlines()),
         "path": doc["path"], "attribution": doc["attribution"]}
        for key, doc in sorted(snapshot["documents"].items())
    ]
    result = _graph(config, writer=True).query(
        "MATCH (g:KnowledgeGeneration) WHERE g.id=$generation "
        "OPTIONAL MATCH (d:KnowledgeDocument) "
        "WITH g, collect(d) AS documents "
        "WHERE size(documents)=size($rows) "
        "UNWIND $rows AS row "
        "MATCH (g)-[:CONTAINS]->(d:KnowledgeDocument {id:row.id,revision:row.revision,"
        "source_path:row.path,attribution:row.attribution}) "
        "WITH g, collect(d) AS matched, collect({doc:d,title:row.title}) AS updates "
        "WHERE size(matched)=size($rows) "
        "WITH g, matched, updates, reduce(ids=[], d IN matched | "
        "CASE WHEN d.id IN ids THEN ids ELSE ids + [d.id] END) AS distinct_ids "
        "WHERE size(distinct_ids)=size($rows) "
        "SET g.metadata_version=$metadata_version "
        "WITH updates UNWIND updates AS entry WITH entry.doc AS doc, entry.title AS title "
        "SET doc.name=title RETURN count(doc)",
        {"generation": snapshot["generation"], "metadata_version": METADATA_VERSION, "rows": rows},
        timeout=1500,
    ).result_set
    if result != [[len(rows)]]:
        raise ValueError("FalkorDB metadata reconciliation requires an exact approved graph")
    verified_order(config, snapshot)
    return len(rows)


def _private_graph(scope):
    if type(scope) is not int or scope < 1:
        raise ValueError("Invalid program scope")
    return f"bb_synthetic_program_{scope}"


def refresh_private(config, scope, snapshot):
    """Replace one bounded synthetic graph atomically, preserving BB-HUGE IDs and payloads."""
    if not (config.get("TESTING") is True and config.get("KNOWLEDGE_PRIVATE_LAB") is True):
        raise PermissionError("Private graph writes require a synthetic test app")
    nodes = [{**row, "payload": json.dumps(row, sort_keys=True)} for row in snapshot["nodes"]]
    edges = [{**row, "payload": json.dumps(row, sort_keys=True)} for row in snapshot["edges"]]
    # A fixed relationship type holds the existing predicate as a property, keeping the query static.
    _graph(config, writer=True, graph=_private_graph(scope)).query(
        "OPTIONAL MATCH (old) WITH collect(old) AS prior "
        "FOREACH (node IN prior | DETACH DELETE node) "
        "CREATE (:KnowledgeGeneration {id:$generation}) "
        "FOREACH (row IN $nodes | CREATE (d:ProgramRecord {id:row.id, ref:row.ref, "
        "label:row.label, kind:row.kind, payload:row.payload}) "
        "FOREACH (key IN row.shared_concepts | MERGE (c:SharedConceptReference {id:key}) "
        "CREATE (d)-[:REFERENCES_SHARED]->(c))) "
        "WITH 1 AS done UNWIND $edges AS row "
        "MATCH (a:ProgramRecord {ref:row.source_ref}),(b:ProgramRecord {ref:row.target_ref}) "
        "CREATE (a)-[:PROGRAM_RELATION {id:row.id, predicate:row.predicate, payload:row.payload}]->(b)",
        {"generation": snapshot["generation"], "nodes": nodes, "edges": edges}, timeout=1500,
    )


def verify_private(config, scope, snapshot):
    graph = _graph(config, graph=_private_graph(scope))
    result = graph.ro_query(
        "MATCH (g:KnowledgeGeneration) RETURN 'generation' AS kind,g.id AS value "
        "UNION ALL MATCH (n:ProgramRecord) RETURN 'nodes' AS kind,n.payload AS value "
        "UNION ALL MATCH ()-[r:PROGRAM_RELATION]->() RETURN 'edges' AS kind,r.payload AS value",
        timeout=1500,
    ).result_set
    groups = {"generation": [], "nodes": [], "edges": []}
    for kind, value in result:
        groups[kind].append(value if kind == "generation" else json.loads(value))
    if groups["generation"] != [snapshot["generation"]]:
        raise ValueError("Private projection generation differs from SQLite")
    for key in ("nodes", "edges"):
        if sorted(groups[key], key=lambda row: row["id"]) != sorted(snapshot[key], key=lambda row: row["id"]):
            raise ValueError("Private projection contents differ from SQLite")
