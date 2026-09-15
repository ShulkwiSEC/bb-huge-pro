import unittest

from app.pattern_projection import VIEW_TOKENS, estimated_tokens, render_projection


class PatternProjectionTests(unittest.TestCase):
    def setUp(self):
        self.definition = {
            "pattern_id": "pat_123",
            "version": 3,
            "name": "Persistent content crosses a privileged boundary",
            "summary": "User-controlled content is stored and rendered to an operator.",
            "status": "active",
            "maturity": "validated",
            "facets": ["structural", "behavioral"],
            "relationships": {"depends_on": ["pat_abc"]},
            "implications": ["Test the renderer in the privileged context."],
            "investigation_questions": ["Who controls the content?"],
            "required_capabilities": ["passive_inspection"],
            "automation": "agent_reasoning",
            "actions": [{"key": "inspect-renderer", "summary": "Inspect safely."}],
            "body": "canonical prose must never enter a compact projection",
        }
        self.trace = {
            "status": "partial",
            "score": 75,
            "confidence": "low",
            "matched_signals": ["content.user_controlled"],
            "missing_signals": ["consumer.privileged"],
            "contradictory_signals": [],
        }

    def test_each_view_is_bounded_and_excludes_canonical_body(self):
        for view, budget in VIEW_TOKENS.items():
            projection = render_projection(self.definition, view=view, trace=self.trace)
            self.assertLessEqual(estimated_tokens(projection), budget)
            self.assertNotIn("body", projection)

    def test_views_disclose_only_their_intended_detail(self):
        recognition = render_projection(self.definition, view="recognition", trace=self.trace)
        planning = render_projection(self.definition, view="planning", trace=self.trace)
        execution = render_projection(self.definition, view="execution", trace=self.trace)
        self.assertNotIn("relationships", recognition)
        self.assertIn("relationships", planning)
        self.assertNotIn("actions", planning)
        self.assertIn("actions", execution)

    def test_large_projection_is_pruned_to_hard_limit(self):
        definition = dict(self.definition)
        definition["implications"] = ["x" * 1000 for _ in range(100)]
        definition["actions"] = [{"key": str(i), "summary": "y" * 1000} for i in range(100)]
        result = render_projection(definition, view="execution", trace=self.trace)
        self.assertLessEqual(estimated_tokens(result), VIEW_TOKENS["execution"])
        self.assertTrue(result["truncated"])

    def test_invalid_view_fails_closed(self):
        with self.assertRaises(ValueError):
            render_projection(self.definition, view="canonical")


if __name__ == "__main__":
    unittest.main()
