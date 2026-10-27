import pathlib
import re
import unittest

from app.services.vuln_eval import capability_manifest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class VulnerabilityEvaluationParityTests(unittest.TestCase):
    def test_provider_contracts_are_generated_from_identical_canonical_bytes(self):
        relative = pathlib.Path("references/vulnerability-evaluation.md")
        contents = [(ROOT / provider / relative).read_bytes()
                    for provider in (".claude", ".codex", ".opencode")]
        self.assertEqual(contents[0], contents[1])
        self.assertEqual(contents[0], contents[2])
        self.assertIn(capability_manifest()["ruleset_version"].encode(), contents[0])
        self.assertTrue((ROOT / ".claude/agents/vulnerability-evaluator.md").is_file())
        self.assertTrue((ROOT / ".codex/agents/vulnerability-evaluator.toml").is_file())
        self.assertTrue((ROOT / ".opencode/agents/vulnerability-evaluator.md").is_file())
        for provider in (".claude", ".codex", ".opencode"):
            self.assertTrue((ROOT / provider / "skills/vulnerability-evaluation/SKILL.md").is_file())
        skills = [(ROOT / provider / "skills/vulnerability-evaluation/SKILL.md").read_text()
                  for provider in (".claude", ".codex", ".opencode")]
        normalized = [text.replace(provider, ".provider")
                      for text, provider in zip(skills, (".claude", ".codex", ".opencode"))]
        self.assertEqual(normalized[0], normalized[1])
        self.assertEqual(normalized[0], normalized[2])
        self.assertTrue(all("bb_evaluate_vulnerability" in text for text in skills))

        blueprint = pathlib.Path("references/Autonomous-Vuln-Eval-Specs")
        for name in (
            "00-MASTER-DIRECTIVE.md", "01-Architecture-and-State-Machine.md",
            "02-Codex-Implementation.md", "03-Claude-Implementation.md",
            "04-OpenCode-Implementation.md", "05-Shared-Python-Logic.md",
        ):
            copies = []
            for provider in (".claude", ".codex", ".opencode"):
                text = (ROOT / provider / blueprint / name).read_text()
                for namespace in (".claude", ".codex", ".opencode"):
                    text = text.replace(namespace, ".provider")
                copies.append(text)
            self.assertEqual(copies[0], copies[1])
            self.assertEqual(copies[0], copies[2])

    def test_manifest_pins_shared_states_profiles_and_limits(self):
        manifest = capability_manifest()
        self.assertEqual(manifest["manifest_version"], "2.0")
        self.assertEqual(manifest["schema_version"], "2.0")
        self.assertEqual(manifest["ruleset_version"], "vuln-eval-2")
        self.assertEqual(manifest["lifecycle_version"], "vuln-lifecycle-2")
        self.assertEqual(manifest["evidence_profile_version"], "evidence-profiles-2")
        self.assertEqual(manifest["limits"], {
            "validation_repairs": 1, "report_repairs": 1, "adversarial_passes": 1,
            "chain_depth": 2, "chain_expansions": 4,
        })
        self.assertEqual(len(manifest["profiles"]), 7)
        self.assertIn("TRIAGED", manifest["transition_graph"]["UNDER_REVIEW"])
        self.assertIn("VALIDATED", manifest["decision_codes"])
        self.assertEqual(len(manifest["asset_types"]), 11)

    # test_harness_drift_detectors_pass removed 2026-10-26: asserted
    # sync_codex_harness.py/sync_opencode_harness.py --check passed clean.
    # Those scripts are deprecated — .claude/, .codex/, .opencode/ are now
    # three independently hand-authored harnesses, so "matches generator
    # output" is no longer a meaningful correctness signal (see
    # tests/test_harness_parity.py's test_doctrine_files_byte_identical_across_harnesses
    # for the replacement check on cross-cutting doctrine files).

    def test_no_application_status_writer_bypasses_transition_core(self):
        pattern = re.compile(r"finding\.(?:status|lifecycle_state)\s*(?<![=!<>])=(?!=)")
        offenders = []
        for path in (ROOT / "app").rglob("*.py"):
            if path.name == "vuln_eval.py":
                continue
            for number, line in enumerate(path.read_text().splitlines(), 1):
                if pattern.search(line):
                    offenders.append(f"{path.relative_to(ROOT)}:{number}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
