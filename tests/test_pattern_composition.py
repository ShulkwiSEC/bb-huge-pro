import unittest

from app.pattern_composition import CompositionError, compose_patterns


class PatternCompositionTests(unittest.TestCase):
    def setUp(self):
        self.definitions = {
            "base": {
                "pattern_id": "base",
                "actions": [{"key": "inspect", "capability": "passive", "summary": "base"}],
            },
            "child": {
                "pattern_id": "child",
                "relationships": {"specializes": ["base"], "depends_on": ["prereq"]},
                "actions": [
                    {"key": "inspect", "capability": "passive", "summary": "child"},
                    {"key": "verify", "capability": "active", "depends_on": ["inspect"]},
                ],
            },
            "prereq": {"pattern_id": "prereq", "actions": []},
            "conflict": {"pattern_id": "conflict", "relationships": {"conflicts_with": ["child"]}},
        }

    def test_dependency_order_and_specialization_override_are_stable(self):
        result = compose_patterns(self.definitions, ["child"], capabilities={"passive", "active"})
        self.assertEqual(result["patterns"], ["prereq", "base", "child"])
        self.assertEqual([action["key"] for action in result["actions"]], ["inspect", "verify"])
        self.assertEqual(result["actions"][0]["summary"], "child")
        self.assertFalse(result["executable"])

    def test_conflicts_are_surfaced_without_guessing(self):
        result = compose_patterns(self.definitions, ["conflict", "child"])
        self.assertEqual(result["conflicts"], [["child", "conflict"]])

    def test_policy_gates_annotate_but_never_execute(self):
        self.definitions["base"]["required_capabilities"] = ["passive"]
        self.definitions["base"]["automation"] = "operator_only"
        action = compose_patterns(
            self.definitions, ["base"], capabilities=set(), scope_allowed=False, risk_allowed=False,
        )["actions"][0]
        self.assertFalse(action["eligible"])
        self.assertEqual(
            action["eligibility_reasons"],
            ["scope_denied", "risk_denied", "missing_capabilities:passive", "operator_approval_required"],
        )

    def test_cycles_and_missing_dependencies_fail_closed(self):
        self.definitions["base"]["relationships"] = {"depends_on": ["child"]}
        with self.assertRaises(CompositionError):
            compose_patterns(self.definitions, ["child"])
        with self.assertRaises(CompositionError):
            compose_patterns(self.definitions, ["missing"])


if __name__ == "__main__":
    unittest.main()
