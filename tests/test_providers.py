import unittest

from app.providers import (
    hunt_instructions,
    field_role,
    skill_names,
    report_reference,
    methodology_reference,
)


class ProviderInstructionsTests(unittest.TestCase):
    def test_field_role_normalizes_and_defaults(self):
        self.assertEqual(field_role("web"), "web")
        self.assertEqual(field_role("Source Code"), "source_code")
        self.assertEqual(field_role("android"), "mobile")
        self.assertEqual(field_role("pwn"), "binary")
        self.assertEqual(field_role(None), "web")
        self.assertEqual(field_role("nonsense"), "web")

    def test_methodology_reference_per_field(self):
        self.assertEqual(methodology_reference("mobile"), "mobile-methodology.md")
        self.assertEqual(methodology_reference("binary"), "binary-analysis-methodology.md")
        self.assertEqual(methodology_reference("source_code"), "source-code-audit-methodology.md")

    def test_report_reference_platform_then_field(self):
        # platform-specific wins
        self.assertEqual(report_reference("HackerOne", "web"), "hackerone-report-writing.md")
        self.assertEqual(report_reference("bugbounty.sa", "web"), "report-style-bugbountysa.txt")
        # unknown platform → field template
        self.assertEqual(report_reference("private", "mobile"), "mobile-report-templates.md")

    def test_skill_names_core_plus_techstack_deduped(self):
        skills = skill_names("web", tech_stack=["GraphQL API", "JWT auth"])
        self.assertIn("bb-huge", skills)          # field core
        self.assertIn("hunt-graphql", skills)     # tech-stack targeted
        self.assertIn("hunt-jwt-crypto", skills)
        self.assertIn("triage-validation", skills)  # lifecycle appended
        self.assertEqual(len(skills), len(set(skills)))  # deduped
        # a field with no matching tech still returns its core + lifecycle
        self.assertIn("android-pentesting-tricks", skill_names("mobile"))

    def test_hunt_instructions_assembles_with_harness_and_field(self):
        prompt = hunt_instructions("web", tech_stack=["GraphQL"], backend="codex", platform="hackerone")
        self.assertIn(".codex", prompt)            # harness namespace injected
        self.assertNotIn(".claude", prompt)        # not another provider's namespace
        self.assertIn("Field: **web**", prompt)
        self.assertIn("bb-eligible-vulnerabilities.md", prompt)  # field methodology named
        self.assertIn("hackerone-report-writing.md", prompt)     # report ref named
        self.assertIn("hunt-graphql", prompt)                    # tech skill listed
        # load-bearing safety rules present
        self.assertIn("scope", prompt.lower())
        self.assertIn("operator approval", prompt.lower())
        self.assertIn("hot/warm/cold", prompt)

    def test_bad_backend_falls_back_to_claude(self):
        prompt = hunt_instructions("web", backend="bogus")
        self.assertIn(".claude", prompt)

    def test_reasoning_regression_contract_is_in_every_prompt(self):
        prompt = hunt_instructions("mobile", backend="claude").lower()
        for contract in (
            "reconcile that checkpoint", "last successful boundary", "first failing boundary",
            "reject shallow handoffs", "record the dead end", "locally recoverable error",
            "open only cited notes",
        ):
            self.assertIn(contract, prompt)


if __name__ == "__main__":
    unittest.main()
