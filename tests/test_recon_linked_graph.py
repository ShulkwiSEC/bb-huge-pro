"""Recon graph: files + portal rows -> linked nodes anchored at the program root."""

import json
import os
import tempfile
import unittest

from app import create_app, db
from app.models import Asset, Finding, Hypothesis, Observation, Program
from app.services.recon_graph import query_graph, rebuild_graph


class ReconGraphTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MAX_CONTENT_LENGTH = 999999
            ALLOWED_EXTENSIONS = {"txt"}
            SESSION_COOKIE_NAME = "session"
            SESSION_COOKIE_HTTPONLY = True
            SESSION_COOKIE_SAMESITE = "Lax"
            SESSION_COOKIE_SECURE = False

        self.app = create_app(Config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.program = Program(name="acme", workspace_slug="acme", scope_in="acme.example")
        db.session.add(self.program)
        db.session.commit()
        from app.workspaces import ensure_program_workspace
        self.recon = ensure_program_workspace(self.program) / "recon"

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()
        self.tmp.cleanup()

    def _write(self, rel, text):
        path = self.recon / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_every_node_reaches_root_and_secrets_are_not_stored(self):
        self._write("discovery/subdomains.jsonl", json.dumps({"value": "acme.example"}) + "\n" + json.dumps({"value": "api.acme.example"}) + "\n")
        self._write("liveness/live_hosts.jsonl", json.dumps({"identifier": "api.acme.example", "ips": ["1.2.3.4"], "cname": ["x.cdn.net"], "tech": ["Nginx"], "live": True}) + "\n")
        self._write("exposure/takeover_candidates_1.jsonl", json.dumps({"hostname": "api.acme.example", "cname_target": "x.gone.net", "dangling": True, "rank": 1}) + "\n")
        self._write("ports/ports.txt", "api.acme.example:8443\n")
        self._write("vulns/cves.txt", "api.acme.example CVE-2021-23017 nginx\n")
        self._write("js_miner/secrets.jsonl", json.dumps({"kind": "hardcoded_token", "value": "SUPERSECRETVALUE", "source_file": "bundles/app.js"}) + "\n")
        asset = Asset(program_id=self.program.id, kind="subdomain", identifier="api.acme.example")
        db.session.add(asset)
        db.session.flush()
        obs = Observation(program_id=self.program.id, title="IDOR on api.acme.example/users")
        db.session.add(obs)
        db.session.flush()
        hyp = Hypothesis(program_id=self.program.id, observation_id=obs.id, asset_id=asset.id, title="IDOR")
        db.session.add(hyp)
        db.session.flush()
        db.session.add(Finding(program_id=self.program.id, hypothesis_id=hyp.id, title="IDOR confirmed", target="api.acme.example"))
        db.session.commit()

        counts = rebuild_graph(self.program)
        self.assertEqual(counts, {**counts, "root": "program:acme"})
        self.assertEqual(rebuild_graph(self.program), counts)  # idempotent

        everything = query_graph(self.program.id, "program:acme", depth=50)
        self.assertEqual(len(everything["nodes"]), counts["nodes"])  # no orphan: all reachable from root
        host = query_graph(self.program.id, "api.acme.example", depth=1)["text"]
        for expected in ("-resolves_to-> ip:1.2.3.4", "-cname_to-> host:x.cdn.net", "-exposes-> port:api.acme.example:8443",
                         "-affected_by-> cve:CVE-2021-23017", "-takeover_candidate-> takeover:api.acme.example", "-has_observation-> observation:"):
            self.assertIn(expected, host)
        lineage = query_graph(self.program.id, "finding:" + str(Finding.query.first().id), direction="lineage")["text"].splitlines()
        self.assertTrue(lineage[0].startswith("program:acme"), lineage)
        self.assertIn("-confirmed_by-> finding:", lineage[-1])
        self.assertNotIn("SUPERSECRETVALUE", (self.recon / "GRAPH.generated.jsonl").read_text())
        self.assertTrue((self.recon / "GRAPH.generated.md").is_file())

    def test_query_graph_respects_limit_on_a_hub_node(self):
        # one host exposing many ports: a hub with high fan-out, the shape that exposed
        # the BFS limit bug (a single expansion step blowing straight past `limit`).
        self._write("liveness/live_hosts.jsonl", json.dumps({"identifier": "hub.acme.example", "live": True}) + "\n")
        self._write("ports/ports.txt", "\n".join(f"hub.acme.example:{p}" for p in range(2000, 2200)) + "\n")
        rebuild_graph(self.program)

        limited = query_graph(self.program.id, "hub.acme.example", direction="both", depth=2, limit=10)
        self.assertLessEqual(len(limited["nodes"]), 10, "a bounded query must not return more nodes than its limit")
        self.assertLessEqual(len(limited["edges"]), 10)

        wider = query_graph(self.program.id, "hub.acme.example", direction="both", depth=2, limit=150)
        self.assertLessEqual(len(wider["nodes"]), 150)
        self.assertGreater(len(wider["nodes"]), len(limited["nodes"]))  # a larger limit returns more, not everything

    def test_load_cache_invalidates_on_rebuild(self):
        # _load() caches the per-program node/edge set between bb_graph_query calls
        # (see app/services/recon_graph.py); a rebuild must still be reflected immediately.
        self._write("liveness/live_hosts.jsonl", json.dumps({"identifier": "cache.acme.example", "live": True}) + "\n")
        rebuild_graph(self.program)
        first = query_graph(self.program.id, "program:acme", depth=50)
        self.assertNotIn("host:new.acme.example", {n["ref"] for n in first["nodes"]})

        self._write("liveness/live_hosts.jsonl",
                     json.dumps({"identifier": "cache.acme.example", "live": True}) + "\n" +
                     json.dumps({"identifier": "new.acme.example", "live": True}) + "\n")
        rebuild_graph(self.program)
        second = query_graph(self.program.id, "program:acme", depth=50)
        self.assertIn("host:new.acme.example", {n["ref"] for n in second["nodes"]},
                      "a stale cache must not hide nodes added by a later rebuild")

    def test_http_routes(self):
        self._write("liveness/live_hosts.jsonl", json.dumps({"identifier": "a.acme.example", "ips": ["9.9.9.9"], "live": True}) + "\n")
        client = self.app.test_client()
        h = {"X-Dev-Key": "test"}
        pid = self.program.id
        self.assertEqual(client.post(f"/api/v1/programs/{pid}/graph/rebuild", headers=h).status_code, 200)
        r = client.get(f"/api/v1/programs/{pid}/graph?ref=a.acme.example&format=text", headers=h)
        self.assertIn("-resolves_to-> ip:9.9.9.9", r.get_data(as_text=True))
        listing = client.get(f"/api/v1/programs/{pid}/graph?kind=host", headers=h).get_json()
        self.assertEqual(listing["nodes"][0]["canonical_key"], "a.acme.example")
        # S6: typed text lines, case-insensitive predicate, 400 on bad arguments, ontology and chains modes
        typed = client.get(f"/api/v1/programs/{pid}/graph?ref=a.acme.example&predicate=RESOLVES_TO&format=text", headers=h)
        self.assertEqual(typed.get_data(as_text=True), "host:a.acme.example -resolves_to-> ip:9.9.9.9 [obs .80]")
        for bad in ("depth=abc", "limit=x", "mode=bogus"):
            self.assertEqual(client.get(f"/api/v1/programs/{pid}/graph?ref=a.acme.example&{bad}", headers=h).status_code, 400, bad)
        self.assertIn("LEAKS_FIELD_FROM_INPUT", {p["name"] for p in client.get(f"/api/v1/programs/{pid}/graph/ontology", headers=h).get_json()["predicates"]})
        chains = client.get(f"/api/v1/programs/{pid}/graph?mode=chains", headers=h).get_json()
        self.assertEqual((chains["count"], chains["chains"], chains["text"]), (0, [], "no attack chains found"))


if __name__ == "__main__":
    unittest.main()
