"""Pipeline controls as the portal exposes them: tool identity (stage, tool), plans/phases, kill of queued runs, the
button-enablement flags and the log tail/download routes. Real app, temp database, temp workspace; no scanner ever runs."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import db
from app.models import PipelineJob, Program
from app.pipelines.control import control_job
from app.pipelines.checkpoint import PIPELINE_PHASES, PIPELINE_PLANS, STAGES, control_run, create_run, load_state, mutate_state
from app.routes.programs import _pipeline_context
from tests.test_scan_queue import QueueFixture


def test_tool_runs_are_independent():
    with TemporaryDirectory() as workspace:
        scope = ["example.com"]
        workflow = [{"name": "discovery", "phase": "recon", "kind": "recon"}]
        subfinder = create_run(workspace, 1, "example.com", scope, workflow=workflow, selected_tool="subfinder")
        assetfinder = create_run(workspace, 1, "example.com", scope, workflow=workflow, selected_tool="assetfinder")
        assert subfinder[0] != assetfinder[0]
        assert create_run(workspace, 1, "example.com", scope, workflow=workflow, selected_tool="subfinder")[2] is False


def test_kill_and_pause_controls():
    with TemporaryDirectory() as workspace:
        workflow = [{"name": "discovery", "phase": "recon", "kind": "recon"}]
        run_path, _, _ = create_run(workspace, 1, "example.com", ["example.com"], workflow=workflow, selected_tool="subfinder")
        assert control_run(run_path, "pause")["status"] == "paused"
        assert control_run(run_path, "resume")["status"] == "pending"
        state = control_run(run_path, "kill")
        assert (state["status"], state.get("kill_requested")) == ("killed", True)
        assert load_state(run_path)["status"] == "killed"


def test_plans_and_phases_cover_every_stage_once_in_run_order():
    assert {"full", "lightweight"} <= set(PIPELINE_PLANS)
    assert [phase["id"] for phase in PIPELINE_PHASES] == ["discovery", "liveness", "fingerprint", "crawling", "mining", "vulnerabilities"]
    assert [stage for phase in PIPELINE_PHASES for stage in phase["stages"]] == list(STAGES)
    assert "source_leaks" in PIPELINE_PHASES[3]["stages"]
    assert "cve_verify" in PIPELINE_PLANS["full"]["stages"] and "cve_verify" not in PIPELINE_PLANS["lightweight"]["stages"]


class PipelineRoutesTest(QueueFixture):
    def setUp(self):
        super().setUp()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        self.worker = patch("app.pipelines.queue.worker_running", return_value=True)
        self.worker.start()
        self.addCleanup(self.worker.stop)

    # -- helpers ---------------------------------------------------------------------------------------------------
    def make(self, name="Panel", status="queued"):
        job_id, path = self.make_job(name, status)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            return job.program_id, job.run_id, job_id, path

    def jobs(self, pid):
        with self.app.app_context():
            return [(job.run_id, job.status, job.error) for job in PipelineJob.query.filter_by(program_id=pid).order_by(PipelineJob.id)]

    def context(self, pid, **kwargs):
        with self.app.app_context():
            return _pipeline_context(db.session.get(Program, pid), **kwargs)

    def rows(self, ctx):
        return {row["key"]: row for phase in ctx["structured_phases"] for row in phase["tools"]}

    def test_the_contract_urls(self):
        from flask import url_for

        with self.app.test_request_context():
            for endpoint, kwargs, url in (
                ("start_plan_route", {"plan_id": "phase:liveness"}, "/programs/3/pipelines/plan/phase:liveness/run"),
                ("control_program_all", {"action": "kill"}, "/programs/3/pipelines/all/kill"),
                ("control_phase_route", {"phase_id": "mining", "action": "pause"}, "/programs/3/pipelines/phases/mining/pause"),
                ("control_tool_route", {"stage": "misconfig_scan", "tool": "nuclei", "action": "run"}, "/programs/3/pipelines/stages/misconfig_scan/tools/nuclei/run"),
                ("control_run_route", {"run_id": "r1", "action": "resume"}, "/programs/3/pipelines/r1/resume"),
                ("pipeline_log_tail", {"job_id": 9}, "/programs/3/pipelines/jobs/9/log"),
                ("pipeline_log_download", {"job_id": 9}, "/programs/3/pipelines/jobs/9/log/download"),
            ):
                self.assertEqual(url_for(f"programs.{endpoint}", pid=3, **kwargs), url)

    # -- kill / pause / resume reach queued and parked runs ----------------------------------------------------------
    def test_a_queued_run_is_killed_from_every_level(self):
        for label, url in (("run", "pipelines/{run}/kill"), ("tool", "pipelines/stages/discovery/tools/subfinder/kill"),
                           ("phase", "pipelines/phases/discovery/kill"), ("all", "pipelines/all/kill")):
            pid, run_id, job_id, path = self.make(f"Kill{label}")
            self.assertEqual(self.client.post(f"/programs/{pid}/{url.format(run=run_id)}").status_code, 302, label)
            self.assertEqual(load_state(path)["status"], "killed", label)
            self.assertEqual(self.jobs(pid)[0][1:], ("killed", "Killed by operator"), label)

    def test_pause_then_resume_requeues_through_the_control_service(self):
        pid, run_id, _, path = self.make("Cycle")
        self.client.post(f"/programs/{pid}/pipelines/all/pause")
        self.assertEqual((load_state(path)["status"], self.jobs(pid)[0][1]), ("paused", "paused"))
        self.client.post(f"/programs/{pid}/pipelines/all/resume")
        self.assertEqual((load_state(path)["status"], self.jobs(pid)[0][1]), ("pending", "queued"))

    def test_actions_and_targets_are_validated(self):
        pid, run_id, _, _ = self.make("Valid")
        for url in (f"pipelines/all/explode", f"pipelines/phases/discovery/explode", f"pipelines/stages/discovery/tools/subfinder/explode", f"pipelines/{run_id}/explode"):
            self.assertEqual(self.client.post(f"/programs/{pid}/{url}").status_code, 400, url)
        for url in ("pipelines/phases/nope/kill", "pipelines/stages/discovery/tools/nope/kill", "pipelines/stages/nope/tools/subfinder/kill", "pipelines/nope-run/kill"):
            self.assertEqual(self.client.post(f"/programs/{pid}/{url}").status_code, 404, url)

    # -- plans -------------------------------------------------------------------------------------------------------
    def test_a_phase_run_queues_inline_and_never_redirects_a_post_to_a_post(self):
        pid = self.client.post("/api/v1/programs", json={"name": "Phase", "scope_in": "*.phase.example.test"}, headers=self.headers).get_json()["id"]
        with patch("app.pipelines.queue.ensure_worker"):
            for action in ("run",):
                response = self.client.post(f"/programs/{pid}/pipelines/phases/liveness/{action}")
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.headers["Location"].endswith(f"/programs/{pid}#pipeline"))  # a GET page, not /pipelines/start
            ajax = self.client.post(f"/programs/{pid}/pipelines/phases/liveness/run", headers={"X-BB-Action": "1"}).get_json()
            self.assertNotIn("/pipelines/", ajax["redirect"])
        (run_id, status, _), = self.jobs(pid)
        self.assertEqual(status, "queued")
        with self.app.app_context():
            path = Path(self.app.config["PROGRAMS_ROOT"]) / "phase" / "pipelines" / ".state" / f"{run_id}.json"
            stages = load_state(next(Path(self.app.config["PROGRAMS_ROOT"]).rglob(f"{run_id}.json")))["stage_order"]
        self.assertEqual(stages, PIPELINE_PHASES[1]["stages"])

    def test_plans_start_through_one_route_and_an_unknown_plan_is_a_400(self):
        pid = self.client.post("/api/v1/programs", json={"name": "Plans", "scope_in": "*.plans.example.test"}, headers=self.headers).get_json()["id"]
        for plan in ("nope", "phase:nope", "tool:discovery:nope", "tool:nope:subfinder"):
            self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/plan/{plan}/run").status_code, 400, plan)
        self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/start", data={"plan": "bogus"}).status_code, 400)
        self.assertEqual(self.jobs(pid), [])  # a bad plan never silently falls back to the full scan
        with patch("app.pipelines.queue.ensure_worker"):
            self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/plan/lightweight/run").status_code, 302)
        (run_id, status, _), = self.jobs(pid)
        with self.app.app_context():
            state = load_state(next(Path(self.app.config["PROGRAMS_ROOT"]).rglob(f"{run_id}.json")))
        self.assertEqual((status, state["stage_order"]), ("queued", PIPELINE_PLANS["lightweight"]["stages"]))

    def test_a_tool_plan_runs_that_tool_for_that_stage_only(self):
        pid = self.client.post("/api/v1/programs", json={"name": "ToolRun", "scope_in": "*.toolrun.example.test"}, headers=self.headers).get_json()["id"]
        with patch("app.pipelines.queue.ensure_worker"):
            self.client.post(f"/programs/{pid}/pipelines/stages/misconfig_scan/tools/nuclei/run")
        (run_id, status, _), = self.jobs(pid)
        with self.app.app_context():
            state = load_state(next(Path(self.app.config["PROGRAMS_ROOT"]).rglob(f"{run_id}.json")))
        self.assertEqual((status, state["selected_tool"], state["stage_order"]), ("queued", "nuclei", ["misconfig_scan"]))

    def test_bulk_takes_stage_tool_pairs_and_rejects_an_ambiguous_tool(self):
        pid, _, _, path = self.make("Bulk")
        self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/tools/bulk/kill", data={"tools": ["nuclei"]}).status_code, 400)  # nuclei lives in two stages
        self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/tools/bulk/kill", data={"tools": []}).status_code, 400)
        self.assertEqual(self.client.post(f"/programs/{pid}/pipelines/tools/bulk/kill", data={"tools": ["discovery:subfinder", "discovery:assetfinder"]}).status_code, 302)
        self.assertEqual(load_state(path)["status"], "killed")

    # -- tool identity and the can_* flags -----------------------------------------------------------------------------
    def test_a_shared_tool_is_two_rows_and_killing_one_never_touches_the_other(self):
        pid, run_id, _, path = self.make("Shared")
        mutate_state(path, lambda s: s.update(target_stage="cve_verify"))
        rows = self.rows(self.context(pid))
        self.assertIn("cve_verify:nuclei", rows)
        self.assertIn("misconfig_scan:nuclei", rows)
        self.assertEqual((rows["cve_verify:nuclei"]["can_kill"], rows["misconfig_scan:nuclei"]["can_kill"]), (True, False))
        self.client.post(f"/programs/{pid}/pipelines/stages/misconfig_scan/tools/nuclei/kill")
        self.assertEqual(load_state(path)["status"], "pending")  # the other stage's nuclei is not this run's tool
        self.client.post(f"/programs/{pid}/pipelines/stages/cve_verify/tools/nuclei/kill")
        self.assertEqual(load_state(path)["status"], "killed")

    def test_row_flags_for_queued_running_paused_and_idle(self):
        pid, run_id, _, path = self.make("Flags")
        row = self.rows(self.context(pid))["discovery:subfinder"]
        self.assertEqual((row["status"], row["can_run"], row["can_pause"], row["can_kill"], row["can_resume"]), ("queued", False, True, True, False))
        self.assertEqual(self.rows(self.context(pid))["liveness:dnsx"]["status"], "queued")  # a later stage of the same run waits its turn
        mutate_state(path, lambda s: s.update(status="paused"))
        row = self.rows(self.context(pid))["discovery:subfinder"]
        self.assertEqual((row["status"], row["can_run"], row["can_pause"], row["can_kill"], row["can_resume"]), ("paused", False, False, True, True))
        self.client.post(f"/programs/{pid}/pipelines/all/kill")
        row = self.rows(self.context(pid))["discovery:subfinder"]
        self.assertEqual((row["status"], row["can_run"], row["can_kill"]), ("killed", True, False))
        self.assertEqual(self.rows(self.context(pid))["port_scan:naabu"]["status"], "not_started")  # a killed run never reached this stage

    def test_a_blocked_stage_shows_blocked_with_its_reason(self):
        pid, _, _, path = self.make("Blocked")
        reason = "blocked: requires liveness, which did not finish in this run"
        mutate_state(path, lambda s: (s.update(status="paused"), s["stages"]["port_scan"].update(status="blocked_upstream", error=reason)))
        ctx = self.context(pid)
        row = self.rows(ctx)["port_scan:naabu"]
        self.assertEqual((row["status"], row["note"], row["can_run"]), ("blocked", reason, False))
        phase = next(item for item in ctx["structured_phases"] if item["id"] == "fingerprint")
        self.assertTrue(phase["blocked"])

    def test_phase_progress_counts_stages_not_tools(self):
        pid, _, _, path = self.make("Progress")
        mutate_state(path, lambda s: s["stages"]["discovery"].update(status="completed", count=7))
        phase = next(item for item in self.context(pid)["structured_phases"] if item["id"] == "discovery")
        self.assertEqual((phase["progress"], phase["count"], phase["status"]), ({"done": 1, "total": 1}, 7, "completed"))

    def test_control_all_flags_follow_what_is_really_there(self):
        pid = self.client.post("/api/v1/programs", json={"name": "Flags2", "scope_in": "*.flags2.example.test"}, headers=self.headers).get_json()["id"]
        idle = self.context(pid)["pipe"]
        self.assertEqual((idle["can_run_all"], idle["can_pause_all"], idle["can_kill_all"], idle["any_active"]), (True, False, False, False))
        job_id, path = self.make_job("Flags3", "queued")
        with self.app.app_context():
            pid = db.session.get(PipelineJob, job_id).program_id
        with patch("app.pipelines.queue.worker_running", return_value=False):
            pipe = self.context(pid)["pipe"]
        self.assertEqual((pipe["can_run_all"], pipe["can_pause_all"], pipe["can_kill_all"], pipe["queued_n"], pipe["worker_down"]), (False, True, True, 1, True))  # stuck in the queue: still killable
        mutate_state(path, lambda s: s.update(status="paused"))
        with self.app.app_context():
            db.session.get(PipelineJob, job_id).status = "paused"
            db.session.commit()
        pipe = self.context(pid)["pipe"]
        self.assertEqual((pipe["can_run_all"], pipe["can_pause_all"], pipe["can_kill_all"], pipe["paused"]), (True, False, True, 1))

    def test_a_missing_state_file_never_hides_the_job_from_kill_all(self):
        pid, _, job_id, path = self.make("Gone")
        os.remove(path)
        self.assertTrue(self.context(pid)["pipe"]["can_kill_all"])
        self.client.post(f"/programs/{pid}/pipelines/all/kill")
        self.assertEqual(self.jobs(pid)[0][1], "killed")

    # -- the pages render --------------------------------------------------------------------------------------------
    def test_the_pipeline_and_logs_fragments_render_and_count_the_logs(self):
        pid, run_id, _, _ = self.make("Render")
        pipeline = self.client.get(f"/programs/{pid}", headers={"X-BB-Fragment": "pipeline"})
        self.assertEqual(pipeline.status_code, 200)
        self.assertIn(f"/pipelines/phases/discovery/run", pipeline.get_json()["html"])
        logs = self.client.get(f"/programs/{pid}", headers={"X-BB-Fragment": "program-logs"}).get_json()
        self.assertEqual(logs["counts"], {"program-logs-count": 1})
        self.assertEqual(self.client.get(f"/programs/{pid}").status_code, 200)

    def test_log_cards_are_paginated_and_only_their_states_are_read(self):
        pid, _, _, _ = self.make("Pages")
        with self.app.app_context():
            for index in range(55):
                db.session.add(PipelineJob(program_id=pid, status="failed", run_id=f"ghost-{index}", resumable=True))
            db.session.commit()
        ctx = self.context(pid)
        self.assertEqual((len(ctx["jobs"]), ctx["jobs_total"], ctx["jobs_pages"]), (50, 56, 2))
        self.assertEqual(len(self.context(pid, page=2)["jobs"]), 6)
        self.assertEqual(len(self.context(pid, page=99)["jobs"]), 6)  # clamped to the last page

    def test_force_resync_targets_the_live_run_before_the_newest(self):
        pid, run_id, _, _ = self.make("Resync")
        with self.app.app_context():
            program = db.session.get(Program, pid)
            from app.pipelines.background import prepare_pipeline_jobs
            (job, path, _, _), = prepare_pipeline_jobs(program, "test", [{"name": "discovery", "phase": "recon", "kind": "recon"}], selected_tool="subfinder")
            control_job(job, "kill")  # newer, but over
        self.assertEqual(self.context(pid)["active_pipeline_state"]["run_id"], run_id)  # the queued full run, not the newest one

    # -- logs: tail and download read only what they must ------------------------------------------------------------------
    def test_tail_offsets_follow_a_growing_log_and_survive_rotation(self):
        pid, run_id, job_id, path = self.make("Tail", "running")
        with TemporaryDirectory() as logs, patch("app.pipelines.queue.LOG_DIR", Path(logs)):
            log = Path(logs) / f"job-{job_id}.log"
            url = f"/programs/{pid}/pipelines/jobs/{job_id}/log"
            missing = self.client.get(url)
            self.assertEqual((missing.status_code, missing.get_json()["exists"], missing.get_json()["chunk"]), (200, False, ""))
            log.write_text("0123456789")
            last = self.client.get(f"{url}?limit=4").get_json()  # no offset: the last 4 bytes
            self.assertEqual((last["chunk"], last["next_offset"], last["size"], last["exists"], last["source"], last["sources"]), ("6789", 10, 10, True, "job", ["job"]))
            log.write_text("0123456789ABC")
            follow = self.client.get(f"{url}?offset=10").get_json()  # follow from where we were: only the new bytes
            self.assertEqual((follow["chunk"], follow["next_offset"]), ("ABC", 13))
            self.assertEqual(self.client.get(f"{url}?offset=13").get_json()["chunk"], "")  # nothing new
            self.assertEqual(self.client.get(f"{url}?offset=999").get_json()["chunk"], "0123456789ABC")  # file rotated: restart at 0
            self.assertEqual(self.client.get(f"{url}?offset=3&limit=2").get_json()["chunk"], "34")
            self.assertEqual(self.client.get(f"{url}?offset=abc").status_code, 400)
            self.assertEqual(self.client.get(f"{url}?source=../../etc/passwd").status_code, 400)
            self.assertEqual(self.client.get(f"/programs/{pid}/pipelines/jobs/{job_id + 99}/log").status_code, 404)
            other = self.client.post("/api/v1/programs", json={"name": "Other"}, headers=self.headers).get_json()["id"]
            self.assertEqual(self.client.get(f"/programs/{other}/pipelines/jobs/{job_id}/log").status_code, 404)  # another program's job

    def test_run_and_stage_logs_are_sources_and_download_is_an_attachment(self):
        from app.pipelines.checkpoint import run_log_path

        pid, run_id, job_id, path = self.make("Sources", "running")
        run_log, stage_log = run_log_path(path), run_log_path(path, "discovery")
        run_log.parent.mkdir(parents=True, exist_ok=True)
        run_log.write_text("run started\n")
        stage_log.write_text("subfinder -d example.test\n")
        with TemporaryDirectory() as logs, patch("app.pipelines.queue.LOG_DIR", Path(logs)):
            (Path(logs) / f"job-{job_id}.log").write_text("worker stdout\n")
            base = f"/programs/{pid}/pipelines/jobs/{job_id}/log"
            data = self.client.get(f"{base}?source=discovery").get_json()
            self.assertEqual((data["chunk"], data["sources"]), ("subfinder -d example.test\n", ["job", "run", "discovery"]))
            self.assertEqual(self.client.get(f"{base}?source=run").get_json()["chunk"], "run started\n")
            self.assertFalse(self.client.get(f"{base}?source=liveness").get_json()["exists"])
            download = self.client.get(f"{base}/download?source=run")
            self.assertEqual((download.status_code, download.mimetype, download.data), (200, "text/plain", b"run started\n"))
            self.assertIn("attachment", download.headers["Content-Disposition"])
            self.assertEqual(self.client.get(f"{base}/download?source=liveness").status_code, 404)
            alias = self.client.get(f"/programs/{pid}/pipelines/jobs/{job_id}/raw_log").get_json()
            self.assertEqual((alias["log"], alias["job_id"], alias["status"]), ("worker stdout\n", job_id, "running"))
            ctx = self.context(pid)
            self.assertEqual((ctx["jobs"][0].has_raw_log, ctx["jobs"][0].log_sources), (True, ["job", "run", "discovery"]))
            (Path(logs) / f"job-{job_id}.log").unlink()
            self.assertEqual(self.client.get(f"/programs/{pid}/pipelines/jobs/{job_id}/raw_log").status_code, 404)

    # -- leads ordering ---------------------------------------------------------------------------------------------------
    def test_leads_json_orders_by_severity_then_newest_first(self):
        pid, _, _, _ = self.make("Leads")
        leads = [{"sev": "low", "at": "2026-11-03", "title": "a"}, {"sev": "high", "at": "2026-11-01", "title": "b"},
                 {"sev": "high", "at": "2026-11-02", "title": "c"}, {"sev": "critical", "at": "2026-10-01", "title": "d"}]
        empty = {"leads": leads, "surface": {}, "intel": {}, "changes": {}, "by_host": {}}
        with patch("app.services.pipeline_findings.program_findings", return_value=empty):
            data = self.client.get(f"/programs/{pid}/leads.json").get_json()
        self.assertEqual([lead["title"] for lead in data["leads"]], ["d", "c", "b", "a"])
