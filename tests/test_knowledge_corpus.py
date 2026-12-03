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
