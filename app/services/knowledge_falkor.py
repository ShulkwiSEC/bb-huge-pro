"""Optional FalkorDB index of approved shared document identities.

The authoritative excerpt and approval checks remain in knowledge.py.
"""

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

GRAPH = "bb_approved_shared"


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
        "CREATE (g:KnowledgeGeneration {id:$generation, name:'generation'}) "
        "FOREACH (row IN $rows | "
        "CREATE (g)-[:CONTAINS]->(d:KnowledgeDocument {id:row.id, name:row.id, revision:row.revision, "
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
        {"generation": snapshot["generation"], "rows": rows, "references": references, "relations": relations},
        timeout=45000,
    )


def verified_order(config, snapshot):
    result = _graph(config).ro_query(
        "MATCH (g:KnowledgeGeneration) WHERE g.id=$generation "
        "OPTIONAL MATCH (g)-[:CONTAINS]->(d:KnowledgeDocument) "
        "RETURN g.id,d.id,d.revision ORDER BY d.id",
        {"generation": snapshot["generation"]}, timeout=1500,
    ).result_set
    expected = {key: document["revision"] for key, document in snapshot["documents"].items()}
    projected = [(row[1], row[2]) for row in result if row[1] is not None]
    if not result or len(projected) != len(expected) or dict(projected) != expected:
        raise ValueError("FalkorDB generation differs from the approved snapshot")
    return [row[1] for row in result if row[1] is not None]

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


def shared_concept_index(config):
    """Approved shared concepts with the pointers a program graph keeps (name, kind, document count, top document paths).

    A document counts when it is about the concept or about a concept that relates to it (a CWE reaches the documents of its
    class); the taxonomy document defines the vocabulary and is not knowledge about a concept, so it never counts.
    """
    rows = _graph(config).ro_query(
        "MATCH (c:KnowledgeConcept) "
        "OPTIONAL MATCH (c)<-[:ABOUT]-(d1:KnowledgeDocument) WHERE d1.id <> 'knowledge-taxonomy' "
        "OPTIONAL MATCH (c)<-[:RELATES]-(:KnowledgeConcept)<-[:ABOUT]-(d2:KnowledgeDocument) WHERE d2.id <> 'knowledge-taxonomy' "
        "WITH c, collect(DISTINCT d1.source_path) AS direct, collect(DISTINCT d2.source_path) AS related "
        "RETURN c.id, c.name, c.kind, size(direct) + size(related), (direct + related)[0..3] ORDER BY c.id",
        timeout=30000).result_set
    return {row[0]: {"name": row[1], "kind": row[2], "documents": row[3], "top": row[4]} for row in rows}
