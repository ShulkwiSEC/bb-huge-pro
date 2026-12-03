"""Canonical publication of approved GraphRAG Builder knowledge.

SQLite stays authoritative (a human approves each source). Approved sources become *reviewed documents* with canonical
concept ids and typed relations, then flow through the same pipeline as every other shared document:
manifest -> snapshot -> `bb_approved_shared`. Nothing here talks to FalkorDB, and it works without the web app, so the
sync worker and `scripts/publish-knowledge-browser` can call it with just the database path.
"""

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import reference_cards
from .knowledge_identity import builder_document_id, concept_id, relation_kind

SKILL_PREFIX = "skill:"
MAX_CONCEPTS = 80
MAX_RELATIONS = 300
MAX_TEXT = 200_000
MAX_DOCUMENTS = 2500   # the shared manifest holds at most 5000 documents; the rest is the pinned corpus, taxonomy and reference cards


def _document(row, root):
    graph = json.loads(row["graph"])
    nodes = {n["id"]: n for n in graph["nodes"]}
    degree = {key: 0 for key in nodes}
    for edge in graph["edges"]:
        degree[edge["source"]] += 1
        degree[edge["target"]] += 1
    name = row["name"]
    entities, concepts, relations = {}, [], []
    if name.startswith(SKILL_PREFIX):
        card = reference_cards.skill_card(root, name[len(SKILL_PREFIX):])
        if card is None:
            return None
        concepts, entities, text, attribution, title = card["concepts"], card["entities"], card["text"], card["attribution"], None
    else:
        ids = {}
        for key in sorted(nodes, key=lambda k: (-degree[k], k)):
            cid = concept_id(nodes[key]["type"], nodes[key]["label"])
            if cid and len(ids) < MAX_CONCEPTS and cid not in ids.values():
                ids[key] = cid
                entities[cid] = {"label": nodes[key]["label"][:120], "type": nodes[key]["type"][:40]}
        concepts = sorted(set(ids.values()))
        seen = set()
        for edge in graph["edges"]:
            a, b, kind = ids.get(edge["source"]), ids.get(edge["target"]), relation_kind(edge["type"])
            if a and b and kind and a != b and (a, kind, b) not in seen and len(relations) < MAX_RELATIONS:
                seen.add((a, kind, b))
                relations.append([a, kind, b])
        facts = [f"- {nodes[e['source']]['label']} — {e['type']} → {nodes[e['target']]['label']}" for e in graph["edges"]]
        facts += [f"- {n['label']} ({n['type']})" for k, n in nodes.items() if degree[k] == 0]
        text = "Reviewed facts:\n" + "\n".join(facts)
        if row["kind"] in {"text", "pdf"}:
            text += "\n\nSource text:\n" + row["content"]
        text = text[:MAX_TEXT]
        attribution = f"GraphRAG Builder source #{row['id']} \"{name}\" revision {row['revision']}, human-reviewed"
        title = name
    if not concepts or not text.strip():
        return None
    body = text if title is None else f"# {title}\n\n{text}\n"
    return {"id": builder_document_id(row["id"]), "path": f"builder/gr-{row['id']}.md", "concepts": concepts,
            "relations": sorted(relations), "entities": {k: entities[k] for k in sorted(entities)},
            "attribution": attribution[:240], "text": body}


def approved_documents(db_path, repo_root, *, now=None):
    """The reviewed documents for every approved, unexpired source, in a stable order."""
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        try:
            settings = connection.execute("SELECT retention_days, projection_limit FROM graph_rag_settings WHERE id = 1").fetchone()
        except sqlite3.OperationalError as error:
            if "no such table: graph_rag_settings" in str(error):
                return []
            raise
        retention = settings["retention_days"] if settings else 0
        limit = min((settings["projection_limit"] if settings else 100) or 100, MAX_DOCUMENTS)
        query = "SELECT id, name, kind, content, graph, revision, created_at FROM graph_rag_source WHERE state = 'approved' AND graph IS NOT NULL"
        args = []
        if retention:
            cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention)
            query += " AND created_at >= ?"
            args.append(cutoff.strftime("%Y-%m-%d %H:%M:%S"))
        rows = connection.execute(query + " ORDER BY id DESC LIMIT ?", [*args, limit]).fetchall()
    finally:
        connection.close()
    documents = (_document(row, repo_root) for row in rows)
    return sorted((d for d in documents if d), key=lambda d: d["id"])


def fingerprint(documents):
    """Changes whenever any approved document or its concepts change, so the sync worker knows to republish."""
    payload = json.dumps([[d["id"], d["attribution"], hashlib.sha256(d["text"].encode()).hexdigest(), d["concepts"], d["relations"]]
                          for d in documents], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()
