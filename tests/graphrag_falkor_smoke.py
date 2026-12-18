"""Run the builder projection against a disposable, network-isolated FalkorDB."""

from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app, db
from app.services import graphrag_builder as builder
from config import Config
from falkordb import FalkorDB

def main():
    compose = ROOT / "deployments" / "knowledge-falkor.compose.yml"
    image = next(line.split("image:", 1)[1].strip()
                 for line in compose.read_text().splitlines() if "image: falkordb/" in line)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        mount = root / "falkor"
        mount.mkdir(mode=0o777)
        mount.chmod(0o777)
        (mount / "users.acl").write_text(
            "user default off\n"
            "user builder on >isolated-test-password -@all ~bb_graphrag_builder +info +graph.query +graph.ro_query\n"
        )
        container = subprocess.check_output([
            "docker", "run", "--rm", "-d", "--network", "none",
            "-v", f"{mount}:/fixture",
            "-e", "BROWSER=0",
            "-e", "REDIS_ARGS=--port 0 --unixsocket /fixture/graph.sock --unixsocketperm 777 --aclfile /fixture/users.acl",
            image,
        ], text=True).strip()
        try:
            socket = mount / "graph.sock"
            for _ in range(100):
                if socket.is_socket():
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError(subprocess.check_output(["docker", "logs", container], text=True))
            Config.SECRET_KEY = "isolated-test-signing-key-for-verification"
            Config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{root / 'builder.db'}"
            app = create_app(SimpleNamespace(
                TESTING=True, SECRET_KEY=Config.SECRET_KEY, DEV_KEY="isolated",
                SQLALCHEMY_DATABASE_URI=Config.SQLALCHEMY_DATABASE_URI,
                UPLOAD_FOLDER=temp, PROGRAMS_ROOT=temp, WORKSPACE_SYNC_ASYNC=False,
            ))
            client = app.test_client()
            client.post("/login", data={"dev_key": "isolated"})
            settings = "/settings/knowledge/graphrag-settings"
            assert client.get(settings).status_code == 200
            with client.session_transaction() as session:
                csrf = session["graphrag_csrf"]
            fields = {
                "csrf": csrf, "provider": "local", "falkor_projection": "publish",
                "falkor_socket": str(socket), "falkor_username": "builder",
                "falkor_password": "isolated-test-password",
            }
            assert client.post(settings, data=fields).status_code == 303
            with app.app_context():
                db.session.add(builder.GraphRAGSource(name="Team", kind="text", content="Raw fixture", state="approved", graph={
                    "nodes": [{"id":"a","label":"Ada","type":"Person"},{"id":"b","label":"Lab","type":"Place"}],
                    "edges": [{"source":"a","target":"b","type":"WORKS_AT"}],
                }))
                db.session.commit()
            tick = runpy.run_path(str(ROOT / "scripts" / "knowledge-sync"))["builder_retention"]
            report = {}
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state":"published","sources":1}, report
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "unchanged", "sources": 1}, report
            remote = FalkorDB.from_url(f"unix://{socket}", username="builder", password="isolated-test-password")
            graph = remote.select_graph("bb_graphrag_builder")
            graph.query("MATCH ()-[r:BUILDER_RELATION]->() DELETE r")
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "published", "sources": 1}, report
            assert graph.ro_query("MATCH ()-[r:BUILDER_RELATION]->() RETURN count(r)").result_set == [[1]]

            interval_settings = {**fields, "falkor_password": "", "projection_minutes": "60"}
            assert client.post(settings, data=interval_settings).status_code == 303
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "unchanged", "sources": 1}, report
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "deferred"}, report
            with app.app_context():
                row = db.session.get(builder.GraphRAGSource, 1)
                row.state = "review"
                db.session.commit()
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "cleared", "sources": 0}, report
            with app.app_context():
                row = db.session.get(builder.GraphRAGSource, 1)
                row.state = "approved"
                db.session.commit()
            assert tick(True, report) == {"state": "disabled"}, report
            assert report["builder_projection"] == {"state": "published", "sources": 1}, report

            remote = FalkorDB.from_url(f"unix://{socket}", username="builder", password="isolated-test-password")
            graph = remote.select_graph("bb_graphrag_builder")
            assert graph.ro_query("MATCH (a)-[r:BUILDER_RELATION]->(b) RETURN a.name,r.kind,b.name").result_set == [["Ada","WORKS_AT","Lab"]]
            assert client.post(settings, data={**fields, "falkor_projection":"clear", "falkor_password":""}).status_code == 303
            assert tick(True, report) == {"state":"disabled"}, report
            assert report["builder_projection"] == {"state":"cleared","sources":0}, report
            assert graph.ro_query("MATCH (n:BuilderDocument) RETURN count(n)").result_set == [[0]]
            assert client.post(settings, data={**fields, "falkor_password": ""}).status_code == 303
            manual = client.post(settings, data={"csrf": csrf, "action": "sync_projection"}, follow_redirects=True)
            assert b"Published 1 approved graphs to FalkorDB." in manual.data
            assert b"Last sync published 1 approved graphs to FalkorDB." in client.get(settings + "?section=storage").data

            assert graph.ro_query("MATCH (n:BuilderDocument) RETURN count(n)").result_set == [[1]]

            print("Verified the Flask settings, encrypted writer, scoped ACL, scheduled worker, and FalkorDB publish and clear.")
        finally:
            subprocess.run(["docker", "stop", "-t", "1", container], stdout=subprocess.DEVNULL, check=False)


if __name__ == "__main__":
    main()
