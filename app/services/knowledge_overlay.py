"""HuntGraph view of approved knowledge: a read-time overlay, never stored in SQLite.

Program entities (tech, finding, cve, endpoint parameters) are matched to canonical shared concepts by the same taxonomy the
semantic layers use, and each concept brings its bounded neighbourhood (documents, typed relations) from the published manifest.
Virtual nodes and edges carry the same provenance classes as everywhere else: a name or parameter match is `inferred`, a CWE
recorded on a finding is `human`, on a CVE `observed`. Nothing here creates or confirms a finding.
"""

import functools
from urllib.parse import parse_qsl

from . import graph_ontology as ont, knowledge_neighborhood as hood, knowledge_taxonomy as taxonomy
from .semantic_graph import param_tags

MAX_CONCEPTS = 20
MAX_NODES = 90
SCAN_ENDPOINTS = 5000


@functools.lru_cache(maxsize=2)
def _load(path, mtime, snapshot_mtime):
    return hood.load(path)


def neighbourhoods():
    path = hood._manifest_path()
    try:
        snapshot = path.with_name("approved-snapshot.json")
        return _load(str(path), path.stat().st_mtime_ns, snapshot.stat().st_mtime_ns if snapshot.is_file() else None)
    except OSError:
        return {}


def concept_refs(entity):
    """(concept id, predicate, derivation, basis, props) for one HuntGraph node dict; empty when it has no canonical identity."""
    kind, label, meta = entity["kind"], entity["label"], entity.get("metadata") or {}
    if kind == "tech":
        key = taxonomy.resolve("technologies", label)
        return [(taxonomy.tech_concept(key), "REFERENCES_CONCEPT", "inferred", "technology-name", {})] if key else []
    cwe = meta.get("cwe") or meta.get("m_cwe")
    if kind in {"finding", "cve", "vuln"} and cwe:
        concept = taxonomy.cwe_concept(cwe)
        return [(concept, "REFERENCES_CONCEPT", "human" if kind == "finding" else "observed", "cwe", {})] if concept else []
    if kind == "endpoint" and "?" in label:
        found = []
        for name, _ in parse_qsl(label.split("?", 1)[1].split(" ")[0], keep_blank_values=True):
            for tag in param_tags(name):
                for cls in taxonomy.classes_for_parameter(tag, name):
                    found.append((taxonomy.class_concept(cls), "SUGGESTS_TESTING", "inferred", "parameter-name:" + tag, {"param": name}))
        return found
    return []


def _edge(counter, source, relation, target, derivation, basis, props=None):
    confidence = ont.DERIVATION_CONFIDENCE.get(derivation, (0.5,))[0]
    review = "needs_review" if derivation == "inferred" else "supported"
    return {"id": f"knowledge:{next(counter)}", "source_ref": source, "target_ref": target, "relation": relation, "predicate": relation,
            "assertion": derivation, "derivation": derivation, "confidence": confidence, "review_status": review, "evidence_ref": None,
            "props": {"basis": basis, "virtual": True, **(props or {})}, "details": {"derivation": derivation, "virtual": True},
            "fact": f"{source} {relation} {target} ({derivation}, {review})"}


def _concept_node(concept, info):
    return {"ref": "concept:" + concept, "kind": "knowledge_concept", "canonical_key": concept, "label": info.get("name") or concept,
            "metadata": {"concept": concept, "type": info.get("kind"), "documents": info.get("documents"), "virtual": True, "source": "bb_approved_shared"}}


def _doc_node(doc):
    return {"ref": "knowledge_doc:" + doc["id"], "kind": "knowledge_document", "canonical_key": doc["id"], "label": doc.get("title") or doc["path"].rsplit("/", 1)[-1],
            "metadata": {"path": doc["path"], "attribution": doc["attribution"], "virtual": True,
                         "source": "bb_approved_shared", **({"revision": doc["revision"]} if "revision" in doc else {})}}


def expand(program_nodes, index=None):
    """Virtual nodes and edges for the given HuntGraph node dicts (bounded). Returns (nodes, edges)."""
    anchors = [(entity["ref"], *ref) for entity in program_nodes for ref in concept_refs(entity)]
    return expand_anchors(anchors, index)


def expand_anchors(anchors, index=None):
    """`anchors`: (entity ref or None, concept, predicate, derivation, basis, props). A None ref shows the concept on its own."""
    index = neighbourhoods() if index is None else index
    nodes, edges, seen, counter = {}, {}, set(), iter(range(1, 10**9))

    def add_concept(concept):
        info = index.get(concept)
        if info is not None:
            nodes.setdefault("concept:" + concept, _concept_node(concept, info))
        return info

    def add_docs(concept, docs):
        for doc in docs:
            if len(nodes) >= MAX_NODES:
                return
            nodes.setdefault("knowledge_doc:" + doc["id"], _doc_node(doc))
            key = ("concept:" + concept, "DOCUMENTED_BY", "knowledge_doc:" + doc["id"])
            edges.setdefault(key, _edge(counter, key[0], key[1], key[2], "structural", "shared-membership"))

    for entity_ref, concept, relation, derivation, basis, props in anchors:
        info = index.get(concept)
        if not info or not info["documents"] or (concept not in seen and len(seen) >= MAX_CONCEPTS):
            continue   # evidence-backed only: a concept with no approved document behind it is not linked
        add_concept(concept)
        if entity_ref:
            key = (entity_ref, relation, "concept:" + concept)
            edges.setdefault(key, _edge(counter, entity_ref, relation, "concept:" + concept, derivation, basis, props))
        if concept in seen:
            continue
        seen.add(concept)
        add_docs(concept, info["docs"])
        for rel in info["related"]:
            if len(nodes) >= MAX_NODES:
                break
            if add_concept(rel["id"]) is None:
                continue
            a, b = ("concept:" + concept, "concept:" + rel["id"]) if rel["direction"] == "out" else ("concept:" + rel["id"], "concept:" + concept)
            edges.setdefault((a, "CLASSIFIED_AS", b), _edge(counter, a, "CLASSIFIED_AS", b, "human", "shared-relation", {"kind": rel["relation"]}))
            add_docs(rel["id"], rel["docs"])
    return list(nodes.values()), list(edges.values())


def program_entities_for(concept, entities):
    """Reverse lookup: which of a program's HuntGraph nodes reference `concept` (bounded scan)."""
    return [e for e in entities if any(c[0] == concept for c in concept_refs(e))]
