"""Pure schema tests: parse, normalize, validate, hash. No database."""

import copy
import datetime
import unittest

import yaml

from app import pattern_schema as schema


def note(meta, body="# Test\n\nA one-line meaning.\n"):
    return "---\n" + yaml.safe_dump(meta, sort_keys=False) + "---\n\n" + body


def base_meta(pattern_id=None):
    return {
        "schema_version": 1,
        "pattern_id": pattern_id or schema.new_pattern_id(),
        "version": 1,
        "name": "Test pattern",
        "facets": ["structural", "behavioral"],
        "status": "active",
        "maturity": "candidate",
        "tags": ["content-flow"],
        "required_capabilities": ["passive_inspection"],
        "signals": {
            "required": ["content.user_controlled", "sink.persistent"],
            "optional": [{"id": "render.html", "weight": 2}],
            "negative": ["render.text_only"],
        },
        "predicate": {
            "all": [
                {"signal": "content.user_controlled"},
                {"any": [{"signal": "render.html"}, {"signal": "sink.persistent"}]},
            ]
        },
        "graph": {
            "nodes": [
                {"key": "actor", "kind": "actor", "required": True},
                {"key": "object", "kind": "object", "required": True},
            ],
            "edges": [{"from": "actor", "relation": "creates", "to": "object", "required": True}],
        },
    }


class ParseTests(unittest.TestCase):
    def test_valid_parse(self):
        pid = schema.new_pattern_id()
        parsed = schema.parse_pattern(note(base_meta(pid)), "p.md")
        self.assertEqual(parsed.pattern_id, pid)
        self.assertEqual(parsed.version, 1)
        self.assertEqual(parsed.signals["required"], ["content.user_controlled", "sink.persistent"])
        self.assertEqual(parsed.signals["optional"], [{"id": "render.html", "weight": 2}])
        self.assertEqual(len(parsed.nodes), 2)
        self.assertEqual(parsed.edges[0]["from_kind"], "actor")
        self.assertEqual(parsed.summary, "A one-line meaning.")
        self.assertEqual(len(parsed.spec_hash), 64)
        self.assertEqual(len(parsed.content_hash), 64)

    def test_note_without_frontmatter_is_not_a_pattern(self):
        self.assertFalse(schema.looks_like_pattern("# Overview\n\nNo frontmatter here.\n"))
        with self.assertRaises(schema.PatternValidationError):
            schema.parse_pattern("# Overview\n\nplain\n", "x.md")

    def test_invalid_pattern_id(self):
        meta = base_meta()
        meta["pattern_id"] = "not-a-valid-id"
        with self.assertRaises(schema.PatternValidationError) as ctx:
            schema.parse_pattern(note(meta), "p.md")
        self.assertTrue(any("pattern_id" in e for e in ctx.exception.errors))

    def test_missing_name_and_bad_facet_collected_together(self):
        meta = base_meta()
        del meta["name"]
        meta["facets"] = ["structural", "not-a-facet"]
        with self.assertRaises(schema.PatternValidationError) as ctx:
            schema.parse_pattern(note(meta), "p.md")
        errors = ctx.exception.errors
        self.assertTrue(any("name" in e for e in errors))
        self.assertTrue(any("facet" in e for e in errors))

    def test_unknown_predicate_operator_rejected(self):
        meta = base_meta()
        meta["predicate"] = {"all": [{"regex": "evil.*"}]}
        with self.assertRaises(schema.PatternValidationError) as ctx:
            schema.parse_pattern(note(meta), "p.md")
        self.assertTrue(any("unknown predicate operator" in e for e in ctx.exception.errors))

    def test_graph_edge_to_unknown_node_rejected(self):
        meta = base_meta()
        meta["graph"]["edges"].append({"from": "actor", "relation": "reads", "to": "ghost"})
        with self.assertRaises(schema.PatternValidationError) as ctx:
            schema.parse_pattern(note(meta), "p.md")
        self.assertTrue(any("ghost" in e for e in ctx.exception.errors))

    def test_bad_signal_identifier_rejected(self):
        meta = base_meta()
        meta["signals"]["required"] = ["Not A Signal"]
        with self.assertRaises(schema.PatternValidationError):
            schema.parse_pattern(note(meta), "p.md")


class ComparatorTests(unittest.TestCase):
    def parse_predicate(self, predicate):
        meta = base_meta("pat_" + "5" * 32)
        meta["predicate"] = predicate
        return schema.parse_pattern(note(meta), "p.md")

    def assert_rejected(self, predicate, fragment):
        with self.assertRaises(schema.PatternValidationError) as ctx:
            self.parse_predicate(predicate)
        self.assertTrue(any(fragment in e for e in ctx.exception.errors), ctx.exception.errors)

    def test_valid_comparator_leaves(self):
        parsed = self.parse_predicate({"all": [
            {"field": {"path": "endpoint.count", "gte": 2}},
            {"count": {"path": "assets", "lte": 10}},
            {"field": {"path": "asset.kind", "in": ["web", "api"]}},
            {"field": {"path": "endpoint.path", "prefix": "/admin"}},
            {"field": {"path": "tech.name", "eq": "nextjs"}},
            {"exists": "endpoint.auth"},
            {"signal": "sink.persistent"},
            {"edge": ["actor", "creates", "object"]},
        ]})
        leaves = parsed.predicate["all"]
        self.assertIn({"field": {"path": "endpoint.count", "gte": 2}}, leaves)
        self.assertIn({"count": {"path": "assets", "lte": 10}}, leaves)
        self.assertIn({"field": {"path": "asset.kind", "in": ["api", "web"]}}, leaves)

    def test_comparator_normalization_is_deterministic(self):
        a = self.parse_predicate({"all": [
            {"field": {"path": "asset.kind", "in": ["web", "api"]}},
            {"field": {"path": "endpoint.count", "gte": 2.0}},
        ]})
        b = self.parse_predicate({"all": [
            {"field": {"gte": 2, "path": "endpoint.count"}},
            {"field": {"path": "asset.kind", "in": ["api", "web"]}},
        ]})
        self.assertEqual(a.predicate, b.predicate)
        self.assertEqual(a.spec_hash, b.spec_hash)
        c = self.parse_predicate({"all": [
            {"field": {"path": "asset.kind", "in": ["api", "web"]}},
            {"field": {"path": "endpoint.count", "gte": 3}},
        ]})
        self.assertNotEqual(a.spec_hash, c.spec_hash)

    def test_invalid_comparator_leaves(self):
        cases = [
            ({"field": "endpoint.count"}, "must be a mapping"),
            ({"count": "assets"}, "must be a mapping"),
            ({"field": {"path": "endpoint.count"}}, "exactly one comparator"),
            ({"field": {"path": "endpoint.count", "gte": 1, "lte": 5}}, "exactly one comparator"),
            ({"field": {"path": "endpoint.path", "regex": ".*"}}, "exactly one comparator"),
            ({"count": {"path": "assets", "contains": "x"}}, "exactly one comparator"),
            ({"field": {"path": "Bad Path", "eq": 1}}, "invalid 'field' path"),
            ({"count": {"path": "assets", "gte": -1}}, "non-negative integer"),
            ({"count": {"path": "assets", "lte": 1.5}}, "non-negative integer"),
            ({"field": {"path": "endpoint.count", "gte": "2"}}, "finite number"),
            ({"field": {"path": "endpoint.count", "lte": True}}, "finite number"),
            ({"field": {"path": "endpoint.count", "gte": float("inf")}}, "finite number"),
            ({"field": {"path": "endpoint.path", "prefix": ""}}, "non-empty string"),
            ({"field": {"path": "endpoint.path", "suffix": 7}}, "non-empty string"),
            ({"field": {"path": "asset.kind", "in": []}}, "list of 1.."),
            ({"field": {"path": "asset.kind", "in": "web"}}, "list of 1.."),
            ({"field": {"path": "asset.kind", "in": ["web", "web"]}}, "duplicate values"),
            ({"field": {"path": "asset.kind", "in": [{"nested": 1}]}}, "bounded strings"),
            ({"field": {"path": "asset.kind", "eq": ["web"]}}, "bounded string, number, or boolean"),
            ({"field": {"path": "asset.kind", "contains": "x" * 600}}, "bounded string, number, or boolean"),
        ]
        for predicate, fragment in cases:
            with self.subTest(predicate=predicate):
                self.assert_rejected(predicate, fragment)


class FrontmatterKeyTests(unittest.TestCase):
    def test_unknown_top_level_keys_rejected(self):
        for key in ("actions", "sginals", "on_match"):
            meta = base_meta()
            meta[key] = [{"run": "curl example"}]
            with self.subTest(key=key), self.assertRaises(schema.PatternValidationError) as ctx:
                schema.parse_pattern(note(meta), "p.md")
            self.assertTrue(any("unknown frontmatter keys" in e and key in e for e in ctx.exception.errors))

    def test_review_after_accepts_yaml_date_and_iso_string(self):
        pid = "pat_" + "6" * 32
        meta = base_meta(pid)
        without = schema.parse_pattern(note(meta), "p.md")
        self.assertIsNone(without.review_after)
        text = note(meta).replace("schema_version: 1", "schema_version: 1\nreview_after: 2027-03-01", 1)
        as_date = schema.parse_pattern(text, "p.md")
        meta["review_after"] = "2027-03-01"
        as_string = schema.parse_pattern(note(meta), "p.md")
        self.assertEqual(as_date.review_after, datetime.date(2027, 3, 1))
        self.assertEqual(as_string.review_after, datetime.date(2027, 3, 1))
        # lifecycle metadata: excluded from the structured spec
        self.assertEqual(without.spec_hash, as_date.spec_hash)

    def test_review_after_rejects_non_dates(self):
        for value in ("2027-13-01", "20270301", "next year", 20270301,
                      datetime.datetime(2027, 3, 1, 12, 0)):
            meta = base_meta()
            meta["review_after"] = value
            with self.subTest(value=value), self.assertRaises(schema.PatternValidationError) as ctx:
                schema.parse_pattern(note(meta), "p.md")
            self.assertTrue(any("review_after" in e for e in ctx.exception.errors))


class HashTests(unittest.TestCase):
    def test_identical_content_same_hashes(self):
        text = note(base_meta("pat_" + "a" * 32))
        a = schema.parse_pattern(text, "p.md")
        b = schema.parse_pattern(text, "p.md")
        self.assertEqual(a.spec_hash, b.spec_hash)
        self.assertEqual(a.content_hash, b.content_hash)

    def test_predicate_reordering_is_spec_stable(self):
        pid = "pat_" + "b" * 32
        m1 = base_meta(pid)
        m2 = copy.deepcopy(m1)
        # swap the order of the `any` children — semantically identical
        m2["predicate"]["all"][1]["any"].reverse()
        a = schema.parse_pattern(note(m1), "p.md")
        b = schema.parse_pattern(note(m2), "p.md")
        self.assertEqual(a.spec_hash, b.spec_hash)

    def test_prose_change_keeps_spec_hash_changes_content_hash(self):
        pid = "pat_" + "c" * 32
        meta = base_meta(pid)
        a = schema.parse_pattern(note(meta, "# T\n\nfirst meaning.\n"), "p.md")
        b = schema.parse_pattern(note(meta, "# T\n\nrewritten meaning.\n"), "p.md")
        self.assertEqual(a.spec_hash, b.spec_hash)
        self.assertNotEqual(a.content_hash, b.content_hash)

    def test_signal_change_changes_spec_hash(self):
        pid = "pat_" + "d" * 32
        m1 = base_meta(pid)
        m2 = copy.deepcopy(m1)
        m2["signals"]["required"].append("extra.signal")
        a = schema.parse_pattern(note(m1), "p.md")
        b = schema.parse_pattern(note(m2), "p.md")
        self.assertNotEqual(a.spec_hash, b.spec_hash)


class CorpusTests(unittest.TestCase):
    def test_duplicate_id(self):
        pid = "pat_" + "e" * 32
        a = schema.parse_pattern(note(base_meta(pid)), "a.md")
        b = schema.parse_pattern(note(base_meta(pid)), "b.md")
        errors = schema.validate_corpus([a, b])
        self.assertTrue(any("duplicate pattern_id" in e for e in errors))

    def test_broken_relationship_reference(self):
        meta = base_meta("pat_" + "1" * 32)
        meta["relationships"] = {"depends_on": ["pat_" + "9" * 32]}
        parsed = schema.parse_pattern(note(meta), "a.md")
        errors = schema.validate_corpus([parsed])
        self.assertTrue(any("unknown pattern" in e for e in errors))

    def test_illegal_dependency_cycle(self):
        a_id, b_id = "pat_" + "2" * 32, "pat_" + "3" * 32
        ma = base_meta(a_id)
        ma["relationships"] = {"depends_on": [b_id]}
        mb = base_meta(b_id)
        mb["relationships"] = {"depends_on": [a_id]}
        a = schema.parse_pattern(note(ma), "a.md")
        b = schema.parse_pattern(note(mb), "b.md")
        errors = schema.validate_corpus([a, b])
        self.assertTrue(any("cycle" in e for e in errors))

    def test_self_reference_rejected_at_parse(self):
        pid = "pat_" + "4" * 32
        meta = base_meta(pid)
        meta["relationships"] = {"specializes": [pid]}
        with self.assertRaises(schema.PatternValidationError) as ctx:
            schema.parse_pattern(note(meta), "a.md")
        self.assertTrue(any("itself" in e for e in ctx.exception.errors))


if __name__ == "__main__":
    unittest.main()
