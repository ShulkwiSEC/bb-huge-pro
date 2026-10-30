import importlib.util
import io
import json
import tempfile
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch


CLI_PATH = Path(__file__).parents[1] / ".opencode/skills/bb-huge/scripts/bb.py"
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

    def test_script_query_uses_vulnerability_facet_and_structured_output(self):
        completed = Mock(returncode=0, stdout="NODE IDOR method", stderr="")
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            graph = Path(directory) / "graph.json"
            graph.touch()
            with patch.object(bb, "GRAPH_PATH", graph), \
                    patch.object(bb, "GRAPH_PYTHON", Path(directory) / ".graphify_python"), \
                    patch.object(bb.shutil, "which", return_value="/usr/bin/graphify"), \
                    patch.object(bb.subprocess, "run", return_value=completed) as run, \
                    patch.object(sys, "argv", ["bb", "script", "query", "idor", "--json"]), \
                    redirect_stdout(output):
                code = bb.main()

        self.assertEqual(code, 0)
        data = json.loads(output.getvalue())["data"]
        self.assertEqual(data["result"], "NODE IDOR method")
        self.assertIn("vulnerability idor", data["query"])
        self.assertIn("--graph", run.call_args.args[0])

    def test_graph_query_missing_index_is_actionable(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(bb, "GRAPH_PATH", Path(directory) / "missing.json"), \
                patch.object(sys, "argv", ["bb", "graph", "retrieve-method", "aws ssrf", "--json"]), \
                redirect_stdout(output), patch("sys.stderr", new=output):
            code = bb.main()

        self.assertEqual(code, 3)
        error = json.loads(output.getvalue())["error"]
        self.assertEqual(error["code"], "GRAPH_NOT_FOUND")
        self.assertEqual(error["fix"], "Run: memory/rebuild.sh")

    def test_recon_query_with_program_reads_that_programs_own_graph(self):
        # Regression guard: `bb recon query` used to always hit the shared
        # repo-wide graph, so per-program recon data (which never lands in
        # that graph — see app/pipelines/recon/sync) was unreachable by ID.
        # Must resolve under recon/graphify-out, NOT the workspace-root
        # graphify-out (a symlink to the shared graph — see
        # app.pipelines.recon.sync._reindex_program_graph); regressing to the
        # workspace root would silently point queries at shared, all-programs
        # data instead of this program's own recon graph.
        completed = Mock(returncode=0, stdout="NODE www.bmc.nl", stderr="")
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            root_graph = Path(directory) / "root-graph.json"
            root_graph.touch()
            program_graph = Path(directory) / "programs" / "bmc" / "recon" / "graphify-out" / "graph.json"
            program_graph.parent.mkdir(parents=True)
            program_graph.touch()

            def request(method, path, body=None):
                self.assertEqual(path, "/programs")
                return [{"id": 7, "workspace_slug": "bmc"}]

            with patch.object(bb, "req", side_effect=request), \
                    patch.object(bb, "GRAPH_PATH", root_graph), \
                    patch.object(bb, "PROGRAMS_ROOT", Path(directory) / "programs"), \
                    patch.object(bb, "GRAPH_PYTHON", Path(directory) / ".graphify_python"), \
                    patch.object(bb.shutil, "which", return_value="/usr/bin/graphify"), \
                    patch.object(bb.subprocess, "run", return_value=completed) as run, \
                    patch.object(sys, "argv", ["bb", "recon", "query", "www.bmc.nl", "--program", "7", "--json"]), \
                    redirect_stdout(output):
                code = bb.main()

        self.assertEqual(code, 0)
        data = json.loads(output.getvalue())["data"]
        self.assertEqual(data["graph"], str(program_graph))
        self.assertIn(str(program_graph), run.call_args.args[0])

    def test_script_rate_maps_like_to_graphify_useful(self):
        completed = Mock(returncode=0, stdout="Saved feedback.md\n", stderr="")
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(bb, "REPO_ROOT", Path(directory)), \
                patch.object(bb, "GRAPH_PYTHON", Path(directory) / ".graphify_python"), \
                patch.object(bb.shutil, "which", return_value="/usr/bin/graphify"), \
                patch.object(bb.subprocess, "run", return_value=completed) as run, \
                patch.object(sys, "argv", ["bb", "script", "rate", "authz-sweep", "--like",
                                           "--reason", "confirmed role differential", "--json"]), \
                redirect_stdout(output):
            code = bb.main()

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["data"]["outcome"], "useful")
        command = run.call_args.args[0]
        self.assertIn("save-result", command)
        self.assertEqual(command[command.index("--outcome") + 1], "useful")

    def test_script_score_counts_local_graphify_feedback(self):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            feedback = Path(directory) / "graphify-out" / "memory"
            feedback.mkdir(parents=True)
            (feedback / "script_feedback_like.md").write_text(
                '---\ntype: "script_feedback"\noutcome: "useful"\nsource_nodes: ["authz-sweep"]\n---\n'
            )
            (feedback / "script_feedback_dislike.md").write_text(
                '---\ntype: "script_feedback"\noutcome: "dead_end"\nsource_nodes: ["authz-sweep"]\n---\n'
            )
            with patch.object(bb, "REPO_ROOT", Path(directory)), \
                    patch.object(sys, "argv", ["bb", "script", "score", "authz-sweep", "--json"]), \
                    redirect_stdout(output):
                code = bb.main()

        self.assertEqual(code, 0)
        data = json.loads(output.getvalue())["data"]
        self.assertEqual((data["likes"], data["dislikes"], data["score"]), (1, 1, 0))

if __name__ == "__main__":
    unittest.main()
