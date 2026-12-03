import json
from datetime import datetime

import pytest

from app import create_app, db
from app.models import HuntLearningEvent, Hypothesis, Observation, Program, TargetEntity, TargetRelationship
from app.services.knowledge import digest, publish_shared


@pytest.fixture
def lab(tmp_path):
    config = type("LabConfig", (), dict(
        TESTING=True, SECRET_KEY="synthetic", SQLALCHEMY_DATABASE_URI=f"sqlite:///{tmp_path}/lab.sqlite",
        UPLOAD_FOLDER=tmp_path / "uploads", KNOWLEDGE_ENABLED=True, PROGRAMS_ROOT=tmp_path / "programs",
        KNOWLEDGE_SHARED_ROOT=tmp_path / "sources", KNOWLEDGE_SHARED_MANIFEST=tmp_path / "manifest.json",
        KNOWLEDGE_SHARED_SNAPSHOT=tmp_path / "snapshot.json", KNOWLEDGE_GRANTS_FILE=tmp_path / "grants.json",
        KNOWLEDGE_PRIVATE_LINKS_DIR=tmp_path / "links",
    ))
    app = create_app(config)
    app.config["KNOWLEDGE_SHARED_ROOT"].mkdir()
    app.config["KNOWLEDGE_PRIVATE_LINKS_DIR"].mkdir()
    source = app.config["KNOWLEDGE_SHARED_ROOT"] / "mulch.txt"
    source.write_text("Mulch can improve soil moisture.\n")
    app.config["KNOWLEDGE_SHARED_MANIFEST"].write_text(json.dumps([{
        "id": "mulch", "path": "mulch.txt", "concepts": ["garden:mulch"], "attribution": "Synthetic garden guide"
    }]))
    app.config["KNOWLEDGE_GRANTS_FILE"].write_text(json.dumps({digest(b"orchard"): 1, digest(b"shared"): "shared"}))
    with app.app_context():
        db.create_all()
        db.session.add_all([Program(id=1, name="Orchard", workspace_slug="orchard"),
                            Program(id=2, name="Meadow", workspace_slug="meadow")])
        db.session.flush()
        for pid in (1, 2):
            for offset in (0, 1):
                rid = pid * 10 + offset
                model, kind = (Hypothesis, "hypothesis") if offset else (Observation, "observation")
                db.session.add(model(id=rid, program_id=pid, title="Soil note" if not offset else f"Detail {pid}"))
                db.session.add(TargetEntity(id=f"ent_{rid}", program_id=pid, kind=kind, canonical_key=str(rid),
                                            label="Soil note" if not offset else f"Detail {pid}"))
        db.session.add(TargetRelationship(id="rel_1", program_id=1, source_ref="observation:10",
                                         target_ref="hypothesis:11", relation="suggests", assertion="human",
                                         evidence_ref="portal:hypothesis:11", valid_at=datetime(2026, 1, 1),
                                         invalid_at=datetime(2027, 1, 1),
                                         details={"review_status":"rejected_by_human"}))
        for index, outcome in enumerate(("correct", "incorrect")):
            db.session.add(HuntLearningEvent(
                id=f"hle_review_{index}", program_id=1, actor="Reviewer", actor_type="human",
                event_type="relation_review", subject_ref="relationship:rel_1", outcome=outcome,
                created_at=datetime(2026, 1, index + 10)))
        db.session.commit()
        (app.config["KNOWLEDGE_PRIVATE_LINKS_DIR"] / "1.json").write_text('{"ent_10":["garden:mulch"]}')
        publish_shared()
    return app, source


def query(client, token="orchard", **params):
    return client.post("/api/v1/knowledge/search", json={"query":"Soil note", **params},
                       headers={"Authorization": f"Bearer {token}"})


def test_federation_temporal_citations_and_scope(lab):
    app, _ = lab
    with app.test_client() as client:
        result = query(client, as_of="2026-06-01T00:00:00Z").json
        assert [r["id"] for r in result["records"]] == ["ent_10"]
        assert [r["id"] for r in result["shared"]] == ["mulch"]
        assert result["reviewed_conflicts"] == ["rel_1"]
        assert not query(client, as_of="2027-01-01T00:00:00Z").json["relationships"]
        view = query(client, format="graphify", as_of="2026-06-01T00:00:00Z").json
        assert view["graph"]["scope"] == 1
        assert {link["relation"] for link in view["links"]} == {"suggests", "references_shared"}
        assert query(client, scope="2", format="graphify").status_code == 403
        assert query(client, scope="2").status_code == 403
        assert query(client, token="shared", scope="1").status_code == 403
        assert query(client, token="wrong").status_code == 403
        response = client.get("/api/v1/knowledge/evidence/rel_1?locator=portal:hypothesis:11",
                              headers={"Authorization": "Bearer orchard"})
        assert response.json["label"] == "Detail 1"
        with app.app_context():
            db.session.delete(db.session.get(Hypothesis, 11))
            db.session.commit()
        assert client.get("/api/v1/knowledge/evidence/rel_1?locator=portal:hypothesis:11",
                          headers={"Authorization": "Bearer orchard"}).status_code == 404
        assert not query(client).json["relationships"]



def test_private_file_revision_and_deletion_are_checked_at_resolution(lab):
    app, _ = lab
    directory = app.config["PROGRAMS_ROOT"] / "orchard" / "recon"
    directory.mkdir(parents=True)
    file = directory / "soil.txt"
    file.write_text("Synthetic soil evidence.\n")
    with app.app_context():
        row = db.session.get(TargetRelationship, "rel_1")
        row.details = {**row.details, "evidence_refs": ["recon/soil.txt:1"]}
        db.session.commit()
    client = app.test_client()
    result = query(client, as_of="2026-06-01T00:00:00Z").json
    file_ref = result["relationships"][0]["citations"][1]
    url = f"/api/v1/knowledge/evidence/rel_1?locator={file_ref['locator']}&revision={file_ref['revision']}"
    headers = {"Authorization": "Bearer orchard"}
    assert client.get(url, headers=headers).json == file_ref
    file.write_text("Updated synthetic evidence.\n")
    assert client.get(url, headers=headers).status_code == 404
    file.unlink()
    assert client.get(url, headers=headers).status_code == 404


def test_shared_deletion_and_revocation(lab):
    app, source = lab
    with app.test_client() as client:
        row = query(client).json["shared"][0]
        url = f"/api/v1/knowledge/shared/mulch/{row['revision']}"
        headers = {"Authorization": "Bearer orchard"}
        assert client.get(url, headers=headers).status_code == 200
        source.unlink()
        assert client.get(url, headers=headers).status_code == 404
        assert query(client).json["state"] == "partial"
        app.config["KNOWLEDGE_GRANTS_FILE"].write_text("{}")
        assert client.get(url, headers=headers).status_code == 403
        assert query(client).status_code == 403



def test_shared_citation_reopens_the_matched_line(lab):
    app, source = lab
    source.write_text("Garden guide\nMulch improves water retention.\n")
    with app.app_context():
        publish_shared()
    client = app.test_client()
    row = query(client, token="shared", query="water retention").json["shared"][0]
    assert row["locator"] == "L2"
    url = f"/api/v1/knowledge/shared/mulch/{row['revision']}?locator=L2"
    response = client.get(url, headers={"Authorization": "Bearer shared"})
    assert response.json == row


def test_failed_publish_leaves_old_snapshot_and_routes_default_disabled(lab):
    app, source = lab
    snapshot = app.config["KNOWLEDGE_SHARED_SNAPSHOT"]
    previous = snapshot.read_bytes()
    replacement = source.with_name("other.txt")
    replacement.write_text("Synthetic")
    source.unlink()
    source.symlink_to(replacement)
    with app.app_context(), pytest.raises(ValueError, match="symlink"):
        publish_shared()
    assert snapshot.read_bytes() == previous
    app.config["KNOWLEDGE_ENABLED"] = False
    assert query(app.test_client()).status_code == 404


def test_scoped_mcp_transport_does_not_dispatch_operator_tools(lab, monkeypatch):
    import mcp_server

    app, _ = lab
    monkeypatch.setattr(mcp_server, "KNOWLEDGE_TOKEN", "orchard")
    assert [tool["name"] for tool in mcp_server.handle_tools_list(1)["result"]["tools"]] == ["bb_knowledge_search"]
    assert "error" in mcp_server.dispatch("bb_graph_query", {"program_id":2})

    def local_request(method, path, body, *, headers):
        assert "X-Dev-Key" not in headers
        return app.test_client().open("/api/v1" + path, method=method, json=body, headers=headers).json

    monkeypatch.setattr(mcp_server, "_req", local_request)
    assert mcp_server.dispatch("bb_knowledge_search", {"query":"Soil note"}) == query(app.test_client()).json


def test_portal_surfaces_scoped_result(lab):
    app, source = lab
    client = app.test_client()
    assert client.get("/knowledge").status_code == 403
    assert query(client).json["shared"][0]["title"] == "mulch"
    source.write_text("# Soil Moisture Guide\n\nMulch can improve soil moisture.\n")
    with app.app_context():
        publish_shared()
    with client.session_transaction() as session:
        session["authenticated"] = True
    response = client.post("/knowledge", data={"query":"improve soil moisture", "scope":"1"})
    assert response.status_code == 200
    assert b"Mulch can improve soil moisture" in response.data
    assert b"<h2>Soil Moisture Guide</h2>" in response.data
    item = query(client, query="improve soil moisture").json["shared"][0]
    locator = f"/api/v1/knowledge/shared/{item['id']}/{item['revision']}?locator={item['locator']}"
    cited = client.get(locator).json
    assert cited["title"] == item["title"] == "Soil Moisture Guide"
    assert cited["locator"] == "L3"


def test_operator_mcp_status_summarizes_program_details(monkeypatch, tmp_path):
    import mcp_server

    status = tmp_path / "sync-status.json"
    monkeypatch.setenv("BB_KNOWLEDGE_SYNC_STATUS", str(status))
    monkeypatch.setattr(mcp_server, "KNOWLEDGE_TOKEN", None)
    details = {f"program-{i}": {"details": "soil measurements " * 100} for i in range(50)}
    status.write_text(json.dumps({
        "checked_at": "2026-12-03T12:00:00Z",
        "discovery": {"state": "current", "pending_review": 2},
        "programs": {"enabled": True, "programs": details, "semantic": details,
                     "awaiting_artifact": [{"slug": "example"}]},
        "isolation": {"ok": False, "probes": 5, "violations": ["internal detail"]},
    }))
    result = mcp_server.dispatch("bb_knowledge_status", {})
    assert result["programs"] == {"enabled": True, "reported": 50, "semantic": 50, "awaiting_artifact": 1}
    assert result["isolation"] == {"ok": False, "probes": 5, "reported_violations": 1}
    assert len(json.dumps(result)) < 500
    monkeypatch.setattr(mcp_server, "KNOWLEDGE_TOKEN", "scoped")
    assert "error" in mcp_server.dispatch("bb_knowledge_status", {})


def test_portal_shows_cached_graph_freshness_only_when_configured(lab, tmp_path):
    app, _ = lab
    client = app.test_client()
    with client.session_transaction() as session:
        session["authenticated"] = True
    assert b"Reference graph" not in client.get("/knowledge").data
    status = tmp_path / "sync-status.json"
    status.write_text('{"checked_at":"t","discovery":{"state":"stale","reasons":["why"],"pending_review":2,"generation":"abcdef0123456789"}}')
    app.config["KNOWLEDGE_SYNC_STATUS"] = str(status)
    page = client.get("/knowledge").data
    assert b"stale" in page and b"abcdef012345" in page and b"2 source(s) awaiting review" in page and b"why" in page
    status.write_text(json.dumps({"checked_at": "t", "discovery": {"state": "current", "reasons": [], "pending_review": 0, "generation": "g"},
        "programs": {"semantic": {"demo": {"classes": {"Subdomain": 3, "Endpoint": 9}, "tops": {"SUBDOMAINS": ["a.example"]},
                                           "generation": "abc", "quality": {"review_needs_review": 4, "review_supported": 9},
                                           "layers": {"raw": "bb_program_demo", "semantic": "bb_semantic_demo", "insight": "bb_insight_demo"}}},
                     "lifecycle": {"demo": {"provisioned": True, "synced": True, "retention_days": 30, "retention_left_days": 29.5}},
                     "awaiting_artifact": [{"slug": "late", "findings": 2, "state": "awaiting HuntGraph rebuild"}]},
        "isolation": {"ok": False, "probes": 10, "violations": ["agent GRAPH.QUERY x: allowed, policy says deny"]}}))
    page = client.get("/knowledge").data
    assert b"retention 30 d (29.5 d left)" in page and b"4 relationship(s) need review" in page
    assert b"VIOLATIONS" in page and b"policy says deny" in page
    assert b"1 program(s) have findings but no recon graph yet (2 findings)" in page
    assert b"Program map: demo" in page and b"bb_insight_demo" in page and b"a.example" in page and b"<strong>3</strong> Subdomain" in page
    status.write_text("not json")
    assert b"Reference graph" not in client.get("/knowledge").data


def test_projection_failure_keeps_canonical_results(lab, monkeypatch):
    from app.services import knowledge_falkor

    app, _ = lab
    app.config["KNOWLEDGE_FALKOR_ENABLED"] = True

    def fail(*args):
        raise OSError("synthetic unavailable projection")

    monkeypatch.setattr(knowledge_falkor, "verified_order", fail)
    result = query(app.test_client()).json
    assert result["shared_freshness"]["projection"] == "fallback"
    assert result["shared"][0]["id"] == "mulch"


def test_optional_live_projection_contract(lab):
    import os
    import statistics
    from time import perf_counter

    from app.services.knowledge import refresh_shared_projection

    socket = os.environ.get("BB_TEST_FALKOR_SOCKET")
    if not socket:
        pytest.skip("Provide a disposable FalkorDB lab socket to run this test")
    app, source = lab
    client = app.test_client()
    baseline = query(client).json

    def sample():
        timings = []
        for _ in range(25):
            start = perf_counter()
            assert query(client).status_code == 200
            timings.append((perf_counter() - start) * 1000)
        return round(statistics.median(timings), 3), round(sorted(timings)[23], 3)

    primary_timing = sample()
    app.config.update(KNOWLEDGE_FALKOR_ENABLED=True, KNOWLEDGE_FALKOR_SOCKET=socket,
                      KNOWLEDGE_FALKOR_READER="reader", KNOWLEDGE_FALKOR_WRITER="writer",
                      KNOWLEDGE_FALKOR_READER_SECRET=os.environ["BB_TEST_FALKOR_READER_SECRET"],
                      KNOWLEDGE_FALKOR_WRITER_SECRET=os.environ["BB_TEST_FALKOR_WRITER_SECRET"])
    with app.app_context():
        refresh_shared_projection()
    projected = query(client).json
    assert projected["shared_freshness"].pop("projection") == "current"
    assert projected == baseline
    print(f"Synthetic Flask federation ms (p50/p95): SQLite {primary_timing}, optional projection {sample()}")
    source.write_text("A new approved revision.\n")
    with app.app_context():
        publish_shared()
    unrefreshed = query(client).json
    assert unrefreshed["shared_freshness"]["projection"] == "fallback"
    assert unrefreshed["shared"][0]["revision"] != baseline["shared"][0]["revision"]
    with app.app_context():
        refresh_shared_projection()
    assert query(client).json["shared_freshness"]["projection"] == "current"
    app.config["KNOWLEDGE_SHARED_MANIFEST"].write_text("[]")
    with app.app_context():
        publish_shared()
        refresh_shared_projection()
    assert query(client).json["shared"] == []


@pytest.mark.parametrize("sandbox", [False, True])
def test_scoped_stdio_mcp_over_local_http(lab, sandbox):
    import os
    import shutil
    import subprocess
    import sys
    import threading
    from pathlib import Path

    from werkzeug.serving import make_server

    if sandbox and not shutil.which("bwrap"):
        pytest.skip("Bubblewrap is unavailable")
    app, _ = lab
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "bb_knowledge_search", "arguments": {"query": "Soil note"},
            }},
        ]
        root = Path(__file__).resolve().parents[1]
        executable = root / ("scripts/knowledge-mcp" if sandbox else "mcp_server.py")
        completed = subprocess.run(
            [sys.executable, str(executable)],
            input="".join(json.dumps(message) + "\n" for message in messages),
            capture_output=True, text=True, timeout=15, check=True,
            env={**os.environ, "BB_HUGE_URL": f"http://127.0.0.1:{server.server_port}",
                 "BB_KNOWLEDGE_TOKEN": "orchard"},
        )
        replies = {item["id"]: item["result"] for item in map(json.loads, completed.stdout.splitlines())}
        assert [tool["name"] for tool in replies[1]["tools"]] == ["bb_knowledge_search"]
        assert json.loads(replies[2]["content"][0]["text"]) == query(app.test_client()).json
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_default_private_rebuild_does_not_publish_shared(lab, tmp_path, monkeypatch):
    from app.services import recon_graph

    app, _ = lab
    workspace = tmp_path / "programs" / "orchard"
    (workspace / "recon").mkdir(parents=True)
    monkeypatch.setattr(recon_graph, "ensure_program_workspace", lambda _: workspace)
    snapshot = app.config["KNOWLEDGE_SHARED_SNAPSHOT"]
    before = snapshot.read_bytes()
    with app.app_context():
        result = recon_graph.rebuild_graph(db.session.get(Program, 1))
    assert result["merged_into_shared"] is False
    assert snapshot.read_bytes() == before
    assert (workspace / "recon" / "GRAPH.graphify.json").is_file()


def test_revocation_during_export_withholds_response(lab, monkeypatch):
    from app.services import knowledge

    app, _ = lab
    original = knowledge.search

    def revoke_after_read(*args):
        result = original(*args)
        app.config["KNOWLEDGE_GRANTS_FILE"].write_text("{}")
        return result

    monkeypatch.setattr(knowledge, "search", revoke_after_read)
    result = query(app.test_client(), format="graphify")
    assert result.status_code == 403
    assert result.cache_control.no_store
    assert "nodes" not in result.json


def test_offline_parent_cannot_open_repository_or_use_network(lab, tmp_path):
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("bwrap"):
        pytest.skip("Bubblewrap is unavailable")
    app, _ = lab
    root = Path(__file__).resolve().parents[1]
    script = tmp_path / "inspection.py"
    script.write_text(
        "import json, os, socket, subprocess, sys\n"
        "assert not os.path.exists('/data/Work/bb-huge')\n"
        "assert 'BB_KNOWLEDGE_TOKEN' not in os.environ\n"
        "assert socket.if_nameindex() == [(1, 'lo')]\n"
        "subprocess.run([sys.executable, '-c', 'import os; assert not os.path.exists(\"/data/Work/bb-huge\")'], check=True)\n"
        "assert 'Detail 2' not in (packet := sys.stdin.read())\n"
        "assert json.loads(packet)['graph']['scope'] == 1\n"
        "print('isolated')\n"
    )
    packet = query(app.test_client(), format="graphify").get_data(as_text=True)
    run = subprocess.run([str(root / "scripts/knowledge-offline-parent"), str(script)],
                         input=packet, text=True, capture_output=True, timeout=10, check=True)
    assert run.stdout == "isolated\n"


def test_optional_private_projection_and_stale_fallback(lab):
    import os

    from app.services.knowledge import refresh_private_lab, refresh_shared_projection
    from app.services.knowledge_falkor import _graph

    app, _ = lab
    socket = os.environ.get("BB_TEST_FALKOR_SOCKET")
    app.config.update(KNOWLEDGE_FALKOR_ENABLED=True)
    with app.app_context(), pytest.raises(PermissionError):
        refresh_private_lab(1)
    if not socket:
        pytest.skip("Provide a disposable FalkorDB lab socket to run this test")
    app.config.update(KNOWLEDGE_PRIVATE_LAB=True, KNOWLEDGE_FALKOR_SOCKET=socket,
                      KNOWLEDGE_FALKOR_READER="reader", KNOWLEDGE_FALKOR_WRITER="writer",
                      KNOWLEDGE_FALKOR_READER_SECRET=os.environ["BB_TEST_FALKOR_READER_SECRET"],
                      KNOWLEDGE_FALKOR_WRITER_SECRET=os.environ["BB_TEST_FALKOR_WRITER_SECRET"])
    client = app.test_client()
    as_of = "2026-06-01T00:00:00Z"
    with app.app_context():
        refresh_shared_projection()
        first = refresh_private_lab(1)
        assert refresh_private_lab(1) == first
        assert refresh_private_lab(2) != first
    result = query(client, as_of=as_of).json
    assert result["program_projection"] == "current"
    assert result["shared"][0]["id"] == "mulch"
    assert result["reviewed_conflicts"] == ["rel_1"]
    assert query(client, scope="2").status_code == 403
    reader = _graph(app.config, graph="bb_synthetic_program_1")
    assert reader.ro_query(
        "MATCH (:ProgramRecord)-[:REFERENCES_SHARED]->(ref) RETURN ref.id"
    ).result_set == [["garden:mulch"]]
    assert reader.ro_query("MATCH (d:KnowledgeDocument) RETURN count(d)").result_set == [[0]]
    assert _graph(app.config).ro_query("MATCH (d:KnowledgeDocument) RETURN d.id").result_set == [["mulch"]]
    with app.app_context():
        db.session.delete(db.session.get(Hypothesis, 11))
        db.session.commit()
    assert query(client, as_of=as_of).json["program_projection"] == "fallback"
    assert not query(client, as_of=as_of).json["relationships"]
    with app.app_context():
        assert refresh_private_lab(1) != first
    assert query(client, as_of=as_of).json["program_projection"] == "current"
    assert reader.ro_query("MATCH (n:ProgramRecord) RETURN n.id").result_set == [["ent_10"]]
    with pytest.raises(Exception, match="permission"):
        _graph(app.config, graph="bb_synthetic_program_2").ro_query("MATCH (n) RETURN n")


def test_during_read_sqlite_deletion_does_not_publish_mixed_federation(lab, monkeypatch):
    from sqlalchemy import delete

    from app.services import knowledge

    app, _ = lab
    original = knowledge._shared_results

    def delete_after_query(*args, **kwargs):
        with db.engine.begin() as connection:
            connection.execute(delete(Observation).where(Observation.id == 10))
        return original(*args, **kwargs)

    monkeypatch.setattr(knowledge, "_shared_results", delete_after_query)
    response = query(app.test_client()).json
    assert response["state"] == "partial"
    assert response["program_freshness"] == "stale"
    assert response["records"] == response["shared"] == []


def test_changed_shared_manifest_withholds_inflight_citation(lab, monkeypatch):
    from app.services import knowledge

    app, _ = lab
    client = app.test_client()
    row = query(client).json["shared"][0]
    original = knowledge._approved_file

    def revoke_after_open(*args):
        result = original(*args)
        app.config["KNOWLEDGE_SHARED_MANIFEST"].write_text("[]")
        return result

    monkeypatch.setattr(knowledge, "_approved_file", revoke_after_open)
    response = client.get(f"/api/v1/knowledge/shared/mulch/{row['revision']}",
                          headers={"Authorization": "Bearer orchard"})
    assert response.status_code == 404
