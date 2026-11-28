"""Hunt graph v5, slice S5: chain inference rules on a hand-built in-memory graph (no DB, fast).

Every assertion is an exact edge, prop or number. The DB-backed acme-demo end-to-end test lives in
tests/test_graph_kg.py (ChainInferenceTests); this file pins the rule semantics and edge cases.
"""

import unittest
from datetime import datetime
from types import SimpleNamespace

from app.services import graph_infer as infer
from app.services import graph_ontology as ont
from app.services.graph_ingest import field_node
from app.services.recon_graph import _Graph

API, ACCOUNT = "api.acme-demo.test", "account.acme-demo.test"
LOOKUP = f"endpoint:GET {API}/v2/profile/lookup"
CONFIRM = f"endpoint:POST {ACCOUNT}/api/account/recover/confirm"
T_LEAK, T_ACCEPT = datetime(2026, 11, 1, 10, 0, 0), datetime(2026, 11, 1, 10, 5, 0)


def new_graph() -> _Graph:
    return _Graph(SimpleNamespace(id=1, workspace_slug="t", name="t"))


def endpoint(g, ref: str) -> str:
    """Add the endpoint node for `endpoint:METHOD host/path` plus its host node (as the pair adapter would)."""
    method_host_path = ref.partition(":")[2]
    method, _, rest = method_host_path.partition(" ")
    g.host(rest.partition("/")[0], "t")
    return g.node(ref, "endpoint", rest, method_host_path, "observed", "t")


def leaks(g, ep: str, field: str = "uuid", conf: float = 0.85, evidence: str = "portal:artifact:1"):
    """Observed LEAKS_FIELD_FROM_INPUT ep -> data_field (input username), as graph_ingest writes it."""
    endpoint(g, ep)
    ref = field_node(g, field, "t")
    g.edge(ep, "LEAKS_FIELD_FROM_INPUT", ref, "observed", evidence, confidence=conf, valid_at=T_LEAK,
           props={"input": "username", "leaks": ont.field_key(field)[0]})
    return ref


def accepts(g, ep: str, field: str = "uuid", evidence: str = "portal:artifact:2"):
    """Observed ACCEPTS_PARAM ep -> data_field (body)."""
    endpoint(g, ep)
    ref = field_node(g, field, "t")
    g.edge(ep, "ACCEPTS_PARAM", ref, "observed", evidence, confidence=0.9, valid_at=T_ACCEPT,
           props={"param": field, "location": "body"})
    return ref


def run(g) -> dict:
    return infer.run_rules(g)


def rels(g, rel):
    return {k: v for k, v in g.edges.items() if k[1] == rel}


class HelperTests(unittest.TestCase):
    def test_endpoint_parts_and_host(self):
        self.assertEqual(infer.endpoint_parts(CONFIRM), ("POST", ACCOUNT, "/api/account/recover/confirm"))
        self.assertEqual(infer.endpoint_host(LOOKUP), API)
        self.assertEqual(infer.endpoint_parts("endpoint:GET a.test"), ("GET", "a.test", "/"))
        self.assertEqual(infer.endpoint_parts("endpoint:GET a.test/users/{id}"), ("GET", "a.test", "/users/{id}"))

    def test_non_endpoint_and_malformed_refs_are_rejected_not_guessed(self):
        for ref in ("host:a.test", "endpoint:", "endpoint:a.test/x", None, 5):
            self.assertIsNone(infer.endpoint_parts(ref), ref)
        self.assertIsNone(infer.endpoint_host("host:a.test"))

    def test_constants_have_the_specified_values(self):
        self.assertEqual(infer.LEAK_CLASSES, {"uuid", "user_id", "account_id", "email", "phone", "token"})
        self.assertEqual(infer.INPUT_CLASSES, {"username", "email", "phone", "user_id", "account_id", "uuid"})
        self.assertEqual((infer.MAX_LEAKERS_PER_FIELD, infer.MAX_REQUIRERS_PER_FIELD, infer.MAX_CHAINS), (20, 20, 100))
        self.assertEqual(ont.IMPACT, {"uuid": "bypasses_guessability", "user_id": "bypasses_guessability",
                                      "account_id": "bypasses_ownership_check", "email": "bypasses_ownership_check",
                                      "phone": "bypasses_ownership_check", "token": "bypasses_authentication"})
        self.assertEqual([r[0] for r in infer.RULES], ["requires_action_request", "requires_attack_path",
                                                       "leak_satisfies_requirement", "satisfy_enables_step",
                                                       "chain_complete_outcome", "host_topology"])

    def test_action_path_regex(self):
        for path in ("/api/account/recover/confirm", "/v1/password/reset", "/auth/login", "/user/change-password",
                     "/x/change_email", "/api/otp", "/team/invite", "/a/delete"):
            self.assertTrue(infer.ACTION_PATH_RE.search(path), path)
        for path in ("/api/ping", "/v2/profile/lookup", "/health", "/users"):
            self.assertIsNone(infer.ACTION_PATH_RE.search(path), path)

    def test_technique_table_first_match_wins(self):
        self.assertEqual(ont.technique_for("/api/account/recover/confirm", "uuid")["id"], "recovery_identifier_abuse")
        self.assertEqual(ont.technique_for("/orders/view", "uuid")["id"], "idor_id_chaining")
        self.assertEqual(ont.technique_for("/x", "token")["id"], "token_chaining")
        self.assertIsNone(ont.technique_for("/recover", "phone"))
        self.assertIsNone(ont.technique_for("/recover", None))
        self.assertEqual(ont.technique_for("/recover", "uuid")["cwe"], "640")


class R0RequiresTests(unittest.TestCase):
    def test_post_action_with_identifier_requires_it_at_050(self):
        g = new_graph()
        accepts(g, CONFIRM)
        run(g)
        edge = g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]
        self.assertEqual((edge["assertion"], edge["confidence"]), ("inferred", 0.50))
        self.assertEqual(edge["props"], {"param": "uuid", "basis": "identifier_in_action_request"})
        self.assertEqual(edge["details"]["rule"], "requires_action_request@1")
        self.assertEqual(edge["details"]["because"], [ont.edge_id(1, CONFIRM, "ACCEPTS_PARAM", "data_field:uuid")])
        self.assertEqual(edge["valid_at"], T_ACCEPT)

    def test_gates_get_non_action_path_and_non_identifier_class(self):
        g = new_graph()
        accepts(g, f"endpoint:GET {ACCOUNT}/api/account/recover/confirm")  # GET is not state-changing
        accepts(g, f"endpoint:POST {ACCOUNT}/api/ping")  # not an action path
        accepts(g, f"endpoint:POST {ACCOUNT}/api/account/recover/start", "username")  # username is an input class, not a leak class
        run(g)
        self.assertEqual(rels(g, "REQUIRES_PARAM"), {})

    def test_rejected_or_quarantined_accepts_edge_is_not_a_premise(self):
        g = new_graph()
        accepts(g, CONFIRM)
        g.edges[(CONFIRM, "ACCEPTS_PARAM", "data_field:uuid")]["details"]["review_status"] = "rejected_by_human"
        run(g)
        self.assertEqual(rels(g, "REQUIRES_PARAM"), {})


class R0bAttackPathTests(unittest.TestCase):
    def hypothesis(self, g, attack_path, hid=7):
        ref = g.node(f"hypothesis:{hid}", "hypothesis", hid, "h", "observed", "t", attack_path=attack_path,
                     impact_hypothesis="0-Click ATO", created_at=datetime(2026, 11, 20, 9, 0, 0))
        g.edge(CONFIRM, "targeted_by", ref, "observed", f"portal:hypothesis:{hid}")
        return ref

    def test_attack_path_alone_requires_at_045_with_hypothesis_evidence(self):
        g = new_graph()
        endpoint(g, CONFIRM)
        field_node(g, "uuid", "t")
        self.hypothesis(g, "username -> uuid -> recover/confirm")
        run(g)
        edge = g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]
        self.assertEqual((edge["confidence"], edge["props"]["basis"], edge["evidence_ref"]), (0.45, "hypothesis_attack_path", "portal:hypothesis:7"))
        self.assertEqual(edge["details"]["because"], [ont.edge_id(1, CONFIRM, "targeted_by", "hypothesis:7")])
        self.assertEqual(edge["valid_at"], datetime(2026, 11, 20, 9, 0, 0))

    def test_agreeing_with_r0_noisy_ors_then_caps_at_070_and_keeps_the_r0_basis(self):
        g = new_graph()
        accepts(g, CONFIRM)
        self.hypothesis(g, "username => uuid → POST /recover/confirm")  # mixed arrows + method prefix are tolerated
        run(g)
        edge = g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]
        self.assertEqual(edge["confidence"], 0.70)
        self.assertEqual(edge["props"]["basis"], "identifier_in_action_request")
        self.assertEqual({c["by"] for c in edge["details"]["contrib"]}, {"rule:requires_action_request@1", "rule:requires_attack_path@1"})

    def test_unknown_field_single_token_and_non_suffix_emit_nothing(self):
        g = new_graph()
        endpoint(g, CONFIRM)
        field_node(g, "uuid", "t")
        self.hypothesis(g, "uuid", 1)  # one token: no path
        self.hypothesis(g, "display_name -> recover/confirm", 2)  # unclassified field
        self.hypothesis(g, "username -> uuid -> confirm/recover", 3)  # not a suffix of the endpoint path
        self.hypothesis(g, "username -> order_uuid -> recover/confirm", 4)  # no such data_field node
        run(g)
        self.assertEqual(rels(g, "REQUIRES_PARAM"), {})

    def test_last_step_written_as_a_full_url_with_query_still_matches(self):
        g = new_graph()
        endpoint(g, CONFIRM)
        field_node(g, "uuid", "t")
        self.hypothesis(g, f"username -> uuid -> POST https://{ACCOUNT}/api/account/recover/confirm?src=mail")
        run(g)
        self.assertEqual(g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]["props"]["basis"], "hypothesis_attack_path")

    def test_suffix_is_segment_aligned(self):
        g = new_graph()
        other = f"endpoint:POST {ACCOUNT}/api/xrecover/confirm"
        endpoint(g, other)
        field_node(g, "uuid", "t")
        self.hypothesis(g, "username -> uuid -> recover/confirm")
        run(g)
        self.assertEqual(rels(g, "REQUIRES_PARAM"), {})  # "/xrecover/confirm" does not end with "/recover/confirm"


class ChainRuleTests(unittest.TestCase):
    def acme(self, confirm=CONFIRM, lookup=LOOKUP, hypothesis=False):
        g = new_graph()
        leaks(g, lookup)
        accepts(g, confirm)
        if hypothesis:
            ref = g.node("hypothesis:7", "hypothesis", 7, "h", "observed", "t", attack_path="username -> uuid -> recover/confirm",
                         impact_hypothesis="0-Click ATO")
            g.edge(confirm, "targeted_by", ref, "observed", "portal:hypothesis:7")
            outcome = g.node("outcome:0-click-ato", "outcome", "0-click-ato", "0-Click ATO", "observed", "t", severity=10)
            g.edge(ref, "HAS_IMPACT", outcome, "observed", "portal:hypothesis:7", props={"basis": "impact_hypothesis"}, confidence=0.8)
        return g

    def test_cross_host_chain_exact_numbers_without_hypothesis(self):
        g = self.acme()
        run(g)
        requires = g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]
        sat = g.edges[("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)]
        enable = g.edges[(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)]
        done = g.edges[(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:account-takeover")]
        self.assertEqual(requires["confidence"], 0.50)
        self.assertEqual((sat["confidence"], sat["props"]), (0.45, {
            "target": f"POST {ACCOUNT}/api/account/recover/confirm", "target_param": "uuid",
            "impact": "bypasses_guessability", "via_endpoints": [LOOKUP]}))
        self.assertEqual(sat["details"]["because"], [ont.edge_id(1, LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"),
                                                     ont.edge_id(1, CONFIRM, "REQUIRES_PARAM", "data_field:uuid")])
        self.assertAlmostEqual(enable["confidence"], 0.41, delta=0.01)
        self.assertEqual(enable["props"], {"from_host": API, "to_host": ACCOUNT, "via_field": "uuid", "impact": "bypasses_guessability"})
        self.assertEqual(enable["details"]["because"], [ont.edge_id(1, LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"), ont.edge_id(1, "data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)])
        self.assertEqual(enable["details"]["rule"], "satisfy_enables_step@1")
        self.assertEqual((done["confidence"], done["props"]), (0.40, {"technique": "recovery_identifier_abuse", "outcome": "Account Takeover",
                                                                     "via_field": "uuid", "basis": "technique_default"}))
        self.assertEqual(done["details"]["confidence_reason"], "technique default; no hypothesis states an outcome")
        self.assertNotIn((CONFIRM, "ENABLES_CROSS_HOST_CHAIN", LOOKUP), g.edges)
        self.assertEqual(g.nodes["outcome:account-takeover"]["metadata"]["severity"], 9)
        self.assertEqual(g.nodes["technique:recovery_identifier_abuse"]["metadata"]["cwe_id"], "640")
        self.assertEqual(g.edges[(CONFIRM, "USES_TECHNIQUE", "technique:recovery_identifier_abuse")]["props"], {"basis": "chain_table"})

    def test_hypothesis_outcome_is_used_and_shares_the_node(self):
        g = self.acme(hypothesis=True)
        run(g)
        done = g.edges[(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato")]
        self.assertEqual((done["confidence"], done["props"]["basis"], done["props"]["outcome"]), (0.60, "hypothesis", "0-Click ATO"))
        self.assertEqual(done["evidence_ref"], "portal:hypothesis:7")
        self.assertEqual(sum(1 for n in g.nodes.values() if n["kind"] == "outcome"), 1)
        self.assertEqual(g.edges[(CONFIRM, "REQUIRES_PARAM", "data_field:uuid")]["confidence"], 0.70)
        self.assertEqual(g.edges[("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)]["confidence"], 0.63)
        self.assertEqual(g.edges[(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)]["confidence"], 0.57)

    def test_every_rule_edge_is_inferred_capped_and_cites_rule_and_premises(self):
        g = self.acme(hypothesis=True)
        run(g)
        ruled = [(k, e) for k, e in g.edges.items() if str(e["details"].get("extractor", "")).startswith("rule:")
                 and e["details"].get("rule", "").split("@")[0] in {r[0] for r in infer.RULES}]
        self.assertEqual(sorted(k[1] for k, _ in ruled), sorted([
            "REQUIRES_PARAM", "SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "COMPLETES_ATTACK_CHAIN",
            "USES_TECHNIQUE", "IMPLEMENTS_WEAKNESS", "BACKS", "SHARES_MECHANISM_WITH"]))
        for key, edge in ruled:
            self.assertEqual(edge["assertion"], "inferred", key)
            self.assertLessEqual(edge["confidence"], 0.70, key)
            self.assertTrue(edge["details"]["because"], key)
            self.assertNotIn("schema_violation", edge["details"], key)

    def test_same_host_gives_a_chain_step_not_a_cross_host_edge_and_no_backs(self):
        confirm = f"endpoint:POST {API}/api/account/recover/confirm"
        g = self.acme(confirm=confirm)
        run(g)
        step = g.edges[(LOOKUP, "ENABLES_CHAIN_STEP", confirm)]
        self.assertEqual(step["props"], {"host": API, "via_field": "uuid", "impact": "bypasses_guessability"})
        self.assertEqual(rels(g, "ENABLES_CROSS_HOST_CHAIN"), {})
        self.assertEqual(rels(g, "BACKS"), {})
        self.assertIn((confirm, "COMPLETES_ATTACK_CHAIN", "outcome:account-takeover"), g.edges)

    def test_self_loop_endpoint_that_leaks_and_requires_the_same_field_yields_nothing(self):
        g = new_graph()
        both = f"endpoint:POST {API}/api/account/recover/confirm"
        leaks(g, both)
        accepts(g, both)
        run(g)
        self.assertIn((both, "REQUIRES_PARAM", "data_field:uuid"), g.edges)  # R0 still states the requirement
        for rel in ("SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "ENABLES_CHAIN_STEP", "COMPLETES_ATTACK_CHAIN", "BACKS"):
            self.assertEqual(rels(g, rel), {}, rel)

    def test_a_leaked_order_uuid_does_not_satisfy_a_required_uuid(self):
        g = new_graph()
        leaks(g, LOOKUP, "order_uuid")
        accepts(g, CONFIRM, "uuid")
        run(g)
        self.assertIn("data_field:order_uuid", g.nodes)
        self.assertEqual(rels(g, "SATISFIES_REQUIRED_PARAM"), {})
        self.assertEqual(rels(g, "ENABLES_CROSS_HOST_CHAIN"), {})
        # and the other direction: required order_uuid is satisfied by a leaked order_uuid only
        g2 = new_graph()
        leaks(g2, LOOKUP, "order_uuid")
        accepts(g2, CONFIRM, "order_uuid")
        run(g2)
        self.assertEqual(list(rels(g2, "SATISFIES_REQUIRED_PARAM")), [("data_field:order_uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)])

    def test_sixty_requirers_are_cut_to_twenty_and_reported_under_the_rule_name(self):
        g = new_graph()
        leaks(g, LOOKUP)
        for i in range(60):
            accepts(g, f"endpoint:POST {ACCOUNT}/api/recover/{i:02d}")
        trunc = run(g)
        self.assertEqual(len(rels(g, "SATISFIES_REQUIRED_PARAM")), 20)
        self.assertEqual(len(rels(g, "REQUIRES_PARAM")), 60)  # R0 itself is not capped
        self.assertEqual(trunc["leak_satisfies_requirement"], 40)

    def test_many_leakers_are_capped_and_via_endpoints_keeps_five(self):
        g = new_graph()
        for i in range(25):
            leaks(g, f"endpoint:GET {API}/v2/lookup{i:02d}", conf=0.85 - i / 1000)
        accepts(g, CONFIRM)
        trunc = run(g)
        sat = g.edges[("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)]
        self.assertEqual(trunc["leak_satisfies_requirement"], 5)
        self.assertEqual(sat["props"]["via_endpoints"], [f"endpoint:GET {API}/v2/lookup{i:02d}" for i in range(5)])  # strongest first
        self.assertEqual(len(sat["details"]["because"]), 6)  # 5 leaks + the requirement
        self.assertEqual(len(rels(g, "ENABLES_CROSS_HOST_CHAIN")), 5)  # one hop per listed leaker, not per leaker seen

    def test_chain_completions_are_capped_at_one_hundred(self):
        g = new_graph()
        for i in range(120):
            field = f"a{i:03d}_uuid"
            leaks(g, f"endpoint:GET {API}/v2/l{i:03d}", field)
            accepts(g, f"endpoint:POST {ACCOUNT}/api/recover/c{i:03d}", field)
        trunc = run(g)
        self.assertEqual(len(rels(g, "COMPLETES_ATTACK_CHAIN")), 100)
        self.assertEqual(trunc["chain_complete_outcome"], 20)

    def test_confirm_path_ping_with_no_hypothesis_yields_no_chain(self):
        g = self.acme(confirm=f"endpoint:POST {ACCOUNT}/api/ping")
        run(g)
        for rel in ("REQUIRES_PARAM", "SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "COMPLETES_ATTACK_CHAIN", "BACKS"):
            self.assertEqual(rels(g, rel), {}, rel)

    def test_no_technique_match_and_no_claim_leaves_the_chain_open_ended(self):
        g = new_graph()
        leaks(g, LOOKUP, "phone")  # phone has no technique row
        accepts(g, CONFIRM, "phone")
        run(g)
        self.assertEqual(len(rels(g, "ENABLES_CROSS_HOST_CHAIN")), 1)
        self.assertEqual(rels(g, "COMPLETES_ATTACK_CHAIN"), {})
        self.assertEqual(rels(g, "USES_TECHNIQUE"), {})

    def test_hypothesis_outcome_without_a_technique_row_completes_as_unclassified(self):
        g = new_graph()
        leaks(g, LOOKUP, "phone")
        accepts(g, CONFIRM, "phone")
        ref = g.node("hypothesis:9", "hypothesis", 9, "h", "observed", "t")
        outcome = g.node("outcome:account-takeover", "outcome", "account-takeover", "Account Takeover", "observed", "t", severity=9)
        g.edge(CONFIRM, "targeted_by", ref, "observed", "portal:hypothesis:9")
        g.edge(ref, "HAS_IMPACT", outcome, "observed", "portal:hypothesis:9", props={"basis": "impact_hypothesis"})
        run(g)
        done = g.edges[(CONFIRM, "COMPLETES_ATTACK_CHAIN", outcome)]
        self.assertEqual((done["props"]["technique"], done["props"]["basis"], done["confidence"]), ("unclassified", "hypothesis", 0.60))
        self.assertEqual(rels(g, "USES_TECHNIQUE"), {})

    def test_token_chain_default_outcome_is_authentication_bypass(self):
        g = new_graph()
        leaks(g, LOOKUP, "token")
        accepts(g, f"endpoint:POST {ACCOUNT}/api/token/exchange", "token")
        run(g)
        (key,) = rels(g, "COMPLETES_ATTACK_CHAIN")
        self.assertEqual((key[2], g.edges[key]["props"]["technique"]), ("outcome:authentication-bypass", "token_chaining"))

    def test_a_rejected_leak_stops_every_descendant_in_the_same_pass(self):
        g = self.acme(hypothesis=True)
        g.edges[(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")]["details"]["review_status"] = "rejected_by_human"
        run(g)
        for rel in ("SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "COMPLETES_ATTACK_CHAIN", "BACKS"):
            self.assertEqual(rels(g, rel), {}, rel)

    def test_a_quarantined_leak_is_not_a_premise(self):
        g = new_graph()
        endpoint(g, LOOKUP)
        field = field_node(g, "uuid", "t")
        g.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", field, "observed", "portal:artifact:1", props={"input": "username"})  # missing `leaks`
        accepts(g, CONFIRM)
        run(g)
        self.assertEqual(g.edges[(LOOKUP, "LEAKS_FIELD_FROM_INPUT", field)]["details"]["schema_violation"], "missing_prop:leaks")
        self.assertEqual(rels(g, "SATISFIES_REQUIRED_PARAM"), {})

    def test_review_runs_between_rules_so_a_rejected_requires_blocks_its_descendants(self):
        g = self.acme()
        key = (CONFIRM, "REQUIRES_PARAM", "data_field:uuid")

        def reject_requires():
            if key in g.edges:
                g.edges[key]["details"]["review_status"] = "rejected_by_human"

        infer.run_rules(g, after_rule=reject_requires)
        self.assertIn(key, g.edges)  # kept and flagged, never deleted
        self.assertEqual(rels(g, "SATISFIES_REQUIRED_PARAM"), {})

    def test_confirmed_premise_keeps_its_floor_when_a_rule_re_asserts_it(self):
        g = self.acme()
        key = (CONFIRM, "REQUIRES_PARAM", "data_field:uuid")
        infer.requires_action_request(g, {})
        g.edges[key]["details"]["review_status"] = "confirmed_by_human"
        g.edges[key]["confidence"] = 0.95
        infer.requires_attack_path(g, {})  # no hypothesis here: nothing merges
        g.node("hypothesis:7", "hypothesis", 7, "h", "observed", "t", attack_path="username -> uuid -> recover/confirm")
        g.edge(CONFIRM, "targeted_by", "hypothesis:7", "observed", "portal:hypothesis:7")
        infer.requires_attack_path(g, {})  # merges a second contribution into the confirmed edge
        self.assertEqual(g.edges[key]["confidence"], 0.95)
        self.assertEqual(len(g.edges[key]["details"]["contrib"]), 2)


class R3TailBoundaryTests(unittest.TestCase):
    """R3 attaches a hypothesis to an endpoint by attack_path tail; the tail must end on a token boundary."""

    def chain(self, attack_path):
        g = ChainRuleTests().acme()
        ref = g.node("hypothesis:9", "hypothesis", 9, "h", "observed", "t", attack_path=attack_path, impact_hypothesis="0-Click ATO")
        outcome = g.node("outcome:0-click-ato", "outcome", "0-click-ato", "0-Click ATO", "observed", "t", severity=10)
        g.edge(ref, "HAS_IMPACT", outcome, "observed", "portal:hypothesis:9", props={"basis": "impact_hypothesis"}, confidence=0.8)
        run(g)
        return g

    def test_tail_ending_on_a_boundary_claims_the_endpoint(self):
        for path in ("username -> uuid -> recover/confirm", "username->uuid->/api/account/recover/confirm/",
                     "username -> uuid -> POST /Recover/Confirm"):
            g = self.chain(path)
            self.assertIn((CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato"), g.edges, path)

    def test_tail_that_merely_ends_with_the_same_letters_does_not(self):
        g = self.chain("username -> uuid -> xrecover/confirm")
        self.assertNotIn((CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:0-click-ato"), g.edges)
        self.assertEqual(g.edges[(CONFIRM, "COMPLETES_ATTACK_CHAIN", "outcome:account-takeover")]["props"]["basis"], "technique_default")


class HostTopologyTests(unittest.TestCase):
    def test_backs_role_and_shared_mechanism_once_stored_sorted(self):
        g = ChainRuleTests().acme()
        run(g)
        backs = g.edges[(f"host:{API}", "BACKS", f"host:{ACCOUNT}")]
        self.assertEqual((backs["props"], backs["confidence"]), ({"role": "api_backend", "via_fields": ["uuid"], "endpoints": 1}, 0.55))
        shares = rels(g, "SHARES_MECHANISM_WITH")
        self.assertEqual(list(shares), [(f"host:{ACCOUNT}", "SHARES_MECHANISM_WITH", f"host:{API}")])  # src < dst, stored once
        edge = shares[next(iter(shares))]
        self.assertEqual((edge["props"], edge["confidence"]), ({"field": "uuid", "mechanism": "user-uuid"}, 0.55))

    def test_non_api_source_host_is_a_data_supplier(self):
        g = ChainRuleTests().acme(lookup="endpoint:GET data.acme-demo.test/v2/lookup")
        run(g)
        (edge,) = rels(g, "BACKS").values()
        self.assertEqual(edge["props"]["role"], "data_supplier")

    def test_two_hosts_touching_a_shared_identity_field_share_the_mechanism_without_a_chain(self):
        g = new_graph()
        accepts(g, f"endpoint:GET {API}/v1/me", "user_id")
        accepts(g, f"endpoint:GET {ACCOUNT}/v1/profile", "userId")
        run(g)
        (edge,) = rels(g, "SHARES_MECHANISM_WITH").values()
        self.assertEqual(edge["props"], {"field": "user_id", "mechanism": "user-id"})
        self.assertEqual(rels(g, "BACKS"), {})

    def test_non_identity_fields_and_single_host_never_share(self):
        g = new_graph()
        accepts(g, f"endpoint:GET {API}/v1/me", "order_uuid")  # class uuid but not the user identifier
        accepts(g, f"endpoint:GET {ACCOUNT}/v1/profile", "order_uuid")
        accepts(g, f"endpoint:GET {API}/v1/a", "uuid")
        accepts(g, f"endpoint:GET {API}/v1/b", "uuid")  # same host twice
        run(g)
        self.assertEqual(rels(g, "SHARES_MECHANISM_WITH"), {})

    def test_hosts_per_field_are_capped_at_eight(self):
        g = new_graph()
        for i in range(10):
            accepts(g, f"endpoint:GET h{i:02d}.acme-demo.test/v1/me", "uuid")
        trunc = run(g)
        self.assertEqual(len(rels(g, "SHARES_MECHANISM_WITH")), 28)  # C(8,2)
        self.assertEqual(trunc["host_topology"], 2)

    def test_hosts_in_a_chain_get_a_priority_bonus(self):
        """Same facts with and without the rules run: the only score difference is +3 on both chain hosts."""
        before, after = ChainRuleTests().acme(), ChainRuleTests().acme()
        before.host("other.acme-demo.test", "t")
        after.host("other.acme-demo.test", "t")
        run(after)
        for g in (before, after):
            g.prioritize()
        score = lambda g, host: g.nodes[f"host:{host}"]["metadata"]["tier_score"]  # noqa: E731
        for host in (API, ACCOUNT):
            self.assertEqual(score(after, host) - score(before, host), 3, host)
        self.assertEqual(score(after, "other.acme-demo.test"), score(before, "other.acme-demo.test"))

    def test_a_human_rejected_hop_gives_no_priority_bonus(self):
        scores = []
        for rejected in (False, True):  # fresh graphs: prioritize() keeps an earlier tier_score in metadata
            g = ChainRuleTests().acme()
            run(g)
            if rejected:
                g.edges[(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)]["details"]["review_status"] = "rejected_by_human"
            g.prioritize()
            scores.append(g.nodes[f"host:{ACCOUNT}"]["metadata"]["tier_score"])
        self.assertEqual(scores[0] - scores[1], 3)


# ── find_chains / render_chains_text (pure, hand-built rows) ──────────────────────────────

def row(src, rel, dst, conf=0.6, derivation="inferred", props=None, because=(), review=None, valid_at=None,
        invalid_at=None, expired_at=None, schema_violation=None):
    """A relationship row as find_chains reads it (same attributes as TargetRelationship), with the deterministic id."""
    details = {"derivation": derivation, "because": list(because)}
    if review:
        details["review_status"] = review
    if schema_violation:
        details["schema_violation"] = schema_violation
    return SimpleNamespace(id=ont.edge_id(1, src, rel, dst), source_ref=src, relation=rel, target_ref=dst, props=props or {},
                           details=details, assertion=derivation, confidence_score=conf, valid_at=valid_at,
                           invalid_at=invalid_at, expired_at=expired_at)


def ep(name, host="h.test", method="GET"):
    """Endpoint ref `endpoint:GET h.test/<name>`."""
    return f"endpoint:{method} {host}/{name}"


def step(a, b, conf=0.6, **kw):
    """ENABLES_CHAIN_STEP row a -> b (same host) carrying via_field uuid."""
    return row(a, "ENABLES_CHAIN_STEP", b, conf, props={"host": "h.test", "via_field": "uuid", "impact": "x"}, **kw)


def outcome_node(label="Account Takeover", severity=9):
    return SimpleNamespace(label=label, details={"severity": severity})


def done(src, conf=0.6, ref="outcome:account-takeover", label="Account Takeover", **kw):
    """COMPLETES_ATTACK_CHAIN row src -> outcome."""
    return row(src, "COMPLETES_ATTACK_CHAIN", ref, conf, props={"technique": "idor_id_chaining", "outcome": label}, **kw)


NODES = {"outcome:account-takeover": outcome_node()}


class FindChainsTests(unittest.TestCase):
    """The pure chain walker: cycles, depth, open chains, ordering, filters, ids."""

    def test_cycle_terminates_and_never_revisits_an_endpoint_within_a_path(self):
        a, b = ep("a"), ep("b")
        chains, truncated = infer.find_chains([step(a, b), step(b, a)], {})
        self.assertFalse(truncated)
        self.assertEqual(len(chains), 2)  # a->b and b->a, each open: the way back is already on the path
        for chain in chains:
            visited = [chain["hops"][0]["from"]] + [h["to"] for h in chain["hops"]]
            self.assertEqual(len(visited), len(set(visited)), visited)
            self.assertEqual(len(chain["hops"]), 1)
            self.assertIsNone(chain["outcome"])

    def test_ten_hop_line_never_returns_more_than_six_hops(self):
        eps = [ep(f"n{i}") for i in range(11)]
        rows = [step(eps[i], eps[i + 1]) for i in range(10)]
        chains, truncated = infer.find_chains(rows, {})
        self.assertEqual(sorted({len(c["hops"]) for c in chains}), [6])
        self.assertEqual(len(chains), 5)  # starts n0..n4; shorter tails are suffixes of those and are not repeated
        self.assertEqual(sorted(c["hops"][0]["from"] for c in chains), sorted(eps[:5]))
        self.assertEqual(len(infer.find_chains(rows, {}, max_depth=2)[0][0]["hops"]), 2)
        self.assertEqual(infer.find_chains(rows, {}, max_depth=0), ([], False))

    def test_open_chain_has_null_outcome_and_half_severity(self):
        (chain,), _ = infer.find_chains([step(ep("a"), ep("b"), conf=0.6)], {})
        self.assertIsNone(chain["outcome"])
        self.assertIsNone(chain["completes"])
        self.assertIsNone(chain["technique"])
        self.assertEqual(chain["score"], 0.3)  # 0.6 x severity 5/10
        self.assertTrue(chain["next_step"].endswith("log a hypothesis with impact_hypothesis"))

    def test_completing_chain_scores_with_outcome_severity_and_sorts_best_first(self):
        rows = [step(ep("s1"), ep("t1"), 0.6), done(ep("t1"), 0.6),                          # 0.6 x 0.6 x 0.9 = 0.324
                step(ep("s2"), ep("t2"), 0.7),                                               # open: 0.7 x 0.5 = 0.35
                step(ep("s3"), ep("t3"), 0.9)]                                               # open: 0.9 x 0.5 = 0.45
        chains, _ = infer.find_chains(rows, NODES)
        self.assertEqual([c["score"] for c in chains], [0.45, 0.35, 0.324])
        self.assertEqual(chains[2]["outcome"], {"ref": "outcome:account-takeover", "label": "Account Takeover", "severity": 9})
        self.assertEqual(chains[2]["technique"], "idor_id_chaining")

    def test_one_chain_per_outcome_and_longer_chain_hides_its_suffix(self):
        a, b, c = ep("a"), ep("b"), ep("c")
        rows = [step(a, b), step(b, c), done(c), done(c, ref="outcome:rce", label="Remote Code Execution")]
        chains, _ = infer.find_chains(rows, {})
        self.assertEqual(sorted(x["outcome"]["label"] for x in chains), ["Account Takeover", "Remote Code Execution"])
        self.assertTrue(all(len(x["hops"]) == 2 for x in chains))  # b->c alone is a suffix of a->b->c: not repeated
        (short,), _ = infer.find_chains(rows, {}, from_ref=b, outcome="remote")  # an explicit start shows it
        self.assertEqual((len(short["hops"]), short["hops"][0]["from"]), (1, b))

    def test_suffix_survives_when_the_longer_chain_fails_a_filter(self):
        """Regression: dedupe used to run before the filters, so a weak first hop hid its strong tail and returned nothing."""
        a, b, c = ep("a"), ep("b"), ep("c")
        rows = [step(a, b, 0.3), step(b, c, 0.9), done(c, 0.9)]
        nodes = {"outcome:account-takeover": outcome_node(severity=10)}
        self.assertEqual([len(x["hops"]) for x in infer.find_chains(rows, nodes)[0]], [2])  # unfiltered: the tail is hidden
        (tail,), _ = infer.find_chains(rows, nodes, min_confidence=0.5)  # 0.3x0.9x0.9=0.243 fails, 0.9x0.9=0.81 passes
        self.assertEqual((len(tail["hops"]), tail["hops"][0]["from"], tail["score"]), (1, b, 0.81))
        weak = [step(a, b, 0.3), step(b, c, 0.9, derivation="observed"), done(c, 0.9, derivation="observed")]
        (only,), _ = infer.find_chains(weak, nodes, include_inferred=False)  # the inferred a->b hop disqualifies the long chain
        self.assertEqual(only["hops"][0]["from"], b)

    def test_unusable_edges_are_ignored(self):
        a, b = ep("a"), ep("b")
        for bad in (step(a, b, review="rejected_by_human"), step(a, b, schema_violation="range:host"),
                    step(a, b, invalid_at=datetime(2026, 1, 1)), step(a, b, expired_at=datetime(2026, 1, 1))):
            self.assertEqual(infer.find_chains([bad], {}), ([], False))
        # a non-chain predicate between the same endpoints is never walked
        self.assertEqual(infer.find_chains([row(a, "serves", b), row(a, "ACCEPTS_PARAM", b)], {}), ([], False))
        self.assertEqual(len(infer.find_chains([step(a, b, review="confirmed_by_human")], {})[0]), 1)

    def test_filters(self):
        rows = [step(ep("a"), ep("b"), 0.6), done(ep("b"), 0.6)]
        found = lambda **kw: infer.find_chains(rows, NODES, **kw)[0]  # noqa: E731
        self.assertEqual(len(found()), 1)
        self.assertEqual(found(outcome="TAKEOVER")[0]["outcome"]["label"], "Account Takeover")
        self.assertEqual(found(outcome="rce"), [])
        self.assertEqual(found(min_confidence=0.32)[0]["score"], 0.324)
        self.assertEqual(found(min_confidence=0.33), [])  # compared with the chain score
        self.assertEqual(found(host="H.TEST")[0]["hosts"], ["h.test"])
        self.assertEqual(found(host="x.test"), [])
        self.assertEqual(found(include_inferred=False), [])
        self.assertEqual(found(from_ref=ep("b")), [])
        self.assertEqual(len(found(from_ref="/a")), 1)
        self.assertEqual(len(found(as_of=datetime(2026, 1, 1))), 1)  # edges with no valid_at are always live
        dated = [step(ep("a"), ep("b"), valid_at=datetime(2026, 11, 1))]
        self.assertEqual(infer.find_chains(dated, {}, as_of=datetime(2026, 10, 1))[0], [])
        self.assertEqual(len(infer.find_chains(dated, {}, as_of=datetime(2026, 11, 2))[0]), 1)

    def test_proven_hops_and_derivation(self):
        a, b, c = ep("a"), ep("b"), ep("c")
        rows = [step(a, b, 0.9, derivation="observed"), step(b, c, 0.95, review="confirmed_by_human"), done(c, 0.6)]
        (chain,), _ = infer.find_chains(rows, NODES)
        # Both hops are vouched for but the 0.6 COMPLETES outcome edge is still a guess: not proven, and NEXT says so.
        self.assertEqual((chain["proven"], chain["proven_hops"], chain["derivation"]), (False, 2, "mixed"))
        self.assertEqual(chain["completes"]["proven"], False)
        self.assertTrue(chain["next_step"].startswith("verify the outcome: replay the chain end to end and confirm it yields Account Takeover"), chain["next_step"])
        self.assertIn(f"relationship:{rows[2].id}", chain["next_step"])
        rows[2] = done(c, 0.6, review="confirmed_by_human")
        (chain,), _ = infer.find_chains(rows, NODES)
        self.assertEqual((chain["proven"], chain["completes"]["proven"]), (True, True))
        self.assertTrue(chain["next_step"].startswith("all hops and the outcome are proven"), chain["next_step"])
        rows[2] = done(c, 0.9, derivation="observed")
        (chain,), _ = infer.find_chains(rows, NODES)
        self.assertEqual((chain["derivation"], chain["score"]), ("observed", round(0.9 * 0.95 * 0.9 * 0.9, 3)))
        self.assertEqual(infer.find_chains(rows, NODES, include_inferred=False)[0][0]["chain_id"], chain["chain_id"])
        (chain,), _ = infer.find_chains([step(a, b, 0.5, derivation="inferred")], {})
        self.assertEqual((chain["proven"], chain["proven_hops"], chain["derivation"]), (False, 0, "inferred"))

    def test_chain_id_is_a_stable_hash_of_the_ordered_edge_ids(self):
        import hashlib
        a, b = ep("a"), ep("b")
        r1, r2 = step(a, b), done(b)
        (chain,), _ = infer.find_chains([r2, r1], NODES)
        self.assertEqual(chain["chain_id"], "c_" + hashlib.sha1(f"{r1.id}|{r2.id}".encode()).hexdigest()[:10])
        (again,), _ = infer.find_chains([r1, r2], NODES)
        self.assertEqual(again["chain_id"], chain["chain_id"])  # input order does not matter

    def test_hop_premises_expand_because_ids(self):
        a, b = ep("a"), ep("b")
        leak = row(a, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid", 0.85, derivation="observed", props={"input": "username", "leaks": "uuid"})
        hop = step(a, b, because=[leak.id, "rel_gone"])
        (chain,), _ = infer.find_chains([hop, leak], {})
        self.assertEqual(chain["hops"][0]["premises"], [{"edge_id": leak.id, "derivation": "observed", "confidence": 0.85,
                                                         "fact": "GET h.test/a leaks uuid from input username"}])  # unknown id skipped

    def test_out_edge_cap_follows_25_strongest_and_marks_truncated(self):
        hub = ep("hub")
        rows = [step(hub, ep(f"leaf{i}")) for i in range(30)]
        chains, truncated = infer.find_chains(rows, {})
        self.assertEqual((len(chains), truncated), (25, True))  # 30 out-edges from one hub: only the 25 strongest are followed

    def test_limit_cuts_and_reports_truncation(self):
        rows = [step(ep(f"s{i}"), ep(f"t{i}")) for i in range(4)]
        chains, truncated = infer.find_chains(rows, {}, limit=3)
        self.assertEqual((len(chains), truncated), (3, True))


class RenderChainsTextTests(unittest.TestCase):
    """The compact grammar: line budget, step collapsing, overflow line."""

    def chains(self, n=1, hops=1):
        rows = []
        for i in range(n):
            names = [ep(f"c{i}_{j}") for j in range(hops + 1)]
            rows += [step(names[j], names[j + 1]) for j in range(hops)] + [done(names[-1])]
        return infer.find_chains(rows, NODES)[0]

    def test_empty(self):
        self.assertEqual(infer.render_chains_text([]), ("no attack chains found", False))

    def test_at_most_six_lines_per_chain_and_long_chains_collapse(self):
        (chain,) = self.chains(hops=5)
        text, truncated = infer.render_chains_text([chain])
        lines = text.splitlines()
        self.assertEqual(len(lines), 6)
        self.assertTrue(lines[0].startswith("CHAIN c_") and "proven 0/5" in lines[0])
        self.assertTrue(lines[4].startswith(" 4 ... +3 more steps"), lines[4])
        self.assertTrue(lines[5].startswith(" NEXT verify hop 1"))
        self.assertFalse(truncated)

    def test_budget_drops_whole_chains_and_says_how_to_narrow(self):
        chains = self.chains(n=30)
        text, truncated = infer.render_chains_text(chains, budget_chars=1500)
        kept = text.count("CHAIN c_")
        self.assertTrue(0 < kept < 30)
        self.assertTrue(truncated)
        self.assertTrue(text.endswith(f"...+{30 - kept} more; narrow with from_ref=/outcome=/min_confidence="), text[-120:])
        self.assertLessEqual(len(text.split("\n...+")[0]), 1500)
        text, _ = infer.render_chains_text(chains[:1], more=4)
        self.assertTrue(text.endswith("...+4 more; narrow with from_ref=/outcome=/min_confidence="))

    def test_first_chain_is_kept_even_over_budget(self):
        text, _ = infer.render_chains_text(self.chains(n=2), budget_chars=10)
        self.assertEqual(text.count("CHAIN c_"), 1)



if __name__ == "__main__":
    unittest.main()
