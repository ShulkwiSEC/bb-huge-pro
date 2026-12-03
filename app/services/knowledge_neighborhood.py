"""Bounded neighbourhoods of approved shared concepts, built once from the published manifest.

The program semantic layers (FalkorDB) and HuntGraph queries both use this, so a concept reached from a program entity shows the
same documents, standards and relations everywhere. Only what a program actually references is materialised, and every list is
capped; the libraries themselves stay in bb_approved_shared and the repository.
"""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from .knowledge_identity import document_title
from .knowledge_taxonomy import TAXONOMY_ID

MAX_DOCS = 4          # documents shown per concept
MAX_RELATED = 6       # related concepts per concept (one typed hop, either direction)
MAX_RELATED_DOCS = 2  # documents shown per related concept


def _manifest_path():
    from . import program_lifecycle
    return program_lifecycle.state_dir() / "approved-manifest.json"


def document_metadata(path=None):
    manifest = Path(path or _manifest_path())
    snapshot = manifest.with_name("approved-snapshot.json")
    try:
        return _document_metadata(manifest, snapshot, manifest.stat().st_mtime_ns, snapshot.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, KeyError):
        return {}


@lru_cache(maxsize=2)
def _document_metadata(manifest, snapshot, manifest_mtime, snapshot_mtime):
    data = json.loads(snapshot.read_text())
    if data["manifest"] != sha256(manifest.read_bytes()).hexdigest():
        return {}
    return {
        key: {"title": document_title(key, doc["text"].splitlines()), "revision": doc["revision"],
              "path": doc["path"], "attribution": doc["attribution"]}
        for key, doc in data["documents"].items()
    }


def display_metadata(ref, metadata):
    doc = metadata.get(ref["id"])
    if doc and (ref["path"], ref["attribution"]) == (doc["path"], doc["attribution"]):
        return {"title": doc["title"], "revision": doc["revision"]}
    return {}


def load(path=None, *, include_metadata=True):
    """concept id -> {name, kind, documents, top, docs, related}; empty when nothing is published yet."""
    try:
        entries = json.loads(Path(path or _manifest_path()).read_text())
    except (OSError, ValueError):
        return {}
    metadata = document_metadata(path) if include_metadata else {}
    labels, direct, edges = {}, {}, set()
    for entry in entries:
        for concept, entity in entry.get("entities", {}).items():
            labels.setdefault(concept, entity)
        for a, kind, b in entry.get("relations", []):
            edges.add((a, kind, b))
        if entry["id"] != TAXONOMY_ID:   # the taxonomy defines the vocabulary; it is not knowledge about a concept
            for concept in entry.get("concepts", []):
                ref = {"id": entry["id"], "path": entry["path"], "attribution": entry["attribution"]}
                direct.setdefault(concept, []).append({**ref, **display_metadata(ref, metadata)})
    out_of, into = {}, {}
    for a, kind, b in sorted(edges):
        out_of.setdefault(a, []).append((kind, b))
        into.setdefault(b, []).append((kind, a))

    def docs_of(concept, limit):
        return direct.get(concept, [])[:limit]

    index = {}
    for concept in sorted(set(labels) | set(direct) | set(out_of) | set(into)):
        related = [{"id": other, "relation": kind, "direction": "out"} for kind, other in out_of.get(concept, [])]
        related += [{"id": other, "relation": kind, "direction": "in"} for kind, other in into.get(concept, [])]
        via = [d for item in related if item["direction"] == "in" for d in direct.get(item["id"], [])]
        own = direct.get(concept, [])
        documents = len({d["id"] for d in own + via})
        # relations that lead to documents come first: a CWE is most useful through the class that documents it
        related.sort(key=lambda item: (-len(direct.get(item["id"], [])), item["id"]))
        info = labels.get(concept, {})
        index[concept] = {
            "name": info.get("label") or concept, "kind": info.get("type"), "documents": documents,
            "top": [d["path"] for d in (own + via)[:3]],
            "docs": docs_of(concept, MAX_DOCS) or [d for d in via][:MAX_DOCS],
            "related": [{**item, "name": labels.get(item["id"], {}).get("label") or item["id"], "kind": labels.get(item["id"], {}).get("type"),
                         "docs": docs_of(item["id"], MAX_RELATED_DOCS)} for item in related[:MAX_RELATED]],
        }
    return index
