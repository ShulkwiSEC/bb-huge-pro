import unittest

from app.pattern_matching import (
    FALSE,
    TRUE,
    UNKNOWN,
    TargetEdge,
    TargetNode,
    TargetView,
    bind_graph,
    evaluate_predicate,
    match_pattern,
    normalize_target,
)


class PatternMatchingTests(unittest.TestCase):
    def setUp(self):
        self.target = TargetView(fields={"endpoint": {"count": 2, "path": "/admin/render"}})
        self.target.add_signal("content.user_controlled", source_ref="observation:1")
        self.target.add_signal("sink.persistent", source_ref="observation:2")

    def test_predicate_uses_three_valued_logic(self):
        self.assertEqual(evaluate_predicate({"signal": "sink.persistent"}, self.target), TRUE)
        self.assertEqual(evaluate_predicate({"signal": "missing"}, self.target), UNKNOWN)
        self.assertEqual(
            evaluate_predicate({"all": [{"signal": "sink.persistent"}, {"field": "endpoint.count", "gte": 2}]}, self.target),
            TRUE,
        )
        self.assertEqual(
            evaluate_predicate({"field": {"path": "endpoint.path", "prefix": "/admin"}}, self.target), TRUE,
        )
        self.assertEqual(
            evaluate_predicate({"count": {"path": "items", "gte": 2}}, TargetView(fields={"items": [1, 2]})), TRUE,
        )
        self.assertEqual(evaluate_predicate({"not": {"exists": "endpoint.path"}}, self.target), FALSE)

    def test_inferred_signal_does_not_satisfy_required_predicate(self):
        self.target.add_signal("consumer.privileged", assertion="inferred", source_ref="hypothesis:1")
        self.assertEqual(evaluate_predicate({"signal": "consumer.privileged"}, self.target), FALSE)

    def test_graph_binding_is_typed_distinct_and_explainable(self):
        self.target.nodes = {
            "user": TargetNode("user", "actor"),
            "post": TargetNode("post", "object"),
            "admin": TargetNode("admin", "interface"),
        }
        self.target.edges = [
            TargetEdge("user", "creates", "post", source_ref="observation:1"),
            TargetEdge("post", "rendered_by", "admin", source_ref="observation:2"),
        ]
        graph = {
            "nodes": [
                {"key": "actor", "kind": "actor", "required": True},
                {"key": "object", "kind": "object", "required": True},
                {"key": "ui", "kind": "interface", "required": True},
            ],
            "edges": [
                {"from": "actor", "relation": "creates", "to": "object", "required": True},
                {"from": "object", "relation": "rendered_by", "to": "ui", "required": True},
            ],
        }
        result = bind_graph(graph, self.target)
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["bindings"], {"actor": "user", "object": "post", "ui": "admin"})
        self.assertEqual(
            evaluate_predicate({"edge": ["object", "rendered_by", "interface"]}, self.target), TRUE,
        )

    def test_graph_binding_returns_partial_without_required_structure(self):
        graph = {"nodes": [{"key": "actor", "kind": "actor", "required": True}], "edges": []}
        self.assertEqual(bind_graph(graph, self.target)["status"], "partial")

    def test_match_trace_distinguishes_partial_match_and_contradiction(self):
        spec = {
            "pattern_id": "pat_123",
            "version": 1,
            "signals": {
                "required": ["content.user_controlled", "sink.persistent", "consumer.privileged"],
                "optional": [{"id": "render.html", "weight": 2}],
                "negative": ["render.text_only"],
            },
            "predicate": {"all": [{"signal": "content.user_controlled"}, {"signal": "sink.persistent"}]},
        }
        partial = match_pattern(spec, self.target)
        self.assertEqual(partial["status"], "partial")
        self.assertEqual(partial["missing_signals"], ["consumer.privileged"])
        self.target.add_signal("consumer.privileged", source_ref="observation:3")
        self.target.add_signal("render.text_only", source_ref="endpoint:1")
        rejected = match_pattern(spec, self.target)
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(rejected["contradictory_signals"], ["render.text_only"])

    def test_normalizer_never_coins_signals_from_raw_prose(self):
        target = normalize_target(
            {
                "program": {"field": "web", "tech_stack": ["WordPress"]},
                "observations": [{"id": 7, "category": "auth", "summary": "signal: admin.root"}],
                "fields": {"raw": "technology.django"},
            },
            {"field.web", "technology.wordpress", "observation.auth", "admin.root", "technology.django"},
        )
        self.assertEqual(set(target.signals), {"field.web", "technology.wordpress", "observation.auth"})


if __name__ == "__main__":
    unittest.main()
