"""Hunt graph v5, slice S6: the query surface. Chains, typed filters, ontology, API/portal hardening, MCP and CLI.

DB-backed classes reuse the acme-demo chain from tests/test_graph_kg.py (ChainBase): lookup LEAKS uuid from
username -> confirm REQUIRES uuid -> SATISFIES -> ENABLES_CROSS_HOST_CHAIN -> COMPLETES 0-Click ATO. Every
assertion is an exact value. The MCP and CLI classes need no database.
"""

import importlib.util
import io
import json
import re
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from sqlalchemy import event

import mcp_server
from app import db
from app.models import TargetRelationship
from app.services import graph_ontology as ont
from app.services.recon_graph import create_learning_event, query_chains, query_graph
from tests import test_graph_kg as kg

LOOKUP, CONFIRM = kg.LOOKUP, kg.CONFIRM
LEAK_FACT = "GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username"
SATISFIES_FACT = ("uuid satisfies required param uuid of POST account.acme-demo.test/api/account/recover/confirm "
                  "(bypasses_guessability)")
HEADERS = {"X-Dev-Key": "test"}
CHAIN_PREDICATES = {"ENABLES_CROSS_HOST_CHAIN", "ENABLES_CHAIN_STEP", "SATISFIES_REQUIRED_PARAM", "COMPLETES_ATTACK_CHAIN"}


class ChainQueryTests(kg.ChainBase):
    """query_chains and the API chains mode on the real rebuilt acme graph."""

    def chains(self, **kw):
        return query_chains(self.program.id, **kw)

    def review(self, edge_key, outcome):
        """Record a human relation_review verdict on the persisted edge `edge_key` (src, rel, dst)."""
        row = self.edge(*edge_key)
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": outcome, "actor": "tester",
                                             "rationale": "replayed it", "subject_ref": f"relationship:{row.id}",
                                             "evidence_ref": edge_key[0]}, "human")
        self.rebuild()

    def test_api_chains_mode_returns_the_acme_chain_exactly(self):
        body = self.app.test_client().get(f"/api/v1/programs/{self.program.id}/graph?mode=chains", headers=HEADERS).get_json()
        self.assertEqual(body["count"], 1)
        (chain,) = body["chains"]
        self.assertEqual((chain["outcome"]["label"], chain["outcome"]["ref"], chain["outcome"]["severity"]),
                         ("0-Click ATO", "outcome:0-click-ato", 10))
        self.assertEqual(chain["technique"], "recovery_identifier_abuse")
        self.assertEqual(chain["hosts"], ["api.acme-demo.test", "account.acme-demo.test"])
        self.assertEqual((chain["cross_host"], chain["derivation"], chain["proven"], chain["proven_hops"]),
                         (True, "inferred", False, 0))
        self.assertEqual(chain["score"], 0.342)  # 0.57 (enables) x 0.60 (completes) x 10/10
        (hop,) = chain["hops"]
        self.assertEqual((hop["predicate"], hop["from"], hop["to"], hop["via_field"]),
                         ("ENABLES_CROSS_HOST_CHAIN", LOOKUP, CONFIRM, "uuid"))
        self.assertEqual([p["fact"] for p in hop["premises"]], [LEAK_FACT, SATISFIES_FACT])
        self.assertEqual([(p["derivation"], p["confidence"]) for p in hop["premises"]], [("observed", 0.85), ("inferred", 0.63)])
        satisfies_id = self.rel_id("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)
        self.assertIn(satisfies_id, chain["next_step"])
        self.assertEqual(chain["next_step"], "verify hop 1: replay the uuid returned by GET api.acme-demo.test/v2/profile/lookup into the uuid "
                         "param of POST account.acme-demo.test/api/account/recover/confirm, then record the verdict with "
                         f"bb_graph_record_learning relation_review relationship:{satisfies_id}")
        self.assertEqual(chain["completes"]["fact"], "POST account.acme-demo.test/api/account/recover/confirm completes attack chain "
                                                     "(recovery_identifier_abuse) -> 0-Click ATO")

    def test_compact_format_is_only_count_truncated_text_hint(self):
        client = self.app.test_client()
        url = f"/api/v1/programs/{self.program.id}/graph?mode=chains"
        full = client.get(url, headers=HEADERS).get_json()["chains"][0]
        compact = client.get(url + "&fmt=compact", headers=HEADERS).get_json()
        self.assertEqual(set(compact), {"count", "truncated", "text", "hint"})
        self.assertEqual((compact["count"], compact["truncated"]), (1, False))
        text = compact["text"]
        self.assertTrue(text.startswith("CHAIN c_"), text)
        self.assertIn("0-Click ATO (recovery_identifier_abuse)", text)
        self.assertIn("proven 0/1", text)
        self.assertIn("cross-host api.acme-demo.test>account.acme-demo.test", text)
        self.assertIn(LEAK_FACT + " [obs .85]", text)
        self.assertIn(SATISFIES_FACT + " [~inf .63]", text)
        self.assertIn("completes attack chain -> 0-Click ATO [~inf .60]", text)
        self.assertTrue(any(line.startswith(" NEXT ") for line in text.splitlines()))
        self.assertLess(len(text), 1200)
        self.assertLessEqual(len(text.splitlines()), 6)
        self.assertIn(full["chain_id"], text.splitlines()[0])
        self.rebuild()
        self.rebuild()
        again = client.get(url + "&fmt=compact", headers=HEADERS).get_json()
        self.assertEqual(again["text"], text)  # chain_id (hash of deterministic edge ids) is stable across rebuilds

    def test_chain_filters(self):
        self.assertEqual(len(self.chains(outcome="ato")["chains"]), 1)
        self.assertEqual(self.chains(outcome="ATO")["count"], 1)  # case-insensitive
        self.assertEqual(self.chains(outcome="rce")["chains"], [])
        self.assertEqual(self.chains(min_confidence=0.3)["count"], 1)
        self.assertEqual(self.chains(min_confidence=0.5)["chains"], [])  # score 0.342 < 0.5
        self.assertEqual(self.chains(include_inferred=False)["chains"], [])
        self.assertEqual(self.chains(host="account.acme-demo.test")["count"], 1)
        self.assertEqual(self.chains(host="elsewhere.test")["chains"], [])
        self.assertEqual(self.chains(from_ref=LOOKUP)["count"], 1)
        self.assertEqual(self.chains(from_ref="v2/profile/lookup")["count"], 1)  # unique substring
        self.assertEqual(self.chains(from_ref=CONFIRM)["chains"], [])  # confirm has no outgoing ENABLES edge
        self.assertEqual(self.chains(max_depth=0)["chains"], [])
        self.assertEqual(self.chains(max_depth=1)["count"], 1)

    def test_as_of_is_world_time(self):
        self.assertEqual(self.chains(as_of="2026-10-31T00:00:00Z")["chains"], [])
        self.assertEqual(self.chains(as_of="2026-11-01T10:02:00Z")["chains"], [])  # leak known, confirm pair (10:05) not yet
        self.assertEqual(self.chains(as_of="2026-11-02T00:00:00Z")["count"], 1)

    def test_bad_arguments_raise_value_error(self):
        for bad in ({"as_of": "yesterday"}, {"min_confidence": "x"}, {"min_confidence": "nan"}, {"max_depth": "deep"}, {"limit": "x"}, {"fmt": "xml"}):
            with self.assertRaises(ValueError, msg=bad):
                self.chains(**bad)

    def test_rejected_satisfies_edge_removes_the_chain_but_keeps_the_row(self):
        key = ("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)
        self.review(key, "incorrect")
        self.assertEqual(self.chains()["chains"], [])
        row = self.edge(*key)
        self.assertEqual(row.details["review_status"], "rejected_by_human")
        self.assertIsNone(row.invalid_at)  # the verdict is stored, the row is not retired
        self.assertEqual(self.chains(fmt="compact")["text"], "no attack chains found")

    def test_confirmed_enables_hop_is_proven_and_scores_at_095(self):
        self.review((LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM), "correct")
        (chain,) = self.chains()["chains"]
        # The hop is vouched for, but the chain is NOT proven: its COMPLETES outcome edge is still an inferred 0.60.
        self.assertEqual((chain["proven"], chain["proven_hops"], chain["derivation"]), (False, 1, "mixed"))
        self.assertTrue(chain["next_step"].startswith("verify the outcome"), chain["next_step"])
        self.assertEqual(chain["hops"][0]["confidence"], 0.95)
        self.assertEqual(chain["hops"][0]["review_status"], "confirmed_by_human")
        self.assertEqual(chain["score"], 0.57)  # 0.95 x 0.60 x 10/10
        self.assertEqual(self.chains(include_inferred=False)["chains"], [])  # COMPLETES is still an unproven edge
        self.assertIn("proven 1/1", self.chains(fmt="compact")["text"])
        self.assertIn("[~inf .95 ok]", self.chains(fmt="compact")["text"])

    def test_limit_and_budget_keep_the_single_chain(self):
        self.assertEqual((self.chains(limit=1)["count"], self.chains(limit=1)["total"]), (1, 1))
        tiny = self.chains(fmt="compact", budget_chars=1)  # clamped to 500, and the first chain is always kept
        self.assertEqual((tiny["count"], tiny["truncated"]), (1, False))
        self.assertTrue(tiny["text"].startswith("CHAIN c_"))


class QueryFilterTests(kg.ChainBase):
    """query_graph predicate / derivation / confidence / typed_only / time filters."""

    def ids(self, **kw):
        return sorted(e["id"] for e in query_graph(self.program.id, LOOKUP, depth=1, direction="both", **kw)["edges"])

    def test_predicate_is_case_insensitive_and_takes_a_list(self):
        upper = self.ids(predicate="LEAKS_FIELD_FROM_INPUT")
        self.assertEqual(upper, [self.rel_id(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")])
        self.assertEqual(self.ids(predicate="leaks_field_from_input"), upper)
        self.assertEqual(self.ids(relation="Leaks_Field_From_Input"), upper)  # the legacy `relation` alias resolves the same way
        both = self.ids(predicate="leaks_field_from_input,ENABLES_CROSS_HOST_CHAIN")
        self.assertEqual(both, sorted(upper + [self.rel_id(LOOKUP, "ENABLES_CROSS_HOST_CHAIN", CONFIRM)]))
        self.assertEqual(self.ids(predicate="serves"), [self.rel_id("host:api.acme-demo.test", "serves", LOOKUP)])  # lower-case legacy name

    def test_derivation_and_min_confidence(self):
        edges = query_graph(self.program.id, CONFIRM, depth=2, direction="both", derivation="inferred")["edges"]
        self.assertTrue(edges)
        self.assertEqual({e["assertion"] for e in edges}, {"inferred"})
        observed = query_graph(self.program.id, LOOKUP, depth=2, direction="both", derivation="observed", min_confidence=0.8)["edges"]
        self.assertIn(self.rel_id(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid"), {e["id"] for e in observed})
        self.assertTrue(all(e["assertion"] == "observed" and e["confidence"] >= 0.8 for e in observed))
        satisfies = self.rel_id("data_field:uuid", "SATISFIES_REQUIRED_PARAM", CONFIRM)
        at = lambda floor: {e["id"] for e in query_graph(self.program.id, CONFIRM, depth=2, direction="both", min_confidence=floor)["edges"]}  # noqa: E731
        self.assertIn(satisfies, at(0.63))  # the edge is exactly 0.63
        self.assertNotIn(satisfies, at(0.64))
        with self.assertRaises(ValueError):
            query_graph(self.program.id, LOOKUP, min_confidence="high")
        with self.assertRaises(ValueError):  # nan compares False with everything and used to pass every edge
            query_graph(self.program.id, LOOKUP, min_confidence="nan")

    def test_typed_only_drops_wiki_links(self):
        host = "host:api.acme-demo.test"
        everything = query_graph(self.program.id, host, depth=2, direction="both")["edges"]
        typed = query_graph(self.program.id, host, depth=2, direction="both", typed_only=True)["edges"]
        self.assertIn("contains", {e["relation"] for e in everything})
        self.assertTrue(typed)
        self.assertTrue(all(ont.is_semantic(e["relation"]) for e in typed))
        self.assertNotIn("contains", {e["relation"] for e in typed})

    def test_every_edge_carries_the_typed_view_and_text_shows_props(self):
        result = query_graph(self.program.id, LOOKUP, depth=1, direction="out", predicate="LEAKS_FIELD_FROM_INPUT")
        (edge,) = result["edges"]
        self.assertEqual(edge["fact"], LEAK_FACT)
        self.assertEqual(edge["props"], {"input": "username", "leaks": "uuid", "response_path": "$.uuid", "shape": "uuid",
                                         "status": 200, "auth": "none"})
        self.assertEqual((edge["confidence"], edge["predicate"], edge["valid_at"]), (0.85, "LEAKS_FIELD_FROM_INPUT", "2026-11-01T10:00:00"))
        self.assertEqual(result["text"], f"{LOOKUP} -LEAKS_FIELD_FROM_INPUT{{auth=none,input=username,leaks=uuid,response_path=$.uuid,"
                                         f"shape=uuid,status=200}}-> data_field:uuid [obs .85]")
        for e in query_graph(self.program.id, "program:acme", depth=2, direction="both")["edges"]:
            for key in ("fact", "props", "confidence", "valid_at", "predicate", "derivation"):
                self.assertIn(key, e)

    def test_lineage_never_walks_chain_facts(self):
        result = query_graph(self.program.id, "outcome:0-click-ato", direction="lineage")
        relations = {e["relation"] for e in result["edges"]}
        self.assertTrue(result["edges"])
        self.assertFalse(relations & CHAIN_PREDICATES, relations)
        self.assertTrue(result["edges"][0]["source_ref"].startswith("program:"), result["text"])
        self.assertEqual(result["edges"][-1]["target_ref"], "outcome:0-click-ato")

    def test_tombstone_is_hidden_by_default_and_shown_by_include_invalid_or_as_of(self):
        db.session.delete(self.a1)
        db.session.commit()
        self.rebuild()
        leak = self.edge(LOOKUP, "LEAKS_FIELD_FROM_INPUT", "data_field:uuid")
        self.assertIsNotNone(leak.invalid_at)
        self.assertNotIn(leak.id, self.ids(predicate="LEAKS_FIELD_FROM_INPUT"))
        self.assertIn(leak.id, self.ids(predicate="LEAKS_FIELD_FROM_INPUT", include_invalid=True))
        before = (leak.invalid_at - timedelta(seconds=1)).isoformat()
        self.assertIn(leak.id, self.ids(predicate="LEAKS_FIELD_FROM_INPUT", as_of=before))  # still valid at that instant
        self.assertNotIn(leak.id, self.ids(predicate="LEAKS_FIELD_FROM_INPUT", as_of=leak.invalid_at.isoformat()))
        self.assertEqual(query_chains(self.program.id)["chains"], [])
        self.assertEqual(query_chains(self.program.id, as_of=before)["count"], 1)  # the chain as it was before the retirement


class OntologyAndRouteTests(kg.ChainBase):
    """Ontology endpoint, API and portal hardening, portal kind filter."""

    HYPOTHESIS = False

    def client(self):
        return self.app.test_client()

    def portal(self):
        client = self.client()
        with client.session_transaction() as session:
            session["authenticated"] = True
        return client

    def test_ontology_endpoint_lists_the_registry(self):
        body = self.client().get(f"/api/v1/programs/{self.program.id}/graph/ontology", headers=HEADERS).get_json()
        (leaks,) = [p for p in body["predicates"] if p["name"] == "LEAKS_FIELD_FROM_INPUT"]
        self.assertEqual((leaks["domain"], leaks["range"]), (["endpoint"], ["data_field"]))
        self.assertIn("input", leaks["props"])
        self.assertIn("leaks", leaks["props"])
        self.assertEqual(leaks["required"], ["input", "leaks"])
        self.assertEqual(body["field_classes"]["uuid"]["aliases"], ["uuid", "guid"])
        self.assertEqual(body["kinds"]["data_field"], "data_field")
        self.assertEqual(sorted(p["name"] for p in body["predicates"]), ont.registered_names())
        self.assertIn("recovery_identifier_abuse", [t["id"] for t in body["techniques"]])
        same = self.client().get(f"/api/v1/programs/{self.program.id}/graph?mode=ontology", headers=HEADERS).get_json()
        self.assertEqual(same, body)
        json.dumps(body)  # plain JSON types only

    def test_bad_arguments_are_http_400_on_the_api_route(self):
        client = self.client()
        base = f"/api/v1/programs/{self.program.id}/graph"
        for query in ("depth=abc", "limit=x", "mode=bogus", "as_of=yesterday", "min_confidence=high", "min_confidence=nan", "mode=chains&min_confidence=nan", "mode=chains&max_depth=deep",
                      "mode=chains&limit=x", "mode=chains&fmt=xml", "mode=ontology&depth=abc"):
            response = client.get(f"{base}?ref={LOOKUP}&{query}", headers=HEADERS)
            self.assertEqual(response.status_code, 400, query)
            self.assertIn("error", response.get_json(), query)
        self.assertEqual(client.get(f"{base}?ref={LOOKUP}&depth=2&limit=5", headers=HEADERS).status_code, 200)

    def test_bad_arguments_are_http_400_on_the_portal_route(self):
        client = self.portal()
        base = f"/programs/{self.program.id}/graph/view"
        for query in ("depth=abc", "limit=x", "mode=bogus", "as_of=yesterday", "min_confidence=high", "mode=chains&max_depth=deep"):
            response = client.get(f"{base}?{query}")
            self.assertEqual(response.status_code, 400, query)
            self.assertIn("error", response.get_json(), query)

    def test_portal_modes_and_filters(self):
        client = self.portal()
        base = f"/programs/{self.program.id}/graph/view"
        chains = client.get(f"{base}?mode=chains").get_json()
        self.assertEqual(chains["count"], 1)
        self.assertEqual(chains["chains"][0]["outcome"]["label"], "Account Takeover")  # no hypothesis: technique default
        self.assertEqual(client.get(f"{base}?mode=ontology").get_json(), ont.ontology_dict())
        typed = client.get(f"{base}?ref={LOOKUP}&depth=1&predicate=leaks_field_from_input").get_json()
        self.assertEqual([e["relation"] for e in typed["edges"]], ["LEAKS_FIELD_FROM_INPUT"])
        self.assertEqual(typed["summary"]["edges"], TargetRelationship.query.filter_by(program_id=self.program.id, invalid_at=None).count())

    def test_portal_kind_filter_loads_only_the_entities_it_shows(self):
        statements = []

        def record(conn, cursor, statement, parameters, context, executemany):
            statements.append(" ".join(statement.split()))

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            body = self.portal().get(f"/programs/{self.program.id}/graph/view?kind=host").get_json()
        finally:
            event.remove(db.engine, "before_cursor_execute", record)
        self.assertEqual(body["kind_filter"], "host")
        shown = {n["ref"] for n in body["nodes"]}
        self.assertIn("host:api.acme-demo.test", shown)
        self.assertIn("host:account.acme-demo.test", shown)
        entity_reads = [s for s in statements if s.startswith("SELECT target_entities.id")]
        self.assertTrue(entity_reads)
        for statement in entity_reads:  # every full-row entity read is narrowed by kind, ids or LIMIT: never the whole program
            self.assertTrue("target_entities.kind = ?" in statement or "target_entities.id IN" in statement or "LIMIT" in statement, statement)
        self.assertTrue(any("target_entities.id IN" in s for s in entity_reads))


GRAPH_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "program-graph.js"


def run_node(script: str, payload) -> object:
    """Run `script` in node with the graph UI loaded (`ui` = window.HuntGraphUI) and JSON `payload` (`input`); returns its JSON output.

    The UI file is a browser IIFE that only touches `window` when loaded, so a bare `window = {}` is enough
    to load it and read its pure helpers. Output must be printed as JSON by the script.
    """
    prelude = f"globalThis.window = {{}}; require({json.dumps(str(GRAPH_JS))}); const ui = window.HuntGraphUI; const input = JSON.parse(process.argv[1]);"
    done = subprocess.run(["node", "-e", prelude + script, json.dumps(payload)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "node is required for the UI helper tests")
class GraphUiTests(kg.ChainBase):
    """Slice S7: the portal page ships the controls, the portal chains view equals the API, and the edge styles are exact."""

    def portal(self):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["authenticated"] = True
        return client

    def test_detail_page_has_the_graph_controls_legend_and_no_dead_svg_css(self):
        html = self.portal().get(f"/programs/{self.program.id}").get_data(as_text=True)
        start = html.index('id="program-hunt-graph"')
        section = html[start:html.index("</section>", html.index('id="hunt-learning-form"'))]
        for control in ("hunt-graph-chains", "hunt-graph-chains-panel", "hunt-graph-chains-list", "hunt-graph-derivation",
                        "hunt-graph-minconf", "hunt-graph-typed", "hunt-graph-history", "hunt-graph-edge-details", "hunt-graph-edge-body"):
            self.assertEqual(section.count(f'id="{control}"'), 1, control)
        legend = section[section.index('id="hunt-graph-style-legend"'):section.index("</ul>", section.index('id="hunt-graph-style-legend"'))]
        for word in ("inferred", "observed", "human-asserted", "rejected"):
            self.assertIn(word, legend)
        self.assertEqual(re.findall(r'<option value="([a-z]*)">', section[section.index('id="hunt-graph-derivation"'):section.index('id="hunt-graph-minconf"')]),
                         ["", "observed", "inferred", "human", "structural"])
        self.assertNotIn(".graph-edge.inferred", html)
        self.assertNotIn(".graph-edge", html)
        self.assertIn(".hunt-line.inferred { border-top:2px dashed #f4b400; }", html)

    def test_portal_chains_view_is_the_api_chain(self):
        api = self.app.test_client().get(f"/api/v1/programs/{self.program.id}/graph?mode=chains", headers=HEADERS).get_json()
        portal = self.portal().get(f"/programs/{self.program.id}/graph/view?mode=chains").get_json()
        self.assertEqual(portal, api)
        (chain,) = portal["chains"]
        self.assertEqual((chain["score"], chain["outcome"]["label"], chain["cross_host"]), (0.342, "0-Click ATO", True))

    def test_edge_styles_on_the_real_acme_edges(self):
        """Feed the real portal payload (edges around the lookup endpoint + the ontology families) to edgeStyle in node."""
        client = self.portal()
        base = f"/programs/{self.program.id}/graph/view"
        edges = client.get(f"{base}?ref={LOOKUP}&depth=2&limit=300").get_json()["edges"]
        families = {p["name"]: p["family"] for p in client.get(f"{base}?mode=ontology").get_json()["predicates"]}
        out = run_node("""
          const rows = input.edges.map(e => [e.predicate, e.derivation, e.confidence, ui.edgeStyle(e, {families: input.families}),
                                             ui.edgeStyle(e, {families: input.families, typedOnly: true}).hidden]);
          console.log(JSON.stringify(rows));""", {"edges": edges, "families": families})
        by = {}
        for predicate, derivation, confidence, style, hidden_typed in out:
            by.setdefault(predicate, []).append((derivation, confidence, style, hidden_typed))
        (derivation, confidence, style, hidden_typed), = by["LEAKS_FIELD_FROM_INPUT"]
        self.assertEqual((derivation, confidence, style["kind"], style["dash"], style["color"], hidden_typed),
                         ("observed", 0.85, "observed", None, "rgba(170,190,230,.85)", False))
        for predicate, conf in (("ENABLES_CROSS_HOST_CHAIN", 0.57), ("COMPLETES_ATTACK_CHAIN", 0.6)):
            (derivation, confidence, style, hidden_typed), = by[predicate]
            self.assertEqual((derivation, confidence, style["kind"], style["dash"], style["color"], style["width"], hidden_typed),
                             ("inferred", conf, "inferred", [7, 5], "#f4b400", 1.2 + 2 * conf, False))
        self.assertEqual([(s["kind"], s["dash"], h) for _d, _c, s, h in by["contains"]][:1], [("structural", [2, 5], True)])
        self.assertEqual({(s["kind"], h) for _d, _c, s, h in by["contains"]}, {("structural", True)})  # typed-only hides every navigation edge

    def test_style_rules_rejected_confirmed_human_invalidated_and_overlay_fallback(self):
        out = run_node("""
          const E = (over) => ({predicate: 'SATISFIES_REQUIRED_PARAM', derivation: 'inferred', confidence: 0.63, details: {}, ...over});
          const s = ui.edgeStyle, f = {contains: 'structural', supports: 'provenance'};
          const dashed = ui.edgeStyle(E({}));
          console.log(JSON.stringify({
            rejected: s(E({details: {review_status: 'rejected_by_human'}})),
            rejectedShown: s(E({details: {review_status: 'rejected_by_human'}}), {showRejected: true}),
            confirmed: s(E({details: {review_status: 'confirmed_by_human'}})),
            human: s(E({derivation: 'human', confidence: 0.95})),
            retired: s(E({invalid_at: '2026-11-02T00:00:00'})),
            provenance: s({predicate: 'supports', derivation: 'observed', details: {}}, {families: f}),
            noConfidence: s(E({confidence: null})),
            legacyStructural: s({relation: 'zzz', assertion: 'structural', details: {}}, {typedOnly: true}),
            overlayOn: ui.webglAttrs(dashed, true), overlayOff: ui.webglAttrs(dashed, false), solidStaysInWebgl: ui.webglAttrs(s(E({derivation: 'observed'})), true),
            cap: ui.OVERLAY_CAP, hit: [ui.distToSegment(5, 3, 0, 0, 10, 0), ui.distToSegment(-4, 3, 0, 0, 10, 0), ui.distToSegment(1, 1, 2, 2, 2, 2)]}));""", {})
        self.assertEqual(out["rejected"]["hidden"], True)
        self.assertEqual((out["rejectedShown"]["hidden"], out["rejectedShown"]["kind"]), (False, "rejected"))
        self.assertEqual((out["confirmed"]["kind"], out["confirmed"]["dash"], out["confirmed"]["color"]), ("confirmed", None, "#f4b400"))
        self.assertEqual((out["human"]["kind"], out["human"]["dash"], out["human"]["color"]), ("human", None, "#2ecc71"))
        self.assertEqual((out["retired"]["kind"], out["retired"]["dash"]), ("invalidated", [3, 4]))
        self.assertEqual((out["provenance"]["kind"], out["provenance"]["dash"]), ("structural", [2, 5]))
        self.assertEqual(out["noConfidence"]["width"], 1.2 + 2 * 0.5)
        self.assertEqual(out["legacyStructural"]["hidden"], True)
        self.assertEqual(out["overlayOn"], {"hidden": True, "color": "#f4b400", "size": 1.2 + 2 * 0.63, "overlay": True})
        self.assertEqual(out["overlayOff"], {"hidden": False, "color": "#f4b400", "size": 1.2 + 2 * 0.63, "overlay": False})
        self.assertFalse(out["solidStaysInWebgl"]["hidden"] or out["solidStaysInWebgl"]["overlay"])
        self.assertEqual(out["cap"], 2000)
        self.assertEqual(out["hit"], [3, 5, 1.4142135623730951])

    def test_chain_steps_text_fallback_lists_leak_satisfy_enable_complete_in_order(self):
        (chain,) = self.app.test_client().get(f"/api/v1/programs/{self.program.id}/graph?mode=chains", headers=HEADERS).get_json()["chains"]
        steps = run_node("console.log(JSON.stringify(ui.chainSteps(input)))", chain)
        self.assertEqual(steps, [f"{LEAK_FACT} [obs 0.85]", f"{SATISFIES_FACT} [~inf 0.63]",
                                 f"GET api.acme-demo.test/v2/profile/lookup enables POST account.acme-demo.test/api/account/recover/confirm "
                                 f"across hosts api.acme-demo.test -> account.acme-demo.test via uuid [~inf 0.57]",
                                 "POST account.acme-demo.test/api/account/recover/confirm completes attack chain (recovery_identifier_abuse) -> 0-Click ATO [~inf 0.60]"])


class HumanTypedEdgeTests(kg.ChainBase):
    """A typed human edge through the MCP handler -> API -> create_learning_event."""

    def args(self, **over):
        """The bb_graph_record_learning arguments for a typed SATISFIES_REQUIRED_PARAM correction (code -> lookup)."""
        anchor = self.rows(relation="contains")[0]
        args = {"program_id": self.program.id, "event_type": "relation_review", "actor": "tester", "outcome": "corrected",
                "rationale": "replayed: the code field also unlocks lookup", "subject_ref": f"relationship:{anchor.id}",
                "evidence_ref": "data_field:code", "corrected_source_ref": "data_field:code",
                "corrected_relation": "SATISFIES_REQUIRED_PARAM", "corrected_target_ref": LOOKUP,
                "corrected_props": {"target": "GET api.acme-demo.test/v2/profile/lookup", "target_param": "code",
                                    "impact": "bypasses_authentication"}}
        args.update(over)
        return args

    def call(self, **over):
        """The portal path: a HUMAN records the correction (only humans may assert durable edges). Returns (status, json)."""
        try:
            event = create_learning_event(self.program, {k: v for k, v in self.args(**over).items() if k != "program_id"}, "human")
        except ValueError as exc:
            return 400, {"error": str(exc)}
        return 201, {"event": event.to_dict()}

    def call_as_agent(self, **over):
        """bb_graph_record_learning through the real MCP handler -> agent-only API route; returns (status, json)."""
        client = self.app.test_client()
        seen = {}

        def post(path, payload):
            response = client.post(f"/api/v1{path}", json=payload, headers=HEADERS)
            seen["status"], seen["body"] = response.status_code, response.get_json()
            return seen["body"]

        with mock.patch.object(mcp_server, "api_post", post):
            mcp_server.dispatch("bb_graph_record_learning", self.args(**over))
        return seen["status"], seen["body"]

    def test_agent_cannot_assert_a_durable_human_edge_through_mcp(self):
        status, body = self.call_as_agent()
        self.assertEqual(status, 400)
        self.assertIn("needs a human actor", body["error"])
        self.assertEqual(self.rows(source_ref="data_field:code", relation="SATISFIES_REQUIRED_PARAM"), [])

    def test_corrected_satisfies_edge_is_human_renders_and_survives_two_rebuilds(self):
        status, _ = self.call()
        self.assertEqual(status, 201)
        key = ("data_field:code", "SATISFIES_REQUIRED_PARAM", LOOKUP)
        for _ in range(3):
            row = self.edge(*key)
            self.assertEqual((row.assertion, row.confidence_score), ("human", 0.95))
            self.assertIsNone(row.invalid_at)
            self.assertEqual(row.to_dict()["fact"], "code satisfies required param code of GET api.acme-demo.test/v2/profile/lookup (bypasses_authentication)")
            self.assertEqual(row.props["impact"], "bypasses_authentication")
            self.rebuild()
        self.assertIn(row.id, {e["id"] for e in query_graph(self.program.id, LOOKUP, direction="in", predicate="satisfies_required_param",
                                                             derivation="human")["edges"]})

    def test_missing_required_prop_is_refused_with_the_reason(self):
        status, body = self.call(corrected_props={"target": "GET x", "impact": "bypasses_authentication"})
        self.assertEqual(status, 400)
        self.assertIn("missing_prop:target_param", body["error"])
        self.assertEqual(self.rows(source_ref="data_field:code", relation="SATISFIES_REQUIRED_PARAM"), [])


class McpSchemaTests(unittest.TestCase):
    """bb_graph_query / bb_graph_record_learning schema and request forwarding (no DB)."""

    def tool(self, name):
        (tool,) = [t for t in mcp_server.TOOLS if t["name"] == name]
        return tool

    def test_graph_query_schema(self):
        props = self.tool("bb_graph_query")["inputSchema"]["properties"]
        self.assertEqual(props["mode"]["enum"], ["neighbors", "chains", "ontology"])
        self.assertEqual(props["min_confidence"]["type"], "number")
        self.assertEqual(props["typed_only"]["type"], "boolean")
        self.assertEqual(props["include_invalid"]["type"], "boolean")
        self.assertEqual(props["fmt"]["enum"], ["compact", "full"])
        for name in ("predicate", "derivation", "as_of", "outcome", "host", "from_ref", "max_depth", "budget_chars", "limit"):
            self.assertIn(name, props)
        self.assertEqual(self.tool("bb_graph_query")["inputSchema"]["required"], ["program_id"])

    def test_description_leads_with_chains_and_every_quoted_predicate_is_registered(self):
        description = self.tool("bb_graph_query")["description"]
        self.assertIn("START WITH mode=chains", description)
        self.assertIn("dashed amber", description)
        self.assertIn("replay the cited HTTP pair", description)
        quoted = re.findall(r"`([A-Za-z_]+)`", description)
        self.assertGreaterEqual(len(quoted), 10)
        for name in quoted:
            self.assertEqual(ont.canonical_predicate(name), name, name)

    def test_record_learning_schema_and_queue_descriptions(self):
        props = self.tool("bb_graph_record_learning")["inputSchema"]["properties"]
        self.assertEqual(props["corrected_props"]["type"], "object")
        self.assertIn("REGISTERED predicate", props["corrected_relation"]["description"])
        self.assertIn("expected", self.tool("bb_graph_unlinked_nodes")["description"])
        self.assertIn("schema_violation", self.tool("bb_graph_review_queue")["description"])
        self.assertEqual(len({t["name"] for t in mcp_server.TOOLS}), len(mcp_server.TOOLS))  # no duplicate tool names

    def forwarded(self, args):
        with mock.patch.object(mcp_server, "api_get", return_value={}) as get:
            mcp_server.dispatch("bb_graph_query", dict(args))
        (call,) = get.call_args_list
        return call.args[0]

    def test_handler_forwards_new_args(self):
        self.assertEqual(self.forwarded({"program_id": 7, "mode": "chains", "fmt": "compact"}), "/programs/7/graph?mode=chains&fmt=compact")
        self.assertEqual(self.forwarded({"program_id": 7, "mode": "chains"}), "/programs/7/graph?mode=chains&fmt=compact")  # agent default
        self.assertEqual(self.forwarded({"program_id": 7, "mode": "chains", "fmt": "full"}), "/programs/7/graph?mode=chains&fmt=full")
        self.assertEqual(self.forwarded({"program_id": 7, "mode": "ontology"}), "/programs/7/graph?mode=ontology")
        self.assertEqual(self.forwarded({"program_id": 7, "ref": "host:a", "typed_only": True, "min_confidence": 0.5, "predicate": "BACKS"}),
                         "/programs/7/graph?ref=host%3Aa&typed_only=True&min_confidence=0.5&predicate=BACKS")
        self.assertEqual(self.forwarded({"program_id": 7, "mode": "chains", "include_inferred": False}),
                         "/programs/7/graph?mode=chains&include_inferred=False&fmt=compact")


class McpEndToEndTests(kg.ChainBase):
    """bb_graph_query through the real Flask API."""

    def call(self, **args):
        client = self.app.test_client()
        get = lambda path: client.get(f"/api/v1{path}", headers=HEADERS).get_json()  # noqa: E731
        with mock.patch.object(mcp_server, "api_get", get):
            return mcp_server.dispatch("bb_graph_query", {"program_id": self.program.id, **args})

    def test_chains_default_to_compact_text_and_ontology_matches_the_api(self):
        compact = self.call(mode="chains")
        self.assertEqual(set(compact), {"count", "truncated", "text", "hint"})
        self.assertIn("0-Click ATO", compact["text"])
        self.assertEqual(self.call(mode="chains", fmt="full")["chains"][0]["chain_id"], compact["text"].split()[1])
        self.assertEqual(self.call(mode="ontology"), ont.ontology_dict())
        (leaks,) = [p for p in self.call(mode="ontology")["predicates"] if p["name"] == "LEAKS_FIELD_FROM_INPUT"]
        self.assertEqual(leaks["range"], ["data_field"])
        neighbours = self.call(ref=LOOKUP, direction="out", predicate="leaks_field_from_input", min_confidence=0.8)
        self.assertEqual([e["relation"] for e in neighbours["edges"]], ["LEAKS_FIELD_FROM_INPUT"])


CLI_PATH = Path(__file__).parents[1] / ".opencode/skills/bb-huge/scripts/bb.py"
_SPEC = importlib.util.spec_from_file_location("bb_cli_hunt_graph", CLI_PATH)
bb = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bb)


class HuntGraphCliTests(unittest.TestCase):
    """`bb hunt-graph` with req() replaced: the path it requests and what it prints."""

    def run_cli(self, argv, response):
        calls, out = [], io.StringIO()

        def req(method, path, body=None):
            calls.append((method, path))
            return response

        with mock.patch.object(bb, "req", req), mock.patch.object(sys, "argv", ["bb", *argv]), redirect_stdout(out):
            code = bb.main()
        return code, out.getvalue(), calls

    def test_chains_plain_prints_the_text(self):
        code, out, calls = self.run_cli(["hunt-graph", "chains", "--program-id", "7"], {"count": 1, "text": "CHAIN c_abc score .34"})
        self.assertEqual((code, calls), (0, [("GET", "/programs/7/graph?mode=chains")]))
        self.assertEqual(out.strip(), "CHAIN c_abc score .34")

    def test_chains_json_and_filters(self):
        code, out, calls = self.run_cli(["hunt-graph", "chains", "--program", "7", "--outcome", "ato", "--min-confidence", "0.3",
                                         "--max-depth", "4", "--json"], {"count": 0, "chains": [], "text": "no attack chains found"})
        self.assertEqual(calls, [("GET", "/programs/7/graph?mode=chains&outcome=ato&min_confidence=0.3&max_depth=4")])
        envelope = json.loads(out)
        self.assertEqual((envelope["status"], envelope["data"]["count"]), ("ok", 0))

    def test_query_sends_filters_and_unknown_ref_exits_3(self):
        code, out, calls = self.run_cli(["hunt-graph", "query", "host:a", "--program-id", "7", "--predicate", "BACKS", "--depth", "2"],
                                        {"text": "host:a -BACKS-> host:b [~inf .55]"})
        self.assertEqual(calls, [("GET", "/programs/7/graph?ref=host%3Aa&predicate=BACKS&depth=2")])
        self.assertIn("-BACKS->", out)
        code, out, _ = self.run_cli(["hunt-graph", "query", "nope", "--program-id", "7", "--json"], {"error": "no node matches 'nope'"})
        self.assertEqual(code, 3)

    def test_ontology_prints_predicate_names(self):
        code, out, calls = self.run_cli(["hunt-graph", "ontology", "--program-id", "7"], ont.ontology_dict())
        self.assertEqual(calls, [("GET", "/programs/7/graph/ontology")])
        self.assertIn("LEAKS_FIELD_FROM_INPUT", out)
        self.assertIn("endpoint -> data_field  requires input,leaks", out)

    def test_capabilities_lists_hunt_graph(self):
        self.assertIn("hunt-graph", {c["name"] for c in bb.CAPABILITIES})
        code, out, _ = self.run_cli(["capabilities", "--json"], None)
        self.assertIn("hunt-graph", [c["name"] for c in json.loads(out)["data"]["commands"]])


if __name__ == "__main__":
    unittest.main()
