"""403/401 bypass stage (fuzzhttpbypass). The tool binary is faked: no network, no real scanner."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.checkpoint import ScopeGuard, UnitFailure
from app.pipelines.recon import fuzz_bypass as stage


def _finding(classification, category="paths", name="trailing slash", status=200, headers=None):
    return {
        "classification": classification, "category": category, "name": name,
        "request": {"method": "GET", "url": "https://a.example.test/admin/", "headers": headers or {"X-Forwarded-For": "127.0.0.1"}},
        "response": {"status": status, "length": 512, "digest": "deadbeef"},
    }


class FuzzBypassStageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        (self.run_dir / "liveness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
            {"identifier": "a.example.test", "url": "https://a.example.test/admin", "status_code": 403},
            {"identifier": "b.example.test", "url": "https://b.example.test/ok", "status_code": 200},   # not forbidden
            {"identifier": "out.other.test", "url": "https://out.other.test/admin", "status_code": 403},  # out of scope
        ]))
        self.guard = ScopeGuard(["*.example.test"])
        self.state = {"chunk_sizes": {"fuzz_bypass": 20}}

    def test_build_input_keeps_only_in_scope_403_401_rows(self):
        _, rows, units = stage.build_input(self.state, self.run_dir, self.guard)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test"])
        self.assertEqual(len(units), 1)

    def test_execute_keeps_confirmed_and_candidate_drops_changed_and_strips_redacted_headers(self):
        payload = [{
            "url": "https://a.example.test/admin",
            "baseline": {"status": 403},
            "findings": [
                _finding("confirmed", headers={"Authorization": "<redacted>", "X-Forwarded-For": "127.0.0.1"}),
                _finding("candidate", category="headers", name="X-Forwarded-For"),
                _finding("changed", category="methods", name="HEAD"),
            ],
        }]
        items = [{"identifier": "a.example.test", "url": "https://a.example.test/admin"}]

        def fake_run(state_path, stage_name, unit, command, **kwargs):
            if command[0] == "/fake/fuzzhttpbypass":
                Path(command[command.index("--json") + 1]).write_text(json.dumps(payload))
                return []
            raise AssertionError("screenshot step should be the only other caller")

        with patch("app.pipelines.recon.fuzz_bypass._fuzzer_path", return_value="/fake/fuzzhttpbypass"), \
             patch("app.pipelines.recon.fuzz_bypass._run_command", side_effect=fake_run), \
             patch("app.pipelines.recon.fuzz_bypass.load_state", return_value={}), \
             patch("app.pipelines.recon.fuzz_bypass._screenshot", return_value=None):
            rows = stage.execute(self.run_dir / ".state" / "r.json", {"seq": 1}, items).rows  # raw output lands in <tmp>/r, never the cwd

        self.assertEqual(len(rows), 2)  # "changed" dropped
        self.assertEqual({r["classification"] for r in rows}, {"confirmed", "candidate"})
        confirmed = next(r for r in rows if r["classification"] == "confirmed")
        self.assertNotIn("Authorization", confirmed["headers"])          # redacted header never replayed/stored
        self.assertEqual(confirmed["headers"]["X-Forwarded-For"], "127.0.0.1")
        self.assertEqual(confirmed["status_code"], 200)
        self.assertEqual(confirmed["baseline_status"], 403)
        self.assertEqual(confirmed["identifier"], "a.example.test")
        self.assertEqual(confirmed["flags"], ["confirmed:paths"])

    def test_execute_raises_when_fuzzer_missing(self):
        with patch("app.pipelines.recon.fuzz_bypass._fuzzer_path", return_value=None):
            with self.assertRaises(UnitFailure):
                stage.execute(Path("unused"), {"seq": 1}, [{"identifier": "a.example.test", "url": "https://a.example.test/admin"}])

    def test_screenshot_failure_is_swallowed_not_raised(self):
        with patch("app.pipelines.recon.fuzz_bypass._binary", return_value="/usr/bin/httpx"), \
             patch("app.pipelines.recon.fuzz_bypass._run_command", side_effect=RuntimeError("boom")):
            result = stage._screenshot(Path("unused"), {"seq": 1}, self.run_dir, "https://a.example.test/admin", {})
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
