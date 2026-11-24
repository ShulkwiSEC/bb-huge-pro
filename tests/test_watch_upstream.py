import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import watch_upstream as w  # noqa: E402


def snap(tools, skills):
    return {"tools": {n: {"repo": f"o/{n}", "version": v} for n, v in tools.items()}, "skill_sources": {r: {"head": h} for r, h in skills.items()}}


class DiffTest(unittest.TestCase):
    def test_nothing_moved_renders_nothing(self):
        a = snap({"nuclei": "v3.1"}, {"o/skills": "abc"})
        self.assertEqual(w.render(w.diff(a, a)), "")

    def test_a_new_tool_version_and_a_new_skill_commit_are_reported(self):
        old, new = snap({"nuclei": "v3.1", "ffuf": "v2.0"}, {"o/skills": "abc"}), snap({"nuclei": "v3.2", "ffuf": "v2.0"}, {"o/skills": "def"})
        changes = w.diff(old, new)
        self.assertEqual([c[0] for c in changes["tools"]], ["nuclei"])
        report = w.render(changes)
        self.assertIn("| nuclei | v3.1 | v3.2 |", report)
        self.assertIn("https://github.com/o/skills/compare/abc...def", report)
        self.assertIn("prompts your agents will follow", report)  # skill updates carry the warning

    def test_a_fetch_that_failed_this_time_is_not_a_change(self):
        old, new = snap({"nuclei": "v3.1"}, {"o/skills": "abc"}), snap({"nuclei": None}, {"o/skills": None})
        self.assertEqual(w.render(w.diff(old, new)), "")

    def test_tools_added_to_the_watch_list_are_listed_separately(self):
        changes = w.diff(snap({}, {}), snap({"kiterunner": "v1.0"}, {}))
        self.assertEqual(changes["tools"], [])
        self.assertEqual([t[0] for t in changes["new_tools"]], ["kiterunner"])

    def test_snapshot_uses_the_injected_fetchers_and_the_real_skill_sources(self):
        s = w.snapshot(fetch_newest=lambda repo: "v1", fetch_head=lambda repo: "sha")
        self.assertEqual(set(s["tools"]), set(w.TOOLS))
        self.assertTrue(s["skill_sources"])
        self.assertTrue(all(v["head"] == "sha" for v in s["skill_sources"].values()))


if __name__ == "__main__":
    unittest.main()
