from hashlib import sha256
import json
from types import SimpleNamespace

from app.services import knowledge_neighborhood, knowledge_overlay, semantic_graph


def test_document_display_metadata_uses_only_matching_approved_snapshot(tmp_path):
    manifest = tmp_path / "approved-manifest.json"
    snapshot = tmp_path / "approved-snapshot.json"
    doc = {"id": "archive", "path": "archive.md", "attribution": "Reviewed archive policy"}
    manifest.write_text(json.dumps([{**doc, "concepts": ["policy:archive"]}]))
    snapshot.write_text(json.dumps({
        "manifest": sha256(manifest.read_bytes()).hexdigest(),
        "documents": {"archive": {**doc, "revision": "fixture-revision", "text": "# Archive policy"}},
    }))
    metadata = knowledge_neighborhood.document_metadata(manifest)
    assert knowledge_neighborhood.display_metadata(doc, metadata) == {
        "title": "Archive policy", "revision": "fixture-revision",
    }
    assert knowledge_neighborhood.display_metadata({**doc, "path": "other.md"}, metadata) == {}
    graph_doc = knowledge_neighborhood.load(manifest)["policy:archive"]["docs"][0]
    assert knowledge_overlay._doc_node(graph_doc)["label"] == "Archive policy"
    assert "title" not in knowledge_neighborhood.load(manifest, include_metadata=False)["policy:archive"]["docs"][0]
    manifest.write_text("[]")
    assert knowledge_neighborhood.document_metadata(manifest) == {}


def test_reference_metadata_excludes_display_fields_from_generation():
    node = {"labels": ["SharedDocumentReference"], "props": {"id": "archive", "path": "archive.md", "name": "archive.md"}}
    before = semantic_graph._content_hash({"shareddoc:archive": node}, {})
    node["props"].update(name="Archive policy", revision="r1")
    assert semantic_graph._content_hash({"shareddoc:archive": node}, {}) == before


def test_reference_reconciliation_scopes_writes_to_matching_provenance(monkeypatch):
    approved = {"title": "Archive policy", "path": "archive.md", "attribution": "Reviewed", "revision": "r1"}
    rows = [
        ["shareddoc:archive", "archive.md", "archive.md", "Reviewed", None, "bb_approved_shared"],
        ["shareddoc:other", "other.md", "other.md", "Different", None, "bb_approved_shared"],
    ]
    writes = []

    class Graph:
        def ro_query(self, query, params, **kwargs):
            return SimpleNamespace(result_set=rows)

        def query(self, query, params, **kwargs):
            writes.append(params["rows"])
            assert "SET d.name=row.title,d.revision=row.revision" in query
            return SimpleNamespace(result_set=[[len(params["rows"])]])

    monkeypatch.setattr(semantic_graph.knowledge_falkor, "_graph", lambda *_, **__: Graph())
    corpus = {"archive": approved}
    expected = {"references": 2, "stale": 1, "invalid": 1}
    assert semantic_graph.reconcile_document_references({}, "fixture", corpus) == expected
    assert not writes
    assert semantic_graph.reconcile_document_references({}, "fixture", corpus, apply=True) == expected
    assert writes == [[{"id": "shareddoc:archive", **approved}]]
