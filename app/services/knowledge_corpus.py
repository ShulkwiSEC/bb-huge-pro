"""Everything that is generated into the shared approved corpus besides the pinned Git documents.

Approved GraphRAG Builder sources and skills, the reviewed taxonomy, and cards for the approved reference collections. One
place decides what is published, so the portal, the sync worker and the publish script always agree.
"""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import graphrag_canonical, reference_cards
from .knowledge_taxonomy import PATH as TAXONOMY_PATH, taxonomy_document

COLLECTIONS = "deployments/knowledge-reference-collections.json"
PINNED_SOURCES = "deployments/knowledge-browser-sources.json"


def generated_documents(db_path, root, *, cards=True):
    docs = graphrag_canonical.approved_documents(db_path, root) + [taxonomy_document()]
    manifest = Path(root) / COLLECTIONS
    if cards and manifest.is_file():
        docs += reference_cards.collection_cards(root, manifest)
    ids = [d["id"] for d in docs]
    if len(ids) != len(set(ids)):
        raise ValueError("Generated documents must have unique ids")
    return docs


def fingerprint(db_path, root):
    """Identify the approved rows, taxonomy, and both pinned source allowlists."""
    parts = [graphrag_canonical.fingerprint(graphrag_canonical.approved_documents(db_path, root)),
             hashlib.sha256(TAXONOMY_PATH.read_bytes()).hexdigest()]
    for name in (COLLECTIONS, PINNED_SOURCES):
        manifest = Path(root) / name
        parts.append(hashlib.sha256(manifest.read_bytes()).hexdigest() if manifest.is_file() else "")
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


WATCH_BOUNDS = {"watch_poll_seconds": (5, 300), "watch_quiet_seconds": (5, 900)}


def watch_policy(db_path):
    """Read overrides without starting the portal or creating a database."""
    if not db_path.is_file():
        return None, None
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)) as connection:
        try:
            row = connection.execute(
                "SELECT watch_poll_seconds, watch_quiet_seconds FROM graph_rag_settings WHERE id=1"
            ).fetchone()
        except sqlite3.OperationalError as error:
            if not str(error).startswith(("no such table:", "no such column:")):
                raise
            row = None
    return tuple(
        value if type(value) is int and lower <= value <= upper else None
        for value, (lower, upper) in zip(row or (None, None), WATCH_BOUNDS.values())
    )
