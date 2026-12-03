import json
from pathlib import Path
import runpy
import sqlite3
import subprocess
from types import SimpleNamespace

from flask import Flask

from app.services import graphrag_canonical, knowledge, knowledge_corpus, knowledge_falkor, knowledge_neighborhood


ROOT = Path(__file__).resolve().parents[1]


def test_neutral_document_publication_survives_interruption_and_stale_receipts(tmp_path, monkeypatch):
    state = tmp_path / "state"
    state.mkdir()
    sources = tmp_path / "reviewed"
    sources.mkdir()
    database = tmp_path / "instance/bb_huge.db"
    database.parent.mkdir()
    with sqlite3.connect(database) as db:
        db.executescript("""
            PRAGMA journal_mode=wal;
            CREATE TABLE graph_rag_settings (id, retention_days, projection_limit);
            INSERT INTO graph_rag_settings VALUES (1, 0, 25);
            CREATE TABLE graph_rag_source (id, name, kind, content, graph, revision, created_at, state);
        """)
    manifest = state / "approved-manifest.json"
    snapshot = state / "approved-snapshot.json"
    receipt = state / "builder-published.json"
    app = Flask("neutral-lifecycle")
    app.config.update(KNOWLEDGE_SHARED_ROOT=sources, KNOWLEDGE_SHARED_MANIFEST=manifest,
                      KNOWLEDGE_SHARED_SNAPSHOT=snapshot, PROGRAMS_ROOT=tmp_path / "programs")
    actions = []

    def update(sql, params=()):
        with sqlite3.connect(database) as db:
            db.execute(sql, params)

    def publisher(command, **kwargs):
        name = actions[-1]
        docs = graphrag_canonical.approved_documents(database, tmp_path)
        approved = []
        for doc in docs:
            doc = {**doc}
            path = sources / doc["path"]
            path.parent.mkdir(exist_ok=True)
            path.write_text(doc.pop("text"))
            approved.append(doc)
        manifest.write_text(json.dumps(approved))
        with app.app_context():
            generation = knowledge.publish_shared()
        if name == "interrupted":
            raise subprocess.TimeoutExpired(command, 1)
        if name == "changed":
            update("UPDATE graph_rag_source SET content='New review window',revision=3 WHERE id=1")
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            "corpus_fingerprint": knowledge_corpus.fingerprint(database, tmp_path),
            "generated_documents": len(docs), "generation": generation,
            "projection_metadata_version": knowledge_falkor.METADATA_VERSION, "retrieval": "verified",
        }))

    def restart():
        sync = runpy.run_path(str(ROOT / "scripts/knowledge-sync"))["builder_publication"]
        monkeypatch.setitem(sync.__globals__, "ROOT", tmp_path)
        monkeypatch.setitem(sync.__globals__, "STATE", state)
        return sync

    def tick(sync, name):
        actions.append(name)
        return sync(True)

    monkeypatch.setattr(subprocess, "run", publisher)
    sync = restart()
    graph = json.dumps({"nodes": [{"id": "doc", "type": "Policy", "label": "Archive retention"}], "edges": []})
    update("INSERT INTO graph_rag_source VALUES (1,'Archive policy','text','Keep the index',?,1,'','new')", (graph,))
    assert sync(False) == {"state": "pending", "metadata_only": False}
    assert tick(sync, "draft")["documents"] == 0
    assert knowledge_neighborhood.document_metadata(manifest) == {}

    update("UPDATE graph_rag_source SET state='approved',revision=2 WHERE id=1")
    before = receipt.read_bytes()
    assert tick(sync, "interrupted") == {"state": "failed", "error": "TimeoutExpired"}
    assert receipt.read_bytes() == before
    assert tick(restart(), "changed") == {"state": "failed", "error": "approved-inputs-changed"}
    assert receipt.read_bytes() == before

    result = tick(restart(), "recovered")
    assert result["documents"] == 1
    doc = knowledge_neighborhood.document_metadata(manifest)["gr-1"]
    assert doc["title"] == "Archive policy"
    with app.app_context():
        cited = knowledge.shared_citation("gr-1", doc["revision"], "L1")
        assert cited["title"] == "Archive policy"
        assert "New review window" in json.loads(snapshot.read_text())["documents"]["gr-1"]["text"]

    def must_not_publish(*args, **kwargs):
        raise AssertionError("Already verified content should be skipped")

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", must_not_publish)
        assert restart()(True) == {"state": "current", "documents": 1}

    update("UPDATE graph_rag_source SET state='rejected',revision=4 WHERE id=1")
    assert tick(restart(), "revoked")["documents"] == 0
    assert knowledge_neighborhood.document_metadata(manifest) == {}
    with app.app_context():
        assert knowledge.shared_citation("gr-1", doc["revision"], "L1") is None
