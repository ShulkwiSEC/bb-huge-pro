"""Hunt graph v5 foundation: typed registry at the edge choke point, numeric confidence, merge rules,
persisted columns, human-row durability, migration and schema-version rebuild. DB-backed."""

import json
import os
import re
import tempfile
import unittest
from contextlib import contextmanager
from unittest import mock

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app import create_app, db
from app.migrations import _migration_graph_kg_v5
from app.models import (Artifact, Asset, AuthSession, CoverageCheck, Endpoint, Finding, Hypothesis, Identity, Observation,
                        PipelineJob, Program, ProgramWebhook, ReconEntry, TargetEntity, TargetRelationship,
                        WebhookCallback)
from app.services import graph_ontology as ont
from app.services import recon_graph
from app.services.recon_graph import (GRAPH_SCHEMA_VERSION, _Graph, create_learning_event, graph_needs_rebuild,
                                      norm_host, query_graph, rebuild_graph, relationship_review_queue,
                                      unlinked_node_queue)
from tests.kg_fixture import (ACCOUNT_HOST, ACME_UUID, API_HOST, BEARER, OTP_CODE, add_pair_artifact, confirm_pair,
                              lookup_pair, pair_text, seed_acme_demo, seed_acme_pairs)

LOOKUP = "endpoint:GET api.acme-demo.test/v2/profile/lookup"
CONFIRM = "endpoint:POST account.acme-demo.test/api/account/recover/confirm"


class GraphEdgeTests(unittest.TestCase):
    """_Graph.edge on an in-memory graph: no DB, no app context."""

    def setUp(self):
        self.g = _Graph(Program(name="p", workspace_slug="p"))
        self.e = lambda src, rel, dst: self.g.edges[(src, rel, dst)]

    def test_unregistered_predicate_is_quarantined_not_dropped(self):
        self.g.edge("host:a.test", "totally_made_up", "host:b.test", "observed", "recon/x:1", confidence="high")
        edge = self.e("host:a.test", "totally_made_up", "host:b.test")
        self.assertEqual(edge["assertion"], "inferred")
        self.assertEqual(edge["details"]["schema_violation"], "unregistered_predicate")
        self.assertEqual(edge["details"]["review_status"], "needs_review")
        self.assertLessEqual(edge["confidence"], 0.30)

    def test_valid_extension_predicate_is_not_quarantined(self):
        ont.register_predicate("x_skill_applies_to", domain={"technique"}, range={"knowledge_source"})
        self.addCleanup(ont.PREDICATES.pop, "x_skill_applies_to", None)
        self.g.edge("technique:idor", "x_skill_applies_to", "knowledge_source:skill:idor", "inferred", "skill:idor")
        edge = self.e("technique:idor", "x_skill_applies_to", "knowledge_source:skill:idor")
        self.assertNotIn("schema_violation", edge["details"])
        self.assertEqual(edge["assertion"], "inferred")

    def test_domain_range_and_missing_prop_quarantine(self):
        self.g.edge("webhook:1", "LEAKS_FIELD_FROM_INPUT", "host:a.test", "observed", props={"input": "u", "leaks": "uuid"})
        bad = self.e("webhook:1", "LEAKS_FIELD_FROM_INPUT", "host:a.test")["details"]
        self.assertEqual(bad["schema_violations"], ["domain:webhook", "range:host"])
        self.g.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", "observed", props={"input": "username"})
        self.assertEqual(self.e(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")["details"]["schema_violation"],
                         "missing_prop:leaks")

    def test_quarantined_first_write_is_superseded_by_a_valid_write(self):
        key = (LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.g.edge(*key[:2], key[2], "observed", props={"input": "username"})
        self.g.edge(*key[:2], key[2], "observed", props={"input": "username", "leaks": "uuid"})
        self.assertNotIn("schema_violation", self.g.edges[key]["details"])
        self.assertEqual(self.g.edges[key]["assertion"], "observed")

    def test_predicate_case_is_canonicalised_and_symmetric_edges_are_stored_once(self):
        self.g.edge("host:z.test", "shares_mechanism_with", "host:a.test", "inferred", props={"field": "uuid"})
        self.g.edge("host:a.test", "SHARES_MECHANISM_WITH", "host:z.test", "inferred", props={"field": "uuid"})
        self.assertEqual([k for k in self.g.edges if k[1] == "SHARES_MECHANISM_WITH"],
                         [("host:a.test", "SHARES_MECHANISM_WITH", "host:z.test")])

    def test_confidence_defaults_caps_and_clamp_reason(self):
        edge = self.g.edge
        edge("host:a", "resolves_to", "ip:1", "inferred", confidence=0.95)
        edge("host:a", "resolves_to", "ip:2", "observed", confidence=1.5)
        edge("host:a", "resolves_to", "ip:3", "observed")
        edge("host:a", "contains", "host:b", "structural")
        edge("host:a", "resolves_to", "ip:4", "inferred", confidence="high")
        inferred, observed, default, structural, legacy = (
            self.e("host:a", "resolves_to", "ip:1"), self.e("host:a", "resolves_to", "ip:2"),
            self.e("host:a", "resolves_to", "ip:3"), self.e("host:a", "contains", "host:b"),
            self.e("host:a", "resolves_to", "ip:4"))
        self.assertEqual(inferred["confidence"], 0.70)
        self.assertIn("clamped", inferred["details"]["confidence_reason"])
        self.assertEqual(observed["confidence"], 0.95)
        self.assertEqual(default["confidence"], 0.8)
        self.assertEqual(structural["confidence"], 1.0)
        self.assertEqual(legacy["confidence"], 0.5)
        self.assertEqual(legacy["details"]["producer_confidence"], "high")
        self.assertEqual(legacy["details"]["confidence"], "medium")  # the producer's "high" no longer leaks through

    def test_regex_guessed_mention_does_not_read_high(self):
        self.g.edge("recon_record:r", "mentions_host", "host:main.js", "inferred", "recon/x:1", confidence="high")
        d = self.e("recon_record:r", "mentions_host", "host:main.js")["details"]
        self.assertEqual((d["confidence"], d["producer_confidence"]), ("medium", "high"))

    def test_multi_props_merge_into_one_edge(self):
        args = (LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.g.edge(*args, "observed", "portal:artifact:1", props={"input": "username", "leaks": "uuid"})
        self.assertNotIn("inputs", self.e(*args)["props"])  # one value: no list
        self.g.edge(*args, "observed", "portal:artifact:2", props={"input": "email", "leaks": "uuid"})
        props = self.e(*args)["props"]
        self.assertEqual((props["input"], props["inputs"], props["leaks"]), ("email", ["email", "username"], "uuid"))
        self.assertEqual(len([k for k in self.g.edges if k[1] == "LEAKS_FIELD_FROM_INPUT"]), 1)
        self.assertEqual(self.e(*args)["details"]["evidence_refs"], ["portal:artifact:1", "portal:artifact:2"])

    def test_noisy_or_over_distinct_evidence_only(self):
        args = ("host:a", "resolves_to", "ip:9")
        self.g.edge(*args, "observed", "recon/a:1")
        self.g.edge(*args, "observed", "recon/a:2")
        self.assertEqual(self.e(*args)["confidence"], 0.95)  # 1 - 0.2*0.2 = 0.96, capped at the observed cap
        self.assertEqual(len(self.e(*args)["details"]["contrib"]), 2)
        inf = ("host:a", "affected_by", "cve:CVE-2020-1")
        self.g.edge(*inf, "inferred", "recon/v:1", rule="r1@1")
        first = self.e(*inf)["confidence"]
        self.g.edge(*inf, "inferred", "recon/v:1", rule="r1@1")  # same rule + same evidence: no new information
        self.assertEqual(self.e(*inf)["confidence"], first)
        self.g.edge(*inf, "inferred", "recon/v:2", rule="r1@1")  # independent evidence does raise it
        self.assertGreater(self.e(*inf)["confidence"], first)
        self.assertLessEqual(self.e(*inf)["confidence"], 0.70)

    def test_structural_edges_keep_cheap_first_wins_merge(self):
        self.g.edge("host:a", "contains", "host:b", "structural")
        self.g.edge("host:a", "contains", "host:b", "structural")
        self.assertNotIn("contrib", self.e("host:a", "contains", "host:b")["details"])

    def test_rank_human_beats_observed_in_either_order(self):
        a = ("host:a", "cname_to", "host:b")
        self.g.edge(*a, "human", "learning_event:1", review_status="confirmed_by_human")
        self.g.edge(*a, "observed", "recon/x:1")
        self.assertEqual(self.e(*a)["assertion"], "human")
        self.assertEqual(self.e(*a)["confidence"], 0.95)  # corroboration never rewrites a human edge
        self.assertEqual(self.e(*a)["details"]["review_status"], "confirmed_by_human")
        b = ("host:a", "cname_to", "host:c")
        self.g.edge(*b, "observed", "recon/x:1")
        self.g.edge(*b, "human", "learning_event:2", review_status="human_asserted")
        self.assertEqual(self.e(*b)["assertion"], "human")
        self.assertEqual(self.e(*b)["details"]["review_status"], "human_asserted")
        self.assertEqual(self.e(*b)["confidence"], 0.95)

    def test_redaction_of_prop_values_and_keys(self):
        args = (LOOKUP, "ACCEPTS_PARAM", "data_field:uuid")
        self.g.edge(*args, "observed", props={"param": "Bearer abc.def.ghi", "location": "query",
                                              "password": "hunter2", "extra": {"password": "hunter2"}})
        blob = json.dumps(self.e(*args)["props"])
        self.assertIn("Bearer [redacted]", blob)
        for raw in ("abc.def.ghi", "hunter2"):
            self.assertNotIn(raw, blob)
        self.assertIn("password", self.e(*args)["props"]["redacted_fields"])

    def test_self_loops_are_dropped(self):
        self.g.edge("host:a", "cname_to", "host:a")
        self.assertEqual(self.g.edges, {})


def _write(path, text_):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text_, encoding="utf-8")


class GraphKGBase(unittest.TestCase):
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

    def rebuild(self):
        return rebuild_graph(self.program, merge_shared=False)

    @contextmanager
    def extra_ingest(self, fn):
        """Run `fn(g)` right after the file ingest of every rebuild inside the block (stand-in for an adapter)."""
        real = recon_graph._ingest_files

        def wrapped(g, recon):
            real(g, recon)
            fn(g)

        with mock.patch.object(recon_graph, "_ingest_files", wrapped):
            yield

    def correct(self, source, relation, target, props=None, **extra):
        """Record a human/agent corrected relation through the real create_learning_event path."""
        anchor = TargetRelationship.query.filter_by(program_id=self.program.id, relation="contains").first()
        data = {"event_type": "relation_review", "outcome": "corrected", "actor": "tester", "rationale": "because",
                "subject_ref": f"relationship:{anchor.id}", "evidence_ref": source,
                "corrected_source_ref": source, "corrected_relation": relation, "corrected_target_ref": target,
                **extra}
        if props is not None:
            data["corrected_props"] = props
        return create_learning_event(self.program, data, "human")

    def rows(self, **filters):
        return TargetRelationship.query.filter_by(program_id=self.program.id, **filters).all()


class HumanRowDurabilityTests(GraphKGBase):
    def test_human_relation_survives_repeated_rebuilds(self):
        _write(self.recon / "discovery/subdomains.jsonl",
               json.dumps({"value": "a.acme.example"}) + "\n" + json.dumps({"value": "b.acme.example"}) + "\n")
        self.rebuild()
        event = self.correct("host:a.acme.example", "cname_to", "host:b.acme.example")
        (human,) = self.rows(relation="cname_to")
        self.assertEqual(human.assertion, "human")
        human_id = human.id
        first, second = self.rebuild(), self.rebuild()  # pre-fix: IntegrityError on uq_target_relationship
        self.assertEqual((first["nodes"], first["edges"]), (second["nodes"], second["edges"]))
        self.assertEqual(human_id, ont.edge_id(self.program.id, "host:a.acme.example", "cname_to", "host:b.acme.example"))
        (after,) = self.rows(relation="cname_to")
        self.assertEqual((after.id, after.assertion, after.evidence_ref), (human_id, "human", f"learning_event:{event.id}"))
        self.assertEqual(TargetRelationship.query.filter_by(program_id=self.program.id).count(), second["edges"])

    def test_derived_twin_of_a_human_row_does_not_insert_a_second_row(self):
        _write(self.recon / "discovery/subdomains.jsonl",
               json.dumps({"value": "a.acme.example"}) + "\n" + json.dumps({"value": "b.acme.example"}) + "\n")
        self.rebuild()
        self.correct("host:a.acme.example", "cname_to", "host:b.acme.example")
        # now the recon files start asserting the same fact: a derived edge with the human row's key
        _write(self.recon / "liveness/live_hosts.jsonl",
               json.dumps({"identifier": "a.acme.example", "cname": ["b.acme.example"], "live": True}) + "\n")
        self.rebuild()
        self.rebuild()
        (row,) = self.rows(relation="cname_to")
        self.assertEqual(row.assertion, "human")
        self.assertEqual(row.details["review_status"], "confirmed_by_human")

    def test_human_row_with_props_keeps_confidence_valid_at_and_fact(self):
        def seed(g):
            g.node(LOOKUP, "endpoint", "api.acme-demo.test/v2/profile/lookup", "GET api.acme-demo.test/v2/profile/lookup", "observed", "t")
            g.node("data_field:uuid", "data_field", "uuid", "uuid", "observed", "t")
        with self.extra_ingest(seed):
            self.rebuild()
            self.correct(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", {"input": "username", "leaks": "uuid"})
            self.rebuild()
            (row,) = self.rows(relation="LEAKS_FIELD_FROM_INPUT")
        self.assertEqual(json.loads(row._props), {"input": "username", "leaks": "uuid"})
        self.assertEqual(row.confidence_score, 0.95)
        self.assertIsNotNone(row.valid_at)
        self.assertIsNone(row.invalid_at)
        self.assertEqual(row.assertion, "human")
        self.assertEqual(row.to_dict()["fact"], "GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username")
        self.assertEqual(row.to_dict()["predicate"], "LEAKS_FIELD_FROM_INPUT")


class StrictHumanPathTests(GraphKGBase):
    def seed_nodes(self, g):
        for ref, kind, key in ((LOOKUP, "endpoint", "api.acme-demo.test/v2/profile/lookup"), (CONFIRM, "endpoint", "account.acme-demo.test/api/account/recover/confirm"),
                               ("data_field:uuid", "data_field", "uuid")):
            g.node(ref, kind, key, ref.partition(":")[2], "observed", "t")
        g.host("api.acme-demo.test", "t")
        g.host("account.acme-demo.test", "t")

    def test_unknown_predicates_are_refused_with_the_registered_list(self):
        _write(self.recon / "discovery/subdomains.jsonl", json.dumps({"value": "a.acme.example"}) + "\n" + json.dumps({"value": "b.acme.example"}) + "\n")
        self.rebuild()
        for name in ("related_to", "totally_made_up"):
            with self.assertRaises(ValueError) as caught:
                self.correct("host:a.acme.example", name, "host:b.acme.example")
            self.assertIn("registered", str(caught.exception))
            self.assertIn("LEAKS_FIELD_FROM_INPUT", str(caught.exception))  # the retry list is in the message
        self.assertEqual(self.rows(assertion="human"), [])  # nothing half-written

    def test_domain_range_props_and_prop_hygiene(self):
        with self.extra_ingest(self.seed_nodes):
            self.rebuild()
            with self.assertRaises(ValueError):  # data_field -> endpoint predicate used host -> host
                self.correct("host:api.acme-demo.test", "SATISFIES_REQUIRED_PARAM", "host:account.acme-demo.test",
                             {"target": "t", "target_param": "uuid", "impact": "x"})
            with self.assertRaises(ValueError) as missing:  # required props absent
                self.correct(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
            self.assertIn("missing_prop", str(missing.exception))
            with self.assertRaises(ValueError):  # undeclared prop
                self.correct(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", {"input": "u", "leaks": "uuid", "bogus": 1})
            with self.assertRaises(ValueError):  # non-scalar prop
                self.correct(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", {"input": ["u"], "leaks": "uuid"})
            with self.assertRaises(ValueError):  # over-long prop
                self.correct(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", {"input": "u" * 201, "leaks": "uuid"})
            with self.assertRaises(ValueError):  # props for a legacy predicate that declares none
                self.correct("host:api.acme-demo.test", "cname_to", "host:account.acme-demo.test", {"x": 1})
            self.assertEqual(self.rows(assertion="human"), [])

    def test_lower_case_typed_name_is_canonicalised_and_secrets_in_props_are_redacted(self):
        with self.extra_ingest(self.seed_nodes):
            self.rebuild()
            self.correct(LOOKUP, "leaks_field_from_input", "data_field:uuid",
                         {"input": "Bearer abc.def.ghi", "leaks": "uuid"})
            (row,) = self.rows(assertion="human")
        self.assertEqual(row.relation, "LEAKS_FIELD_FROM_INPUT")
        self.assertIn("Bearer [redacted]", row._props)
        self.assertNotIn("abc.def.ghi", row._props + row._details)

    def test_corrected_relation_is_visible_without_a_rebuild(self):
        _write(self.recon / "discovery/subdomains.jsonl", json.dumps({"value": "a.acme.example"}) + "\n" + json.dumps({"value": "b.acme.example"}) + "\n")
        self.rebuild()
        before = query_graph(self.program.id, "host:a.acme.example", depth=1)["text"]  # warms the load cache
        self.assertNotIn("-cname_to->", before)
        self.correct("host:a.acme.example", "cname_to", "host:b.acme.example")
        after = query_graph(self.program.id, "host:a.acme.example", depth=1)
        self.assertIn("host:a.acme.example -cname_to-> host:b.acme.example", after["text"])
        edge = next(e for e in after["edges"] if e["relation"] == "cname_to")
        self.assertEqual((edge["assertion"], edge["derivation"], edge["confidence"]), ("human", "human", 0.95))
        self.assertEqual(edge["fact"], "a.acme.example cname to b.acme.example")

    def test_symmetric_correction_is_stored_sorted(self):
        def seed(g):
            g.host("zeta.acme.example", "t")
            g.host("alpha.acme.example", "t")
        with self.extra_ingest(seed):
            self.rebuild()
            self.correct("host:zeta.acme.example", "SHARES_MECHANISM_WITH", "host:alpha.acme.example",
                         {"field": "uuid", "mechanism": "user-uuid"})
        (row,) = self.rows(relation="SHARES_MECHANISM_WITH")
        self.assertEqual((row.source_ref, row.target_ref), ("host:alpha.acme.example", "host:zeta.acme.example"))
        self.assertEqual(row.to_dict()["fact"], "alpha.acme.example and zeta.acme.example share the user-uuid mechanism")


class QuarantineTests(GraphKGBase):
    def test_violating_derived_edge_is_persisted_flagged_counted_and_queued(self):
        _write(self.recon / "discovery/subdomains.jsonl", json.dumps({"value": "a.acme.example"}) + "\n")

        def bad(g):
            g.edge("host:a.acme.example", "totally_made_up", "host:a.acme.example".replace("a.", "b."), "observed", "recon/x:1", confidence="high")
            g.edge("host:a.acme.example", "ACCEPTS_PARAM", "data_field:uuid", "observed", "recon/x:2", props={"param": "uuid"})
        with self.extra_ingest(bad):
            result = self.rebuild()
        self.assertEqual(result["schema_violations"], 2)
        (row,) = self.rows(relation="totally_made_up")
        self.assertEqual(row.assertion, "inferred")
        self.assertEqual(row.details["schema_violation"], "unregistered_predicate")
        self.assertEqual(row.details["review_status"], "needs_review")
        self.assertLessEqual(row.confidence_score, 0.30)
        queue = relationship_review_queue(self.program.id)
        self.assertIn(row.id, {e["id"] for e in queue["edges"]})
        self.assertEqual(self.rows(relation="ACCEPTS_PARAM")[0].details["schema_violations"],
                         ["domain:host", "missing_prop:location"])

    def test_quarantined_edge_is_not_walked_as_lineage_but_counts_for_connectivity_fallback(self):
        # typed fact edges that are not lineage must not stop a node getting its root fallback
        def seed(g):
            g.node(LOOKUP, "endpoint", "x", "x", "observed", "t")
            g.node("data_field:uuid", "data_field", "uuid", "uuid", "observed", "t")
            g.edge("data_field:uuid", "SATISFIES_REQUIRED_PARAM", LOOKUP, "inferred", "r", rule="t@1",
                   props={"target": "t", "target_param": "uuid", "impact": "x"})
        with self.extra_ingest(seed):
            self.rebuild()
        everything = query_graph(self.program.id, "program:acme", depth=50)
        self.assertIn("endpoint:GET api.acme-demo.test/v2/profile/lookup", {n["ref"] for n in everything["nodes"]})
        lineage = query_graph(self.program.id, "data_field:uuid", direction="lineage")["text"]
        self.assertTrue(lineage.startswith("program:acme -contains-> data_field:uuid"), lineage)
        self.assertNotIn("SATISFIES_REQUIRED_PARAM", lineage)


class LegacyRegistryMatchesEmittersTests(GraphKGBase):
    """Every edge the existing emitters produce must be registry-valid; a mismatch means fix the REGISTRY row."""

    def test_full_legacy_fixture_has_zero_schema_violations(self):
        w = lambda rel, text_: _write(self.recon / rel, text_)  # noqa: E731
        j = lambda *rows: "\n".join(json.dumps(r) for r in rows) + "\n"  # noqa: E731
        w("discovery/subdomains.jsonl", j({"value": "acme.example"}, {"value": "api.acme.example"}))
        w("liveness/live_hosts.jsonl", j({"identifier": "api.acme.example", "ips": ["1.2.3.4"], "cname": ["x.cdn.net"], "tech": ["Nginx"], "live": True}))
        w("dossier.json", json.dumps([{"host": "api.acme.example", "ips": ["1.2.3.5"], "tech": ["Go"], "ports": [{"port": 8443, "web": True}],
                                        "cves": [{"cve": "CVE-2021-23017", "score": 9.1}]}]))
        w("exposure/takeover_candidates_1.jsonl", j({"hostname": "api.acme.example", "cname_target": "x.gone.net", "dangling": True, "rank": 1}))
        w("ports/ports.txt", "api.acme.example:8443\n")
        w("dns/resolved.txt", "api.acme.example 1.2.3.4\n")
        w("tech/tech.txt", "api.acme.example: nginx, go\n")
        w("vulns/cves.txt", "api.acme.example CVE-2021-23017 nginx\n")
        w("vulns/nuclei.txt", "api.acme.example exposed-panel something\n")
        w("historical/urls.jsonl", j({"identifier": "api.acme.example", "path": "/old"}))
        w("js_miner/endpoints.jsonl", j({"host": "api.acme.example", "path": "/v1/users", "method": "GET", "source_file": "bundles/app.js"}))
        w("js_miner/secrets.jsonl", j({"kind": "hardcoded_token", "value": "SUPERSECRETVALUE", "source_file": "bundles/app.js"},
                                      {"kind": "key", "value": "x", "source_file": "https://api.acme.example/static/b.js"}))
        w("NEXT_ACTIONS.generated.md", "- Probe the admin panel on api.acme.example for default creds\n- Review the generic backlog of unrelated tasks\n")
        w("notes/raw.txt", "see api.acme.example and main.js and robots.txt\n")
        w("notes/rows.jsonl", j({"host": "api.acme.example", "x": 1}, {"url": "https://api.acme.example/p"}))
        w("notes/rows.csv", "host,port\napi.acme.example,80\n")
        w("extra.json", json.dumps([{"hostname": "acme.example"}]))
        pid = self.program.id
        asset = Asset(program_id=pid, kind="subdomain", identifier="api.acme.example")
        mobile = Asset(program_id=pid, kind="mobile", identifier="Acme iOS app")
        db.session.add_all([asset, mobile])
        db.session.flush()
        endpoint = Endpoint(asset_id=asset.id, method="GET", path="/v1/users")
        db.session.add(endpoint)
        job = PipelineJob(program_id=pid, status="done", run_id="run-1", stage="recon",
                          artifact_manifest_json=json.dumps({"subs": {"path": "/abs/run-1/subs.txt", "sha256": "x", "count": 1}}))
        db.session.add(job)
        db.session.add_all([ReconEntry(program_id=pid, category="subdomain", value="dev.acme.example", source="pipeline:run-1:subfinder"),
                            ReconEntry(program_id=pid, category="ip", value="8.8.8.8"),
                            ReconEntry(program_id=pid, category="technology", value="React"),
                            ReconEntry(program_id=pid, category="parameter", value="redirect")])
        obs = Observation(program_id=pid, title="IDOR on api.acme.example/users CVE-2020-1234", summary="s")
        obs_plain = Observation(program_id=pid, title="generic note without host", summary="s")
        db.session.add_all([obs, obs_plain])
        db.session.flush()
        hyp = Hypothesis(program_id=pid, observation_id=obs.id, endpoint_id=endpoint.id, asset_id=asset.id, title="IDOR")
        hyp_root = Hypothesis(program_id=pid, title="floating hypothesis")
        db.session.add_all([hyp, hyp_root])
        db.session.flush()
        f1 = Finding(program_id=pid, hypothesis_id=hyp.id, endpoint_id=endpoint.id, title="IDOR confirmed", target="api.acme.example")
        f2 = Finding(program_id=pid, asset_id=asset.id, title="asset-level", target="api.acme.example")
        f3 = Finding(program_id=pid, title="mentions api.acme.example only", target="api.acme.example")
        f4 = Finding(program_id=pid, title="no parents at all", target="elsewhere")
        db.session.add_all([f1, f2, f3, f4])
        db.session.flush()
        ident = Identity(program_id=pid, label="attacker", login_url="https://api.acme.example/login")
        db.session.add_all([ident, AuthSession(program_id=pid, label="attacker", auth_type="cookie")])
        db.session.add_all([Artifact(program_id=pid, finding_id=f1.id, filename="a", original_name="a", path="/x/a"),
                            Artifact(program_id=pid, hypothesis_id=hyp.id, observation_id=obs.id, filename="b", original_name="b", path="/x/b"),
                            Artifact(program_id=pid, filename="c", original_name="c", path="/x/c")])
        hook = ProgramWebhook(program_id=pid, webhook_token="tok1", webhook_url="https://hooks.example/x", finding_id=f1.id)
        hook2 = ProgramWebhook(program_id=pid, webhook_token="tok2", webhook_url="https://hooks.example/y")
        db.session.add_all([hook, hook2])
        db.session.flush()
        db.session.add(WebhookCallback(webhook_id=hook.id, request_uuid="u1", callback_type="http", method="GET", source_ip="9.9.9.9"))
        db.session.commit()
        self.rebuild()
        # ledger-driven edges: next_action (+ recommends/records_action/about), recall (+ recalled), review (+ reviews/source_node/target_node)
        host = "host:api.acme.example"
        action = create_learning_event(self.program, {"event_type": "next_action", "outcome": "recommended", "actor": "t", "rationale": "r",
                                                      "action": "Probe the admin panel", "subject_ref": host}, "agent")
        create_learning_event(self.program, {"event_type": "action_outcome", "outcome": "completed", "actor": "t", "rationale": "r",
                                             "subject_ref": f"next_action:{action.id}"}, "agent")
        create_learning_event(self.program, {"event_type": "skill_recall", "outcome": "used", "actor": "t", "rationale": "r",
                                             "skill_ref": "skill:recon", "evidence_ref": host}, "agent")
        create_learning_event(self.program, {"event_type": "skill_recall", "outcome": "used", "actor": "t", "rationale": "unscoped"}, "agent")
        target = TargetRelationship.query.filter_by(program_id=pid, relation="resolves_to").first()
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "t", "rationale": "r",
                                             "subject_ref": f"relationship:{target.id}", "evidence_ref": host,
                                             "next_action_status": "queued", "action": "recheck dns"}, "agent")
        result = self.rebuild()
        bad = [(r.source_ref, r.relation, r.target_ref, r.details["schema_violations"]) for r in self.rows()
               if r.details.get("schema_violation")]
        self.assertEqual(bad, [])
        self.assertEqual(result["schema_violations"], 0)
        kinds = {r.relation for r in self.rows()}  # the fixture really exercised the emitters it claims to
        for relation in ("resolves_to", "cname_to", "runs", "exposes", "affected_by", "takeover_candidate", "has_lead", "serves", "hosts",
                         "leaks", "references", "identifies", "recommends", "records_action", "has_observation", "suggests",
                         "targeted_by", "confirmed_by", "supported_by", "has_session", "uses_webhook", "received", "produced", "generated",
                         "mentions_host", "documents_host", "url_host", "performed", "about", "cites", "recalled", "reviews",
                         "source_node", "target_node", "supports", "organizes", "contains"):
            self.assertIn(relation, kinds, relation)


class PersistedColumnsAndVersionTests(GraphKGBase):
    def test_edges_persist_numeric_confidence_props_and_null_validity(self):
        _write(self.recon / "liveness/live_hosts.jsonl", json.dumps({"identifier": "a.acme.example", "ips": ["1.2.3.4"], "live": True}) + "\n")
        self.rebuild()
        row = self.rows(relation="resolves_to")[0]
        self.assertEqual((row.confidence_score, row.props, row.invalid_at, row.expired_at), (0.8, {}, None, None))
        self.assertEqual(row.to_dict()["fact"], "a.acme.example resolves to 1.2.3.4")
        contains = self.rows(relation="contains")[0]
        self.assertEqual(contains.confidence_score, 1.0)
        lines = [json.loads(x) for x in (self.recon / "GRAPH.generated.jsonl").read_text().splitlines()]
        edge = next(x for x in lines if x["type"] == "edge" and x["relation"] == "resolves_to")
        self.assertEqual((edge["confidence"], edge["props"], edge["valid_at"]), (0.8, {}, None))
        graphify = json.loads((self.recon / "GRAPH.graphify.json").read_text())
        link = next(x for x in graphify["links"] if x["relation"] == "resolves_to")
        self.assertEqual((link["confidence"], link["confidence_score"]), ("EXTRACTED", 0.8))
        self.assertTrue(all(x["confidence_score"] == 0.0 for x in graphify["links"] if x["m_assertion"] == "structural"))

    def test_edge_valid_at_is_persisted_when_an_adapter_supplies_it(self):
        def seed(g):
            g.host("a.acme.example", "t")
            g.edge(LOOKUP, "ACCEPTS_PARAM", "data_field:uuid", "observed", "portal:artifact:1",
                   props={"param": "uuid", "location": "query"}, valid_at="2026-11-01T10:00:00Z")
        with self.extra_ingest(seed):
            self.rebuild()
        (row,) = self.rows(relation="ACCEPTS_PARAM")
        self.assertEqual(row.valid_at.isoformat(), "2026-11-01T10:00:00")
        self.assertEqual(row.to_dict()["fact"], "GET api.acme-demo.test/v2/profile/lookup accepts uuid in query")

    def test_old_schema_graph_rebuilds_cleanly(self):
        _write(self.recon / "liveness/live_hosts.jsonl", json.dumps({"identifier": "a.acme.example", "ips": ["1.2.3.4"], "live": True}) + "\n")
        self.rebuild()
        self.assertFalse(graph_needs_rebuild(self.program))
        root = TargetEntity.query.filter_by(program_id=self.program.id, kind="program").one()
        meta = root.details
        self.assertEqual(meta["graph_schema_version"], GRAPH_SCHEMA_VERSION)
        root.details = {**meta, "graph_schema_version": 4}
        db.session.commit()
        # legacy rows: wipe the v5 columns the way a pre-migration row looks
        TargetRelationship.query.update({"confidence_score": None, "_props": "{}"})
        db.session.commit()
        self.assertTrue(graph_needs_rebuild(self.program))
        self.rebuild()
        self.assertFalse(graph_needs_rebuild(self.program))
        root = TargetEntity.query.filter_by(program_id=self.program.id, kind="program").one()
        self.assertEqual(root.details["graph_schema_version"], GRAPH_SCHEMA_VERSION)
        self.assertEqual(self.rows(relation="resolves_to")[0].confidence_score, 0.8)


class MigrationTests(unittest.TestCase):
    OLD = """CREATE TABLE target_relationships (
        id VARCHAR(40) PRIMARY KEY, program_id INTEGER NOT NULL, source_ref VARCHAR(200) NOT NULL,
        relation VARCHAR(40) NOT NULL, target_ref VARCHAR(200) NOT NULL, assertion VARCHAR(20) NOT NULL DEFAULT 'observed',
        evidence_ref VARCHAR(200), details_json TEXT NOT NULL DEFAULT '{}', created_at DATETIME,
        CONSTRAINT uq_target_relationship UNIQUE (program_id, source_ref, relation, target_ref))"""

    def test_adds_five_columns_keeps_rows_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine(f"sqlite:///{tmp}/old.db")
            with engine.begin() as conn:
                conn.execute(text(self.OLD))
                for i, rel in enumerate(("contains", "resolves_to", "supports")):
                    conn.execute(text("INSERT INTO target_relationships (id, program_id, source_ref, relation, target_ref, assertion, details_json) "
                                      "VALUES (:i, 1, 'host:a', :r, :t, 'observed', '{\"reason\": \"old\"}')"), {"i": f"rel_{i}", "r": rel, "t": f"x:{i}"})
            with engine.begin() as conn:
                _migration_graph_kg_v5(conn)
            columns = {c["name"] for c in inspect(engine).get_columns("target_relationships")}
            self.assertTrue({"valid_at", "invalid_at", "expired_at", "confidence_score", "props_json"} <= columns)
            with engine.begin() as conn:
                before = conn.execute(text("SELECT id, details_json, valid_at, props_json, confidence_score FROM target_relationships ORDER BY id")).fetchall()
                _migration_graph_kg_v5(conn)  # second run: no error, nothing changes
                after = conn.execute(text("SELECT id, details_json, valid_at, props_json, confidence_score FROM target_relationships ORDER BY id")).fetchall()
            self.assertEqual(before, after)
            self.assertEqual([(r[2], r[3], r[4]) for r in before], [(None, "{}", None)] * 3)
            self.assertEqual(json.loads(before[0][1]), {"reason": "old"})
            with Session(engine) as session:  # the ORM model loads legacy rows (NULL v5 columns) without complaint
                rows = session.query(TargetRelationship).order_by(TargetRelationship.id).all()
                self.assertEqual(len(rows), 3)
                data = rows[1].to_dict()
                self.assertEqual((data["props"], data["confidence"], data["valid_at"], data["predicate"]), ({}, None, None, "resolves_to"))
                self.assertEqual(data["fact"], "a resolves to 1")
            engine.dispose()

    def test_missing_table_is_a_noop_and_fresh_database_has_the_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = create_engine(f"sqlite:///{tmp}/empty.db")
            with engine.begin() as conn:
                _migration_graph_kg_v5(conn)
                self.assertNotIn("target_relationships", inspect(conn).get_table_names())
            engine.dispose()
        with tempfile.TemporaryDirectory() as tmp:  # create_app = create_all + run_migrations on a brand-new file
            class Config:
                TESTING = True
                SECRET_KEY = DEV_KEY = "t"
                SQLALCHEMY_TRACK_MODIFICATIONS = False
                SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp}/fresh.db"
                UPLOAD_FOLDER = f"{tmp}/u"
                PROGRAMS_ROOT = f"{tmp}/p"
                HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
                MAX_CONTENT_LENGTH = 999999
                ALLOWED_EXTENSIONS = {"txt"}
            app = create_app(Config)
            with app.app_context():
                columns = {c["name"] for c in inspect(db.engine).get_columns("target_relationships")}
                applied = {r[0] for r in db.session.execute(text("SELECT version FROM schema_migrations"))}
                db.session.remove()
                db.engine.dispose()
            self.assertTrue({"valid_at", "invalid_at", "expired_at", "confidence_score", "props_json"} <= columns)
            self.assertIn("20261128_graph_kg_v5", applied)


class NormHostTests(unittest.TestCase):
    """norm_host: pure, no DB. File names are not hosts; real short TLDs are."""

    def test_file_names_are_not_hosts(self):
        for name in ("main.js", "robots.txt", "app.min.js", "data.JSON"):
            self.assertIsNone(norm_host(name), name)
        self.assertEqual(norm_host("https://cdn.acme.test/static/style.css"), "cdn.acme.test")  # a file in the PATH is not the host

    def test_real_hosts_and_short_tlds_still_pass(self):
        self.assertEqual(norm_host("api.acme-demo.test"), "api.acme-demo.test")
        self.assertEqual(norm_host("x.io"), "x.io")
        self.assertEqual(norm_host("api.example.py"), "api.example.py")
        self.assertEqual(norm_host("https://*.A.com:443/x"), "a.com")

    def test_known_host_never_invents_a_host(self):
        g = _Graph(Program(name="p", workspace_slug="p"))
        g.host("api.acme-demo.test", "t")
        self.assertEqual(g.known_host("https://api.acme-demo.test:8443/login"), "host:api.acme-demo.test")
        self.assertIsNone(g.known_host("https://other.test/login"))
        self.assertIsNone(g.known_host("main.js"))
        self.assertNotIn("host:other.test", g.nodes)


class S3Base(GraphKGBase):
    """Acme-demo data plus one of each reconnectable source (identity, session, coverage, hypothesis, findings, webhook callback)."""

    def setUp(self):
        super().setUp()
        pid = self.program.id
        self.acme = seed_acme_demo(self.program)
        self.users = Endpoint(asset_id=self.acme.api.id, method="GET", path="/v2/users")
        self.alice = Identity(program_id=pid, label="alice", login_url=f"https://{API_HOST}/login")
        db.session.add_all([self.users, self.alice])
        db.session.add(AuthSession(program_id=pid, label="alice", auth_type="cookie", base_url=f"https://{ACCOUNT_HOST}/v1"))
        db.session.add(Observation(program_id=pid, title=f"Check CVE-2021-23017 on {API_HOST}", summary="s"))
        db.session.flush()
        db.session.add(CoverageCheck(endpoint_id=self.users.id, vulnerability_class="idor", identity_label="alice", status="tested"))
        self.hyp = Hypothesis(program_id=pid, endpoint_id=self.users.id, title="IDOR on users, see CVE-2021-23017",
                              weakness_hint="IDOR", cwe="CWE-640", impact_hypothesis="0-Click ATO")
        db.session.add(self.hyp)
        db.session.flush()
        self.f1 = Finding(program_id=pid, hypothesis_id=self.hyp.id, endpoint_id=self.users.id, title="IDOR confirmed", target=API_HOST)
        self.f2 = Finding(program_id=pid, asset_id=self.acme.api.id, title="second finding", target=API_HOST)
        db.session.add_all([self.f1, self.f2])
        db.session.flush()
        self.f1.related_finding_ids = [self.f2.id]
        self.hook = ProgramWebhook(program_id=pid, webhook_token="tok1", webhook_url="https://hooks.example/x", finding_id=self.f1.id)
        db.session.add(self.hook)
        db.session.flush()
        self.callback = WebhookCallback(webhook_id=self.hook.id, request_uuid="u1", callback_type="http", method="GET", source_ip="203.0.113.7")
        db.session.add(self.callback)
        db.session.commit()
        self.result = self.rebuild()
        self.users_ref = f"endpoint:GET {API_HOST}/v2/users"
        self.hyp_ref, self.f1_ref, self.f2_ref = (f"hypothesis:{self.hyp.id}", f"finding:{self.f1.id}", f"finding:{self.f2.id}")

    def edge(self, src, rel, dst):
        """The single persisted row for a key; fails loudly when absent or duplicated."""
        (row,) = self.rows(source_ref=src, relation=rel, target_ref=dst)
        return row


class TypedReconnectionTests(S3Base):
    """S3: hypotheses, findings, identities, coverage and webhook callbacks get typed edges (exact facts)."""

    def test_identity_authenticates_to_login_and_session_hosts_with_basis(self):
        login = self.edge(f"identity:{self.alice.id}", "AUTHENTICATES_TO", f"host:{API_HOST}")
        self.assertEqual((login.props, login.assertion), ({"basis": "login_url"}, "observed"))
        session = self.edge(f"identity:{self.alice.id}", "AUTHENTICATES_TO", f"host:{ACCOUNT_HOST}")
        self.assertEqual(session.props, {"basis": "session_base_url"})
        self.assertEqual(session.details["evidence_refs"][0].split(":")[:2], ["portal", "auth_session"])
        self.assertEqual(len(self.rows(relation="AUTHENTICATES_TO")), 2)  # one edge per host

    def test_unknown_login_host_creates_no_host_node_or_edge(self):
        self.alice.login_url = "https://login.third-party.test/sso"
        db.session.commit()
        self.rebuild()
        live = [r.target_ref for r in self.rows(relation="AUTHENTICATES_TO") if r.invalid_at is None]
        self.assertEqual(live, [f"host:{ACCOUNT_HOST}"])
        retired = self.edge(f"identity:{self.alice.id}", "AUTHENTICATES_TO", f"host:{API_HOST}")  # the old login edge is history, not deleted
        self.assertIsNotNone(retired.invalid_at)
        self.assertIsNone(TargetEntity.query.filter_by(program_id=self.program.id, canonical_key="login.third-party.test").first())

    def test_coverage_becomes_exercised_with_class_and_status(self):
        row = self.edge(f"identity:{self.alice.id}", "EXERCISED", self.users_ref)
        self.assertEqual(row.props, {"via": "coverage", "vulnerability_class": "idor", "status": "tested"})
        self.assertEqual(row.assertion, "observed")
        self.assertEqual(row.details["evidence_refs"], [f"portal:coverage_check:{CoverageCheck.query.one().id}"])

    def test_two_coverage_classes_give_one_edge_with_sorted_classes(self):
        db.session.add(CoverageCheck(endpoint_id=self.users.id, vulnerability_class="bola", identity_label="alice", status="tested"))
        db.session.commit()
        self.rebuild()
        row = self.edge(f"identity:{self.alice.id}", "EXERCISED", self.users_ref)
        self.assertEqual(row.props["vulnerability_classes"], ["bola", "idor"])
        self.assertEqual(len(self.rows(relation="EXERCISED")), 1)

    def test_coverage_skips_are_counted_and_never_raise(self):
        other = Program(name="other", workspace_slug="other")
        db.session.add(other)
        db.session.flush()
        foreign_asset = Asset(program_id=other.id, kind="subdomain", identifier="x.other.test")
        db.session.add(foreign_asset)
        db.session.flush()
        foreign = Endpoint(asset_id=foreign_asset.id, method="GET", path="/v2/users")
        db.session.add(foreign)
        db.session.flush()
        db.session.add_all([
            CoverageCheck(endpoint_id=self.users.id, vulnerability_class="xss", identity_label="unauthenticated"),
            CoverageCheck(endpoint_id=self.users.id, vulnerability_class="sqli", identity_label="ghost"),
            CoverageCheck(endpoint_id=foreign.id, vulnerability_class="idor", identity_label="alice", status="tested")])
        db.session.commit()
        result = self.rebuild()
        self.assertEqual([r.target_ref for r in self.rows(relation="EXERCISED")], [self.users_ref])  # nothing for the foreign endpoint
        self.assertEqual(self.rows(relation="EXERCISED")[0].props.get("vulnerability_classes"), None)  # xss/sqli rows added nothing
        self.assertEqual(result["ingest_stats"], {"coverage_unauthenticated": 1, "coverage_unknown_identity": 1})

    def test_technique_and_impact_edges_from_hypothesis(self):
        cwe = self.edge(self.hyp_ref, "USES_TECHNIQUE", "technique:cwe-640")
        self.assertEqual((cwe.props, cwe.assertion, cwe.confidence_score), ({"basis": "cwe"}, "observed", 0.8))
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="technique", canonical_key="cwe-640").one().details["cwe_id"], "640")
        hint = self.edge(self.hyp_ref, "USES_TECHNIQUE", "technique:idor")
        self.assertEqual((hint.props, hint.assertion), ({"basis": "weakness_hint"}, "observed"))
        impact = self.edge(self.hyp_ref, "HAS_IMPACT", "outcome:0-click-ato")
        self.assertEqual((impact.props, impact.assertion, impact.confidence_score), ({"basis": "impact_hypothesis"}, "observed", 0.8))
        outcome = TargetEntity.query.filter_by(program_id=self.program.id, kind="outcome", canonical_key="0-click-ato").one()
        self.assertEqual((outcome.label, outcome.details["severity"]), ("0-Click ATO", 10))

    def test_finding_impact_via_hypothesis_is_inferred_with_premise(self):
        row = self.edge(self.f1_ref, "HAS_IMPACT", "outcome:0-click-ato")
        self.assertEqual((row.assertion, row.confidence_score, row.props), ("inferred", 0.6, {"basis": "via_hypothesis"}))
        self.assertEqual(row.details["rule"], "finding_impact_via_hypothesis@1")
        premise = self.edge(self.hyp_ref, "HAS_IMPACT", "outcome:0-click-ato")
        self.assertEqual(row.details["because"], [premise.id])  # the cited premise id IS the persisted edge id
        self.assertEqual(self.rows(source_ref=self.f2_ref, relation="HAS_IMPACT"), [])  # no hypothesis, no impact

    def test_finding_cwe_makes_a_technique_edge(self):
        self.f2.cwe = "639"
        db.session.commit()
        self.rebuild()
        self.assertEqual(self.edge(self.f2_ref, "USES_TECHNIQUE", "technique:cwe-639").props, {"basis": "cwe"})

    def test_related_findings_chain_once_in_sorted_order(self):
        self.f2.related_finding_ids = [self.f1.id, self.f2.id, "not-an-id", 9999]  # mutual + self + garbage + missing
        db.session.commit()
        self.rebuild()
        (row,) = self.rows(relation="CHAINS_WITH")
        self.assertEqual((row.source_ref, row.target_ref), tuple(sorted([self.f1_ref, self.f2_ref])))
        self.assertEqual(row.props, {"basis": "related_finding_ids"})
        self.assertLessEqual(row.confidence_score, 0.95)

    def test_callback_evidences_finding_and_originates_from_ip(self):
        cb = f"webhook_callback:{self.callback.id}"
        ev = self.edge(cb, "EVIDENCES", self.f1_ref)
        self.assertEqual((ev.assertion, ev.confidence_score, ev.props), ("inferred", 0.6, {"kind": "oob_callback"}))
        self.assertEqual(len(ev.details["because"]), 2)
        self.assertEqual({r.id for r in self.rows()} & set(ev.details["because"]),
                         {self.edge(self.f1_ref, "uses_webhook", f"webhook:{self.hook.id}").id,
                          self.edge(f"webhook:{self.hook.id}", "received", cb).id})
        origin = self.edge(cb, "ORIGINATED_FROM", "ip:203.0.113.7")
        self.assertEqual(origin.assertion, "observed")

    def test_invalid_source_ip_creates_no_ip_edge_and_is_counted(self):
        db.session.add(WebhookCallback(webhook_id=self.hook.id, request_uuid="u2", callback_type="http", source_ip="not-an-ip"))
        db.session.commit()
        result = self.rebuild()
        self.assertEqual([r.target_ref for r in self.rows(relation="ORIGINATED_FROM")], ["ip:203.0.113.7"])
        self.assertEqual(result["ingest_stats"], {"callback_invalid_ip": 1})

    def test_cve_raises_hypothesis_only_for_known_cves(self):
        row = self.edge("cve:CVE-2021-23017", "RAISES_HYPOTHESIS", self.hyp_ref)
        self.assertEqual((row.assertion, row.confidence_score, row.props), ("inferred", 0.5, {"basis": "cve_id_in_text"}))
        self.hyp.attack_path = "chain via CVE-1999-0001"  # a CVE nothing else mentions must not become a node
        db.session.commit()
        self.rebuild()
        self.assertIsNone(TargetEntity.query.filter_by(program_id=self.program.id, canonical_key="CVE-1999-0001").first())
        self.assertEqual(len(self.rows(relation="RAISES_HYPOTHESIS")), 1)

    def test_fixture_has_zero_schema_violations_and_rebuild_is_stable(self):
        self.assertEqual(self.result["schema_violations"], 0)
        self.assertEqual([r.source_ref for r in self.rows() if r.details.get("schema_violation")], [])
        before = sorted((r.source_ref, r.relation, r.target_ref) for r in self.rows())
        again = self.rebuild()
        self.assertEqual(sorted((r.source_ref, r.relation, r.target_ref) for r in self.rows() if r.invalid_at is None), before)
        self.assertEqual(again["nodes"], self.result["nodes"])

    def test_removed_coverage_retires_the_exercised_edge_instead_of_deleting_it(self):
        CoverageCheck.query.delete()
        db.session.commit()
        result = self.rebuild()
        row = self.edge(f"identity:{self.alice.id}", "EXERCISED", self.users_ref)
        self.assertIsNotNone(row.invalid_at)
        self.assertGreaterEqual(result["invalidated"], 1)

    def test_graph_needs_rebuild_notices_a_new_coverage_check(self):
        self.assertFalse(graph_needs_rebuild(self.program))
        db.session.add(CoverageCheck(endpoint_id=self.users.id, vulnerability_class="bola", identity_label="alice"))
        db.session.commit()
        self.assertTrue(graph_needs_rebuild(self.program))
        self.rebuild()
        self.assertFalse(graph_needs_rebuild(self.program))

    def test_junk_file_names_do_not_become_hosts(self):
        _write(self.recon / "notes/raw.txt", f"see main.js on {API_HOST} and robots.txt and app.min.js\n")
        db.session.add(Observation(program_id=self.program.id, title=f"see main.js on {API_HOST}", summary="s"))
        db.session.commit()
        self.rebuild()
        hosts = {e.canonical_key for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="host")}
        self.assertEqual(hosts & {"main.js", "robots.txt", "app.min.js"}, set())
        self.assertIn(API_HOST, hosts)


    def test_secrets_in_impact_and_weakness_text_never_reach_node_keys(self):
        """The slug of free text becomes the node key/ref, so redaction must run BEFORE slugging."""
        self.hyp.impact_hypothesis = "leak api_key=sk_live_ABCDEF1234567890 via Bearer abcdefghijklmnopqrstuvwxyz0123456789"
        self.hyp.weakness_hint = "IDOR password=hunter2"
        db.session.commit()
        self.rebuild()
        keys = " ".join(f"{e.canonical_key} {e.label}" for e in TargetEntity.query.filter_by(program_id=self.program.id))
        keys += " ".join(f"{r.source_ref} {r.target_ref}" for r in self.rows())
        for secret in ("sk_live", "sk-live", "ABCDEF123", "abcdefghijklmn", "hunter2"):
            self.assertNotIn(secret.lower(), keys.lower())

    def test_junk_related_finding_ids_do_not_chain_findings(self):
        """A JSON string like "12" must not be iterated as ids 1 and 2; non-list values produce no CHAINS_WITH."""
        import json as _json
        self.f1.related_finding_ids = []
        self.f2._related_finding_ids = _json.dumps(f"{self.f1.id}{self.f2.id}")
        db.session.commit()
        self.rebuild()
        live = [r for r in self.rows(relation="CHAINS_WITH") if r.invalid_at is None]
        self.assertEqual(live, [])


class UnlinkedQueueTests(S3Base):
    """S3 linkage rule: only live, semantic, non-quarantined edges count; provenance kinds are exempt by default."""

    def refs(self, **kw):
        return {n["ref"]: n for n in unlinked_node_queue(self.program.id, limit=200, **kw)["nodes"]}

    def test_reconnected_node_kinds_are_not_reported(self):
        reported = self.refs()
        connected = {"hypothesis", "finding", "webhook", "webhook_callback", "technique", "outcome"}
        self.assertEqual({ref for ref, n in reported.items() if n["kind"] in connected}, set())
        self.assertNotIn(f"identity:{self.alice.id}", reported)

    def test_identity_without_session_login_or_coverage_is_reported_with_expected(self):
        node = self.refs()[f"identity:{self.acme.attacker.id}"]
        self.assertIn("AUTHENTICATES_TO", node["expected"])
        self.assertEqual(node["expected"], ["AUTHENTICATES_TO", "EXERCISED", "has_session"])

    def test_provenance_kinds_hidden_by_default_and_shown_on_request(self):
        _write(self.recon / "notes/raw.txt", f"see {API_HOST}\n")
        self.rebuild()
        default = {n["kind"] for n in self.refs().values()}
        self.assertEqual(default & {"recon_record", "source_artifact", "collection", "recon_entry", "pipeline_job"}, set())
        shown = {n["kind"] for n in self.refs(include_provenance=True).values()}
        self.assertTrue({"recon_record", "source_artifact"} <= shown, shown)

    def test_node_with_only_contains_supports_or_mentions_host_is_reported(self):
        _write(self.recon / "notes/raw.txt", "see ghost.acme-demo.test only\n")
        self.rebuild()
        relations = {r.relation for r in self.rows(target_ref="host:ghost.acme-demo.test")}
        self.assertEqual(relations, {"mentions_host", "supports", "contains"})
        self.assertIn("host:ghost.acme-demo.test", self.refs())

    def test_observation_linked_only_structurally_to_the_root_is_reported(self):
        plain = Observation(program_id=self.program.id, title="generic note without a host", summary="s")
        db.session.add(plain)
        db.session.commit()
        self.rebuild()
        (edge,) = self.rows(target_ref=f"observation:{plain.id}")
        self.assertEqual((edge.relation, edge.assertion), ("has_observation", "structural"))
        self.assertIn("has_observation", self.refs()[f"observation:{plain.id}"]["expected"])

    def test_node_whose_only_edge_is_quarantined_is_reported(self):
        def seed(g):
            g.node("data_field:lonely", "data_field", "lonely", "lonely", "observed", "t")
            g.edge(self.users_ref, "ACCEPTS_PARAM", "data_field:lonely", "observed", "portal:artifact:1", props={"param": "lonely"})
        with self.extra_ingest(seed):
            result = self.rebuild()
        (row,) = self.rows(target_ref="data_field:lonely")
        self.assertEqual(row.details["schema_violation"], "missing_prop:location")
        self.assertEqual(result["schema_violations"], 1)
        self.assertIn("data_field:lonely", self.refs())
        self.assertEqual(self.refs()["data_field:lonely"]["expected"], ["ACCEPTS_PARAM", "RETURNS_FIELD"])

    def test_retired_edge_stops_counting_as_linkage(self):
        self.assertNotIn(f"identity:{self.alice.id}", self.refs())
        CoverageCheck.query.delete()
        AuthSession.query.delete()
        self.alice.login_url = None
        db.session.commit()
        self.rebuild()
        self.assertIn(f"identity:{self.alice.id}", self.refs())  # AUTHENTICATES_TO/EXERCISED/has_session all gone or retired


class HttpPairAdapterTests(GraphKGBase):
    """S4: the `http_pairs` adapter on the acme-demo exchange. Every assertion is an exact edge/prop/number."""

    LOOKUP_REF = LOOKUP
    CONFIRM_REF = CONFIRM

    def setUp(self):
        super().setUp()
        self.acme = seed_acme_demo(self.program)
        self.pairs = seed_acme_pairs(self.program)
        self.result = self.rebuild()
        self.a1, self.a2 = f"artifact:{self.pairs.a1.id}", f"artifact:{self.pairs.a2.id}"

    def edge(self, src, rel, dst):
        """The single persisted row for a key; fails loudly when absent or duplicated."""
        (row,) = self.rows(source_ref=src, relation=rel, target_ref=dst)
        return row

    def relations(self, rel):
        return {(r.source_ref, r.target_ref) for r in self.rows(relation=rel)}

    def test_lookup_accepts_and_returns_exact_props(self):
        self.assertEqual(self.edge(LOOKUP, "ACCEPTS_PARAM", "data_field:username").props, {"param": "username", "location": "query"})
        returns = self.edge(LOOKUP, "RETURNS_FIELD", "data_field:uuid")
        self.assertEqual(returns.props, {"field": "uuid", "path": "$.uuid", "status": 200, "shape": "uuid"})
        self.assertEqual(self.relations("RETURNS_FIELD") & {(LOOKUP, "data_field:username"), (LOOKUP, "data_field:uuid")},
                         {(LOOKUP, "data_field:username"), (LOOKUP, "data_field:uuid")})

    def test_lookup_leaks_uuid_from_username(self):
        from datetime import datetime
        row = self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertEqual(row.props, {"input": "username", "leaks": "uuid", "response_path": "$.uuid", "shape": "uuid",
                                     "status": 200, "auth": "none"})
        self.assertEqual((row.assertion, row.confidence_score, row.valid_at), ("observed", 0.85, datetime(2026, 11, 1, 10, 0, 0)))
        self.assertEqual(row.evidence_ref, f"portal:artifact:{self.pairs.a1.id}")
        self.assertEqual(row.details["extractor"], "adapter:http_pairs")
        self.assertTrue(row.details["episode"].startswith(f"http_pair:artifact:{self.pairs.a1.id}@"))
        self.assertEqual(row.details["episode"].partition("@")[2], self.pairs.a1.sha256[:12])

    def test_confirm_accepts_body_fields_and_unclassified_names_create_nothing(self):
        self.assertEqual(self.edge(CONFIRM, "ACCEPTS_PARAM", "data_field:uuid").props, {"param": "uuid", "location": "body"})
        self.assertEqual(self.edge(CONFIRM, "ACCEPTS_PARAM", "data_field:code").props, {"param": "code", "location": "body"})
        fields = {e.canonical_key for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="data_field")}
        self.assertEqual(fields, {"username", "uuid", "code"})
        self.assertEqual({r.target_ref for r in self.rows(source_ref=CONFIRM, relation="ACCEPTS_PARAM")},
                         {"data_field:uuid", "data_field:code"})  # new_password / display_name: no node, no edge

    def test_no_leak_from_the_confirm_exchange(self):
        self.assertEqual({s for s, _t in self.relations("LEAKS_FIELD_FROM_INPUT")}, {LOOKUP})

    def test_artifact_evidences_endpoint_and_identity_exercised_it(self):
        ev = self.edge(self.a1, "EVIDENCES", LOOKUP)
        self.assertEqual(ev.props, {"kind": "http_pair", "status": 200, "occurred_at": "2026-11-01T10:00:00"})
        self.assertEqual(self.edge(self.a2, "EVIDENCES", CONFIRM).props["status"], 400)
        self.assertEqual(self.edge(f"identity:{self.acme.attacker.id}", "EXERCISED", LOOKUP).props, {"via": "http_pair"})
        self.assertEqual(self.relations("EXERCISED"), {(f"identity:{self.acme.attacker.id}", LOOKUP)})  # A2 has no Account:

    def test_pair_endpoints_are_the_db_row_nodes(self):
        endpoints = {e.canonical_key for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint")}
        self.assertEqual(endpoints, {LOOKUP.partition(":")[2], CONFIRM.partition(":")[2]})
        self.assertEqual(self.result["ingest_stats"]["http_pairs_ingested"], 2)

    def test_data_field_node_keeps_names_not_values(self):
        node = TargetEntity.query.filter_by(program_id=self.program.id, kind="data_field", canonical_key="uuid").one()
        self.assertEqual(node.details, {"semantic_class": "uuid", "names": ["uuid"]})

    def test_two_inputs_give_one_leak_edge_with_both_inputs(self):
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/profile/other?username=alice&email=a%40b.co"))
        self.rebuild()
        other = f"endpoint:GET {API_HOST}/v2/profile/other"
        row = self.edge(other, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertEqual((row.props["input"], row.props["inputs"]), ("email", ["email", "username"]))
        self.assertEqual(len(self.rows(source_ref=other, relation="LEAKS_FIELD_FROM_INPUT")), 1)

    def test_error_status_and_unclassified_input_leak_nothing(self):
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/forbidden?username=alice", response_status=403))
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/search?q=alice"))  # q has no class: no fallback
        self.rebuild()
        self.assertEqual({s for s, _t in self.relations("LEAKS_FIELD_FROM_INPUT")}, {LOOKUP})
        self.assertIn((f"endpoint:GET {API_HOST}/v2/forbidden", "data_field:uuid"), self.relations("RETURNS_FIELD"))

    def test_input_value_echoed_back_is_not_a_leak(self):
        body = json.dumps({"uuid": ACME_UUID})
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/echo?user_id=5&profile={ACME_UUID}",
                                                    response_body_text=body))
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/echo2?user_id=5", response_body_text=body))
        self.rebuild()
        self.assertEqual({s for s, _t in self.relations("LEAKS_FIELD_FROM_INPUT")}, {LOOKUP, f"endpoint:GET {API_HOST}/v2/echo2"})

    def test_credentialed_pair_lowers_confidence(self):
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/me?username=bob",
                                                    request_headers={"Authorization": BEARER}))
        self.rebuild()
        me = f"endpoint:GET {API_HOST}/v2/me"
        row = self.edge(me, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertEqual((row.confidence_score, row.props["auth"]), (0.70, "credentialed"))
        self.assertEqual(self.edge(me, "ACCEPTS_PARAM", "data_field:username").props["authenticated"], True)

    def test_pair_without_a_db_endpoint_makes_a_templated_node_and_serves_edge(self):
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v3/users/42/orders/{ACME_UUID}?username=a1"))
        self.rebuild()
        ref = f"endpoint:GET {API_HOST}/v3/users/{{id}}/orders/{{id}}"
        self.assertIsNotNone(TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint", canonical_key=ref.partition(":")[2]).first())
        serves = self.edge(f"host:{API_HOST}", "serves", ref)
        self.assertEqual(serves.assertion, "observed")
        self.assertNotIn(ACME_UUID, json.dumps([r.source_ref + r.target_ref for r in self.rows()]))

    def test_ambiguous_db_rows_are_not_reused(self):
        db.session.add_all([Endpoint(asset_id=self.acme.api.id, method="GET", path="/users/1"),
                            Endpoint(asset_id=self.acme.api.id, method="GET", path="/users/2")])
        db.session.commit()
        pair = add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/users/7?username=a1"))
        self.rebuild()
        templated = f"endpoint:GET {API_HOST}/users/{{id}}"
        self.edge(f"artifact:{pair.id}", "EVIDENCES", templated)
        self.assertEqual(self.rows(source_ref=f"artifact:{pair.id}", relation="EVIDENCES")[0].target_ref, templated)
        self.assertEqual(self.rows(target_ref=f"endpoint:GET {API_HOST}/users/1", relation="EVIDENCES"), [])

    def test_unique_template_match_reuses_the_db_row(self):
        db.session.add(Endpoint(asset_id=self.acme.api.id, method="GET", path="/accounts/1"))
        db.session.commit()
        pair = add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/accounts/9?username=a1"))
        self.rebuild()
        self.edge(f"artifact:{pair.id}", "EVIDENCES", f"endpoint:GET {API_HOST}/accounts/1")

    def test_skips_are_counted_flagged_on_the_artifact_and_never_fail_the_build(self):
        foreign = add_pair_artifact(self.program, lookup_pair(request_url="https://evil.example.org/v2/x?username=a"))
        missing = add_pair_artifact(self.program, lookup_pair())
        os.remove(missing.path)
        malformed = add_pair_artifact(self.program, "this is not an http message\x00\x01")
        outside = Artifact(program_id=self.program.id, filename="x", original_name="hostname", path="/etc/hostname", media_type="message/http")
        db.session.add(outside)
        db.session.commit()
        result = self.rebuild()
        stats = result["ingest_stats"]
        self.assertEqual((stats["http_pairs_skipped_host_not_in_graph"], stats["http_pairs_skipped_missing_file"],
                          stats["http_pairs_skipped_unparseable"], stats["http_pairs_skipped_outside_upload_folder"],
                          stats["http_pairs_ingested"]), (1, 1, 1, 1, 2))
        flagged = {a.id: TargetEntity.query.filter_by(program_id=self.program.id, kind="artifact", canonical_key=str(a.id)).one().details["pair_skipped"]
                   for a in (foreign, missing, malformed, outside)}
        self.assertEqual(flagged, {foreign.id: "host_not_in_graph", missing.id: "missing_file",
                                   malformed.id: "unparseable", outside.id: "outside_upload_folder"})
        self.assertEqual(TargetEntity.query.filter(TargetEntity.program_id == self.program.id, TargetEntity.canonical_key.like("evil.example.org%")).count(), 0)
        self.assertEqual(self.rows(source_ref=f"artifact:{foreign.id}", relation="EVIDENCES"), [])

    def test_only_the_newest_thousand_pairs_are_read(self):
        from app.services import graph_ingest
        with mock.patch.object(graph_ingest, "MAX_PAIRS", 1):
            result = self.rebuild()
        self.assertEqual((result["ingest_stats"]["http_pairs_truncated"], result["ingest_stats"]["http_pairs_ingested"]), (1, 1))
        self.assertEqual({r.source_ref for r in self.rows(relation="EVIDENCES") if r.invalid_at is None}, {self.a2})  # newest only
        self.assertIsNotNone(self.edge(self.a1, "EVIDENCES", LOOKUP).invalid_at)  # A1's facts are retired (tombstoned), not deleted

    def test_recon_parameters_route_to_data_field_only_when_they_classify(self):
        classified = ReconEntry(program_id=self.program.id, category="parameter", value="userUuid")
        plain = ReconEntry(program_id=self.program.id, category="parameter", value="searchTerm")
        db.session.add_all([classified, plain])
        db.session.commit()
        self.rebuild()
        self.edge(f"recon_entry:{classified.id}", "identifies", "data_field:uuid")
        self.edge(f"recon_entry:{plain.id}", "identifies", "parameter:searchTerm")
        names = TargetEntity.query.filter_by(program_id=self.program.id, kind="data_field", canonical_key="uuid").one().details["names"]
        self.assertEqual(names, ["userUuid", "uuid"])  # the portal adapter runs first
        self.assertIsNone(TargetEntity.query.filter_by(program_id=self.program.id, kind="data_field", canonical_key="searchterm").first())

    def test_rebuild_is_idempotent_lint_clean_and_every_data_field_is_linked(self):
        def snapshot():
            return sorted((r.source_ref, r.relation, r.target_ref, r._props,
                           r.confidence_score, r.valid_at) for r in self.rows())
        first, before = self.rebuild(), snapshot()
        second, after = self.rebuild(), snapshot()
        self.assertEqual(before, after)
        self.assertEqual((first["nodes"], first["edges"]), (second["nodes"], second["edges"]))
        self.assertEqual((first["schema_violations"], second["schema_violations"]), (0, 0))
        unlinked = {n["kind"] for n in unlinked_node_queue(self.program.id, limit=200)["nodes"]}
        self.assertNotIn("data_field", unlinked)
        self.assertNotIn("artifact", unlinked)

    def test_no_secret_value_reaches_any_row_or_generated_file(self):
        """The uuid, the OTP, the password, the email, 'alice' and a bearer token are stored nowhere (names are fine)."""
        add_pair_artifact(self.program, pair_text(
            request_method="POST", request_url=f"https://{ACCOUNT_HOST}/api/account/login?email=bob%40example.com",
            request_headers={"Authorization": BEARER, "Content-Type": "application/json"},
            request_body_text=json.dumps({"password": "S3cretPassw0rd", "uuid": "11111111-2222-4333-8444-555555555555"}),
            response_status=200, response_body_text=json.dumps({"user_id": "u-99887766", "uuid": "99999999-2222-4333-8444-555555555555"})))
        self.rebuild()
        blob = []
        for table in ("target_entities", "target_relationships"):
            for row in db.session.execute(text(f"select * from {table}")).fetchall():
                blob.append(json.dumps([str(c) for c in row]))
        for name in ("GRAPH.generated.jsonl", "GRAPH.generated.md", "GRAPH.graphify.json"):
            self.assertTrue((self.recon / name).is_file(), name)
            blob.append((self.recon / name).read_text())
        blob = "\n".join(blob)
        self.assertIsNone(re.search(rf"(?<![\d.]){OTP_CODE}(?!\d)", blob))  # not a substring of a microsecond timestamp
        for secret in (ACME_UUID, "alice", "Hunter2", "S3cretPassw0rd", "bob%40example.com", "bob@example.com",
                       "PAYLOADxyz123", "SIGNATURExyz987", "eyJhbGciOi", "11111111-2222", "99999999-2222", "u-99887766"):
            self.assertNotIn(secret, blob, secret)
        self.assertIn("uuid", blob)  # sanity: the blob is not empty, names are allowed


class ChainBase(GraphKGBase):
    """S5: the acme-demo exchange (lookup leaks uuid from username, confirm requires it), optionally with the hypothesis.

    Class attributes tune the scenario: HYPOTHESIS adds the 0-Click ATO hypothesis on the confirm endpoint;
    CONFIRM_PATH swaps the consuming endpoint's path (DB row and pair URL together).
    """

    HYPOTHESIS = True
    CONFIRM_PATH = "/api/account/recover/confirm"

    def setUp(self):
        super().setUp()
        self.acme = seed_acme_demo(self.program)
        self.acme.confirm.path = self.CONFIRM_PATH
        self.confirm_ref = f"endpoint:POST {ACCOUNT_HOST}{self.CONFIRM_PATH}"
        self.a1 = add_pair_artifact(self.program, lookup_pair(), "lookup")
        self.a2 = add_pair_artifact(self.program, confirm_pair(request_url=f"https://{ACCOUNT_HOST}{self.CONFIRM_PATH}"), "confirm")
        self.hyp = None
        if self.HYPOTHESIS:
            self.hyp = Hypothesis(program_id=self.program.id, endpoint_id=self.acme.confirm.id, title="Recovery confirm takes a leaked uuid",
                                  attack_path="username -> uuid -> recover/confirm", impact_hypothesis="0-Click ATO")
            db.session.add(self.hyp)
        db.session.commit()
        self.result = self.rebuild()

    def edge(self, src, rel, dst):
        """The single persisted row for a key (live or tombstone); fails loudly when absent or duplicated."""
        (row,) = self.rows(source_ref=src, relation=rel, target_ref=dst)
        return row

    def live(self, rel):
        """Keys of the live (not retired) rows of one predicate."""
        return {(r.source_ref, r.target_ref) for r in self.rows(relation=rel) if ont.edge_live(r)}

    def rel_id(self, src, rel, dst):
        return ont.edge_id(self.program.id, src, rel, dst)


class ChainInferenceTests(ChainBase):
    """The acme-demo chain end to end through the real rebuild: exact rows of the spec's expectation table."""

    def test_leak_edge_is_observed_at_085(self):
        row = self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertEqual((row.assertion, row.confidence_score), ("observed", 0.85))
        self.assertEqual(row.to_dict()["fact"], "GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username")

    def test_requires_is_noisy_or_of_both_hints_capped_at_070(self):
        row = self.edge(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")
        self.assertEqual((row.assertion, row.confidence_score), ("inferred", 0.70))
        self.assertEqual(row.props, {"param": "uuid", "basis": "identifier_in_action_request"})
        self.assertEqual({c["by"] for c in row.details["contrib"]}, {"rule:requires_action_request@1", "rule:requires_attack_path@1"})
        self.assertEqual(row.details["confidence_reason"], "noisy-OR of 2 independent contributions")

    def test_satisfies_edge_props_confidence_and_premises(self):
        row = self.edge("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)
        self.assertEqual(row.props, {"target": f"POST {ACCOUNT_HOST}/api/account/recover/confirm", "target_param": "uuid",
                                     "impact": "bypasses_guessability", "via_endpoints": [LOOKUP]})
        self.assertEqual((row.assertion, row.confidence_score), ("inferred", 0.63))
        self.assertEqual(row.details["because"], [self.rel_id(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"),
                                                  self.rel_id(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")])
        self.assertEqual(row.details["rule"], "leak_satisfies_requirement@1")

    def test_cross_host_enables_edge(self):
        row = self.edge(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)
        self.assertEqual(row.props, {"from_host": API_HOST, "to_host": ACCOUNT_HOST, "via_field": "uuid", "impact": "bypasses_guessability"})
        self.assertEqual((row.assertion, row.confidence_score, row.details["rule"]), ("inferred", 0.57, "satisfy_enables_step@1"))
        self.assertEqual(row.details["because"], [self.rel_id(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"),
                                                  self.rel_id("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)])
        self.assertEqual(row.to_dict()["fact"], f"GET {API_HOST}/v2/profile/lookup enables POST {ACCOUNT_HOST}/api/account/recover/confirm "
                                                f"across hosts {API_HOST} -> {ACCOUNT_HOST} via uuid")
        self.assertEqual(self.rows(source_ref=CONFIRM, relation="ENABLES_CROSS_HOST_CHAIN"), [])  # direction matters
        self.assertEqual(self.rows(relation="ENABLES_CHAIN_STEP"), [])

    def test_completes_edge_uses_the_hypothesis_outcome_and_technique(self):
        row = self.edge(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato")
        self.assertEqual(row.props, {"technique": "recovery_identifier_abuse", "outcome": "0-Click ATO", "via_field": "uuid", "basis": "hypothesis"})
        self.assertEqual((row.assertion, row.confidence_score, row.evidence_ref), ("inferred", 0.60, f"portal:hypothesis:{self.hyp.id}"))
        self.assertEqual(row.to_dict()["fact"], f"POST {ACCOUNT_HOST}/api/account/recover/confirm completes attack chain "
                                                "(recovery_identifier_abuse) -> 0-Click ATO")
        uses = self.edge(CONFIRM, "USES_TECHNIQUE", "technique:recovery_identifier_abuse")
        self.assertEqual((uses.props, uses.assertion), ({"basis": "chain_table"}, "inferred"))
        technique = TargetEntity.query.filter_by(program_id=self.program.id, kind="technique", canonical_key="recovery_identifier_abuse").one()
        self.assertEqual(technique.details["cwe_id"], "640")

    def test_hypothesis_impact_and_completion_share_one_outcome_node(self):
        outcomes = TargetEntity.query.filter_by(program_id=self.program.id, kind="outcome").all()
        self.assertEqual([o.canonical_key for o in outcomes], ["0-click-ato"])
        self.assertEqual([(r.source_ref, r.target_ref) for r in self.rows(relation="HAS_IMPACT")], [(f"hypothesis:{self.hyp.id}", "outcome:0-click-ato")])
        self.assertEqual(outcomes[0].details["severity"], 10)

    def test_host_topology_edges(self):
        backs = self.edge(f"host:{API_HOST}", "BACKS", f"host:{ACCOUNT_HOST}")
        self.assertEqual((backs.props, backs.confidence_score), ({"role": "api_backend", "via_fields": ["uuid"], "endpoints": 1}, 0.55))
        (shares,) = self.rows(relation="SHARES_MECHANISM_WITH")
        self.assertEqual((shares.source_ref, shares.target_ref), (f"host:{ACCOUNT_HOST}", f"host:{API_HOST}"))
        self.assertEqual((shares.props, shares.confidence_score), ({"field": "uuid", "mechanism": "user-uuid"}, 0.55))
        self.assertEqual(shares.to_dict()["fact"], f"{ACCOUNT_HOST} and {API_HOST} share the user-uuid mechanism")

    def test_every_inferred_chain_edge_is_capped_and_cites_rule_and_premises(self):
        chain = [r for r in self.rows() if str(r.details.get("rule", "")).split("@")[0] in
                 {name for name, _v, _f in recon_graph.graph_infer.RULES}]
        # 8 chain facts (incl. technique -> CWE weakness) + REQUIRES_PARAM confirm -> data_field:code (R0: a token-class param on an action POST; nothing leaks it)
        self.assertEqual(sorted((r.relation, r.target_ref) for r in chain), sorted([
            ("REQUIRES_PARAM", "data_field:uuid"), ("REQUIRES_PARAM", "data_field:code"), ("SATISFIES_REQUIRED_PARAM", CONFIRM),
            ("ENABLES_CROSS_HOST_CHAIN", CONFIRM), ("COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato"),
            ("USES_TECHNIQUE", "technique:recovery_identifier_abuse"), ("IMPLEMENTS_WEAKNESS", "technique:cwe-640"),
            ("BACKS", f"host:{ACCOUNT_HOST}"), ("SHARES_MECHANISM_WITH", f"host:{API_HOST}")]))
        for row in chain:
            self.assertEqual(row.assertion, "inferred", row.relation)
            self.assertLessEqual(row.confidence_score, 0.70, row.relation)
            self.assertTrue(row.details["because"], row.relation)
            self.assertNotIn("schema_violation", row.details)
        self.assertEqual(self.result["schema_violations"], 0)
        self.assertEqual(self.result["truncated"], {})

    def test_hosts_in_the_chain_are_prioritised(self):
        for host in (API_HOST, ACCOUNT_HOST):
            node = TargetEntity.query.filter_by(program_id=self.program.id, kind="host", canonical_key=host).one()
            self.assertGreaterEqual(node.details["tier_score"], 3, host)

    def test_three_rebuilds_are_identical(self):
        def snapshot():
            return sorted((r.source_ref, r.relation, r.target_ref, r._props) for r in self.rows()), len(self.rows())
        first = snapshot()
        self.rebuild()
        self.rebuild()
        self.assertEqual(snapshot(), first)
        self.assertEqual(self.rebuild()["truncated"], {})

    def test_human_correct_on_the_enables_edge_floors_it_at_095_and_keeps_it_inferred(self):
        row = self.edge(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "correct", "actor": "tester", "rationale": "replayed both hops",
                                             "subject_ref": f"relationship:{row.id}", "evidence_ref": LOOKUP}, "human")
        self.rebuild()
        row = self.edge(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)
        self.assertGreaterEqual(row.confidence_score, 0.95)
        self.assertEqual((row.assertion, row.details["review_status"]), ("inferred", "confirmed_by_human"))
        self.assertEqual(self.edge(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato").confidence_score, 0.60)  # downstream not inflated

    def test_rejecting_the_leak_retires_every_descendant_but_keeps_the_row(self):
        leak = self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "tester", "rationale": "not a leak",
                                             "subject_ref": f"relationship:{leak.id}", "evidence_ref": LOOKUP}, "human")
        result = self.rebuild()
        self.assertGreaterEqual(result["invalidated"], 3)
        leak = self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertEqual(leak.details["review_status"], "rejected_by_human")
        self.assertIsNone(leak.invalid_at)  # flagged, not deleted or retired
        for src, rel, dst in (("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM), (LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM),
                              (CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato")):
            row = self.edge(src, rel, dst)
            self.assertIsNotNone(row.invalid_at, rel)
            self.assertEqual(row.details["invalidated_reason"], "source_no_longer_supports")
            self.assertNotIn((src, dst), self.live(rel))
        self.assertEqual(self.live("BACKS"), set())
        # a second rebuild keeps the verdict and retires nothing more
        self.assertEqual(self.rebuild()["invalidated"], 0)
        self.assertEqual(self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid").details["review_status"], "rejected_by_human")

    def test_rejecting_the_requires_edge_blocks_its_descendants_in_the_same_rebuild(self):
        requires = self.edge(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "tester", "rationale": "optional param",
                                             "subject_ref": f"relationship:{requires.id}", "evidence_ref": CONFIRM}, "human")
        self.rebuild()
        self.assertEqual(self.edge(CONFIRM, "REQUIRES_PARAM", "data_field:uuid").details["review_status"], "rejected_by_human")
        self.assertEqual(self.live("SATISFIES_REQUIRED_PARAM"), set())
        self.assertEqual(self.live("ENABLES_CROSS_HOST_CHAIN"), set())

    def test_removing_the_lookup_pair_retires_the_chain_and_restoring_it_reopens_with_history(self):
        keys = [(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"), ("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM),
                (LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM), (CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato")]
        original = {k: (self.edge(*k).valid_at, self.edge(*k).id) for k in keys}
        self.assertIn("ENABLES_CROSS_HOST_CHAIN", json.dumps(query_graph(self.program.id, LOOKUP, depth=1, direction="out")["edges"]))
        db.session.delete(self.a1)
        db.session.commit()
        self.assertGreaterEqual(self.rebuild()["invalidated"], 4)
        for key in keys:
            row = self.edge(*key)
            self.assertIsNotNone(row.invalid_at, key)
            self.assertNotIn((key[0], key[2]), self.live(key[1]))
        self.assertEqual(self.live("REQUIRES_PARAM"), {(CONFIRM, "data_field:uuid"), (CONFIRM, "data_field:code")})  # its own evidence (A2, hypothesis) is untouched
        default_view = query_graph(self.program.id, LOOKUP, depth=1, direction="out")
        self.assertNotIn("ENABLES_CROSS_HOST_CHAIN", json.dumps(default_view["edges"]))

        add_pair_artifact(self.program, lookup_pair(), "lookup")
        self.rebuild()
        for key in keys:
            row = self.edge(*key)
            self.assertIsNone(row.invalid_at, key)
            self.assertEqual((row.valid_at, row.id), original[key], key)
            self.assertEqual(len(row.details["history"]), 1, key)
            self.assertIn((key[0], key[2]), self.live(key[1]))


class ChainWithoutHypothesisTests(ChainBase):
    """No hypothesis: R0 alone, and the outcome falls back to the technique default."""

    HYPOTHESIS = False

    def test_numbers_fall_back_to_r0_only(self):
        self.assertEqual(self.edge(CONFIRM, "REQUIRES_PARAM", "data_field:uuid").confidence_score, 0.50)
        self.assertEqual(self.edge("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM).confidence_score, 0.45)
        self.assertAlmostEqual(self.edge(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM).confidence_score, 0.41, delta=0.01)
        done = self.edge(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:account-takeover")
        self.assertEqual((done.confidence_score, done.props["basis"], done.props["outcome"]), (0.40, "technique_default", "Account Takeover"))
        self.assertEqual(self.rows(relation="HAS_IMPACT"), [])


class ChainPingEndpointTests(ChainBase):
    """The consuming endpoint is /api/ping and nothing claims impact: no requirement, no chain, no outcome."""

    HYPOTHESIS = False
    CONFIRM_PATH = "/api/ping"

    def test_no_requires_no_chain_no_completes(self):
        for rel in ("REQUIRES_PARAM", "SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "ENABLES_CHAIN_STEP",
                    "COMPLETES_ATTACK_CHAIN", "USES_TECHNIQUE", "BACKS"):
            self.assertEqual(self.rows(relation=rel), [], rel)
        self.assertIn((LOOKUP, "data_field:uuid"), self.live("LEAKS_FIELD_FROM_INPUT"))  # the observed leak itself is still there


if __name__ == "__main__":
    unittest.main()
