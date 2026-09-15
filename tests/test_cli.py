import importlib.util
import io
import json
import tempfile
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

    def test_workspace_sync_has_structured_output(self):
        path = "/programs/7/workspace/sync"
        code, output, calls = self.run_cli(
            ["workspace", "sync", "--program", "7", "--json"],
            {path: {"program_id": 7, "files_written": 4}},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["status"], "ok")
        self.assertEqual(calls, [("POST", path, {})])

    def test_observation_create_dry_run_does_not_call_portal(self):
        code, output, calls = self.run_cli(
            ["observation", "create", "--program", "7", "--title", "Signal", "--dry-run", "--json"],
            {},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["data"]["method"], "POST")
        self.assertEqual(calls, [])

    def test_evaluation_run_reads_facts_file_and_emits_stable_json(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as facts:
            json.dump({"technical_validity": {"behavior_confirmed": True}}, facts)
            facts.flush()
            path = "/evaluations/run"
            code, output, calls = self.run_cli(
                ["evaluation", "run", "--hypothesis", "9", "--phase", "validation", "--facts-file", facts.name, "--json"],
                {path: {"decision": "NEEDS_VALIDATION"}},
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["data"]["decision"], "NEEDS_VALIDATION")
        self.assertEqual(calls[0][2]["hypothesis_id"], 9)

    def test_pattern_match_routes_to_compact_program_api(self):
        path = "/programs/7/patterns/match"
        code, output, calls = self.run_cli(
            ["pattern", "match", "--program", "7", "--limit", "3", "--json"],
            {path: {"matches": [], "registry_generation": 1}},
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["data"]["registry_generation"], 1)
        self.assertEqual(calls, [("POST", path, {"limit": 3, "explain": True})])

if __name__ == "__main__":
    unittest.main()
