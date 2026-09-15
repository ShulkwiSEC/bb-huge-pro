import json
import subprocess
import runpy
import tempfile
import unittest
from pathlib import Path

from app.continuity import (
    ConcurrentCheckpointError,
    checkpoint,
    history,
    initialize,
    initialize_ref,
    read_checkpoint,
    read_head,
    read_ref,
    state_from_progress,
    update_task_ref,
)


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = {"mission": {"kind": "development", "id": "test"}, "phase": "ready"}

    def tearDown(self):
        self.temp.cleanup()

    def test_checkpoints_are_immutable_and_head_is_compare_and_swap(self):
        first = initialize(self.root, self.state, actor="codex")
        second = checkpoint(self.root, {**self.state, "phase": "active"}, actor="claude",
                            reason="started", expected_head=first)
        self.assertEqual(read_head(self.root), second)
        self.assertEqual(read_checkpoint(self.root, first)["state"]["phase"], "ready")
        self.assertEqual(read_checkpoint(self.root, second)["parent"], first)
        self.assertEqual(len(history(self.root)), 2)
        with self.assertRaises(ConcurrentCheckpointError):
            checkpoint(self.root, self.state, actor="opencode", reason="stale", expected_head=first)

    def test_task_refs_require_the_version_the_writer_read(self):
        claim = {"owner": "codex", "lease_expires_at": "2026-09-13T02:00:00Z"}
        update_task_ref(self.root, "repo:change:1", claim, expected=None)
        with self.assertRaises(ConcurrentCheckpointError):
            update_task_ref(self.root, "repo:change:1", {"owner": "claude"}, expected=None)
        update_task_ref(self.root, "repo:change:1", None,
                        expected={"task_key": "repo:change:1", **claim})

    def test_worker_ref_does_not_move_aggregate_head(self):
        aggregate = initialize(self.root, self.state, actor="codex")
        worker = initialize_ref(self.root, "refs/workers/session-1", self.state,
                                actor="codex", reason="fork")
        checkpoint(self.root, {**self.state, "phase": "active"}, actor="codex", reason="work",
                   expected_head=worker, ref="refs/workers/session-1")
        self.assertEqual(read_head(self.root), aggregate)
        self.assertNotEqual(read_ref(self.root, "refs/workers/session-1"), aggregate)

    def test_workspace_sync_skips_swarm_workers(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_workspace_sync.py"
        is_worker = runpy.run_path(hook)["is_worker"]
        self.assertFalse(is_worker(self.root))
        (self.root / ".bb-worktree.json").write_text("{}")
        self.assertTrue(is_worker(self.root))

    def test_codex_stop_continues_active_mission_once(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_checkpoint_hook.py"
        stop_output = runpy.run_path(hook)["_codex_stop_output"]
        state = {"phase": "hunting", "next_action": "Test the next in-scope host."}
        self.assertEqual(stop_output(state, {})["decision"], "block")
        self.assertEqual(stop_output({**state, "stop_continuation_count": 2}, {})["decision"], "block")
        self.assertEqual(stop_output({**state, "stop_continuation_count": 3}, {}), {})
        self.assertEqual(stop_output({**state, "phase": "completed"}, {}), {})

    def test_checkpoint_hook_tolerates_legacy_and_missing_mission(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_checkpoint_hook.py"
        mission_of = runpy.run_path(hook)["_mission_of"]
        self.assertEqual(mission_of({"mission": {"id": "m", "kind": "development"}})["id"], "m")
        legacy = mission_of({"program_id": 18, "status": "active"})
        self.assertEqual((legacy["id"], legacy["kind"], legacy["program_id"]), ("program-18", "program", 18))
        self.assertEqual(mission_of({})["kind"], "development")

    def test_checkpoint_hook_runs_over_legacy_head_with_progress(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_checkpoint_hook.py"
        initialize(self.root, {"program_id": 18, "status": "active", "next_action": "keep going"}, actor="codex")
        (self.root / ".bb-hunt-progress").write_text("## Status\nactive\n\n## Objective\ntest\n")
        process = subprocess.run(["python", str(hook), "--provider", "claude", "--event", "session_start"],
                                 cwd=self.root, input=b"{}", capture_output=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(read_checkpoint(self.root)["state"]["mission"]["id"], "program-18")

    def test_opencode_checkpoint_does_not_wait_for_tui_stdin(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_checkpoint_hook.py"
        process = subprocess.Popen(
            ["python", str(hook), "--provider", "opencode", "--event", "session.idle"],
            cwd=self.root, stdin=subprocess.PIPE,
        )
        try:
            self.assertEqual(process.wait(timeout=2), 0)
        finally:
            if process.poll() is None:
                process.kill()
            if process.stdin:
                process.stdin.close()

    def test_opencode_workspace_sync_does_not_wait_for_tui_stdin(self):
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_workspace_sync.py"
        process = subprocess.Popen(
            ["python", str(hook), "--provider", "opencode", "--tool", "bb_update_program"],
            cwd=self.root, stdin=subprocess.PIPE,
        )
        try:
            self.assertEqual(process.wait(timeout=2), 0)
        finally:
            if process.poll() is None:
                process.kill()
            if process.stdin:
                process.stdin.close()

    def test_legacy_progress_becomes_structured_state(self):
        state = state_from_progress(
            "Status: hunting\nSession ID: c1\nUpdated at: now\n\n## Objective\nFind proof.\n\n"
            "## Active claim\nTask key: p:test:1\nOwner: codex\nClaimed at: now\n\n"
            "## Completed task keys\n- p:test:0\n\n## Next action\nVerify it.\n",
            mission_id="program:1", mission_kind="program", program_id=1,
        )
        self.assertEqual(state["phase"], "hunting")
        self.assertEqual(state["active_claim"]["owner"], "codex")
        self.assertEqual(state["completed_task_keys"], ["p:test:0"])
        json.dumps(state)

    def test_cli_stages_commits_and_verifies_state(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-continuity"
        state_file = self.root / "state.json"
        state_file.write_text(json.dumps(self.state))

        def run(*arguments, check=True):
            result = subprocess.run(
                [str(cli), "--root", str(self.root), *arguments, "--json"],
                text=True, capture_output=True, check=False,
            )
            if check:
                self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            return result, json.loads(result.stdout)

        _, initialized = run("init", "--kind", "development", "--mission-id", "test", "--actor", "codex")
        first = initialized["data"]["head"]
        _, dry_run = run("add", "--state", str(state_file), "--dry-run")
        self.assertTrue(dry_run["data"]["dry_run"])
        self.assertFalse((self.root / ".bb-continuity" / "index.json").exists())
        run("add", "--state", str(state_file))
        _, committed = run("commit", "--actor", "codex", "--message", "test checkpoint")
        self.assertEqual(committed["data"]["parent"], first)
        _, status = run("status")
        self.assertFalse(status["data"]["staged"])
        _, verified = run("verify")
        self.assertEqual(verified["data"]["verified"], 2)

    def test_cli_reports_stale_staged_state_as_conflict(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-continuity"
        first = initialize(self.root, self.state, actor="codex")
        state_file = self.root / "state.json"
        state_file.write_text(json.dumps(self.state))
        subprocess.run([str(cli), "--root", str(self.root), "add", "--state", str(state_file)], check=True,
                       capture_output=True, text=True)
        checkpoint(self.root, self.state, actor="claude", reason="moved", expected_head=first)
        result = subprocess.run([str(cli), "--root", str(self.root), "commit", "--actor", "codex",
                                 "--message", "stale", "--json"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 5)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "HEAD_CONFLICT")

    def test_cli_swarm_worktree_isolates_state_and_artifacts(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "bb-continuity"
        subprocess.run(["git", "init", "--quiet", str(self.root)], check=True)
        (self.root / ".gitignore").write_text(".bb-continuity\n.bb-worktree.json\n")
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "settings.json").write_text("{}\n")
        (self.root / "README.md").write_text("baseline\n")
        subprocess.run(["git", "-C", str(self.root), "add", ".gitignore", ".claude", "README.md"], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=test", "-c",
                        "user.email=test@example.invalid", "commit", "--quiet", "-m", "baseline"], check=True)
        aggregate = initialize(self.root, self.state, actor="codex")
        created = subprocess.run(
            [str(cli), "--root", str(self.root), "swarm", "create", "--task-key", "test:docs:1",
             "--owner", "codex/session-1", "--json"], text=True, capture_output=True, check=True,
        )
        data = json.loads(created.stdout)["data"]
        worker = Path(data["worktree"])
        self.assertFalse((worker / ".claude").is_symlink())
        self.assertEqual((worker / ".claude" / "settings.json").read_text(), "{}\n")
        self.assertTrue((worker / ".bb-continuity").is_symlink())
        aggregate_before_hook = read_head(self.root)
        hook = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "provider_checkpoint_hook.py"
        subprocess.run(["python", str(hook), "--provider", "codex", "--event", "stop"], cwd=worker,
                       input=json.dumps({"cwd": str(worker), "session_id": "session-1"}), text=True, check=True)
        self.assertEqual(read_head(self.root), aggregate_before_hook)
        self.assertNotEqual(read_ref(self.root, data["continuity_ref"]), aggregate_before_hook)
        renewed = subprocess.run(
            [str(cli), "--root", str(worker), "swarm", "renew", "--owner", "codex/session-1", "--json"],
            text=True, capture_output=True, check=True,
        )
        self.assertIn("lease_expires_at", json.loads(renewed.stdout)["data"])
        (worker / "README.md").write_text("worker\n")
        subprocess.run(["git", "-C", str(worker), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(worker), "-c", "user.name=test", "-c",
                        "user.email=test@example.invalid", "commit", "--quiet", "-m", "worker"], check=True)
        worker_status = subprocess.run(
            ["git", "-C", str(worker), "status", "--porcelain"], text=True, capture_output=True, check=True,
        ).stdout
        self.assertEqual(worker_status, "")
        finished = subprocess.run(
            [str(cli), "--root", str(worker), "swarm", "finish", "--owner", "codex/session-1", "--json"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(finished.returncode, 0, finished.stderr or finished.stdout)
        self.assertEqual(json.loads(finished.stdout)["data"]["status"], "ready")
        self.assertEqual(read_head(self.root), aggregate)
        self.assertEqual((self.root / "README.md").read_text(), "baseline\n")


if __name__ == "__main__":
    unittest.main()
