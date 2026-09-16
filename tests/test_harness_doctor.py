import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.harness_doctor import _skills, codex_config, install_codex_mcp, remove_codex_mcp, report


class HarnessDoctorTests(unittest.TestCase):
    def test_tracked_agents_skill_aliases_are_not_reported_as_shadows(self):
        result = _skills()
        self.assertNotIn(".agents/skills", result["shadow_paths"])
        self.assertIn(".claude/skills/academic-paper-reviewer", result["aliases"])
        self.assertEqual(result["broken_links"], [])
        self.assertTrue(result["generated_provider_paths"])

    def test_project_codex_mcp_is_effective(self):
        result = report()["codex_mcp"]
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["source"], "project")

    def test_managed_codex_mcp_round_trip_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"CODEX_HOME": directory}
        ):
            path = codex_config()
            path.write_text('model = "test"\n')
            self.assertEqual(install_codex_mcp(path), "installed")
            installed = path.read_text()
            self.assertEqual(install_codex_mcp(path), "already installed")
            self.assertEqual(path.read_text(), installed)
            self.assertEqual(remove_codex_mcp(path), "removed")
            self.assertEqual(path.read_text(), 'model = "test"\n')
            self.assertEqual(remove_codex_mcp(path), "already absent")

    def test_conflicting_entry_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[mcp_servers.bb-huge]\ncommand = "other"\n')
            with self.assertRaises(RuntimeError):
                install_codex_mcp(path)
            self.assertIn('command = "other"', path.read_text())


if __name__ == "__main__":
    unittest.main()
