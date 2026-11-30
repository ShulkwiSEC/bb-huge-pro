"""Bounded FalkorDB projection of reviewed builder documents."""

import fcntl
import hashlib
import json
import time
from pathlib import Path

from flask import current_app

from .. import db
from . import graphrag_builder as builder, knowledge_falkor

GRAPH = "bb_graphrag_builder"
SOURCE_LIMIT = 100
GENERATION_FORMAT = "bb-graphrag-projection-v1"
READ_PROJECTION_STATE = """
MATCH (g:BuilderGeneration) RETURN 'generation' AS kind, g.id AS value
UNION ALL MATCH (n) RETURN 'nodes' AS kind, count(n) AS value
UNION ALL MATCH ()-[r]->() RETURN 'relationships' AS kind, count(r) AS value
"""


class GraphRAGProjectionCredential(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), nullable=False)
    ciphertext = db.Column(db.Text, nullable=False)
    socket_path = db.Column(db.String(512))



class GraphRAGProjectionSchedule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    checked_at = db.Column(db.BigInteger, nullable=False)
    destination = db.Column(db.String(64), nullable=False)


def installation_socket():
    socket = current_app.config.get("KNOWLEDGE_FALKOR_SOCKET")
    if isinstance(socket, str) and len(socket) <= 512 and Path(socket).is_absolute() and not any(
        ord(char) < 32 for char in socket
    ):
        return socket
    return None


def projection_writer():
    credential = db.session.get(GraphRAGProjectionCredential, 1)
    if credential is None:
        return None
    socket = credential.socket_path or installation_socket()
    if not socket or not Path(socket).is_absolute() or not Path(socket).is_socket():
        return None
    password = builder._cipher().decrypt(credential.ciphertext.encode()).decode()
    return knowledge_falkor._client(socket, credential.username, password, "builder").select_graph(GRAPH)


# Stable labels and parameters keep source content out of the query language.
REPLACE = """
OPTIONAL MATCH (old)
WITH collect(old) AS previous
FOREACH (node IN previous | DETACH DELETE node)
CREATE (g:BuilderGeneration {id:$generation})
FOREACH (source IN $sources |
    CREATE (g)-[:CONTAINS]->(d:BuilderDocument {id:source.id, revision:source.revision, name:source.name})
    FOREACH (entity IN source.nodes |
        CREATE (d)-[:MENTIONS]->(:BuilderEntity {id:entity.id, name:entity.label, kind:entity.type})))
WITH g UNWIND $edges AS edge
MATCH (g)-[:CONTAINS]->(d:BuilderDocument {id:edge.document})
MATCH (d)-[:MENTIONS]->(a:BuilderEntity {id:edge.source})
MATCH (d)-[:MENTIONS]->(b:BuilderEntity {id:edge.target})
CREATE (a)-[:BUILDER_RELATION {kind:edge.type}]->(b)
"""


def sync_projection(apply=False, *, force=False, scheduled=False):
    if not apply:
        return _sync_projection(False)
    database = db.engine.url.database
    if db.engine.url.get_backend_name() == "sqlite" and database and database != ":memory:":
        database_path = Path(database).resolve()
        lock_path = database_path.with_name(database_path.name + ".graphrag-falkor.lock")
    else:
        lock_path = Path(current_app.instance_path) / "graphrag-falkor.lock"
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"state": "busy"}
        return _sync_projection(True, force=force, scheduled=scheduled)


def _sync_projection(apply, *, force=False, scheduled=False):
    config = builder.settings()
    if config.falkor_projection == "off":
        return {"state": "disabled"}
    sources, edges = [], []
    if config.falkor_projection == "publish":
        model = builder.GraphRAGSource
        query = builder.visible_sources(config).where(model.state == "approved")
        rows = db.session.scalars(query.order_by(model.id.desc()).limit(config.projection_limit or SOURCE_LIMIT))
        for row in rows:
            sources.append({"id": str(row.id), "revision": row.revision, "name": row.name,
                            "nodes": [{key: item[key] for key in ("id", "label", "type")} for item in row.graph["nodes"]]})
            edges.extend(
                {**{key: edge[key] for key in ("source", "target", "type")}, "document": str(row.id)}
                for edge in row.graph["edges"]
            )
    if not apply:
        return {"state": "report-only", "sources": len(sources)}
    payload = {"sources": sources, "edges": edges}
    generation_input = json.dumps([GENERATION_FORMAT, payload], sort_keys=True)
    generation = hashlib.sha256(generation_input.encode()).hexdigest()
    schedule_key = None
    if scheduled and not force and config.falkor_projection == "publish" and config.projection_minutes:
        credential = db.session.get(GraphRAGProjectionCredential, 1)
        if credential is None:
            return {"state": "unconfigured"}
        schedule_key = hashlib.sha256(json.dumps([
            credential.socket_path or installation_socket(),
            credential.username, credential.ciphertext, generation,
        ]).encode()).hexdigest()
        schedule = db.session.get(GraphRAGProjectionSchedule, 1)
        if schedule and schedule.destination == schedule_key:
            elapsed = int(time.time()) - schedule.checked_at
            if 0 <= elapsed < config.projection_minutes * 60:
                return {"state": "deferred"}
    graph = projection_writer()
    if graph is None:
        return {"state": "unconfigured"}
    documents_and_entities = len(sources) + sum(len(source["nodes"]) for source in sources)
    expected = {
        ("generation", generation), ("nodes", 1 + documents_and_entities),
        ("relationships", documents_and_entities + len(edges)),
    }
    remote_state = [] if force else graph.query(READ_PROJECTION_STATE, timeout=1500).result_set
    if len(remote_state) == len(expected) and {tuple(row) for row in remote_state} == expected:
        state = "unchanged"
    else:
        graph.query(REPLACE, {**payload, "generation": generation}, timeout=5000)
        state = "published" if sources else "cleared"
    if schedule_key:
        db.session.merge(GraphRAGProjectionSchedule(id=1, checked_at=int(time.time()), destination=schedule_key))
    elif (schedule := db.session.get(GraphRAGProjectionSchedule, 1)) is not None:
        db.session.delete(schedule)
    db.session.commit()
    return {"state": state, "sources": len(sources)}
