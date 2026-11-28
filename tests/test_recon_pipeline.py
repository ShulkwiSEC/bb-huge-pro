import hashlib
import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from app.pipelines.checkpoint import (
    DEFAULT_STAGES,
    LEGACY_STAGES,
    STAGES,
    SimulatedInterruption,
    UnitFailure,
    UnitResult,
    _exec_lock_path,
    _lock,
    _run_dir,
    create_run,
    create_scope_runs,
    execute_run,
    load_state,
    mutate_state,
    stage_display_status,
)
from app.pipelines.checkpoint.state import _binary, _TOOL_DIRS


ALL_CHUNKS = {name: 1 for name in STAGES}
NEW_STAGES = {"takeover_scan", "asset_intel", "cloud_assets", "content_fuzz", "source_leaks", "api_discovery", "js_endpoints", "js_deep", "static_files", "vuln_probes", "change_monitor"}


class FakeExecutor:
    """Deterministic local target: no network, scanner binaries, or AI providers."""

    def __init__(self):
        self.calls = Counter()
        self.crash_stage = None
        self.crashed = set()

    def fingerprints(self, stage):
        return [{"name": f"fake-{stage}", "path": "/fake", "version": "1"}]

    def arm(self, stage):
        self.crash_stage = stage

    def execute(self, state_path, stage, unit, items):
        key = (stage, unit["seq"])
        self.calls[key] += 1
        if stage == self.crash_stage and unit["seq"] == 2 and stage not in self.crashed:
            self.crashed.add(stage)
            raise SimulatedInterruption(stage)
        now = "2026-09-18T00:00:00Z"
        if stage == "discovery":
            return UnitResult([
                {"category": "subdomain", "value": host, "source": unit["source"], "discovered_at": now}
                for host in ("api.example.test", "static.example.test")
            ])
        if stage == "liveness":
            return UnitResult([
                # 403 on purpose: every host is "forbidden" so fuzz_bypass gets the same per-host unit
                # count (and so the same seq==2 crash-recovery coverage) as every other active stage.
                {"identifier": str(item), "url": f"https://{item}", "status_code": 403,
                 "title": "Local", "tech": ["nginx"], "server": "nginx/1.18.0", "kind": "subdomain", "checked_at": now,
                 "live": True, "resolved": True, "ips": ["192.0.2.1"], "cname": ["fake.herokuapp.com"], "flags": []}
                for item in items
            ])
        if stage == "cve_match":
            return UnitResult([{"identifier": item["identifier"], "url": item["url"], "product": "nginx", "version": "1.18.0", "cve": "CVE-2021-23017", "score": 7.7,
                                "severity": "HIGH", "template": "/fake/CVE-2021-23017.yaml", "checked_at": now} for item in items])
        if stage == "cve_verify":
            return UnitResult([{"identifier": item["identifier"], "cve": "CVE-2021-23017", "verified": False, "tested": True, "checked_at": now} for item in items])
        if stage == "port_scan":
            return UnitResult([{"identifier": item["identifier"], "ip": "192.0.2.1", "port": 8443, "protocol": "tcp", "web": None, "checked_at": now} for item in items])
        if stage == "tech_fingerprint":
            return UnitResult([{"identifier": item["identifier"], "url": item["url"], "status": 200, "tech": ["Nginx:1.18.0"], "server": "nginx/1.18.0", "checked_at": now} for item in items])
        if stage == "dir_bruteforce":
            return UnitResult([{"identifier": item["identifier"], "url": item["url"] + "admin", "path": "/admin", "protocol": "https", "status": 200, "size": 10,
                                "directory": False, "discovered_by": "dirb", "found_at": now} for item in items])
        if stage == "js_discovery":
            return UnitResult([{"identifier": item["identifier"], "url": f"https://{item['identifier']}/static/app.js", "found_on": item["url"], "path": "/static/app.js",
                                "protocol": "https", "found_at": now} for item in items])
        if stage == "param_mining":
            return UnitResult([{"identifier": "api.example.test", "url": "https://api.example.test/?id=FUZZ", "params": ["id"], "source": unit["source"], "found_at": now}])
        if stage == "historical_urls":
            rows = []
            if unit["source"] == "katana":
                for item in items:
                    path = "/app.js" if item["identifier"].startswith("api.") else "/vendor.js"
                    rows.append({"identifier": item["identifier"], "path": path, "protocol": "https", "discovered_by": "katana", "found_at": now})
            else:
                rows.append({"identifier": "api.example.test", "path": "/archive", "protocol": "https", "discovered_by": unit["source"], "found_at": now})
            return UnitResult(rows)
        if stage == "js_secret_mining":
            return UnitResult([
                {"kind": "secret_candidate", "bundle_url": f"https://{item['identifier']}{item['path']}",
                 "pattern": "fake_key", "excerpt_redacted": "FAKE********KEY", "validation_status": "unverified", "ai_triage": None}
                for item in items
            ] + [
                {"kind": "endpoint_candidate", "bundle_url": f"https://{item['identifier']}{item['path']}",
                 "path": "/api/from-js", "validation_status": "unverified", "ai_triage": None, "found_at": now}
                for item in items
            ])
        if stage == "fuzz_bypass":
            return UnitResult([{"identifier": item["identifier"], "url": item["url"], "method": "GET", "headers": {},
                                "classification": "candidate", "category": "paths", "name": "trailing slash",
                                "status_code": 200, "response_length": 128, "response_digest": "fake", "baseline_status": 403,
                                "screenshot": None, "flags": ["candidate:paths"], "discovered_at": now} for item in items])
        if stage in NEW_STAGES:  # takeover/intel/cloud/fuzz/leaks/api/js-endpoint/probe/monitor: one marker row per input item
            return UnitResult([{"identifier": item["identifier"], "kind": "fake", "source": unit.get("source"), "flags": [], "checked_at": now} for item in items])
        return UnitResult([json.dumps({"template-id": "local-misconfig", "host": item["identifier"]}, separators=(",", ":")) for item in items])


class ReconPipelineStateMachineTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.scope = ["example.test", "*.example.test"]

    @staticmethod
    def _allow_arjun(state_path):
        # what _apply_policy records for a program that explicitly permits scanning (Arjun's units exist only then)
        mutate_state(state_path, lambda s: s.setdefault("policy", {}).update(param_mining={"active": True}))
        return state_path

    def new_run_for(self, target):
        return self._allow_arjun(create_run(self.workspace, 7, target, self.scope, chunks=ALL_CHUNKS)[0])

    def new_run(self):
        state_path, _, created = create_run(self.workspace, 7, "example.test", self.scope, chunks=ALL_CHUNKS)
        self.assertTrue(created)
        return self._allow_arjun(state_path)

    def test_scope_ingestion_creates_every_domain_without_manual_targets(self):
        (self.workspace / "scope.yaml").write_text(
            "in_scope:\n  - '*.example.test'\n  - 'https://api.other.test/v1'\n  - '192.0.2.1'\nout_of_scope:\n  - '*.blocked.test'\n",
            encoding="utf-8",
        )
        runs = create_scope_runs(self.workspace, 7, "")
        self.assertEqual([state["target"] for _, state, _ in runs], ["api.other.test", "example.test"])
        self.assertTrue(all(created for _, _, created in runs))

    def test_every_stage_resumes_without_reinvoking_committed_units(self):
        state_path = self.new_run()
        executor = FakeExecutor()
        for stage in DEFAULT_STAGES:
            if stage == "change_monitor":
                continue  # a single diff unit by design: there is no second unit to crash on
            executor.arm(stage)
            with self.assertRaises(SimulatedInterruption):
                execute_run(state_path, self.scope, executor=executor)
            state = load_state(state_path)
            self.assertEqual(state["stages"][stage]["units"][0]["status"], "committed")
            self.assertEqual(executor.calls[(stage, 1)], 1)

        executor.crash_stage = None
        state = execute_run(state_path, self.scope, executor=executor)
        self.assertEqual(state["status"], "completed")
        self.assertTrue(all(state["stages"][stage]["status"] == "completed" for stage in DEFAULT_STAGES))
        self.assertTrue(all(executor.calls[(stage, 1)] == 1 for stage in DEFAULT_STAGES))
        self.assertEqual(state["ai_assist"]["js_triage"]["status"], "not_started")

        run_dir = _run_dir(state_path, state)
        discovery = [json.loads(line) for line in (run_dir / "discovery.jsonl").read_text().splitlines()]
        self.assertEqual({row["value"] for row in discovery}, {"api.example.test", "static.example.test"})
        self.assertTrue(all(set(row["sources"]) >= {"amass", "assetfinder", "subfinder", "crtsh"} for row in discovery))
        urls = [json.loads(line) for line in (run_dir / "urls.jsonl").read_text().splitlines()]
        self.assertEqual(len({(row["identifier"], row["path"], row["protocol"]) for row in urls}), len(urls))
        self.assertTrue(any(row["discovered_by"] == "js-mining" for row in urls))
        self.assertGreater((run_dir / "js-findings.jsonl").stat().st_size, 0)
        self.assertEqual(state["stage_order"], list(DEFAULT_STAGES))
        for name in ("ports", "tech", "dirs", "js-urls", "params", "misconfig", "cves", "cve-verified"):
            self.assertGreater((run_dir / f"{name}.jsonl").stat().st_size, 0, name)

    def test_default_flow_is_the_documented_one(self):
        self.assertEqual(list(DEFAULT_STAGES), [
            "discovery", "liveness", "port_scan", "tech_fingerprint", "asset_intel", "takeover_scan", "cve_match", "historical_urls",
            "js_discovery", "dir_bruteforce", "content_fuzz", "api_discovery", "source_leaks", "js_endpoints", "js_secret_mining", "js_deep",
            "static_files", "param_mining", "vuln_probes", "cve_verify", "misconfig_scan", "fuzz_bypass", "cloud_assets", "change_monitor"])
        self.assertEqual(set(DEFAULT_STAGES), set(STAGES))

    def test_legacy_five_stage_run_still_loads_and_default_start_attaches_to_it(self):
        legacy = [{"name": name, "phase": "recon", "kind": "recon"} for name in LEGACY_STAGES]
        legacy_path, legacy_state, _ = create_run(self.workspace, 7, "example.test", self.scope, workflow=legacy)
        self.assertEqual(load_state(legacy_path)["stage_order"], [item["name"] for item in legacy])
        attached_path, _, created = create_run(self.workspace, 7, "example.test", self.scope)
        self.assertFalse(created)
        self.assertEqual(attached_path, legacy_path)

    def test_retry_after_orphan_reconciliation_and_executor_lease(self):
        state_path = self.new_run()

        class RateLimited(FakeExecutor):
            def execute(inner, path, stage, unit, items):
                if stage == "discovery" and unit["seq"] == 2 and inner.calls[(stage, unit["seq"])] == 0:
                    inner.calls[(stage, unit["seq"])] += 1
                    raise UnitFailure("HTTP 429", retryable=True, retry_after=120)
                return super().execute(path, stage, unit, items)

        executor = RateLimited()
        state = execute_run(state_path, self.scope, executor=executor)
        self.assertEqual(state["status"], "waiting_rate_limit")
        waiting = state["stages"]["discovery"]["units"][1]
        self.assertEqual(waiting["status"], "waiting_rate_limit")
        self.assertEqual(waiting["retry_after"], 120)

        def make_due(current):
            current["stages"]["discovery"]["units"][1]["next_retry_at"] = "2026-01-01T00:00:00Z"

        mutate_state(state_path, make_due)
        state = execute_run(state_path, self.scope, executor=executor)
        self.assertEqual(state["status"], "completed")
        self.assertEqual(executor.calls[("discovery", 1)], 1)

        with _lock(_exec_lock_path(state_path), blocking=False):
            attached = execute_run(state_path, self.scope, executor=executor)
            self.assertTrue(attached["attached"])
            mutated = mutate_state(state_path, lambda current: current["sync"]["pull"].update(portal_revision=9))
            self.assertEqual(mutated["sync"]["pull"]["portal_revision"], 9)

    def test_non_unit_exception_fails_only_that_unit_and_run_finishes(self):
        state_path = self.new_run()

        class TransportBlip(FakeExecutor):
            def execute(inner, path, stage, unit, items):
                if stage == "historical_urls" and unit["seq"] == 1:
                    raise TimeoutError("The read operation timed out")
                return super().execute(path, stage, unit, items)

        state = execute_run(state_path, self.scope, executor=TransportBlip(), auto_wait=True)
        self.assertNotEqual(state["status"], "failed")
        stage = state["stages"]["historical_urls"]
        self.assertEqual(stage["status"], "completed_with_errors")
        self.assertEqual(stage["units"][0]["status"], "failed")
        self.assertIn("TimeoutError", stage["units"][0]["error"])

    def test_hash_verified_orphan_is_adopted_without_replay(self):
        state_path = self.new_run()
        executor = FakeExecutor()
        executor.arm("discovery")
        with self.assertRaises(SimulatedInterruption):
            execute_run(state_path, self.scope, executor=executor)
        state = load_state(state_path)
        run_dir = _run_dir(state_path, state)
        part = run_dir / ".parts" / "discovery" / "000002.jsonl"
        row = {"category": "subdomain", "value": "api.example.test", "source": "amass", "discovered_at": "2026-09-18T00:00:00Z"}
        content = json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
        part.write_text(content, encoding="utf-8")
        digest = hashlib.sha256(content.encode()).hexdigest()

        def prove_part(current):
            unit = current["stages"]["discovery"]["units"][1]
            unit["pending_output_sha256"] = digest

        mutate_state(state_path, prove_part)
        executor.crash_stage = None
        execute_run(state_path, self.scope, executor=executor)
        self.assertEqual(executor.calls[("discovery", 2)], 1)
        self.assertEqual(load_state(state_path)["status"], "completed")

    def test_scope_narrowing_blocks_without_erroring(self):
        state_path = self.new_run()
        state = execute_run(state_path, ["other.test"], executor=FakeExecutor())
        self.assertEqual(state["status"], "blocked_scope")
        self.assertEqual(state["stages"]["discovery"]["status"], "blocked_scope")

    def test_drift_blocks_resume_until_operator_override(self):
        state_path = self.new_run()
        executor = FakeExecutor()
        executor.arm("discovery")
        with self.assertRaises(SimulatedInterruption):
            execute_run(state_path, self.scope, executor=executor)

        def corrupt_input_hash(current):
            current["stages"]["discovery"]["input_sha256"] = "0" * 64

        mutate_state(state_path, corrupt_input_hash)
        executor.crash_stage = None
        blocked = execute_run(state_path, self.scope, executor=executor)
        self.assertEqual(blocked["status"], "blocked_drift")
        self.assertEqual(blocked["stages"]["discovery"]["status"], "blocked_drift")
        self.assertEqual(executor.calls[("discovery", 2)], 1)

        resumed = execute_run(state_path, self.scope, executor=executor, drift_override=True)
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(len(resumed["drift_overrides"]), 1)

    def test_background_runs_wait_out_a_short_backoff_instead_of_parking_the_run(self):
        class Flaky(FakeExecutor):
            def execute(self, state_path, stage, unit, items):
                if stage == "discovery" and unit["seq"] == 1 and self.calls[(stage, 1)] == 0:
                    self.calls[(stage, 1)] += 1
                    raise UnitFailure("429 slow down", retryable=True, retry_after=1)
                return super().execute(state_path, stage, unit, items)

        parked = execute_run(self.new_run(), self.scope, executor=Flaky())
        self.assertEqual(parked["status"], "waiting_rate_limit")  # default: hand the run back, nothing is lost
        state_path = self.new_run_for("other.example.test")
        done = execute_run(state_path, self.scope, executor=Flaky(), auto_wait=True)
        self.assertEqual(done["status"], "completed")  # auto_wait: slept ~1 s and carried on

    def test_a_stage_with_nothing_to_do_is_completed_not_completed_with_errors(self):
        class NoUrls(FakeExecutor):
            def execute(self, state_path, stage, unit, items):
                return UnitResult([]) if stage == "historical_urls" else super().execute(state_path, stage, unit, items)

        workflow = [{"name": name, "phase": "recon", "kind": "recon"} for name in ("historical_urls", "js_secret_mining")]
        state_path, _, _ = create_run(self.workspace, 7, "example.test", self.scope, workflow=workflow)
        state = execute_run(state_path, self.scope, executor=NoUrls())
        self.assertEqual(state["stages"]["js_secret_mining"]["status"], "completed")
        self.assertTrue(state["stages"]["js_secret_mining"]["errors"][0]["info"])  # still shown as a note

    def test_on_progress_fires_per_commit_and_per_stage_materialize(self):
        state_path = self.new_run()
        events = []
        execute_run(state_path, self.scope, executor=FakeExecutor(), on_progress=lambda stage, event: events.append((stage, event)))
        for stage in DEFAULT_STAGES:
            self.assertIn((stage, "commit"), events)
            self.assertEqual(events.count((stage, "materialize")), 1)

    def test_no_ai_environment_is_required(self):
        state_path = self.new_run()
        keys = [key for key in os.environ if any(name in key.upper() for name in ("OPENAI", "ANTHROPIC", "GEMINI"))]
        saved = {key: os.environ.pop(key) for key in keys}
        self.addCleanup(os.environ.update, saved)
        state = execute_run(state_path, self.scope, executor=FakeExecutor())
        self.assertIn(state["status"], {"completed", "completed_with_errors"})
        self.assertTrue(all(state["stages"][name]["status"] in {"completed", "completed_with_errors", "failed"} for name in DEFAULT_STAGES))
        self.assertEqual(state["ai_assist"]["js_triage"], {"status": "not_started", "triaged_count": 0, "candidate_count": 0})


class BinaryResolutionTest(unittest.TestCase):
    """`_binary()` is the single choke point every stage resolves tools through
    (`.opencode/agent-memory/dev-lifecycle-architect/`); a regression here silently
    breaks every stage at once. Uses a dir that's in `_TOOL_DIRS` but genuinely
    absent from PATH on this host (`~/go/bin`, not the populated `~/.go/bin`),
    so this fails if `_binary` reverts to plain `shutil.which(name)`.
    """

    def test_resolves_a_tool_installed_outside_the_inherited_path(self):
        target_dir = next(d for d in _TOOL_DIRS if d.name == "bin" and d.parent.name == "go" and str(d) not in os.environ.get("PATH", ""))
        target_dir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: target_dir.rmdir() if not any(target_dir.iterdir()) else None)
        fake = target_dir / "bb-recon-test-tool"
        fake.write_text("#!/bin/sh\necho fake\n", encoding="utf-8")
        fake.chmod(0o755)
        self.addCleanup(fake.unlink)
        self.assertEqual(_binary("bb-recon-test-tool"), str(fake))
        self.assertIsNone(_binary("bb-recon-test-tool-does-not-exist"))


class StageDisplayStatusTest(unittest.TestCase):
    """A crashed tool (`completed_with_errors`) must render distinctly from a
    clean run and from a merely-blocked stage — this is what tells an operator
    "Failed" from "Skipped" in the pipeline grid.
    """

    def test_errored_stage_is_distinct_from_clean_and_blocked(self):
        self.assertEqual(stage_display_status("completed"), "Done")
        self.assertEqual(stage_display_status("completed_with_errors"), "Failed")
        self.assertEqual(stage_display_status("failed"), "Failed")
        self.assertEqual(stage_display_status("blocked_scope"), "Skipped")
        self.assertEqual(stage_display_status("blocked_drift"), "Skipped")
        self.assertNotEqual(stage_display_status("completed_with_errors"), stage_display_status("completed"))
        self.assertNotEqual(stage_display_status("completed_with_errors"), stage_display_status("blocked_scope"))


class HttpTextTimeoutTest(unittest.TestCase):
    def test_a_stalled_read_is_a_retryable_unit_failure_not_a_crash(self):
        from unittest import mock

        from app.pipelines.checkpoint import state

        response = mock.MagicMock()
        response.__enter__.return_value.read.side_effect = TimeoutError("The read operation timed out")
        with mock.patch.object(state, "urlopen", return_value=response):
            with self.assertRaises(UnitFailure) as caught:
                state._http_text("https://slow.example.test/app.js")
        self.assertTrue(caught.exception.retryable)


if __name__ == "__main__":
    unittest.main()
