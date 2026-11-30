"""Bounded neighbourhoods of approved shared concepts, built once from the published manifest.

The program semantic layers (FalkorDB) and HuntGraph queries both use this, so a concept reached from a program entity shows the
same documents, standards and relations everywhere. Only what a program actually references is materialised, and every list is
capped; the libraries themselves stay in bb_approved_shared and the repository.
"""

import json
from pathlib import Path

from .knowledge_taxonomy import TAXONOMY_ID

MAX_DOCS = 4          # documents shown per concept
MAX_RELATED = 6       # related concepts per concept (one typed hop, either direction)
MAX_RELATED_DOCS = 2  # documents shown per related concept


def _manifest_path():
    from . import program_lifecycle
    return program_lifecycle.state_dir() / "approved-manifest.json"


def load(path=None):
    """concept id -> {name, kind, documents, top, docs, related}; empty when nothing is published yet."""
    try:
        entries = json.loads(Path(path or _manifest_path()).read_text())
    except (OSError, ValueError):
        return {}
    labels, direct, edges = {}, {}, set()
    for entry in entries:
        for concept, entity in entry.get("entities", {}).items():
            labels.setdefault(concept, entity)
        for a, kind, b in entry.get("relations", []):
            edges.add((a, kind, b))
        if entry["id"] != TAXONOMY_ID:   # the taxonomy defines the vocabulary; it is not knowledge about a concept
            for concept in entry.get("concepts", []):
                direct.setdefault(concept, []).append({"id": entry["id"], "path": entry["path"], "attribution": entry["attribution"]})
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
