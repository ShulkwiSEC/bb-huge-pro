"""Hunt-graph ontology registry: pure checks (no DB, no app context)."""

import hashlib
import re
import unittest
from pathlib import Path
from datetime import datetime, timedelta

from app.services import graph_ontology as ont
from app.services.recon_graph import SENSITIVE_FIELD

NEW_TYPED = {
    "ACCEPTS_PARAM", "RETURNS_FIELD", "REQUIRES_PARAM", "LEAKS_FIELD_FROM_INPUT", "SATISFIES_REQUIRED_PARAM",
    "ENABLES_CROSS_HOST_CHAIN", "ENABLES_CHAIN_STEP", "COMPLETES_ATTACK_CHAIN", "USES_TECHNIQUE", "HAS_IMPACT",
    "BACKS", "SHARES_MECHANISM_WITH", "EVIDENCES", "EXERCISED", "AUTHENTICATES_TO", "CHAINS_WITH",
    "ORIGINATED_FROM", "RAISES_HYPOTHESIS", "IMPLEMENTS_WEAKNESS", "OBSERVED_ON",
}


class RegistryLintTests(unittest.TestCase):
    def test_all_typed_predicates_and_every_legacy_predicate_are_registered(self):
        self.assertTrue(NEW_TYPED <= set(ont.PREDICATES))
        legacy = {"contains", "organizes", "source_node", "target_node", "supports", "produced", "generated",
                  "mentions_host", "documents_host", "url_host", "performed", "about", "cites", "recalled", "reviews",
                  "resolves_to", "cname_to", "runs", "exposes", "takeover_candidate", "has_lead", "serves", "hosts",
                  "leaks", "references", "identifies", "recommends", "records_action", "has_observation",
                  "affected_by", "suggests", "targeted_by", "confirmed_by", "supported_by", "has_session",
                  "uses_webhook", "received"}
        self.assertTrue(legacy <= set(ont.PREDICATES), legacy - set(ont.PREDICATES))
        knowledge = {"REFERENCES_CONCEPT", "SUGGESTS_TESTING", "CLASSIFIED_AS", "DOCUMENTED_BY"}   # virtual links to approved shared knowledge
        self.assertEqual(set(ont.PREDICATES), NEW_TYPED | legacy | knowledge)

    def test_every_entry_is_well_formed(self):
        known = set(ont.KIND_CLASS) | set(ont.KIND_CLASS.values()) | {"*"}
        for name, spec in ont.PREDICATES.items():
            with self.subTest(name):
                self.assertRegex(name, r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
                self.assertNotIn(name, ont.BANNED_PREDICATES)
                self.assertTrue(spec["family"])
                self.assertTrue(spec["domain"] and spec["domain"] <= known, spec["domain"] - known)
                self.assertTrue(spec["range"] and spec["range"] <= known, spec["range"] - known)
                self.assertTrue(set(spec["required"]) <= set(spec["props"]) | set(spec["multi"]))
                if spec["derivation"] == "inferred":
                    self.assertLessEqual(min(0.70, spec["cap"] or 0.70), 0.70)
                # template renders with exactly its declared props (no KeyError, no leftover braces, no "?")
                if spec["template"]:
                    sample = {p: f"<{p}>" for p in spec["props"]}
                    text = ont.render_fact(name, "a:S", "b:O", sample)
                    self.assertNotIn("{", text)
                    self.assertNotIn("?", text, f"{name} template references an undeclared prop: {text}")

    def test_no_prop_name_is_redacted_by_the_graph_redactor(self):
        for name, spec in ont.PREDICATES.items():
            for prop in spec["props"]:
                self.assertIsNone(SENSITIVE_FIELD.search(prop), f"{name}.{prop} would be stripped from stored props")

    def test_banned_vague_predicates_are_unknown_and_unregisterable(self):
        for vague in ont.BANNED_PREDICATES:
            self.assertIsNone(ont.canonical_predicate(vague))
            with self.assertRaises(ValueError):
                ont.register_predicate(vague, domain={"host"}, range={"host"})

    def test_required_props_match_the_spec_exactly(self):
        req = lambda n: set(ont.PREDICATES[n]["required"])  # noqa: E731
        self.assertEqual(req("LEAKS_FIELD_FROM_INPUT"), {"input", "leaks"})
        self.assertEqual(req("SATISFIES_REQUIRED_PARAM"), {"target", "target_param", "impact"})
        self.assertEqual(req("ENABLES_CROSS_HOST_CHAIN"), {"from_host", "to_host", "via_field"})
        self.assertEqual(req("COMPLETES_ATTACK_CHAIN"), {"technique", "outcome"})

    def test_family_and_lineage_flags(self):
        self.assertFalse(ont.is_semantic("contains"))
        self.assertFalse(ont.is_semantic("mentions_host"))
        self.assertTrue(ont.is_semantic("resolves_to"))
        self.assertTrue(ont.is_semantic("leaks_field_from_input"))  # case-insensitive resolution
        self.assertFalse(ont.is_semantic("totally_made_up"))  # quarantined edges never count as linkage
        for legacy in ("contains", "serves", "targeted_by", "confirmed_by", "affected_by", "supports"):
            self.assertTrue(ont.is_lineage(legacy), legacy)
        for typed in ("SATISFIES_REQUIRED_PARAM", "ENABLES_CROSS_HOST_CHAIN", "COMPLETES_ATTACK_CHAIN", "BACKS"):
            self.assertFalse(ont.is_lineage(typed), typed)
        self.assertTrue(ont.is_lineage("ACCEPTS_PARAM"))
        self.assertTrue(ont.PREDICATES["SHARES_MECHANISM_WITH"]["symmetric"])
        self.assertTrue(ont.PREDICATES["CHAINS_WITH"]["symmetric"])
        self.assertTrue(all(not s["temporal"] for n, s in ont.PREDICATES.items() if n not in NEW_TYPED))


class CanonicalAndValidateTests(unittest.TestCase):
    def test_canonical_predicate(self):
        self.assertEqual(ont.canonical_predicate("leaks_field_from_input"), "LEAKS_FIELD_FROM_INPUT")
        self.assertEqual(ont.canonical_predicate("  Resolves_To "), "resolves_to")
        self.assertIsNone(ont.canonical_predicate("related_to"))
        self.assertIsNone(ont.canonical_predicate("totally_made_up"))
        self.assertIsNone(ont.canonical_predicate(None))

    def test_unregistered_predicate(self):
        self.assertEqual(ont.validate_edge("totally_made_up", "host", "host", {}), ["unregistered_predicate"])

    def test_domain_range_and_props(self):
        props = {"input": "username", "leaks": "uuid"}
        self.assertEqual(ont.validate_edge("LEAKS_FIELD_FROM_INPUT", "webhook", "host", props),
                         ["domain:webhook", "range:host"])
        self.assertEqual(ont.validate_edge("LEAKS_FIELD_FROM_INPUT", "endpoint", "data_field", {"input": "username"}),
                         ["missing_prop:leaks"])
        self.assertEqual(ont.validate_edge("LEAKS_FIELD_FROM_INPUT", "endpoint", "data_field", props), [])
        # the multi twin satisfies the required prop
        self.assertEqual(ont.validate_edge("LEAKS_FIELD_FROM_INPUT", "endpoint", "data_field",
                                           {"inputs": ["a", "b"], "leaks": "uuid"}), [])
        # a class in the domain accepts every kind of that class: asset is class host
        self.assertEqual(ont.validate_edge("BACKS", "asset", "host", {"role": "api_backend"}), [])
        # unknown kinds only fit "*"
        self.assertEqual(ont.validate_edge("contains", "technology", "whatever", {}), [])
        self.assertEqual(ont.validate_edge("resolves_to", "technology", "ip", {}), ["domain:technology"])

    def test_render_fact_matches_the_mission_sentences(self):
        self.assertEqual(
            ont.render_fact("LEAKS_FIELD_FROM_INPUT", "endpoint:GET api.acme-demo.test/v2/profile/lookup",
                            "data_field:uuid", {"input": "username", "leaks": "uuid"}),
            "GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username")
        self.assertEqual(
            ont.render_fact("COMPLETES_ATTACK_CHAIN", "endpoint:POST account.acme-demo.test/api/account/recover/confirm",
                            "outcome:0-click-ato", {"technique": "recovery_identifier_abuse", "outcome": "0-Click ATO"}),
            "POST account.acme-demo.test/api/account/recover/confirm completes attack chain "
            "(recovery_identifier_abuse) -> 0-Click ATO")
        # several inputs are all shown; a missing prop degrades to '?', a legacy predicate gets a default sentence
        self.assertIn("email, username", ont.render_fact("LEAKS_FIELD_FROM_INPUT", "endpoint:e", "data_field:uuid",
                                                         {"input": "email", "inputs": ["email", "username"], "leaks": "uuid"}))
        self.assertIn("?", ont.render_fact("ACCEPTS_PARAM", "endpoint:e", "data_field:uuid", {}))
        self.assertEqual(ont.render_fact("resolves_to", "host:a.test", "ip:1.2.3.4"), "a.test resolves to 1.2.3.4")


class ConfidenceAndIdTests(unittest.TestCase):
    def test_edge_id_formula_is_frozen(self):
        self.assertEqual(ont.edge_id("1", "a", "r", "b"), "rel_" + hashlib.sha1(b"1arb").hexdigest()[:32])
        self.assertEqual(ont.edge_id(1, "a", "r", "b"), ont.edge_id("1", "a", "r", "b"))

    def test_clamp_defaults_and_caps(self):
        self.assertEqual(ont.clamp_confidence(0.95, "inferred"), 0.70)
        self.assertEqual(ont.clamp_confidence(1.5, "observed"), 0.95)
        self.assertEqual(ont.clamp_confidence(None, "observed"), 0.8)
        self.assertEqual(ont.clamp_confidence(None, "structural"), 1.0)
        self.assertEqual(ont.clamp_confidence(None, "inferred"), 0.5)
        self.assertEqual(ont.clamp_confidence(None, "human"), 0.95)
        self.assertEqual(ont.clamp_confidence(0.9, "inferred", cap=0.6), 0.6)
        self.assertEqual(ont.clamp_confidence(-3, "observed"), 0.0)
        self.assertEqual(ont.clamp_confidence(float("nan"), "observed"), 0.8)  # garbage never propagates
        self.assertEqual(ont.clamp_confidence("high", "inferred"), 0.5)

    def test_labels_and_noisy_or(self):
        self.assertEqual([ont.confidence_label(x) for x in (0.95, 0.8, 0.79, 0.5, 0.49, 0.0)],
                         ["high", "high", "medium", "medium", "low", "low"])
        self.assertAlmostEqual(ont.noisy_or([0.8, 0.8]), 0.96)
        self.assertEqual(ont.noisy_or([]), 0.0)
        self.assertAlmostEqual(ont.noisy_or([0.5, 0.45]), 0.725)

    def test_edge_live_semantics(self):
        t = datetime(2026, 11, 1, 10)
        live = {"valid_at": t, "invalid_at": None, "expired_at": None}
        retired = {"valid_at": t, "invalid_at": t + timedelta(days=1), "expired_at": t + timedelta(days=1)}
        legacy = {"valid_at": None, "invalid_at": None, "expired_at": None}
        self.assertTrue(ont.edge_live(live) and ont.edge_live(legacy))
        self.assertFalse(ont.edge_live(retired))
        self.assertTrue(ont.edge_live(retired, include_invalid=True))
        self.assertTrue(ont.edge_live(retired, as_of=t + timedelta(hours=1)))   # held at that time
        self.assertFalse(ont.edge_live(retired, as_of=t + timedelta(days=2)))   # stopped by then
        self.assertFalse(ont.edge_live(live, as_of=t - timedelta(hours=1)))     # not yet valid
        self.assertTrue(ont.edge_live(legacy, as_of=t))


class ExtensionTests(unittest.TestCase):
    def tearDown(self):
        ont.PREDICATES.pop("x_skill_applies_to", None)
        ont.KIND_CLASS.pop("x_memory_note", None)

    def test_register_rules(self):
        for bad in ("related_to", "skill_foo", "x_a", "X_skill_foo", "x_" + "a" * 40, "contains", "LEAKS_FIELD_FROM_INPUT"):
            with self.assertRaises(ValueError, msg=bad):
                ont.register_predicate(bad, domain={"technique"}, range={"knowledge_source"})
        with self.assertRaises(ValueError):
            ont.register_predicate("x_skill_applies_to", domain=set(), range={"knowledge_source"})
        with self.assertRaises(ValueError):
            ont.register_predicate("x_skill_applies_to", domain={"technique"}, range={"knowledge_source"}, family="nope")

    def test_register_ok_is_idempotent_and_validates(self):
        ont.register_predicate("x_skill_applies_to", domain={"technique"}, range={"knowledge_source"},
                               props={"note": "why"}, template="{s} applies to {o}")
        ont.register_predicate("x_skill_applies_to", domain={"technique"}, range={"knowledge_source"})  # re-register
        self.assertEqual(ont.validate_edge("x_skill_applies_to", "technique", "knowledge_source", {}), [])
        self.assertEqual(ont.validate_edge("x_skill_applies_to", "host", "knowledge_source", {}), ["domain:host"])
        self.assertTrue(ont.is_semantic("x_skill_applies_to"))

    def test_register_kind(self):
        with self.assertRaises(ValueError):
            ont.register_kind("note", "evidence")
        with self.assertRaises(ValueError):
            ont.register_kind("x_memory_note", "no_such_class")
        ont.register_kind("x_memory_note", "evidence")
        # a class-level domain accepts the new kind; a kind-level domain (EVIDENCES lists artifact) does not
        ont.register_predicate("x_skill_applies_to", domain={"evidence"}, range={"claim"})
        self.assertEqual(ont.validate_edge("x_skill_applies_to", "x_memory_note", "hypothesis", {}), [])
        self.assertEqual(ont.validate_edge("EVIDENCES", "x_memory_note", "endpoint", {"kind": "n"}), ["domain:x_memory_note"])


class MarkdownDumpTests(unittest.TestCase):
    def test_dump_lists_every_predicate(self):
        table = ont.markdown_table()
        for name in ont.PREDICATES:
            self.assertIn(f"`{name}`", table)
        self.assertEqual(len(table.splitlines()), len(ont.PREDICATES) + 2)
        self.assertTrue(re.match(r"^\| predicate", table))


if __name__ == "__main__":
    unittest.main()


class OutcomeTests(unittest.TestCase):
    """outcome_for: free impact text -> (node key, label, severity)."""

    def test_canonical_outcomes_map_to_one_key_each(self):
        self.assertEqual(ont.outcome_for("0-Click ATO via username lookup"), ("0-click-ato", "0-Click ATO", 10))
        self.assertEqual(ont.outcome_for("zero... 0 click account takeover"), ("0-click-ato", "0-Click ATO", 10))
        self.assertEqual(ont.outcome_for("Account takeover"), ("account-takeover", "Account Takeover", 9))
        self.assertEqual(ont.outcome_for("RCE through upload"), ("remote-code-execution", "Remote Code Execution", 10))
        self.assertEqual(ont.outcome_for("IDOR on orders"), ("unauthorized-data-access-idor", "Unauthorized Data Access (IDOR)", 7))

    def test_unknown_text_is_a_non_canonical_outcome_at_severity_5(self):
        self.assertEqual(ont.outcome_for("some odd impact"), ("some-odd-impact", "some odd impact", 5))

    def test_empty_or_symbol_only_text_is_none(self):
        for value in ("", "   ", None, "!!! ???"):
            self.assertIsNone(ont.outcome_for(value), repr(value))

    def test_specific_pattern_wins_over_generic(self):
        # "0-click ATO" must not be shadowed by the plain "ato" row, whatever the word order
        self.assertEqual(ont.outcome_for("ATO, fully 0-click")[0], "0-click-ato")
        self.assertEqual(ont.outcome_for("ATO needs a click")[0], "account-takeover")

    def test_exempt_kinds_and_expected_hints_are_consistent_with_the_registry(self):
        self.assertTrue({"recon_record", "source_artifact", "learning_event"} <= ont.LINKAGE_EXEMPT_KINDS)
        self.assertFalse(ont.LINKAGE_EXEMPT_KINDS & {"identity", "hypothesis", "finding", "webhook", "technique", "outcome"})
        for kind, names in ont.EXPECTED_LINKS.items():
            self.assertIn(kind, ont.KIND_CLASS)
            for name in names:  # every hinted predicate really exists, or the hint would mislead
                self.assertIsNotNone(ont.canonical_predicate(name), (kind, name))
        self.assertIn("AUTHENTICATES_TO", ont.expected_links("identity"))
        self.assertEqual(ont.expected_links("recon_record"), [])


ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "documentations" / "system" / "20-recon-engine.md"
SKILL = ROOT / ".opencode" / "skills" / "bb-huge" / "SKILL.md"
TABLE_BLOCK = re.compile(r"<!-- BEGIN predicate-table[^>]*-->\n(.*?)\n<!-- END predicate-table -->", re.S)


def _core_table_rows() -> list[str]:
    """`markdown_table()` minus runtime `x_` extension rows (other tests register some in-process)."""
    return [row for row in ont.markdown_table().splitlines() if not row.startswith("| `x_")]


class DocsDriftTests(unittest.TestCase):
    """The docs are generated from the registry: editing one without the other must fail here."""

    def _doc_table(self) -> list[str]:
        """Rows of the generated predicate table inside the doc (fails loudly if the markers are gone)."""
        match = TABLE_BLOCK.search(DOC.read_text())
        self.assertIsNotNone(match, "20-recon-engine.md lost its <!-- BEGIN predicate-table --> block")
        return match.group(1).splitlines()

    def test_doc_table_equals_generated_output(self):
        self.assertEqual(self._doc_table(), _core_table_rows(),
                         "registry changed: rerun `python -m app.services.graph_ontology` and paste the table between the markers")

    def test_every_core_predicate_is_in_the_doc_and_every_doc_predicate_is_registered(self):
        text = DOC.read_text()
        core = {name for name in ont.PREDICATES if not name.startswith("x_")}
        for name in core:
            self.assertIn(f"`{name}`", text, name)
        documented = {m.group(1) for row in self._doc_table() if (m := re.match(r"\| `([A-Za-z_]+)` \|", row))}
        self.assertEqual(documented, core)
        for name in documented:
            self.assertEqual(ont.canonical_predicate(name), name)

    def test_doc_names_the_acme_chain_facts_the_tests_assert(self):
        text = DOC.read_text()
        for needle in ("0.342", "recovery_identifier_abuse", "bypasses_guessability", "api_backend", "user-uuid",
                       "schema_violations", "invalidated", "adapter_errors", "truncated", "Two graphs"):
            self.assertIn(needle, text, needle)

    def test_skill_vocabulary_is_fixed_and_teaches_the_chain_workflow(self):
        text = SKILL.read_text()
        self.assertNotIn("observed, asserted, inferred, structural", text)
        self.assertNotIn("`asserted`", text)
        self.assertIn("observed | inferred | structural | human", text)
        self.assertIn("mode=\"chains\"", text)
        self.assertIn("relation_review", text)
        self.assertIn("replay", text)
