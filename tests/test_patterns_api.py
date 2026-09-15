import os
import tempfile
import unittest
from unittest import mock

from app import create_app, db
from app import pattern_compiler
from app.models import Observation, PatternInstance, PatternProposal, Program
import mcp_server


class PatternConfig:
    TESTING = True
    SECRET_KEY = "test"
    DEV_KEY = "pattern-test-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 1024 * 1024
    ALLOWED_EXTENSIONS = {"txt"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_NAME = "pattern_test"


class PatternApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

        class Config(PatternConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{os.path.join(self.tmp.name, 'test.db')}"
            UPLOAD_FOLDER = os.path.join(self.tmp.name, "uploads")
            PROGRAMS_ROOT = os.path.join(self.tmp.name, "programs")
            HARNESS_ROOT = os.path.join(self.tmp.name, ".claude")

        os.makedirs(Config.HARNESS_ROOT)
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY}
        with self.app.app_context():
            pattern_compiler.build(patterns_dir=os.path.join(os.path.dirname(__file__), "..", "memory", "patterns"))
            program = Program(name="Pattern Target", workspace_slug="pattern-target", field="web")
            db.session.add(program)
            db.session.flush()
            observation = Observation(program_id=program.id, title="Stored renderer flow", category="behavior")
            db.session.add(observation)
            db.session.commit()
            self.program_id = program.id
            self.observation_ref = f"observation:{observation.id}"

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def _post(self, path, data):
        return self.client.post(path, json=data, headers=self.headers)

    def _entity(self, kind, key):
        response = self._post(f"/api/v1/programs/{self.program_id}/target-entities", {
            "kind": kind, "canonical_key": key, "source_ref": self.observation_ref,
        })
        self.assertEqual(response.status_code, 201, response.get_json())
        return f"entity:{response.get_json()['id']}"

    def test_full_match_trace_confirmation_and_proposal_are_idempotent(self):
        actor = self._entity("actor", "customer")
        obj = self._entity("object", "ticket")
        interface = self._entity("interface", "support-dashboard")
        role = self._entity("role", "support-agent")
        for source, relation, target in (
            (actor, "creates", obj), (obj, "rendered_by", interface), (interface, "used_by", role),
        ):
            response = self._post(f"/api/v1/programs/{self.program_id}/target-relationships", {
                "source_ref": source, "relation": relation, "target_ref": target,
                "evidence_ref": self.observation_ref,
            })
            self.assertEqual(response.status_code, 201, response.get_json())

        match_body = {"signals": [
            {"id": signal, "assertion": "observed", "source_ref": self.observation_ref}
            for signal in ("content.user_controlled", "sink.persistent", "consumer.privileged", "render.html")
        ]}
        path = f"/api/v1/programs/{self.program_id}/patterns/match"
        first = self._post(path, match_body)
        self.assertEqual(first.status_code, 200, first.get_json())
        match = first.get_json()["matches"][0]
        self.assertEqual(match["match_status"], "matched")
        self.assertEqual(match["confidence"], "medium")
        self.assertEqual(len(match["trace"]["graph"]["bindings"]), 4)

        second = self._post(path, match_body)
        self.assertEqual(second.get_json()["matches"][0]["instance_id"], match["instance_id"])
        with self.app.app_context():
            self.assertEqual(PatternInstance.query.count(), 1)

        trace_path = f"/api/v1/programs/{self.program_id}/pattern-instances/{match['instance_id']}/trace"
        trace = self.client.get(trace_path, headers=self.headers)
        self.assertEqual(trace.status_code, 200)
        self.assertEqual(trace.get_json()["trace"]["status"], "matched")
        confirmed = self.client.patch(trace_path.removesuffix("/trace"), json={"state": "confirmed"}, headers=self.headers)
        self.assertEqual(confirmed.get_json()["state"], "confirmed")

        proposal = {"source_refs": [self.observation_ref], "proposal": {"kind": "specialize", "summary": "Stored ticket path"}, "created_by": "codex"}
        proposal_path = f"/api/v1/programs/{self.program_id}/pattern-proposals"
        self._post(proposal_path, proposal)
        self._post(proposal_path, proposal)
        with self.app.app_context():
            self.assertEqual(PatternProposal.query.count(), 1)

    def test_untrusted_signal_cannot_satisfy_required_gate(self):
        response = self._post(f"/api/v1/programs/{self.program_id}/patterns/match", {
            "signals": ["content.user_controlled", "sink.persistent", "consumer.privileged", "render.html"]
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["matches"], [])

        invalid = self._post(f"/api/v1/programs/{self.program_id}/patterns/match", {
            "signals": [{"id": "content.user_controlled", "assertion": "observed"}]
        })
        self.assertEqual(invalid.status_code, 400)

        with self.app.app_context():
            other = Program(name="Other Pattern Target", workspace_slug="other-pattern-target")
            db.session.add(other)
            db.session.flush()
            foreign = Observation(program_id=other.id, title="Foreign evidence")
            db.session.add(foreign)
            db.session.commit()
            foreign_ref = f"observation:{foreign.id}"
        cross_program = self._post(f"/api/v1/programs/{self.program_id}/patterns/match", {
            "signals": [{"id": "content.user_controlled", "assertion": "observed", "source_ref": foreign_ref}]
        })
        self.assertEqual(cross_program.status_code, 400)

    def test_registry_reads_and_composition(self):
        listed = self.client.get("/api/v1/patterns?status=active", headers=self.headers)
        self.assertEqual(len(listed.get_json()["patterns"]), 2)
        pattern_id = listed.get_json()["patterns"][0]["pattern_id"]
        fetched = self.client.get(f"/api/v1/patterns/{pattern_id}?view=planning", headers=self.headers)
        self.assertEqual(fetched.status_code, 200)
        composed = self._post(f"/api/v1/programs/{self.program_id}/patterns/compose", {"pattern_ids": [pattern_id]})
        self.assertEqual(composed.status_code, 200, composed.get_json())
        self.assertFalse(composed.get_json()["executable"])


class PatternMcpTests(unittest.TestCase):
    def test_tools_are_advertised_and_dispatch_to_rest(self):
        names = {tool["name"] for tool in mcp_server.TOOLS}
        expected = {"bb_list_patterns", "bb_get_pattern", "bb_match_patterns", "bb_compose_patterns",
                    "bb_list_pattern_instances", "bb_get_pattern_trace", "bb_propose_pattern_change"}
        self.assertTrue(expected <= names)
        with mock.patch.object(mcp_server, "api_post", return_value={"matches": []}) as post:
            result = mcp_server.dispatch("bb_match_patterns", {"program_id": 7, "limit": 3})
        self.assertEqual(result, {"matches": []})
        post.assert_called_once_with("/programs/7/patterns/match", {"limit": 3})


if __name__ == "__main__":
    unittest.main()
