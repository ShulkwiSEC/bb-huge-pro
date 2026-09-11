import importlib.util
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


CLI_PATH = Path(__file__).parents[1] / ".claude/skills/bb-huge/scripts/bb.py"
SPEC = importlib.util.spec_from_file_location("bb_cli", CLI_PATH)
bb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bb)


class CliContractTests(unittest.TestCase):
    def run_cli(self, argv, responses):
        calls = []

        def request(method, path, body=None):
            calls.append((method, path, body))
            return responses[path]

        output = io.StringIO()
        with patch.object(bb, "req", side_effect=request), patch.object(sys, "argv", ["bb", *argv]), redirect_stdout(output):
            code = bb.main()
        return code, output.getvalue(), calls

    def test_hunt_dry_run_uses_plan_endpoint(self):
        path = "/programs/7/hunt/plan"
        code, output, calls = self.run_cli(
            ["hunt", "start", "--program", "7", "--dry-run", "--json"],
            {path: {"runnable_live": True, "options": {"maxBudgetUsd": None}}},
        )
        self.assertEqual(code, 0)
        self.assertIn('"runnable_live": true', output)
        self.assertEqual(calls[0][:2], ("GET", path))

    def test_work_list_combines_shared_portal_records(self):
        code, output, _ = self.run_cli(
            ["work", "list", "--program", "7", "--json"],
            {
                "/programs/7/observations": [{"id": 1, "title": "signal", "status": "open"}],
                "/programs/7/hypotheses": [],
                "/findings?program_id=7": {"findings": []},
            },
        )
        self.assertEqual(code, 0)
        self.assertIn('"kind": "observation"', output)

    def test_inbox_answer_uses_answer_endpoint(self):
        path = "/inbox/abc/answer"
        code, output, calls = self.run_cli(
            ["inbox", "answer", "abc", "--answer", "approved"],
            {path: {"id": "abc", "status": "answered"}},
        )
        self.assertEqual(code, 0)
        self.assertIn("answered abc", output)
        self.assertEqual(calls[0], ("PATCH", path, {"answer": "approved"}))

    def test_interactive_console_quit_does_not_stop_worker(self):
        with patch.object(bb, "req") as request, patch.object(sys, "argv", ["bb", "console", "--program", "7"]), \
             patch("builtins.input", return_value="/quit"), redirect_stdout(io.StringIO()):
            self.assertEqual(bb.main(), 0)
        self.assertFalse(any("hunt/stop" in str(call) for call in request.call_args_list))


if __name__ == "__main__":
    unittest.main()
