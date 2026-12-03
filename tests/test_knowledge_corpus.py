from app.services import knowledge_corpus


def test_publication_fingerprint_tracks_pinned_source_approval(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_corpus.graphrag_canonical, "approved_documents", lambda *_: [])
    approval = tmp_path / knowledge_corpus.PINNED_SOURCES
    approval.parent.mkdir()
    approval.write_text('{"commit":"first","documents":[]}')
    db_path = tmp_path / "synthetic.db"

    first = knowledge_corpus.fingerprint(db_path, tmp_path)
    (tmp_path / "unapproved.md").write_text("# Unapproved draft")
    assert knowledge_corpus.fingerprint(db_path, tmp_path) == first

    approval.write_text('{"commit":"second","documents":[]}')
    second = knowledge_corpus.fingerprint(db_path, tmp_path)
    assert second != first
    assert knowledge_corpus.fingerprint(db_path, tmp_path) == second

    approval.unlink()
    assert knowledge_corpus.fingerprint(db_path, tmp_path) != second


def test_shared_projection_uses_source_title_without_altering_identity(monkeypatch):
    from app.services import knowledge_falkor

    class Graph:
        def query(self, query, params, **_):
            assert "name:row.title" in query
            row, = params["rows"]
            assert (row["id"], row["revision"], row["title"]) == (
                "archive-note", "revision", "Archive Retention"
            )

    monkeypatch.setattr(knowledge_falkor, "_graph", lambda *_, **__: Graph())
    knowledge_falkor.refresh({}, {
        "generation": "synthetic",
        "documents": {"archive-note": {
            "revision": "revision",
            "concepts": [],
            "text": "# Archive Retention\n\nReviewed archive policy.",
        }},
    })


def test_projection_metadata_mismatch_disallows_verified_order(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from app.services import knowledge_falkor

    rows = [[knowledge_falkor.METADATA_VERSION, "archive", "r1", "archive", "a.md", "Archive"]]

    class Graph:
        def ro_query(self, *args, **kwargs):
            return SimpleNamespace(result_set=rows)

    monkeypatch.setattr(knowledge_falkor, "_graph", lambda *_: Graph())
    snapshot = {"generation": "synthetic", "documents": {"archive": {
        "revision": "r1", "text": "# Archive notes", "path": "a.md", "attribution": "Archive",
    }}}
    with pytest.raises(ValueError, match="document metadata"):
        knowledge_falkor.verified_order({}, snapshot)
    assert knowledge_falkor.verified_order({}, snapshot, check_metadata=False) == ["archive"]
    rows[0][3] = "Archive notes"
    assert knowledge_falkor.reconcile_metadata({}, snapshot) == 1
