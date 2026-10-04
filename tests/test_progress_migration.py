import importlib.util
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "migrate_progress.py"
SPEC = importlib.util.spec_from_file_location("migrate_progress", SCRIPT)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


class ProgressMigrationTests(unittest.TestCase):
    def test_migration_keeps_current_state_and_drops_attempt_history(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / ".bb-hunt-progress").write_text(
                "## Objective\nFind authorization bypass.\n\n"
                "## Current hypothesis\nTenant binding may be missing.\n\n"
                "## Attempts\nSearch A failed.\nSearch B failed.\n\n"
                "## Next action\nCompare tenant A and B invoice access.\n",
                encoding="utf-8",
            )

            result = MIGRATION.from_legacy(workspace)

            self.assertIn("Find authorization bypass.", result)
            self.assertIn("Tenant binding may be missing.", result)
            self.assertIn("Compare tenant A and B invoice access.", result)
            self.assertNotIn("Search A failed", result)
            for section in MIGRATION.SECTIONS:
                self.assertIn(f"## {section}", result)

    def test_migration_filters_secret_like_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / ".bb-hunt-progress").write_text(
                "## Objective\nResume account recovery\npassword=unsafe\n\n"
                "## Next action\nCheck token expiry\n",
                encoding="utf-8",
            )
            result = MIGRATION.from_legacy(workspace)
            self.assertNotIn("unsafe", result)
            self.assertIn("Resume account recovery", result)


if __name__ == "__main__":
    unittest.main()
