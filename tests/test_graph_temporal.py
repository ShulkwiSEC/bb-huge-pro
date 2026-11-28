"""Hunt graph v5, slice S2: bi-temporal retire/reopen, review overlay, replay ordering, adapter seam, rebuild lock.

No built-in emitter produces temporal edges yet, so every test drives the seam with a registered test
predicate (`x_test_fact`, temporal) and a registered test adapter ("demo"). DB-backed, so a few seconds each.
"""

import json
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest import mock

from app import db
from app.models import Program, TargetEntity, TargetRelationship
from app.services import graph_ontology as ont
from app.services import recon_graph
from app.services.recon_graph import (create_learning_event, query_graph, rebuild_graph, register_adapter,
                                      relationship_review_queue, unlinked_node_queue, unregister_adapter)
from tests.test_graph_kg import GraphKGBase

A, B, C = "host:a.demo.test", "host:b.demo.test", "host:c.demo.test"
REL = "x_test_fact"
SOURCE_TIME = datetime(2026, 11, 1, 10, 0, 0)
T1, T2, T3, T4 = (datetime(2026, 11, d, 12, 0, 0) for d in (2, 3, 5, 7))


class TemporalBase(GraphKGBase):
    """Registers the test predicate + adapter; `self.emit` toggles whether the adapter asserts a -> b."""

    def setUp(self):
        super().setUp()
        ont.register_predicate(REL, domain=("*",), range=("*",), family="fact", temporal=True)
        self.addCleanup(ont.PREDICATES.pop, REL, None)
        self.emit, self.emit_valid_at = True, "2026-11-01T10:00:00Z"
        register_adapter("demo", self.demo)
        self.addCleanup(unregister_adapter, "demo")

    def demo(self, g, program, recon):
        """Test adapter: always creates the three hosts (so queries can start at them), asserts a -> b when `emit`."""
        for host in ("a.demo.test", "b.demo.test", "c.demo.test"):
            g.host(host, "demo")
        if self.emit:
            g.edge(A, REL, B, "observed", "portal:test:1", valid_at=self.emit_valid_at)

    @contextmanager
    def clock(self, now):
        """Freeze the graph clock for one rebuild (every valid_at default / tombstone stamp reads it once)."""
        with mock.patch.object(recon_graph, "_utcnow", return_value=now):
            yield

    def rebuild_at(self, now):
        with self.clock(now):
            return self.rebuild()

    def row(self, src=A, dst=B, rel=REL):
        """The single row for a key; fails if there is not exactly one (the unique key must hold)."""
        (row,) = self.rows(source_ref=src, relation=rel, target_ref=dst)
        return row

    def edge_texts(self, **kw):
        return query_graph(self.program.id, A, depth=1, **kw)["text"]


class RetireReopenTests(TemporalBase):
    def test_adapter_edge_carries_source_valid_at_and_extractor(self):
        self.rebuild_at(T1)
        row = self.row()
        self.assertEqual(row.valid_at, SOURCE_TIME)  # the adapter's own timestamp, not the build clock T1
        self.assertIsNone(row.invalid_at)
        self.assertIsNone(row.expired_at)
        self.assertEqual(row.details["extractor"], "adapter:demo")
        self.assertEqual(row.assertion, "observed")
        self.assertEqual(row.id, ont.edge_id(self.program.id, A, REL, B))

    def test_builtin_adapters_stamp_their_name(self):
        from tests.test_graph_kg import _write
        _write(self.recon / "liveness/live_hosts.jsonl", json.dumps({"identifier": "a.acme.example", "ips": ["1.2.3.4"], "live": True}) + "\n")
        self.rebuild()
        self.assertEqual(self.rows(relation="resolves_to")[0].details["extractor"], "adapter:files")

    def test_temporal_edge_without_adapter_time_gets_build_clock_then_keeps_it(self):
        self.emit_valid_at = None
        self.rebuild_at(T1)
        self.assertEqual(self.row().valid_at, T1)
        self.rebuild_at(T2)  # inherited from the prior row, NOT reset to the new build clock
        self.assertEqual(self.row().valid_at, T1)

    def test_rebuild_is_idempotent_for_ids_valid_at_counts_and_result(self):
        first = self.rebuild_at(T1)
        row = self.row()
        before = (row.id, row.valid_at, row.created_at is not None)
        second = self.rebuild_at(T2)
        third = self.rebuild_at(T2 + timedelta(days=1))
        self.assertEqual(first, second)
        self.assertEqual(second, third)
        self.assertEqual((first["invalidated"], first["schema_violations"], first["adapter_errors"]), (0, 0, {}))
        row = self.row()
        self.assertEqual((row.id, row.valid_at, row.created_at is not None), before)
        self.assertEqual(TargetRelationship.query.filter_by(program_id=self.program.id).count(), first["edges"])

    def test_vanished_temporal_edge_is_retired_not_deleted(self):
        self.rebuild_at(T1)
        original_id = self.row().id
        self.emit = False
        result = self.rebuild_at(T3)
        row = self.row()  # exactly one row for the key: the tombstone
        self.assertEqual((row.id, row.invalid_at, row.expired_at), (original_id, T3, T3))
        self.assertEqual(row.details["invalidated_reason"], "source_no_longer_supports")
        self.assertEqual(row.valid_at, SOURCE_TIME)  # world time of the fact is kept
        self.assertEqual(row.props, {})
        self.assertEqual(result["invalidated"], 1)
        self.assertEqual(result["edges"], self.rebuild_at(T3)["edges"])  # tombstones are history, not graph edges
        self.assertEqual(self.rebuild_at(T3)["invalidated"], 0)  # an existing tombstone is not retired twice
        self.assertEqual(self.row().expired_at, T3)

    def test_retired_edge_visibility_default_include_invalid_and_as_of(self):
        self.rebuild_at(T1)
        needle = f"{A} -{REL}-> {B}"
        self.assertIn(needle, self.edge_texts())
        self.emit = False
        self.rebuild_at(T3)
        self.assertNotIn(needle, self.edge_texts())  # default: live only
        self.assertIn(needle, self.edge_texts(include_invalid=True))
        self.assertIn(needle, self.edge_texts(as_of="2026-11-02T00:00:00Z"))  # after valid_at, before T3
        self.assertNotIn(needle, self.edge_texts(as_of="2026-10-31T23:59:59Z"))  # before valid_at
        self.assertNotIn(needle, self.edge_texts(as_of="2026-11-05T12:00:00Z"))  # exactly invalid_at: no longer valid
        self.assertNotIn(needle, self.edge_texts(as_of="2026-11-09T00:00:00Z"))  # after T3
        self.assertIn(needle, self.edge_texts(as_of=datetime(2026, 11, 1, 10, 0, 0)))  # exactly valid_at: valid
        with self.assertRaises(ValueError):
            query_graph(self.program.id, A, as_of="not-a-date")
        shown = next(e for e in query_graph(self.program.id, A, include_invalid=True)["edges"] if e["relation"] == REL)
        self.assertEqual((shown["invalid_at"], shown["expired_at"]), (T3.isoformat(), T3.isoformat()))

    def test_review_queue_and_unlinked_queue_ignore_tombstones(self):
        self.emit_valid_at = None

        def inferred(g, program, recon):
            """An inferred b -> c edge that exists only while `emit` (so it can be retired)."""
            if self.emit:
                g.edge(B, REL, C, "inferred", "portal:test:2", rule="t@1")
        register_adapter("inf", inferred)
        self.addCleanup(unregister_adapter, "inf")
        # an inferred edge needs review while live ...
        self.rebuild_at(T1)
        self.assertEqual([e["target_ref"] for e in relationship_review_queue(self.program.id)["edges"]], [C])
        linked_before = {n["ref"] for n in unlinked_node_queue(self.program.id, limit=200)["nodes"]}
        self.assertNotIn(C, linked_before)  # c is linked by the live semantic edge
        self.emit = False
        self.rebuild_at(T3)
        self.assertEqual(relationship_review_queue(self.program.id)["edges"], [])
        self.assertIn(C, {n["ref"] for n in unlinked_node_queue(self.program.id, limit=200)["nodes"]})  # tombstone is not linkage

    def test_reappearing_edge_reopens_the_same_row_with_history(self):
        self.rebuild_at(T1)
        original_id = self.row().id
        self.emit = False
        self.rebuild_at(T3)
        self.emit = True
        result = self.rebuild_at(T4)  # pre-fix design: IntegrityError, or a second row
        row = self.row()
        self.assertEqual((row.id, row.invalid_at, row.expired_at), (original_id, None, None))
        self.assertEqual(row.valid_at, SOURCE_TIME)
        self.assertEqual(row.details["history"], [{"invalid_at": T3.isoformat(), "expired_at": T3.isoformat(), "restored_at": T4.isoformat()}])
        self.assertNotIn("invalidated_reason", row.details)
        self.assertEqual(result["invalidated"], 0)
        self.assertIn(f"{A} -{REL}-> {B}", self.edge_texts())
        # flapping again appends a second entry and keeps the first
        self.emit = False
        self.rebuild_at(T4 + timedelta(days=1))
        self.emit = True
        self.rebuild_at(T4 + timedelta(days=2))
        self.assertEqual([h["invalid_at"] for h in self.row().details["history"]], [T3.isoformat(), (T4 + timedelta(days=1)).isoformat()])
        self.assertEqual(self.row().details["history"][0]["restored_at"], T4.isoformat())

    def test_tombstone_of_a_predicate_that_stopped_being_temporal_does_not_collide(self):
        """Skeptic pass: only currently-temporal predicates were scanned for tombstones, so flipping the
        registry flag left a tombstone that collided (uq_target_relationship) with the re-derived live row."""
        self.rebuild_at(T1)
        self.emit = False
        self.rebuild_at(T3)
        self.emit = True
        with mock.patch.dict(ont.PREDICATES[REL], {"temporal": False}):
            result = self.rebuild_at(T4)
        row = self.row()
        self.assertEqual((row.invalid_at, row.expired_at), (None, None))
        self.assertEqual(result["edges"], 4)

    def test_history_survives_ordinary_rebuilds_and_is_capped_at_ten(self):
        self.rebuild_at(T1)
        for day in range(12):  # 12 retire/reopen cycles
            self.emit = False
            self.rebuild_at(T2 + timedelta(days=2 * day))
            self.emit = True
            self.rebuild_at(T2 + timedelta(days=2 * day + 1))
        history = self.row().details["history"]
        self.assertEqual(len(history), 10)
        self.assertEqual(history[-1]["invalid_at"], (T2 + timedelta(days=22)).isoformat())  # newest kept, oldest dropped
        self.rebuild_at(T4 + timedelta(days=60))
        self.assertEqual(self.row().details["history"], history)  # a plain rebuild keeps the history verbatim

    def test_retirement_cascades_to_edges_derived_from_the_retired_premise(self):
        def derived(g, program, recon):
            """Only asserts b -> c while its premise (a -> b) is present in g, like a rule that consumes a live premise."""
            premise = g.edges.get((A, REL, B))
            if premise and ont.edge_usable(premise):
                g.edge(B, REL, C, "inferred", "portal:test:2", rule="derive@1", because=[ont.edge_id(self.program.id, A, REL, B)])
        register_adapter("derived", derived)
        self.addCleanup(unregister_adapter, "derived")
        self.rebuild_at(T1)
        self.assertEqual(self.row(B, C).details["because"], [ont.edge_id(self.program.id, A, REL, B)])
        self.assertEqual(self.row(B, C).details["extractor"], "rule:derive@1")
        self.emit = False
        result = self.rebuild_at(T3)
        self.assertEqual(result["invalidated"], 2)
        self.assertEqual((self.row().invalid_at, self.row(B, C).invalid_at), (T3, T3))
        self.emit = True
        self.rebuild_at(T4)
        self.assertEqual((self.row().invalid_at, self.row(B, C).invalid_at), (None, None))

    def test_non_temporal_edges_are_deleted_not_tombstoned(self):
        state = {"emit": True}

        def legacy(g, program, recon):
            g.node("recon_record:r1", "recon_record", "r1", "r1", "observed", "t")
            if state["emit"]:
                g.edge("recon_record:r1", "mentions_host", B, "inferred", "recon/x:1")
        register_adapter("legacy", legacy)
        self.addCleanup(unregister_adapter, "legacy")
        self.rebuild_at(T1)
        self.assertEqual(len(self.rows(relation="mentions_host")), 1)
        self.assertFalse(ont.PREDICATES["mentions_host"]["temporal"])
        state["emit"] = False
        result = self.rebuild_at(T3)
        self.assertEqual(self.rows(relation="mentions_host"), [])
        self.assertEqual(TargetRelationship.query.filter(TargetRelationship.invalid_at.isnot(None)).count(), 0)
        self.assertEqual(result["invalidated"], 0)

    def test_tombstones_beyond_the_cap_are_pruned_oldest_first(self):
        base = datetime(2026, 1, 1)
        db.session.add_all([TargetRelationship(
            id=f"rel_seed{i:05d}", program_id=self.program.id, source_ref=A, relation=REL, target_ref=f"host:t{i}.demo.test",
            assertion="inferred", valid_at=base, invalid_at=base + timedelta(seconds=i), expired_at=base + timedelta(seconds=i))
            for i in range(5005)])
        db.session.commit()
        self.rebuild_at(T1)
        kept = TargetRelationship.query.filter(TargetRelationship.invalid_at.isnot(None)).order_by(TargetRelationship.expired_at).all()
        self.assertEqual(len(kept), recon_graph.TOMBSTONE_CAP)
        self.assertEqual((kept[0].expired_at, kept[-1].expired_at), (base + timedelta(seconds=5), base + timedelta(seconds=5004)))
        self.assertEqual(self.row().invalid_at, None)  # the live edge is never pruned

    def test_new_tombstones_are_newest_and_survive_the_prune(self):
        base = datetime(2026, 1, 1)
        db.session.add_all([TargetRelationship(
            id=f"rel_seed{i:05d}", program_id=self.program.id, source_ref=A, relation=REL, target_ref=f"host:t{i}.demo.test",
            assertion="inferred", valid_at=base, invalid_at=base + timedelta(seconds=i), expired_at=base + timedelta(seconds=i))
            for i in range(recon_graph.TOMBSTONE_CAP)])
        db.session.commit()
        self.rebuild_at(T1)
        self.emit = False
        self.rebuild_at(T3)  # one new tombstone pushes the oldest seed out, not itself
        self.assertEqual(self.row().invalid_at, T3)
        self.assertEqual(TargetRelationship.query.filter(TargetRelationship.invalid_at.isnot(None)).count(), recon_graph.TOMBSTONE_CAP)
        self.assertEqual(self.rows(id="rel_seed00000"), [])


class HumanAndReviewTests(TemporalBase):
    def correct_edge(self, src, dst):
        return self.correct(src, REL, dst, evidence_ref=src)

    def test_human_edge_survives_emit_and_no_emit_rebuilds_and_blocks_a_derived_twin(self):
        self.rebuild_at(T1)
        event = self.correct_edge(A, C)  # human a -> c
        self.assertEqual(self.row(A, C).assertion, "human")
        self.assertEqual(self.row(A, C).evidence_ref, f"learning_event:{event.id}")
        for emit in (True, False):
            self.emit = emit
            self.rebuild_at(T2)
            human = self.row(A, C)
            self.assertEqual((human.assertion, human.invalid_at, human.expired_at), ("human", None, None))
        # now a derived twin of the human key appears
        register_adapter("twin", lambda g, p, r: g.edge(A, REL, C, "observed", "portal:test:9"))
        self.addCleanup(unregister_adapter, "twin")
        result = self.rebuild_at(T3)
        twin = self.row(A, C)  # still ONE row, still the human one
        self.assertEqual((twin.assertion, twin.evidence_ref), ("human", f"learning_event:{event.id}"))
        self.assertEqual(result["invalidated"], 0)
        self.assertEqual(result["adapter_errors"], {})

    def test_human_can_reassert_a_retired_fact_and_it_survives_rebuilds(self):
        """Skeptic pass: a tombstone used to block create_learning_event ('already exists') forever."""
        self.rebuild_at(T1)
        self.emit = False
        self.rebuild_at(T3)  # a -> b is now a tombstone
        self.assertIsNotNone(self.row(A, B).invalid_at)
        self.correct_edge(A, B)
        human = self.row(A, B)  # exactly one row: the tombstone was replaced, no IntegrityError
        self.assertEqual((human.assertion, human.invalid_at, human.expired_at), ("human", None, None))
        self.assertEqual(human.id, ont.edge_id(self.program.id, A, REL, B))
        for emit in (False, True):
            self.emit = emit
            self.rebuild_at(T4)
            self.assertEqual(self.row(A, B).assertion, "human")
            self.assertIsNone(self.row(A, B).invalid_at)

    def test_review_rejection_sticks_across_rebuilds_with_stable_id(self):
        self.rebuild_at(T1)
        edge_id = self.row().id
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "tester",
                                             "rationale": "not true", "subject_ref": f"relationship:{edge_id}", "evidence_ref": A}, "human")
        for now in (T2, T3):
            self.rebuild_at(now)
            row = self.row()
            self.assertEqual((row.id, row.assertion), (edge_id, "observed"))
            self.assertEqual(row.details["review_status"], "rejected_by_human")
            self.assertEqual(row.details["reviewed_by"], "tester")
            self.assertEqual(row.confidence_score, 0.8)  # a rejection keeps the stored confidence

    def test_review_correct_confirms_and_floors_confidence(self):
        def inferred(g, program, recon):
            g.edge(B, REL, C, "inferred", "portal:test:2", rule="r@1", confidence=0.4)
        register_adapter("inf", inferred)
        self.addCleanup(unregister_adapter, "inf")
        self.rebuild_at(T1)
        row = self.row(B, C)
        self.assertEqual((row.assertion, row.confidence_score, row.details["review_status"]), ("inferred", 0.4, "needs_review"))
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "correct", "actor": "tester",
                                             "rationale": "replayed it", "subject_ref": f"relationship:{row.id}", "evidence_ref": B}, "human")
        for now in (T2, T3):
            self.rebuild_at(now)
            row = self.row(B, C)
            self.assertEqual((row.id, row.assertion), (ont.edge_id(self.program.id, B, REL, C), "inferred"))  # derivation unchanged: still dashed amber
            self.assertEqual(row.details["review_status"], "confirmed_by_human")
            self.assertGreaterEqual(row.confidence_score, 0.95)
        self.assertNotIn(row.id, {e["id"] for e in relationship_review_queue(self.program.id)["edges"]})

    def test_rule_style_edge_review_is_marked_and_excluded_from_premises(self):
        seen = []

        def emitter(g, program, recon):
            g.edge(B, REL, C, "inferred", "portal:test:2", rule="r@1")
        register_adapter("rule_like", emitter)
        self.addCleanup(unregister_adapter, "rule_like")
        self.rebuild_at(T1)
        reviewed = self.row(B, C)
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "tester",
                                             "rationale": "wrong", "subject_ref": f"relationship:{reviewed.id}", "evidence_ref": B}, "human")

        def fake_derive(g):
            """A derive-phase pass: collects the premises a real rule would be allowed to use."""
            seen.append({k for k, e in g.edges.items() if k[1] == REL and ont.edge_usable(e)})
            seen.append(g.edges[(B, REL, C)]["details"]["review_status"])
        recon_graph.DERIVE_PASSES.append(fake_derive)
        self.addCleanup(recon_graph.DERIVE_PASSES.remove, fake_derive)
        self.rebuild_at(T2)
        self.assertEqual(seen[0], {(A, REL, B)})  # the rejected b -> c is not a usable premise
        self.assertEqual(seen[1], "rejected_by_human")  # marked BEFORE inference, by the post-replay overlay
        self.rebuild_at(T3)
        self.assertEqual(self.row(B, C).details["review_status"], "rejected_by_human")
        self.assertEqual(self.row(B, C).id, reviewed.id)

    def test_edges_emitted_by_the_derive_phase_get_the_review_too(self):
        """The overlay runs again after inference: a rule-emitted edge reviewed earlier is marked on the next build."""
        def rule(g):
            g.edge(B, REL, C, "inferred", "portal:test:2", rule="late@1")
        recon_graph.DERIVE_PASSES.append(rule)
        self.addCleanup(recon_graph.DERIVE_PASSES.remove, rule)
        self.rebuild_at(T1)
        row = self.row(B, C)
        create_learning_event(self.program, {"event_type": "relation_review", "outcome": "incorrect", "actor": "tester",
                                             "rationale": "wrong", "subject_ref": f"relationship:{row.id}", "evidence_ref": B}, "human")
        self.rebuild_at(T2)
        self.assertEqual(self.row(B, C).details["review_status"], "rejected_by_human")

    def test_human_edge_to_an_adapter_created_node_is_in_g_before_derive_and_in_the_jsonl(self):
        self.rebuild_at(T1)
        self.correct_edge(A, C)
        in_derive = []
        recon_graph.DERIVE_PASSES.append(lambda g: in_derive.append((A, REL, C) in g.edges))
        self.addCleanup(recon_graph.DERIVE_PASSES.pop)
        self.rebuild_at(T2)  # node c is (re)created by the "demo" adapter, which runs BEFORE replay now
        self.assertEqual(in_derive, [True])
        lines = [json.loads(x) for x in (self.recon / "GRAPH.generated.jsonl").read_text().splitlines()]
        edge = next(x for x in lines if x["type"] == "edge" and x["source"] == A and x["relation"] == REL and x["target"] == C)
        self.assertEqual(edge["assertion"], "human")

    def test_human_edge_whose_node_is_missing_is_skipped_but_kept_in_the_db(self):
        self.rebuild_at(T1)
        self.correct_edge(A, C)
        unregister_adapter("demo")  # hosts a/b/c no longer exist after this build
        self.rebuild_at(T2)
        self.assertEqual(self.row(A, C).assertion, "human")  # DB row untouched (the node is gone, the edge is not replayed)
        self.assertNotIn(A, {n["ref"] for n in query_graph(self.program.id, kind="host")["nodes"]})

    def test_unregistered_legacy_human_row_is_flagged_but_keeps_its_human_trust(self):
        self.rebuild_at(T1)
        db.session.add(TargetRelationship(id="rel_legacyhuman", program_id=self.program.id, source_ref=A, relation="related_to",
                                          target_ref=B, assertion="human", evidence_ref="learning_event:x", details={"reason": "old"}))
        db.session.commit()
        seen = []
        recon_graph.DERIVE_PASSES.append(lambda g: seen.append(g.edges[(A, "related_to", B)]))
        self.addCleanup(recon_graph.DERIVE_PASSES.pop)
        result = self.rebuild_at(T2)
        # Flagged (so rules never build on it) but NOT downgraded: a human's statement keeps assertion and confidence.
        self.assertEqual((seen[0]["assertion"], seen[0]["confidence"], seen[0]["details"]["schema_violation"]),
                         ("human", 0.95, "unregistered_predicate"))
        self.assertNotEqual(seen[0]["details"]["review_status"], "needs_review")
        self.assertFalse(ont.edge_usable(seen[0]))
        self.assertEqual(result["schema_violations"], 1)
        row = self.row(A, B, "related_to")
        self.assertEqual((row.assertion, row.id), ("human", "rel_legacyhuman"))  # the DB row was not rewritten
        self.assertNotIn("schema_violation", row.details)


class AdapterSeamTests(TemporalBase):
    def test_failing_extension_adapter_is_reported_and_the_rebuild_continues(self):
        def boom(g, program, recon):
            g.host("boom.demo.test", "boom")
            raise RuntimeError("source offline Bearer abc.def.ghi")
        register_adapter("boom", boom)
        self.addCleanup(unregister_adapter, "boom")
        result = self.rebuild_at(T1)
        self.assertEqual(list(result["adapter_errors"]), ["boom"])
        self.assertIn("RuntimeError: source offline", result["adapter_errors"]["boom"])
        self.assertNotIn("abc.def.ghi", result["adapter_errors"]["boom"])  # error text is redacted
        self.assertEqual(self.row().assertion, "observed")  # the healthy adapter's output was persisted
        self.assertIsNone(TargetEntity.query.filter_by(program_id=self.program.id, kind="host", canonical_key="nowhere").first())

    def test_a_failing_builtin_adapter_propagates_and_leaves_the_old_graph_intact(self):
        self.rebuild_at(T1)
        before = TargetRelationship.query.filter_by(program_id=self.program.id).count()
        with mock.patch.object(recon_graph, "_ingest_db", side_effect=RuntimeError("bug in portal ingest")):
            with self.assertRaises(RuntimeError):
                self.rebuild_at(T2)
        self.assertEqual(TargetRelationship.query.filter_by(program_id=self.program.id).count(), before)
        self.assertEqual(self.row().valid_at, SOURCE_TIME)

    def test_register_replaces_by_name_keeps_position_and_unregister_removes(self):
        names = lambda: [n for n, _f, _b in recon_graph.ADAPTERS]  # noqa: E731
        self.assertEqual(names()[:2], ["files", "portal"])
        order = names()
        register_adapter("demo", lambda g, p, r: None)
        self.assertEqual(names(), order)
        self.assertEqual([b for n, _f, b in recon_graph.ADAPTERS if n in ("files", "portal", "demo")], [True, True, False])
        unregister_adapter("demo")
        unregister_adapter("demo")  # idempotent
        self.assertNotIn("demo", names())

    def test_adapters_run_in_registration_order_before_replay_and_derive(self):
        order = []
        register_adapter("first", lambda g, p, r: order.append("first"))
        register_adapter("second", lambda g, p, r: order.append("second"))
        recon_graph.DERIVE_PASSES.append(lambda g: order.append("derive"))
        self.addCleanup(recon_graph.DERIVE_PASSES.pop)
        self.addCleanup(unregister_adapter, "first")
        self.addCleanup(unregister_adapter, "second")
        with mock.patch.object(recon_graph, "replay_human", side_effect=lambda g, p: order.append("replay")):
            self.rebuild_at(T1)
        self.assertEqual(order, ["first", "second", "replay", "derive"])

    def test_schema_violating_temporal_edge_is_retired_like_any_other(self):
        state = {"emit": True}
        register_adapter("bad", lambda g, p, r: state["emit"] and g.edge(A, "ACCEPTS_PARAM", C, "observed", "portal:test:3", props={"param": "x"}))
        self.addCleanup(unregister_adapter, "bad")
        self.assertEqual(self.rebuild_at(T1)["schema_violations"], 1)
        state["emit"] = False
        result = self.rebuild_at(T3)
        self.assertEqual((result["schema_violations"], result["invalidated"]), (0, 1))


class ConcurrencyTests(TemporalBase):
    def test_two_threads_retiring_the_same_edge_serialise(self):
        """Both threads rebuild while the live edge has vanished. Unserialised, each snapshots the edge as
        live and tries to insert the same tombstone id (IntegrityError / double retire). Serialised, exactly one
        retires it and the other sees the tombstone."""
        self.rebuild_at(T1)
        pid = self.program.id
        self.emit = False
        db.session.remove()  # release the main thread's read transaction before others write
        start, meet, results, errors = threading.Barrier(2), threading.Barrier(2), [], []
        real_persist = recon_graph._persist_graph

        def persist_together(g, program):
            """Line both threads up right before persisting, so without the lock they overlap for real."""
            try:
                meet.wait(timeout=0.5)  # with the lock the second thread is not here: the first just times out
            except threading.BrokenBarrierError:
                pass
            return real_persist(g, program)

        def work():
            with self.app.app_context():
                try:
                    program = db.session.get(Program, pid)
                    start.wait(timeout=10)
                    results.append(rebuild_graph(program, merge_shared=False))
                except Exception as exc:  # noqa: BLE001 - the assertion below reports it
                    errors.append(repr(exc))
                finally:
                    db.session.remove()
        with mock.patch.object(recon_graph, "_persist_graph", persist_together):
            threads = [threading.Thread(target=work) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual(sorted(r["invalidated"] for r in results), [0, 1])
        self.assertEqual({r["edges"] for r in results}, {results[0]["edges"]})
        self.assertEqual(TargetRelationship.query.filter_by(program_id=pid).count(), results[0]["edges"] + 1)  # + the one tombstone
        self.assertEqual(self.row().invalid_at is not None, True)

    def test_locks_are_per_program(self):
        self.assertIs(recon_graph._rebuild_lock(1), recon_graph._rebuild_lock(1))
        self.assertIsNot(recon_graph._rebuild_lock(1), recon_graph._rebuild_lock(2))
