"""bb-init-workspace.py's render/merge functions (hyphenated filename, so import via
importlib like test_harness_parity.py does for the sync scripts). Full coverage lives
in the script's own `--selftest`; this asserts the specific idempotency contract the
merge-block pattern depends on and runs the script's offline self-check end to end."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".opencode/skills/bb-huge/scripts/bb-init-workspace.py"

spec = importlib.util.spec_from_file_location("bb_init_workspace", SCRIPT)
initws = importlib.util.module_from_spec(spec)
spec.loader.exec_module(initws)


class MergeBlockIdempotencyTests(unittest.TestCase):
    def test_recon_navigation_block_merge_is_idempotent(self):
        original = "# Existing hand-written file\n\nCustom program notes.\n"
        once = initws.merge_recon_navigation_block(original)
        twice = initws.merge_recon_navigation_block(once)
        self.assertEqual(once, twice)
        self.assertEqual(once.count(initws.RECON_NAV_START), 1)
        self.assertEqual(once.count(initws.RECON_NAV_END), 1)
        self.assertIn("Custom program notes.", once)
        self.assertIn("bb-recon.md", once)

    def test_all_merge_blocks_are_idempotent(self):
        original = "custom\n"
        for merger in (
            initws.merge_current_work_block,
            initws.merge_script_library_block,
            initws.merge_specialist_pipeline_block,
            initws.merge_recon_navigation_block,
        ):
            once = merger(original)
            twice = merger(once)
            self.assertEqual(once, twice, merger.__name__)

    def test_new_workspace_templates_carry_the_recon_navigation_block(self):
        sample = {
            "id": 1, "name": "Acme", "platform": "hackerone",
            "program_url": "https://example.test", "workspace_slug": "acme",
            "scope_in": "- acme.example.com", "scope_out": "", "notes": "", "summary": "",
        }
        self.assertIn(initws.RECON_NAV_START, initws.render_agents_md(sample))
        self.assertIn(initws.RECON_NAV_START, initws.render_opencode_local(sample))

    def test_context_migration_and_read_only_check(self):
        sample = {
            "id": 7, "name": "Acme", "platform": "intigriti",
            "program_url": "https://example.test", "workspace_slug": "acme",
            "field": "web", "scope_in": "https://acme.test",
            "scope_out": "DoS", "notes": "Safe harbour.", "summary": "",
        }
        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td) / "acme"
            workspace.mkdir()
            (workspace / "opencode.md").write_text("legacy\n")
            initws.migrate_context(sample, workspace)
            self.assertEqual(initws.check_workspace(workspace), [])
            self.assertEqual((workspace / "opencode.md").read_text(), "@CONTEXT.md\n")
            self.assertTrue((workspace / "agent-modules").is_symlink())
            self.assertIn(initws.AGENT_BOOTSTRAP_MARKER, (workspace / "AGENTS.md").read_text())

            # Drift must be detected without repairing or rewriting the file.
            context = workspace / "CONTEXT.md"
            before = context.read_text()
            context.write_text(before + "\nmanual drift\n")
            problems = initws.check_workspace(workspace)
            self.assertIn("hash drift: CONTEXT.md", problems)
            self.assertTrue(context.read_text().endswith("manual drift\n"))

    def test_script_selftest(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--selftest"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("selftest OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
