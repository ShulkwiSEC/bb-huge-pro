import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hunt_wrapped as h  # noqa: E402


def make_program(root: Path, slug: str, stages: dict, leads=()):
    state = root / slug / "pipelines" / ".state"
    state.mkdir(parents=True)
    (state / "run-1.json").write_text(json.dumps({"started_at": "2026-05-01T00:00:00Z", "stages": stages}), encoding="utf-8")
    if leads:
        run = root / slug / "pipelines" / "run-1"
        run.mkdir(parents=True)
        (run / "leaks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in leads), encoding="utf-8")


class WrappedTest(unittest.TestCase):
    def test_counts_and_privacy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            skip = {"status": "skipped", "errors": [{"warning": "Skipped by program policy: class port_scan is prohibited"}]}
            make_program(root, "secret-client-corp", {"discovery": {"status": "completed"}, "port_scan": skip, "takeover_scan": skip, "js_deep": {"status": "completed_with_errors"}},
                         leads=[{"identifier": "a.secret-client.test", "kind": "exposed_env", "url": "https://a.secret-client.test/.env"}])
            make_program(root, "another-program", {"discovery": {"status": "completed"}, "fuzz_bypass": {"status": "skipped", "errors": [{"warning": "no input"}]}})
            (root / "empty-program").mkdir()
            stats = h.collect(root)
            self.assertEqual((stats["programs"], stats["runs"], stats["stages_done"]), (2, 2, 3))
            self.assertEqual(stats["gate_said_no"], 2)  # the skip with another reason is not the gate's doing
            self.assertEqual((stats["leads"], stats["high_leads"]), (1, 1))
            self.assertEqual(stats["period"], "2026")
            card = h.render(stats, "demo")
            for private in ("secret-client", "another-program", "a.secret-client.test"):
                self.assertNotIn(private, card)
            self.assertIn(">2<", card)
            self.assertIn("demo&#x27;s hunt", card)

    def test_a_missing_programs_folder_gives_zeros(self):
        self.assertEqual(h.collect(Path("/nonexistent-programs-dir"))["gate_said_no"], 0)


if __name__ == "__main__":
    unittest.main()
