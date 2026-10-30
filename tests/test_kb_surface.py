import importlib.util
import tempfile
import unittest
from pathlib import Path


HOOK = Path(__file__).parents[1] / ".opencode/hooks/kb_surface.py"
SPEC = importlib.util.spec_from_file_location("kb_surface", HOOK)
kb_surface = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kb_surface)


class KnowledgeSurfaceTests(unittest.TestCase):
    def test_script_feedback_summary_is_local_and_compact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "memory" / "snippets").mkdir(parents=True)
            (root / "memory" / "snippets" / "README.md").write_text("# scripts\n")
            feedback = root / "graphify-out" / "memory"
            feedback.mkdir(parents=True)
            (feedback / "script_feedback_one.md").write_text('outcome: "useful"\n')
            (feedback / "script_feedback_two.md").write_text('outcome: "dead_end"\n')

            summary = kb_surface.script_feedback_summary(root)

        self.assertIn("1 like / 1 dislike", summary)
        self.assertIn("bb script rate", summary)


if __name__ == "__main__":
    unittest.main()
