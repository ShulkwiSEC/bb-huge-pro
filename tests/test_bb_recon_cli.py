import subprocess
import sys
import unittest
from pathlib import Path

BB = Path(__file__).resolve().parents[1] / ".opencode" / "skills" / "bb-huge" / "scripts" / "bb.py"


class BbReconCliHelpTest(unittest.TestCase):
    def test_recon_subcommands_have_working_help(self):
        for action in ("start", "resume", "sync", "status", "query"):
            result = subprocess.run(
                [sys.executable, str(BB), "recon", action, "--help"],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("usage:", result.stdout)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
