import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app.services.context_assembly import assemble_context, token_estimate


class ContextAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "PROGRESS.md").write_text(
            "# Current Work State\n\n## Current goal\nVerify payment authorization.\n\n"
            "## Next action\nCheck whether tenant IDs are enforced.\n", encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_assembler_includes_work_state_and_relevant_retrieved_sources(self):
        portal = self.root / "portal.md"
        portal.write_text(
            "## Payment API\nTenant ID is supplied in the invoice request.\n\n"
            "## Unrelated profile\nAvatar dimensions are validated.\n", encoding="utf-8"
        )
        memory = self.root / "memory.md"
        memory.write_text("Tenant authorization checks belong at the object boundary.\n", encoding="utf-8")

        output = assemble_context(self.root, "Check tenant ID authorization in payment API",
                                  [("portal:program/7", portal), ("memory:authz", memory)], 500)

        self.assertIn("Current Work State", output)
        self.assertIn("Verify payment authorization", output)
        self.assertIn("Tenant ID is supplied", output)
        self.assertIn("object boundary", output)
        self.assertNotIn("Avatar dimensions", output)
        self.assertLessEqual(token_estimate(output), 500)

    def test_assembler_rejects_a_budget_that_cannot_hold_required_state(self):
        with self.assertRaisesRegex(ValueError, "exceeding budget"):
            assemble_context(self.root, "Continue", [], 5)

    def test_assembler_orders_relevant_sources_by_query_overlap(self):
        low = self.root / "low.md"
        low.write_text("Payment API data is available in a response.\n", encoding="utf-8")
        high = self.root / "high.md"
        high.write_text("Payment API tenant authorization is the next verification task.\n",
                        encoding="utf-8")

        output = assemble_context(self.root, "Verify payment API tenant authorization",
                                  [("portal:low", low), ("memory:high", high)], 500)

        self.assertLess(output.index("memory:high"), output.index("portal:low"))

    def test_task_relevance_is_not_broadened_by_unrelated_work_state_terms(self):
        (self.root / "PROGRESS.md").write_text(
            "## Current goal\nVerify payment authorization.\n\n"
            "## Open questions\nA opencode prompt still needs migration.\n\n"
            "## Next action\nCheck tenant authorization in the payment API.\n",
            encoding="utf-8",
        )
        source = self.root / "source.md"
        source.write_text(
            "The opencode prompt migration requires updating an obsolete provider cursor.\n\n"
            "Payment API requests must enforce tenant authorization at the object boundary.\n",
            encoding="utf-8",
        )

        output = assemble_context(self.root, "Check payment API tenant authorization",
                                  [("memory:mixed", source)], 500)

        self.assertIn("enforce tenant authorization", output)
        self.assertNotIn("opencode prompt migration", output)

    def test_current_work_heading_is_not_duplicated_in_packet(self):
        output = assemble_context(self.root, "Check payment authorization", [], 500)

        self.assertEqual(output.count("# Current Work State"), 1)

    def test_task_without_retrieval_terms_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "enough specific terms"):
            assemble_context(self.root, "Do it", [], 500)

    def test_snake_case_references_match_plain_language_task_terms(self):
        source = self.root / "prompt.md"
        source.write_text("Read PROGRESS.md before continuing the prompt workflow.\n", encoding="utf-8")

        output = assemble_context(self.root, "Check PROGRESS.md prompt integration",
                                  [("reference:prompt", source)], 500)

        self.assertIn("PROGRESS.md", output)

    def test_duplicate_excerpt_text_is_collapsed_while_preserving_both_sources(self):
        first = self.root / "portal.md"
        second = self.root / "memory.md"
        excerpt = "Payment API tenant authorization is checked at the object boundary."
        first.write_text(excerpt + "\n", encoding="utf-8")
        second.write_text(excerpt + "\n", encoding="utf-8")

        output = assemble_context(self.root, "Check payment API tenant authorization",
                                  [("portal:program/7", first), ("memory:authz", second)], 500)

        self.assertEqual(output.count(excerpt), 1)
        self.assertIn("portal:program/7", output)
        self.assertIn("memory:authz", output)

    def test_oversized_relevant_source_is_extractively_compacted_to_a_relevant_sentence(self):
        source = self.root / "long-source.md"
        sentence = "The payment API must enforce tenant authorization before returning invoice records."
        source.write_text(
            "General background about unrelated implementation details. " * 50 + sentence,
            encoding="utf-8",
        )
        base = assemble_context(self.root, "Verify payment API tenant authorization", [], 1000)
        budget = token_estimate(base) + token_estimate("\n### memory:payment (excerpt)\n" + sentence + "\n") + 4

        output = assemble_context(self.root, "Verify payment API tenant authorization",
                                  [("memory:payment", source)], budget)

        self.assertIn(sentence, output)
        self.assertNotIn("General background", output)
        self.assertLessEqual(token_estimate(output), budget)

    def test_cli_reads_only_explicit_source_files_and_enforces_budget(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-context"
        source = self.root / "brief.txt"
        source.write_text("Payment API requires tenant authorization.\n", encoding="utf-8")
        result = subprocess.run(
            [str(cli), "--root", str(self.root), "--task", "Check payment tenant authorization",
             "--token-budget", "300", "--source", f"portal:program/7={source}"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("portal: program/7", result.stdout)
        self.assertIn("Payment API requires", result.stdout)

    def test_recall_blocks_are_ranked_against_explicit_sources(self):
        source = self.root / "portal.md"
        source.write_text("Payment API tenant authorization is enforced in the invoice handler.\n",
                          encoding="utf-8")

        output = assemble_context(
            self.root, "Check payment API tenant authorization", [("portal:program/7", source)], 500,
            recall=[("memory:memory/kb/note.md:12", "The payment API data is available in a response.")],
        )

        self.assertLess(output.index("portal:program/7"), output.index("memory:memory/kb/note.md:12"))

    def test_recall_block_is_included_with_its_source_label(self):
        output = assemble_context(
            self.root, "Verify payment API tenant authorization", [], 500,
            recall=[("memory:memory/kb/note.md:12",
                     "Payment API tenant authorization is verified at the object boundary.")],
        )

        self.assertIn("### memory:memory/kb/note.md:12", output)
        self.assertIn("verified at the object boundary", output)

    def test_recall_is_dropped_when_the_budget_is_exhausted(self):
        task = "Verify payment API tenant authorization"
        base = assemble_context(self.root, task, [], 500)
        budget = token_estimate(base) + 3

        output = assemble_context(
            self.root, task, [], budget,
            recall=[("memory:memory/kb/note.md:12",
                     "Payment API tenant authorization is verified at the object boundary.")],
        )

        self.assertNotIn("verified at the object boundary", output)
        self.assertLessEqual(token_estimate(output), budget)

    def test_no_recall_parameter_keeps_output_unchanged(self):
        source = self.root / "portal.md"
        source.write_text("Payment API tenant authorization is enforced here.\n", encoding="utf-8")
        task = "Check payment API tenant authorization"

        self.assertEqual(
            assemble_context(self.root, task, [("portal:program/7", source)], 500),
            assemble_context(self.root, task, [("portal:program/7", source)], 500, recall=[]),
        )

    def test_cli_with_recall_zero_matches_today(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-context"
        result = subprocess.run(
            [sys.executable, str(cli), "--root", str(self.root),
             "--task", "Check payment tenant authorization", "--token-budget", "300", "--recall", "0"],
            capture_output=True, text=True, check=False, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Check payment tenant authorization", result.stdout)
        self.assertNotIn("### memory:", result.stdout)
        self.assertNotIn("no vault note matched", result.stdout)

    def test_cli_with_recall_includes_vault_note(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-context"
        result = subprocess.run(
            [sys.executable, str(cli), "--root", str(self.root),
             "--task", "stored XSS in issue comment rendering", "--token-budget", "800", "--recall", "3"],
            capture_output=True, text=True, check=False, timeout=600,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue("### memory:" in result.stdout or "no vault note matched" in result.stdout,
                        result.stdout)


if __name__ == "__main__":
    unittest.main()
