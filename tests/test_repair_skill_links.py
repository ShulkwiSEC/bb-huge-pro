import tempfile
import unittest
from pathlib import Path

from scripts.repair_skill_links import linked_skill_closure, repair_text, rewrite_catalog_links


class RepairSkillLinksTests(unittest.TestCase):
    def test_repairs_missing_and_redirects_trimmed_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "kept").mkdir()
            (root / "kept" / "SKILL.md").write_text("# kept\n")
            text = "[good](../kept/SKILL.md) [dead](../missing/SKILL.md)"

            repaired, count = repair_text(text, root)
            self.assertEqual(count, 1)
            self.assertEqual(repaired, "[good](../kept/SKILL.md) dead")
            self.assertIn(
                "../../../.opencode/skills/kept/SKILL.md",
                rewrite_catalog_links(repaired, root, set()),
            )

            (root / "kept" / "SKILL.md").write_text("[next](../next/SKILL.md)\n")
            (root / "next").mkdir()
            (root / "next" / "SKILL.md").write_text("# next\n")
            self.assertEqual(linked_skill_closure(root, {"kept"}), {"kept", "next"})


if __name__ == "__main__":
    unittest.main()
