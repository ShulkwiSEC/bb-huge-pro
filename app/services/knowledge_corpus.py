"""Everything that is generated into the shared approved corpus besides the pinned Git documents.

Approved GraphRAG Builder sources and skills, the reviewed taxonomy, and cards for the approved reference collections. One
place decides what is published, so the portal, the sync worker and the publish script always agree.
"""

import hashlib
import json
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
