"""Hunt graph S8: edge cases run through the REAL rebuild/query code (DB-backed, one acme-demo fixture).

Each test states the concrete behaviour observed and asserted: an empty program, a pair file deleted
from disk, malformed JSON, a pair on a host that is not in the graph, two programs with identical field
names, refs at the 190-character cap, a unicode path, an interrupted rebuild, and a human assertion that
outlives its endpoint node. A green run proves these cases, not the absence of other bugs.
"""

import json
import os
from unittest import mock

from app import db
from app.models import Artifact, Asset, Endpoint, Identity, Program, TargetEntity, TargetRelationship
from app.services import recon_graph
from app.services.recon_graph import query_chains, query_graph
from tests.kg_fixture import (ACCOUNT_HOST, API_HOST, add_pair_artifact, confirm_pair, lookup_pair, seed_acme_demo,
                              seed_acme_pairs)
from tests.test_graph_kg import GraphKGBase

LOOKUP = f"endpoint:GET {API_HOST}/v2/profile/lookup"
CONFIRM = f"endpoint:POST {ACCOUNT_HOST}/api/account/recover/confirm"


def snapshot(program_id: int) -> set:
    """Every relationship row of a program as comparable tuples (id, key, assertion, invalid_at, details)."""
    return {(r.id, r.source_ref, r.relation, r.target_ref, r.assertion, r.invalid_at, json.dumps(r.details, sort_keys=True, default=str))
            for r in TargetRelationship.query.filter_by(program_id=program_id)}


class EdgeCaseTests(GraphKGBase):
    """Real-code edge cases; `self.program` is acme with the lookup/confirm endpoints seeded per test."""

    def test_empty_program_rebuilds_to_a_root_only_graph_without_chains(self):
        result = self.rebuild()
        self.assertEqual((result["nodes"], result["schema_violations"], result["adapter_errors"]), (1, 0, {}))
        self.assertEqual(result["edges"], 0)
        self.assertEqual(query_chains(self.program.id)["count"], 0)
        self.assertEqual(query_chains(self.program.id, fmt="compact")["count"], 0)

    def test_deleted_pair_file_retires_its_facts_and_names_the_reason(self):
        seed_acme_demo(self.program)
        pairs = seed_acme_pairs(self.program)
        self.rebuild()
        self.assertEqual(query_chains(self.program.id)["count"], 1)
        os.unlink(pairs.a1.path)  # the leak premise is gone from disk
        result = self.rebuild()
        self.assertEqual(result["ingest_stats"]["http_pairs_skipped_missing_file"], 1)
        node = TargetEntity.query.filter_by(program_id=self.program.id, kind="artifact", canonical_key=str(pairs.a1.id)).one()
        self.assertEqual(node.details["pair_skipped"], "missing_file")
        leak = TargetRelationship.query.filter_by(program_id=self.program.id, relation="LEAKS_FIELD_FROM_INPUT").one()
        self.assertIsNotNone(leak.invalid_at)  # tombstoned, not deleted
        self.assertEqual(query_chains(self.program.id)["count"], 0)  # the cascade removed the whole chain
        self.assertGreaterEqual(result["invalidated"], 4)  # leak + satisfies + enables + completes at least

    def test_malformed_json_response_keeps_request_facts_and_makes_no_leak(self):
        seed_acme_demo(self.program)
        add_pair_artifact(self.program, lookup_pair(response_body_text='{"uuid": "3f2b8c1e-9d4a-4e6b-8f10-2a7c5d9e0b14", '), "bad")
        result = self.rebuild()
        self.assertEqual(result["adapter_errors"], {})
        rels = {r.relation for r in TargetRelationship.query.filter_by(program_id=self.program.id)}
        self.assertIn("ACCEPTS_PARAM", rels)  # the request side still parsed
        self.assertNotIn("RETURNS_FIELD", rels)
        self.assertNotIn("LEAKS_FIELD_FROM_INPUT", rels)

    def test_pair_on_a_host_that_is_not_in_the_graph_is_skipped_and_counted(self):
        seed_acme_demo(self.program)
        stray = add_pair_artifact(self.program, lookup_pair(request_url="https://third-party.example.net/v2/profile/lookup?username=alice"))
        result = self.rebuild()
        self.assertEqual(result["ingest_stats"]["http_pairs_skipped_host_not_in_graph"], 1)
        node = TargetEntity.query.filter_by(program_id=self.program.id, kind="artifact", canonical_key=str(stray.id)).one()
        self.assertEqual(node.details["pair_skipped"], "host_not_in_graph")
        self.assertIsNone(TargetEntity.query.filter(TargetEntity.program_id == self.program.id,
                                                    TargetEntity.canonical_key.like("%third-party%")).first())
        self.assertFalse(TargetRelationship.query.filter_by(program_id=self.program.id, relation="LEAKS_FIELD_FROM_INPUT").count())

    def test_two_programs_with_the_same_field_names_never_share_nodes_or_edges(self):
        other = Program(name="acme-two", workspace_slug="acme-two", scope_in="acme.example")
        db.session.add(other)
        db.session.commit()
        for program in (self.program, other):
            seed_acme_demo(program)
            seed_acme_pairs(program)
        results = [recon_graph.rebuild_graph(p, merge_shared=False) for p in (self.program, other)]
        self.assertEqual(results[0]["edges"], results[1]["edges"])  # identical content, independent graphs
        for program in (self.program, other):
            refs = {e.canonical_key and f"{e.kind}:{e.canonical_key}" for e in TargetEntity.query.filter_by(program_id=program.id)}
            for rel in TargetRelationship.query.filter_by(program_id=program.id):
                for ref in (rel.source_ref, rel.target_ref):
                    self.assertIn(ref, refs | {f"program:{program.workspace_slug}"}, (program.id, ref))
        ids = [{r.id for r in TargetRelationship.query.filter_by(program_id=p.id)} for p in (self.program, other)]
        self.assertFalse(ids[0] & ids[1])  # edge ids embed the program id
        chains = [query_chains(p.id)["chains"] for p in (self.program, other)]
        self.assertEqual([len(c) for c in chains], [1, 1])
        self.assertNotEqual(chains[0][0]["chain_id"], chains[1][0]["chain_id"])
        self.assertEqual(chains[0][0]["score"], chains[1][0]["score"])

    def test_refs_at_and_over_the_190_char_cap_are_stable_and_chains_still_form(self):
        # `_ref` hashes a key once len("endpoint") + 1 + len(key) > 190; pick pads just under, at and over that boundary.
        base = len(f"POST {ACCOUNT_HOST}/api/account/recover/confirm/")
        boundary = 190 - len("endpoint:") - base
        for pad in (boundary - 1, boundary, boundary + 1, boundary + 120):
            for model in (Artifact, Endpoint, Identity, Asset):  # fresh fixture per pad (artifact files stay on disk, harmless)
                model.query.delete()
            TargetRelationship.query.delete()
            TargetEntity.query.delete()
            db.session.commit()
            seed_acme_demo(self.program)
            tail = ("seg-" * pad)[:pad]  # hyphenated words: a bare run of letters is (correctly) templated as an opaque token
            add_pair_artifact(self.program, lookup_pair(), f"lookup{pad}")
            add_pair_artifact(self.program, confirm_pair(request_url=f"https://{ACCOUNT_HOST}/api/account/recover/confirm/{tail}"), f"c{pad}")
            self.rebuild()
            first = snapshot(self.program.id)
            self.rebuild()
            refs = [e for e in TargetEntity.query.filter_by(program_id=self.program.id)]
            for rel in TargetRelationship.query.filter_by(program_id=self.program.id):
                self.assertLessEqual(len(rel.source_ref), 190, (pad, rel.source_ref))
                self.assertLessEqual(len(rel.target_ref), 190, (pad, rel.target_ref))
            long_eps = [e for e in refs if e.kind == "endpoint" and tail[:50] in e.canonical_key]
            self.assertEqual(len(long_eps), 1, pad)  # one node, no duplicate from truncation
            self.assertEqual({r[0] for r in first}, {r[0] for r in snapshot(self.program.id)}, pad)  # same ids after rebuild
            self.assertEqual(query_chains(self.program.id)["count"], 1, pad)

    def test_unicode_path_is_one_stable_endpoint_and_renders_in_the_fact(self):
        seed_acme_demo(self.program)
        add_pair_artifact(self.program, lookup_pair(request_url=f"https://{API_HOST}/v2/профиль/查找?username=alice"))
        self.rebuild()
        self.rebuild()
        endpoints = [e for e in TargetEntity.query.filter_by(program_id=self.program.id, kind="endpoint") if "查找" in e.canonical_key]
        self.assertEqual(len(endpoints), 1)
        self.assertEqual(endpoints[0].canonical_key, f"GET {API_HOST}/v2/профиль/查找")
        leak = [e for e in query_graph(self.program.id, f"endpoint:{endpoints[0].canonical_key}")["edges"]
                if e["predicate"] == "LEAKS_FIELD_FROM_INPUT"]
        self.assertEqual(len(leak), 1)
        self.assertEqual(leak[0]["fact"], f"GET {API_HOST}/v2/профиль/查找 leaks uuid from input username")

    def test_interrupted_rebuild_leaves_every_row_as_before(self):
        seed_acme_demo(self.program)
        seed_acme_pairs(self.program)
        self.rebuild()
        before = snapshot(self.program.id)
        entities_before = TargetEntity.query.filter_by(program_id=self.program.id).count()
        db.session.add(Identity(program_id=self.program.id, label="late"))  # changes the next build's content
        db.session.commit()
        real = recon_graph._persist_graph

        def persist_then_die(g, program):
            real(g, program)  # all deletes and inserts executed in the session...
            raise RuntimeError("killed before commit")  # ...but the process dies before the single commit

        with mock.patch.object(recon_graph, "_persist_graph", persist_then_die):
            with self.assertRaises(RuntimeError):
                self.rebuild()
        db.session.rollback()
        self.assertEqual(snapshot(self.program.id), before)
        self.assertEqual(TargetEntity.query.filter_by(program_id=self.program.id).count(), entities_before)
        self.rebuild()  # and the next build completes normally
        self.assertTrue(TargetEntity.query.filter_by(program_id=self.program.id, kind="identity", canonical_key=str(
            Identity.query.filter_by(label="late").one().id)).count())

    def test_human_assertion_survives_while_its_endpoint_node_is_absent(self):
        seeded = seed_acme_demo(self.program)
        self.rebuild()
        identity = f"identity:{seeded.attacker.id}"
        self.correct(identity, "EXERCISED", LOOKUP, props={"via": "coverage"}, evidence_ref=identity)
        human = TargetRelationship.query.filter_by(program_id=self.program.id, assertion="human").one()
        row = (human.id, human.source_ref, human.relation, human.target_ref, json.dumps(human.details, sort_keys=True, default=str))
        db.session.delete(seeded.lookup)  # the endpoint node disappears from the graph
        db.session.commit()
        self.rebuild()
        kept = TargetRelationship.query.filter_by(program_id=self.program.id, assertion="human").one()
        self.assertEqual((kept.id, kept.source_ref, kept.relation, kept.target_ref, json.dumps(kept.details, sort_keys=True, default=str)), row)
        self.assertEqual([e for e in query_graph(self.program.id, identity)["edges"] if e["predicate"] == "EXERCISED"], [])
        db.session.add(Endpoint(asset_id=seeded.api.id, method="GET", path="/v2/profile/lookup"))  # same ref returns
        db.session.commit()
        self.rebuild()
        back = [e for e in query_graph(self.program.id, identity)["edges"] if e["predicate"] == "EXERCISED"]
        self.assertEqual(len(back), 1)
        self.assertEqual((back[0]["derivation"], back[0]["confidence"], back[0]["props"]["via"]), ("human", 0.95, "coverage"))
        self.assertEqual(TargetRelationship.query.filter_by(program_id=self.program.id, assertion="human").count(), 1)
