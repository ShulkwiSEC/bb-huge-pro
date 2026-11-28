"""Hunt graph: regression tests for the reviewer-reported defects (v9). DB-backed through the real rebuild.

Each test reproduces the reported scenario and asserts the exact post-fix value. A green run proves these
scenarios, not the absence of other bugs; the neighbouring cases (a control that must still work) sit next to
each negative so a fix that simply switches a feature off fails too.
"""

import json
import shutil
import unittest
from datetime import datetime

from app import db
from app.models import Asset, Hypothesis, Identity, ReconEntry, TargetEntity, TargetRelationship
from app.services import graph_ontology as ont
from app.services import recon_graph
from app.services.graph_ingest import template_path
from app.services.recon_graph import (create_learning_event, query_chains, register_adapter, unlinked_node_queue,
                                      unregister_adapter)
from tests.kg_fixture import (ACCOUNT_HOST, API_HOST, add_pair_artifact, confirm_pair, lookup_pair, pair_text,
                              seed_acme_demo)
from tests.test_graph_kg import CONFIRM, LOOKUP, ChainBase, GraphKGBase, _write
from tests.test_graph_query import run_node

HEADERS = {"X-Dev-Key": "test"}


def jsonl(base):
    """Parsed GRAPH.generated.jsonl lines of the program under test."""
    return [json.loads(line) for line in (base.recon / "GRAPH.generated.jsonl").read_text().splitlines()]


def everything(base) -> str:
    """Every stored node and edge row plus the generated mirror as one string, for 'this value appears nowhere' asserts."""
    nodes = [(e.kind, e.canonical_key, e.label, e._details) for e in TargetEntity.query.filter_by(program_id=base.program.id)]
    edges = [(r.source_ref, r.relation, r.target_ref, r.evidence_ref, r._details, r._props)
             for r in TargetRelationship.query.filter_by(program_id=base.program.id)]
    return json.dumps([nodes, edges], default=str) + (base.recon / "GRAPH.generated.jsonl").read_text()


class HumanRowTests(GraphKGBase):
    """Stored human rows: case-variant durability and trust of free-form (v4) relations."""

    def hosts(self):
        _write(self.recon / "discovery/subdomains.jsonl",
               json.dumps({"value": "a.acme.example"}) + "\n" + json.dumps({"value": "b.acme.example"}) + "\n"
               + json.dumps({"value": "api.acme.example"}) + "\n")
        self.rebuild()

    def human(self, src, relation, dst, props=None):
        row = TargetRelationship(id=f"rel_{relation}_{len(relation)}", program_id=self.program.id, source_ref=src, relation=relation,
                                 target_ref=dst, assertion="human", evidence_ref="learning_event:x", confidence_score=0.95,
                                 details={"reason": "authored", "review_status": "human_asserted"}, props=props or {})
        db.session.add(row)
        db.session.commit()

    def test_lowercase_v4_human_row_of_a_new_uppercase_predicate_is_not_duplicated_by_rebuilds(self):
        self.hosts()
        self.human("host:a.acme.example", "backs", "host:b.acme.example", {"role": "api_backend"})
        for _ in range(3):
            self.rebuild()
        rows = TargetRelationship.query.filter_by(program_id=self.program.id, source_ref="host:a.acme.example",
                                                  target_ref="host:b.acme.example").filter(
            TargetRelationship.relation.in_(["backs", "BACKS"])).all()
        # pre-fix: [('BACKS','human', minted), ('backs','human')] and the minted one was permanent
        self.assertEqual([(r.relation, r.assertion) for r in rows], [("backs", "human")])

    def test_free_form_human_relation_keeps_human_trust_in_the_mirror_and_counts_as_linkage(self):
        self.hosts()
        identity = Identity(program_id=self.program.id, label="victim")
        db.session.add(identity)
        db.session.commit()
        self.rebuild()
        ref = f"identity:{identity.id}"
        self.assertIn(ref, [n["ref"] for n in unlinked_node_queue(self.program.id)["nodes"]])  # starts unlinked
        self.human(ref, "affects", "host:api.acme.example")
        result = self.rebuild()
        (line,) = [e for e in jsonl(self) if e["type"] == "edge" and e["relation"] == "affects"]
        # pre-fix: ('inferred', 0.3, 'needs_review') in the mirror while the DB row stayed human
        self.assertEqual((line["assertion"], line["confidence"], line["details"]["review_status"]), ("human", 0.95, "human_asserted"))
        self.assertEqual(line["details"]["schema_violation"], "unregistered_predicate")  # flagged, not hidden
        self.assertEqual(result["schema_violations"], 1)
        self.assertNotIn(ref, [n["ref"] for n in unlinked_node_queue(self.program.id)["nodes"]])  # a human's statement is linkage


class ValidAtTests(GraphKGBase):
    def test_valid_at_is_the_earliest_occurrence_not_the_first_file_read(self):
        seed_acme_demo(self.program)
        # artifact ids ascend with upload order, but the SECOND upload was observed EARLIER in world time
        add_pair_artifact(self.program, lookup_pair(occurred_at="2026-11-20T10:00:00Z"), "late")
        add_pair_artifact(self.program, lookup_pair(occurred_at="2026-11-01T10:00:00Z"), "early")
        add_pair_artifact(self.program, confirm_pair(occurred_at="2026-11-01T10:05:00Z"), "confirm")
        self.rebuild()
        leak = TargetRelationship.query.filter_by(program_id=self.program.id, relation="LEAKS_FIELD_FROM_INPUT").one()
        self.assertEqual(leak.valid_at, datetime(2026, 11, 1, 10, 0))  # pre-fix: 2026-11-20 10:00
        self.assertEqual(len(leak.details["evidence_refs"]), 2)
        self.assertEqual(query_chains(self.program.id, as_of="2026-11-05T00:00:00Z")["count"], 1)  # pre-fix: 0
        self.assertEqual(query_chains(self.program.id, as_of="2026-10-31T00:00:00Z")["count"], 0)  # still before it was seen


class FieldClassificationTests(unittest.TestCase):
    """Anchored classes: only real identifier field names classify."""

    def test_non_identifier_names_do_not_classify(self):
        for name in ("mobile_app_version", "email_template", "phone_model", "email_verified", "mobile_os",
                     "msisdn_447700900123", "phone_5551234567", "email_alice_example"):
            self.assertIsNone(ont.field_key(name)[1], name)

    def test_real_identifier_names_still_classify(self):
        self.assertEqual(ont.field_key("user_email"), ("email", "email"))
        self.assertEqual(ont.field_key("contactEmail"), ("contact_email", "email"))
        self.assertEqual(ont.field_key("mobile"), ("phone", "phone"))
        self.assertEqual(ont.field_key("billing_phone_number"), ("billing_phone_number", "phone"))  # key stays the full name
        self.assertEqual(ont.field_key("order_uuid"), ("order_uuid", "uuid"))
        self.assertEqual(ont.field_key("userUuid"), ("uuid", "uuid"))

    def test_token_like_shapes(self):
        for value in ("OK", "done", "success", 200, 404, True, None, "", "ok ok ok 12345678"):
            self.assertFalse(ont.token_like(value), repr(value))
        for value in ("000000", 482917, "a1b2c3d4e5f6", "eyJhbGciOi.PAYLOAD.SIG", "3f2b8c1e-9d4a-4e6b-8f10-2a7c5d9e0b14"):
            self.assertTrue(ont.token_like(value), repr(value))


class PairRedactionTests(ChainBase):
    """End-to-end: path secrets, dynamic keys and envelope fields never become graph facts."""

    HYPOTHESIS = False

    def test_path_templating_unit(self):
        self.assertEqual(template_path("/api/account/reset/aB3dE9fGhJ2k"), "/api/account/reset/{id}")
        self.assertEqual(template_path("/verify/abcdefghijklmnopqrst"), "/verify/{id}")
        self.assertEqual(template_path("/invite/ab12cd34"), "/invite/{id}")
        for static in ("/v2/profile/lookup", "/oauth2/callback", "/api/getUserProfile", "/notifications/settings",
                       "/api/account/recover/confirm"):
            self.assertEqual(template_path(static), static)

    def test_short_reset_token_in_a_path_never_reaches_a_key_a_row_a_mirror_or_chain_text(self):
        add_pair_artifact(self.program, pair_text(
            request_method="POST", request_url=f"https://{ACCOUNT_HOST}/api/account/reset/aB3dE9fGhJ2k?x=1",
            request_headers={"Content-Type": "application/json"}, request_body_text=json.dumps({"uuid": "u-1234"}),
            response_status=200, response_headers={"Content-Type": "application/json"},
            response_body_text=json.dumps({"ok": True}), occurred_at="2026-11-02T10:00:00Z"), "reset")
        self.rebuild()
        self.assertTrue(TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint",
                                                     canonical_key=f"POST {ACCOUNT_HOST}/api/account/reset/{{id}}").one())
        blob = everything(self) + json.dumps(query_chains(self.program.id, fmt="compact")) + json.dumps(query_chains(self.program.id))
        self.assertNotIn("aB3dE9fGhJ2k", blob)  # pre-fix: in the node key, label, ref and every edge src

    def test_dynamic_keys_and_envelope_fields_make_no_nodes_no_leaks_and_no_values(self):
        add_pair_artifact(self.program, pair_text(
            request_method="GET", request_url=f"https://{API_HOST}/v2/profile/lookup?username=zed",
            request_headers={"Accept": "application/json"}, response_status=200,
            response_headers={"Content-Type": "application/json"},
            response_body_text=json.dumps({"username": "zed", "mobile_app_version": "3.2.1", "email_template": "welcome",
                                           "phone_5551234567": {"uuid": "11111111-2222-4333-8444-555555555555"},
                                           "user_email_bob_example": "x"}),
            occurred_at="2026-11-03T10:00:00Z"), "dyn")
        add_pair_artifact(self.program, pair_text(
            request_method="POST", request_url=f"https://{ACCOUNT_HOST}/api/account/recover/confirm",
            request_headers={"Content-Type": "application/json"},
            request_body_text=json.dumps({"msisdn_447700900123": "1", "username": "zed"}),
            response_status=400, response_headers={"Content-Type": "application/json"},
            response_body_text="{}", occurred_at="2026-11-03T10:01:00Z"), "dyn2")
        self.rebuild()
        fields = {e.canonical_key for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="data_field")}
        for bad in ("mobile_app_version", "email_template", "msisdn_447700900123", "phone_5551234567", "user_email_bob_example"):
            self.assertNotIn(bad, fields)
        leaks = {(r.props.get("input"), r.props.get("leaks")) for r in self.rows(relation="LEAKS_FIELD_FROM_INPUT")}
        self.assertEqual(leaks, {("username", "uuid")})  # only the real acme leak (control: the feature still works)
        blob = everything(self)
        for raw in ("447700900123", "5551234567", "bob_example"):
            self.assertNotIn(raw, blob)


class EnvelopeCodeTests(GraphKGBase):
    """`{"code":"OK"}` on one host must not join an OTP `code` parameter on another host."""

    def setUp(self):
        super().setUp()
        for host in ("shop.acme-demo.test", "auth.acme-demo.test"):
            db.session.add(Asset(program_id=self.program.id, kind="subdomain", identifier=host))
        db.session.commit()

    def search(self, body):
        add_pair_artifact(self.program, pair_text(
            request_method="GET", request_url="https://shop.acme-demo.test/v1/search?email=a%40b.co",
            request_headers={"Accept": "application/json"}, response_status=200,
            response_headers={"Content-Type": "application/json"}, response_body_text=json.dumps(body),
            occurred_at="2026-11-04T10:00:00Z"), "search")
        add_pair_artifact(self.program, pair_text(
            request_method="POST", request_url="https://auth.acme-demo.test/api/verify",
            request_headers={"Content-Type": "application/json"}, request_body_text=json.dumps({"code": "000000"}),
            response_status=400, response_headers={"Content-Type": "application/json"},
            response_body_text="{}", occurred_at="2026-11-04T10:01:00Z"), "verify")
        self.rebuild()

    def test_status_word_code_fabricates_no_chain(self):
        self.search({"code": "OK", "message": "done"})
        self.assertEqual(self.rows(relation="LEAKS_FIELD_FROM_INPUT"), [])
        self.assertEqual(query_chains(self.program.id)["count"], 0)  # pre-fix: 1 cross-host 'Authentication Bypass' chain

    def test_a_real_otp_shaped_code_still_leaks(self):
        self.search({"code": "482917"})
        (leak,) = self.rows(relation="LEAKS_FIELD_FROM_INPUT")
        self.assertEqual((leak.props["input"], leak.props["leaks"], leak.props["shape"]), ("email", "code", "numeric"))


@unittest.skipUnless(shutil.which("node"), "node is required for the UI helper tests")
class CorrectionFormTests(ChainBase):
    """The portal correction form can express typed edges: props parsing, the datalist and the server round trip."""

    def run_parse(self, text):
        """`ui.parseProps(text)` in node: returns {ok: props} or {error: message}."""
        return run_node("let out; try { out = {ok: ui.parseProps(input) ?? null}; } catch (e) { out = {error: e.message}; }"
                        " console.log(JSON.stringify(out));", text)

    def test_parse_props_accepts_key_value_and_json_and_rejects_junk(self):
        self.assertEqual(self.run_parse("param=uuid, location=body"), {"ok": {"param": "uuid", "location": "body"}})
        self.assertEqual(self.run_parse('{"role": "api_backend"}'), {"ok": {"role": "api_backend"}})
        self.assertEqual(self.run_parse("  "), {"ok": None})
        self.assertEqual(self.run_parse("path=$.a=b"), {"ok": {"path": "$.a=b"}})  # only the FIRST = splits
        self.assertEqual(self.run_parse("justaword"), {"error": "Property “justaword” needs the form key=value."})
        self.assertEqual(self.run_parse("{bad"), {"error": "Relationship properties are not valid JSON."})
        self.assertEqual(self.run_parse("[1]"), {"error": "Property “[1]” needs the form key=value."})

    def test_page_ships_the_props_box_and_the_predicate_datalist_not_the_untyped_placeholder(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["authenticated"] = True
        html = client.get(f"/programs/{self.program.id}").get_data(as_text=True)
        self.assertIn('id="hunt-predicate-list"', html)
        self.assertIn('name="corrected_props"', html)
        self.assertIn('list="hunt-predicate-list"', html)
        self.assertNotIn('placeholder="e.g. supports"', html)  # a provenance predicate a human cannot attach to ordinary nodes

    def test_typed_edges_the_old_form_could_not_make_now_round_trip_with_props(self):
        """What the form sends for ACCEPTS_PARAM and BACKS (pre-fix: missing_prop errors for both)."""
        for relation, source, target, props in (
                ("ACCEPTS_PARAM", LOOKUP, "data_field:code", {"param": "code", "location": "query"}),
                ("BACKS", f"host:{ACCOUNT_HOST}", f"host:{API_HOST}", {"role": "data_supplier"})):  # the derived BACKS runs the other way
            anchor = self.rows(relation="contains")[0]
            create_learning_event(self.program, {"event_type": "relation_review", "outcome": "corrected", "actor": "tester",
                                                 "rationale": "replayed", "subject_ref": f"relationship:{anchor.id}",
                                                 "evidence_ref": source, "corrected_source_ref": source,
                                                 "corrected_relation": relation, "corrected_target_ref": target,
                                                 "corrected_props": props}, "human")
            self.assertEqual(self.edge(source, relation, target).props, props)
            self.assertEqual(self.edge(source, relation, target).assertion, "human")


class ReviewTrustTests(ChainBase):
    """Only a human actor changes trust; agents cannot launder an inferred edge."""

    def enables(self):
        return self.edge(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)

    def verdict(self, actor_type, outcome="correct", row=None):
        row = row or self.enables()
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": outcome, "actor": "t",
                                             "rationale": "replayed", "subject_ref": f"relationship:{row.id}",
                                             "evidence_ref": "portal:artifact:1"}, actor_type)
        self.rebuild()

    def test_agent_correct_does_not_confirm_floor_or_prove(self):
        before = self.enables().confidence_score
        self.verdict("agent")
        row = self.enables()
        self.assertEqual(row.details["review_status"], "agent_reviewed")  # pre-fix: confirmed_by_human
        self.assertEqual(row.confidence_score, before)  # pre-fix: 0.95
        (chain,) = query_chains(self.program.id)["chains"]
        self.assertEqual((chain["proven"], chain["proven_hops"]), (False, 0))
        self.assertNotIn("all hops", chain["next_step"])
        self.assertIn(row.id, [e["id"] for e in recon_graph.relationship_review_queue(self.program.id)["edges"]])  # still needs a human

    def test_agent_incorrect_does_not_hide_the_edge_from_rules(self):
        self.verdict("agent", "incorrect")
        self.assertEqual(self.enables().details["review_status"], "agent_reviewed")
        self.assertEqual(query_chains(self.program.id)["count"], 1)

    def test_agent_and_tool_corrections_are_refused_and_write_nothing(self):
        anchor = self.rows(relation="contains")[0]
        for actor_type in ("agent", "tool"):
            with self.assertRaisesRegex(ValueError, "needs a human actor"):
                create_learning_event(self.program, {
                    "event_type": "relation_review", "outcome": "corrected", "actor": "t", "rationale": "because",
                    "subject_ref": f"relationship:{anchor.id}", "evidence_ref": LOOKUP, "corrected_source_ref": LOOKUP,
                    "corrected_relation": "EXERCISED", "corrected_target_ref": CONFIRM,
                    "corrected_props": {"via": "coverage"}}, actor_type)
        self.assertEqual(self.rows(assertion="human"), [])

    def test_human_correct_on_hop_alone_leaves_the_outcome_edge_unproven(self):
        self.verdict("human")
        (chain,) = query_chains(self.program.id)["chains"]
        self.assertEqual((chain["proven"], chain["proven_hops"]), (False, 1))
        self.assertTrue(chain["next_step"].startswith("verify the outcome"), chain["next_step"])
        done = self.edge(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato")
        self.verdict("human", row=done)
        (chain,) = query_chains(self.program.id)["chains"]
        self.assertEqual(chain["proven"], True)
        self.assertTrue(chain["next_step"].startswith("all hops and the outcome are proven"), chain["next_step"])


class ReconSignalTests(GraphKGBase):
    """ReconEntry signals join hosts/tech/endpoints; unlinked signals and actions are reported honestly."""

    def setUp(self):
        super().setUp()
        seed_acme_demo(self.program)
        for category, value, notes in (
                ("technology", "nginx", f"seen on {API_HOST}"),
                ("technology", "Redis", "no host named here"),
                ("endpoint", "/api/v1/admin", f"found on {API_HOST}"),
                ("endpoint", f"POST https://{ACCOUNT_HOST}/api/account/recover/confirm", ""),
                ("endpoint", "/api/account/recover/confirm", f"mentioned for {ACCOUNT_HOST}"),  # no method: reuse the one portal endpoint
                ("parameter", "debug_flag", f"on {ACCOUNT_HOST}"),
                ("credential", "ops-login", f"login for {API_HOST}"),
                ("other", "weird-banner", "")):
            db.session.add(ReconEntry(program_id=self.program.id, category=category, value=value, notes=notes))
        db.session.commit()
        self.rebuild()

    def edges(self, **filters):
        return {(r.source_ref, r.relation, r.target_ref) for r in TargetRelationship.query.filter_by(program_id=self.program.id, **filters)}

    def test_technology_is_the_shared_tech_node_and_runs_on_the_named_host(self):
        self.assertIn((f"host:{API_HOST}", "runs", "tech:nginx"), self.edges())
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="technology").count(), 0)  # pre-fix: technology:nginx
        (runs,) = TargetRelationship.query.filter_by(program_id=self.program.id, relation="runs", target_ref="tech:nginx")
        self.assertEqual((runs.assertion, runs.details["rule"], runs.evidence_ref), ("inferred", "recon_entry_host@1", "portal:recon_entry:1"))

    def test_endpoint_values_become_host_qualified_endpoints(self):
        assumed = TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint",
                                               canonical_key=f"GET {API_HOST}/api/v1/admin").one()
        self.assertEqual((assumed.label, assumed.details.get("method_assumed")), (f"GET {API_HOST}/api/v1/admin", True))
        self.assertIn((f"host:{API_HOST}", "serves", f"endpoint:GET {API_HOST}/api/v1/admin"), self.edges())
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint",
                                                      canonical_key="/api/v1/admin").count(), 0)
        # no method given + exactly one existing endpoint of that host/path: its method (POST) is reused, GET is not invented
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint",
                                                      canonical_key=f"GET {ACCOUNT_HOST}/api/account/recover/confirm").count(), 0)
        # an explicit method + URL joins the endpoint the portal row already created (same node, no duplicate)
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint",
                                                      canonical_key=f"POST {ACCOUNT_HOST}/api/account/recover/confirm").count(), 1)

    def test_other_signals_are_observed_on_their_named_host(self):
        edges = self.edges(relation="OBSERVED_ON")
        self.assertEqual(edges, {("parameter:debug_flag", "OBSERVED_ON", f"host:{ACCOUNT_HOST}"),
                                 # `g.node` redacts a `credential:<value>` ref as a secret assignment: the value never becomes a key
                                 ("credential:[redacted]", "OBSERVED_ON", f"host:{API_HOST}")})

    def test_signals_with_no_resolvable_host_stay_unlinked_and_are_listed(self):
        listed = {(n["kind"], n["ref"].partition(":")[2]) for n in unlinked_node_queue(self.program.id, limit=200)["nodes"]}
        # `recon_entry -identifies->` (provenance bookkeeping) no longer counts as being connected to the hunt
        self.assertTrue({("tech", "redis"), ("other", "weird-banner")} <= listed, listed)
        for linked in (("tech", "nginx"), ("parameter", "debug_flag"), ("credential", "[redacted]")):
            self.assertNotIn(linked, listed)

    def test_next_action_without_a_subject_is_listed_unlinked_with_a_subject_it_is_linked(self):
        free = create_learning_event(self.program, {"event_type": "next_action", "outcome": "recommended", "actor": "t", "rationale": "r",
                                                    "action": "test idor on lookup"}, "agent")
        tied = create_learning_event(self.program, {"event_type": "next_action", "outcome": "recommended", "actor": "t", "rationale": "r",
                                                    "action": "probe admin", "subject_ref": f"host:{API_HOST}"}, "agent")
        self.rebuild()
        listed = {n["ref"] for n in unlinked_node_queue(self.program.id, limit=200)["nodes"] if n["kind"] == "next_action"}
        self.assertEqual(listed, {f"next_action:{free.id}"})  # pre-fix: none; records_action from its own learning_event counted
        self.assertIn((f"host:{API_HOST}", "recommends", f"next_action:{tied.id}"), self.edges())


class TechniqueResolutionTests(ChainBase):
    """One weakness, one technique node: the hypothesis' CWE joins the attack chain's technique."""

    HYPOTHESIS = False

    def test_cwe_hint_and_cwe_field_share_a_node_and_the_chain_technique_implements_it(self):
        hyp = Hypothesis(program_id=self.program.id, endpoint_id=self.acme.confirm.id, title="recovery", cwe="CWE-640",
                         weakness_hint="CWE-640", attack_path="username -> uuid -> recover/confirm", impact_hypothesis="0-Click ATO")
        db.session.add(hyp)
        db.session.commit()
        self.rebuild()
        techniques = {e.canonical_key for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="technique")}
        self.assertEqual(techniques, {"cwe-640", "recovery_identifier_abuse"})  # pre-fix: also cwe_640
        (uses,) = self.rows(source_ref=f"hypothesis:{hyp.id}", relation="USES_TECHNIQUE")
        self.assertEqual((uses.target_ref, uses.props["basis"]), ("technique:cwe-640", "cwe"))
        impl = self.edge("technique:recovery_identifier_abuse", "IMPLEMENTS_WEAKNESS", "technique:cwe-640")
        self.assertEqual((impl.assertion, impl.confidence_score, impl.props, impl.details["rule"]),
                         ("inferred", 0.7, {"basis": "chain_table"}, "chain_complete_outcome@1"))
        self.assertEqual(impl.to_dict()["fact"], "recovery_identifier_abuse implements weakness cwe-640")


class AdapterContractTests(GraphKGBase):
    """The documented contract is enforced for extension adapters."""

    def setUp(self):
        super().setUp()
        seed_acme_demo(self.program)
        self.addCleanup(unregister_adapter, "skills_demo")

    def test_extension_cannot_mint_human_facts_unregistered_kinds_or_dangling_edges(self):
        host = f"host:{API_HOST}"
        other = f"host:{ACCOUNT_HOST}"

        def adapter(g, program, recon):
            g.node("x_skill_note:idor", "x_skill_note", "idor", "IDOR note", "observed", "skills")  # unregistered kind
            g.node("bogus:1", "bogus", "1", "bogus", "observed", "skills")
            g.edge(host, "cname_to", other, "human", "skill:idor")  # human is reserved
            g.edge(host, "serves", f"endpoint:POST {API_HOST}/nowhere", "observed", "skill:idor")  # dangling target
            g.edge(host, "resolves_to", "ip:10.0.0.1", "observed", None)  # no evidence + missing node
            g.node("ip:10.0.0.9", "ip", "10.0.0.9", "10.0.0.9", "observed", "skills")
            g.edge(host, "resolves_to", "ip:10.0.0.9", "observed", "skill:idor")  # control: a clean edge

        register_adapter("skills_demo", adapter)
        result = self.rebuild()
        self.assertEqual(result["ingest_stats"]["adapter_nodes_rejected"], 2)
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id, kind="bogus").count(), 0)
        rows = {(r.relation, r.target_ref): r for r in TargetRelationship.query.filter_by(program_id=self.program.id)
                if r.details.get("extractor") == "adapter:skills_demo"}
        human = rows[("cname_to", other)]
        self.assertEqual((human.assertion, human.details["schema_violation"], human.confidence_score <= 0.30), ("inferred", "human_reserved", True))
        self.assertEqual(rows[("serves", f"endpoint:POST {API_HOST}/nowhere")].details["schema_violation"],
                         f"missing_node:endpoint:POST {API_HOST}/nowhere")
        self.assertEqual(rows[("resolves_to", "ip:10.0.0.1")].details["schema_violations"],
                         ["missing_evidence", "missing_node:ip:10.0.0.1"])
        clean = rows[("resolves_to", "ip:10.0.0.9")]
        self.assertEqual((clean.assertion, "schema_violation" in clean.details), ("observed", False))
        unregister_adapter("skills_demo")
        self.rebuild()
        self.assertEqual(TargetRelationship.query.filter_by(program_id=self.program.id, assertion="human").count(), 0)
        self.assertEqual([r for r in TargetRelationship.query.filter_by(program_id=self.program.id, relation="cname_to")
                          if r.invalid_at is None], [])  # nothing permanent survived the adapter


class TargetRelationshipsRouteTests(ChainBase):
    """GET /target-relationships is live-only unless include_invalid is asked for."""

    def test_retired_chain_facts_are_hidden_by_default_and_shown_with_include_invalid(self):
        import os
        os.unlink(self.a1.path)  # the leak premise vanishes, retiring the chain
        self.rebuild()
        self.assertEqual(query_chains(self.program.id)["count"], 0)
        client = self.app.test_client()
        url = f"/api/v1/programs/{self.program.id}/target-relationships"
        live = client.get(url, headers=HEADERS).get_json()["relationships"]
        every = client.get(url + "?include_invalid=1", headers=HEADERS).get_json()["relationships"]
        retired = {r["relation"] for r in every if r["invalid_at"]}
        self.assertTrue({"LEAKS_FIELD_FROM_INPUT", "ENABLES_CROSS_HOST_CHAIN", "COMPLETES_ATTACK_CHAIN"} <= retired, retired)
        self.assertEqual([r for r in live if r["invalid_at"] or r["expired_at"]], [])  # pre-fix: 12 tombstones listed as relationships
        self.assertEqual(len(every) - len(live), len([r for r in every if r["invalid_at"]]))  # exactly the tombstones differ


if __name__ == "__main__":
    unittest.main()
