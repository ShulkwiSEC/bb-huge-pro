import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "install_codex_prompts.py"


class InstallCodexPromptsTests(unittest.TestCase):
    def test_preserves_existing_prompt_and_accepts_managed_link(self):
        with tempfile.TemporaryDirectory() as home:
            prompts = Path(home) / ".codex" / "prompts"
            prompts.mkdir(parents=True)
            existing = prompts / "self-improve.md"
            existing.write_text("mine")
            env = {**os.environ, "HOME": home}

            result = subprocess.run(
                ["python3", SCRIPT], env=env, capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(existing.read_text(), "mine")

            existing.unlink()
            existing.symlink_to(ROOT / ".codex" / "prompts" / "self-improve.md")
            subprocess.run(["python3", SCRIPT], env=env, check=True)


if __name__ == "__main__":
    unittest.main()
