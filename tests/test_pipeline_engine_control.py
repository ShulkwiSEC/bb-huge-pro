"""Pipeline control plane: kill/pause/resume with REAL subprocesses, raw audit logs, stage DAG, blocked_upstream, stop-wins.

Only `sleep`/`sh` ever run. Every run lives in a temp workspace; nothing here touches instance/ or the real database.
"""

import os
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from app.pipelines import control
from app.pipelines.checkpoint import (ACTIVE_JOB_STATES, ACTIVE_RUN_STATES, DEFAULT_STAGES, PIPELINE_PHASES, PIPELINE_PLANS, STAGE_REQUIRES, STAGE_SOFT, STAGES,
                                      OperatorStop, UnitFailure, UnitResult, check_stop, control_run, create_run, execute_run, load_state, missing_requirements,
                                      mutate_state, run_log_path, tail_log)
from app.pipelines.checkpoint.state import _run_command, _tagged_pids
from tests.test_scan_queue import QueueFixture

SCOPE = ["*.example.test", "example.test"]


def new_run(tmp_path, workflow=("discovery",), target="example.test", **kwargs):
    flow = [{"name": name, "phase": "recon", "kind": "recon"} for name in workflow]
    path, _, _ = create_run(tmp_path, 1, target, SCOPE, workflow=flow, **kwargs)
    return path


def one_unit(path, stage="discovery"):
    unit = {"seq": 1, "id": f"{stage}:1", "status": "running", "attempt": 1}
    mutate_state(path, lambda s: s["stages"][stage].update(status="running", units=[unit]))
    return unit


def run_in_thread(fn):
    box = {}

    def target():
        try:
            box["result"] = fn()
        except BaseException as exc:  # OperatorStop is a BaseException
            box["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread, box


def wait_for(predicate, timeout=10.0, step=0.05):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if value := predicate():
            return value
        time.sleep(step)
    raise AssertionError("condition not reached in time")


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    return stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"


# ---------------------------------------------------------------------------------------------------- kill / pause


def test_kill_terminates_the_whole_process_tree_within_seconds(tmp_path):
    path = new_run(tmp_path)
    unit = one_unit(path)
    # a shell that forks two grandchildren, one of which ignores SIGTERM and detaches into its own session
    script = "sleep 60 & setsid sh -c 'trap \"\" TERM; sleep 60' & sleep 60; wait"
    thread, box = run_in_thread(lambda: _run_command(path, "discovery", unit, ["/bin/sh", "-c", script]))
    pids = wait_for(lambda: len(found := _tagged_pids(path.stem)) >= 4 and found)  # sh + 3 sleeps (+ the setsid sh)
    started = time.monotonic()
    state = control_run(path, "kill")
    thread.join(10)
    elapsed = time.monotonic() - started
    assert not thread.is_alive() and isinstance(box.get("error"), OperatorStop) and box["error"].kind == "kill"
    assert elapsed < 8, elapsed
    assert not any(alive(pid) for pid in pids), "a process of the killed run survived"
    assert state["status"] == "killed"
    final = load_state(path)
    assert final["status"] == "killed" and final["lease_owner"] is None
    assert not final["stages"]["discovery"]["units"][0].get("children")
    assert final["stages"]["discovery"]["units"][0]["status"] == "pending"  # the tool died with the run: no attempt consumed
    assert final["stages"]["discovery"]["units"][0]["attempt"] == 0


def test_kill_is_idempotent_and_resweeps_stragglers(tmp_path):
    path = new_run(tmp_path)
    control_run(path, "kill")
    straggler = subprocess.Popen(["sleep", "60"], env={**os.environ, "BB_RUN_ID": path.stem}, start_new_session=True)
    try:
        wait_for(lambda: path.stem and _tagged_pids(path.stem))
        control_run(path, "kill")  # second kill of an already killed run still sweeps the process table
        straggler.wait(timeout=8)
    finally:
        straggler.kill()
        straggler.wait()


def test_pause_interrupts_the_tool_and_resume_completes(tmp_path):
    path = new_run(tmp_path)
    marker = tmp_path / "second-attempt"
    calls = []

    class Executor:
        def fingerprints(self, stage):
            return [{"name": "fake", "path": "/fake", "version": "1"}]

        def execute(self, state_path, stage, unit, items):
            calls.append(unit["id"])
            if not marker.exists():
                _run_command(state_path, stage, unit, ["sleep", "60"])  # long first attempt: interrupted by the pause
            return UnitResult([{"category": "subdomain", "value": "a.example.test", "source": unit["source"]}])

    thread, box = run_in_thread(lambda: execute_run(path, SCOPE, executor=Executor()))
    wait_for(lambda: any(u.get("children") for u in load_state(path)["stages"]["discovery"].get("units", [])))
    sleeper = _tagged_pids(path.stem)
    started = time.monotonic()
    control_run(path, "pause")
    thread.join(15)
    assert not thread.is_alive() and time.monotonic() - started < 10
    parked = box["result"]
    assert parked["status"] == "paused" and parked["lease_owner"] is None
    unit = parked["stages"]["discovery"]["units"][0]
    assert unit["status"] == "pending" and unit["attempt"] == 0  # back to pending, the attempt was not consumed
    assert not any(alive(pid) for pid in sleeper)

    marker.touch()
    control_run(path, "resume")
    done = execute_run(path, SCOPE, executor=Executor())
    assert done["status"] == "completed" and done["lease_owner"] is None
    assert [u["status"] for u in done["stages"]["discovery"]["units"]] == ["committed"] * len(done["stages"]["discovery"]["units"])


def test_kill_through_execute_run_is_final_and_never_resurrected(tmp_path):
    path = new_run(tmp_path)

    class Executor:
        def fingerprints(self, stage):
            return [{"name": "fake", "path": "/fake", "version": "1"}]

        def execute(self, state_path, stage, unit, items):
            _run_command(state_path, stage, unit, ["sleep", "60"])

    thread, box = run_in_thread(lambda: execute_run(path, SCOPE, executor=Executor()))
    wait_for(lambda: any(u.get("children") for u in load_state(path)["stages"]["discovery"].get("units", [])))
    control_run(path, "kill")
    thread.join(15)
    assert not thread.is_alive()
    state = load_state(path)
    assert state["status"] == "killed" and state["kill_requested"] and state["lease_owner"] is None
    assert box["result"]["status"] == "killed"
    assert not _tagged_pids(path.stem)


def test_stop_wins_a_late_writer_cannot_undo_a_kill_or_a_parked_pause(tmp_path):
    path = new_run(tmp_path)
    control_run(path, "kill")
    assert mutate_state(path, lambda s: s.update(status="running"))["status"] == "killed"
    control_run(path, "resume")
    control_run(path, "pause")
    assert load_state(path)["status"] == "paused"
    assert mutate_state(path, lambda s: s.update(status="running"))["status"] == "paused"


def test_check_stop_raises_only_for_kill_pause(tmp_path):
    path = new_run(tmp_path)
    check_stop(path)
    mutate_state(path, lambda s: s.update(lease_owner={"host": "x", "pid": 1}))
    control_run(path, "pause")
    with pytest.raises(OperatorStop) as caught:
        check_stop(path)
    assert caught.value.kind == "pause" and not isinstance(caught.value, Exception)  # BaseException: `except Exception` cannot eat it


def test_a_tool_that_ignores_sigterm_is_killed_at_the_timeout_and_never_hangs_the_unit(tmp_path):
    path = new_run(tmp_path)
    unit = one_unit(path)
    started = time.monotonic()
    with pytest.raises(UnitFailure) as caught:
        _run_command(path, "discovery", unit, ["/bin/sh", "-c", "trap '' TERM; sleep 60"], timeout=1)
    assert time.monotonic() - started < 15
    assert "timed out" in str(caught.value) and caught.value.retryable  # the first timeout is retried once ...
    with pytest.raises(UnitFailure) as again:
        _run_command(path, "discovery", {**unit, "attempt": 2}, ["sleep", "60"], timeout=1)
    assert not again.value.retryable  # ... the second one is not
    assert not _tagged_pids(path.stem)


# ----------------------------------------------------------------------------------------------------- raw logging


def test_raw_log_has_argv_exit_code_stderr_and_redacts_secrets(tmp_path):
    path = new_run(tmp_path)
    unit = one_unit(path)
    with pytest.raises(UnitFailure):
        _run_command(path, "discovery", unit, ["/bin/sh", "-c", "echo to-stdout; echo to-stderr >&2; exit 3", "--api-key", "SuperSecret123"],
                     env={"SHODAN_API_KEY": "SuperSecret123"})
    log = run_log_path(path, "discovery").read_text()
    assert "argv:" in log and "to-stdout" in log and "E| to-stderr" in log and "exit=3" in log and "reason=ok" in log
    assert "SuperSecret123" not in log and "[redacted]" in log
    assert "SHODAN_API_KEY" in log and "BB_RUN_ID" in log  # env KEYS only
    chunk, offset, size = tail_log(run_log_path(path, "discovery"), limit=64)
    assert len(chunk) <= 64 and offset == size
    assert tail_log(run_log_path(path, "discovery"), offset)[0] == ""


def test_killed_command_is_logged_with_its_termination_reason_and_events_mirror_to_run_log(tmp_path):
    path = new_run(tmp_path)
    unit = one_unit(path)
    thread, box = run_in_thread(lambda: _run_command(path, "discovery", unit, ["sleep", "60"]))
    wait_for(lambda: _tagged_pids(path.stem))
    control_run(path, "kill")
    thread.join(10)
    assert "reason=killed" in run_log_path(path, "discovery").read_text()
    assert "Kill requested" in run_log_path(path).read_text()  # control actions land in run.log too


def test_stage_log_rotates_at_its_cap(tmp_path):
    path = new_run(tmp_path)
    unit = one_unit(path)
    with patch("app.pipelines.checkpoint.state.LOG_STAGE_CAP", 2000):
        for _ in range(3):
            _run_command(path, "discovery", unit, ["/bin/sh", "-c", "yes line | head -n 100"])
    log = run_log_path(path, "discovery")
    assert log.is_file() and log.with_name(log.name + ".1").is_file()


# ----------------------------------------------------------------------------------------------- DAG, plans, blocking


def test_stage_order_is_a_dependency_order_and_phases_partition_it():
    index = {name: i for i, name in enumerate(STAGES)}
    assert set(STAGE_REQUIRES) == set(STAGE_SOFT) == set(STAGES) and tuple(DEFAULT_STAGES) == STAGES
    for name in STAGES:
        assert all(index[up] < index[name] for up in (*STAGE_REQUIRES[name], *STAGE_SOFT[name])), name
    flat = [stage for phase in PIPELINE_PHASES for stage in phase["stages"]]
    assert flat == list(STAGES)  # every stage in exactly one phase, phases contiguous and in run order
    assert "source_leaks" in flat


@pytest.mark.parametrize("plan", sorted(PIPELINE_PLANS))
def test_plans_are_in_order_and_dependency_complete(plan):
    stages = PIPELINE_PLANS[plan]["stages"]
    assert stages == [name for name in STAGES if name in stages]
    assert not missing_requirements(stages)
    if plan == "lightweight":
        assert {"discovery", "liveness", "tech_fingerprint", "asset_intel", "cve_match"} <= set(stages)


def test_create_run_rejects_a_workflow_that_puts_a_requirement_after_its_consumer(tmp_path):
    with pytest.raises(ValueError):
        new_run(tmp_path, workflow=("liveness", "discovery"))
    assert new_run(tmp_path, workflow=("liveness",))  # an omitted requirement is allowed: seeded or blocked at run time


class Recorder:
    def __init__(self):
        self.stages = []

    def fingerprints(self, stage):
        return [{"name": "fake", "path": "/fake", "version": "1"}]

    def execute(self, state_path, stage, unit, items):
        self.stages.append(stage)
        return UnitResult([{"identifier": "example.test", "url": "https://example.test", "live": True, "resolved": True} if stage == "liveness"
                           else {"category": "subdomain", "value": "example.test", "source": unit.get("source")}])


def test_a_stage_with_a_missing_hard_requirement_is_blocked_and_the_run_parks_paused(tmp_path):
    path = new_run(tmp_path, workflow=("liveness", "port_scan"))
    executor = Recorder()
    state = execute_run(path, SCOPE, executor=executor)
    assert executor.stages == []  # nothing ran on empty input
    assert state["stages"]["liveness"]["status"] == "blocked_upstream" and "discovery" in state["stages"]["liveness"]["error"]
    assert state["stages"]["port_scan"]["status"] == "blocked_upstream"  # cascades: liveness never finished
    assert state["status"] == "paused" and state["lease_owner"] is None
    assert "blocked_upstream" in run_log_path(path).read_text()


def test_a_missing_requirement_is_seeded_from_the_latest_finished_run_of_the_target(tmp_path):
    first = new_run(tmp_path, workflow=("discovery",))
    assert execute_run(first, SCOPE, executor=Recorder())["status"] == "completed"
    second = new_run(tmp_path, workflow=("liveness",))
    assert second != first
    executor = Recorder()
    state = execute_run(second, SCOPE, executor=executor)
    assert state["status"] == "completed" and executor.stages == ["liveness"]
    assert state["seeded"]["discovery"]["from_run"] == first.stem
    assert (tmp_path / "pipelines" / second.stem / "discovery.jsonl").is_file()
    assert "Seeded discovery" in run_log_path(second).read_text()


def test_a_target_stage_that_cannot_run_ends_paused_not_running(tmp_path):
    path = new_run(tmp_path, workflow=("discovery", "liveness"))
    mutate_state(path, lambda s: s.update(target_stage="liveness"))  # discovery never ran: liveness is blocked
    state = execute_run(path, SCOPE, executor=Recorder())
    assert state["status"] == "paused" and state["target_stage"] is None and state["lease_owner"] is None


# ----------------------------------------------------------------------- queued jobs, control service, worker, reconcile


class ControlTest(QueueFixture):
    def test_kill_all_reaches_queued_jobs_and_the_worker_refuses_to_spawn_them(self):
        from app.pipelines import worker as worker_module

        job_id, path = self.make_job("Queued", "queued")
        with self.app.app_context():
            from app import db
            from app.models import PipelineJob, Program

            program = db.session.get(PipelineJob, job_id).program
            result = control.control_program(program, "kill")
            assert result["changed"] == 1 and result["job_ids"] == [job_id]
            job = db.session.get(PipelineJob, job_id)
            assert job.status == "killed" and load_state(path)["status"] == "killed"
            # even a stale row that still says queued must not start: the manifest is re-read at spawn time
            job.status = "queued"
            db.session.commit()
            with patch("subprocess.Popen") as popen:
                assert worker_module.Worker(self.app).spawn(job) is False
                popen.assert_not_called()
            assert db.session.get(PipelineJob, job_id).status == "killed"

    def test_pause_run_pause_is_idempotent_and_run_requeues(self):
        job_id, path = self.make_job("Pause", "queued")
        with self.app.app_context(), patch("app.pipelines.queue.ensure_worker"):
            from app import db
            from app.models import PipelineJob

            job = db.session.get(PipelineJob, job_id)
            assert control.control_job(job, "pause")["changed"] == 1
            assert job.status == "paused" and load_state(path)["status"] == "paused"
            again = control.control_job(job, "stop")  # alias, idempotent
            assert again["changed"] == 0 and again["skipped"]
            assert control.control_job(job, "run")["changed"] == 1
            assert job.status == "queued" and load_state(path)["status"] == "pending"
            assert control.control_job(job, "kill")["changed"] == 1
            assert control.control_job(job, "kill")["changed"] == 1  # re-kill re-sweeps; never raises
            assert control.control_job(job, "run")["changed"] == 1 and job.status == "queued"  # a killed run can be run again

    def test_terminal_runs_are_skipped_not_errors(self):
        job_id, path = self.make_job("Done", "completed")
        mutate_state(path, lambda s: s.update(status="completed"))
        with self.app.app_context():
            from app import db
            from app.models import PipelineJob

            job = db.session.get(PipelineJob, job_id)
            for action in ("pause", "kill", "run"):
                result = control.control_job(job, action)
                assert result["changed"] == 0 and not result["errors"] and result["skipped"], action

    def test_phase_and_tool_controls_only_touch_runs_currently_in_them(self):
        job_id, path = self.make_job("Scoped", "queued")  # current stage = first unfinished = discovery
        with self.app.app_context(), patch("app.pipelines.queue.ensure_worker"):
            from app import db
            from app.models import PipelineJob, Program

            program = db.session.get(PipelineJob, job_id).program
            assert control.control_phase(program, "liveness", "pause")["changed"] == 0
            assert control.control_tool(program, "liveness", "httpx", "kill")["changed"] == 0
            assert load_state(path)["status"] == "pending"
            assert control.control_tool(program, "discovery", "subfinder", "pause")["changed"] == 1
            assert db.session.get(PipelineJob, job_id).status == "paused"
            assert control.control_phase(program, "discovery", "resume")["changed"] == 1
            assert db.session.get(PipelineJob, job_id).status == "queued"
            assert control.control_phase(program, "discovery", "kill")["job_ids"] == [job_id]
            assert load_state(path)["status"] == "killed"

    def test_start_plan_queues_plans_and_rejects_unknown_ones(self):
        pid = self.client.post("/api/v1/programs", json={"name": "Plans", "scope_in": "*.plans.example.test"}, headers=self.headers).get_json()["id"]
        with self.app.app_context(), patch("app.pipelines.queue.ensure_worker"):
            from app import db
            from app.models import Program

            program = db.session.get(Program, pid)
            jobs = control.start_plan(program, "lightweight")
            assert jobs and all(job.status == "queued" for job in jobs)
            again = control.start_plan(program, "lightweight")  # attaches to the active runs, nothing duplicated
            assert [job.id for job in again] == [job.id for job in jobs]
            for bad in ("tool:liveness:nope", "phase:nope", "nonsense"):
                with pytest.raises(ValueError):
                    control.start_plan(program, bad)

    def test_a_late_final_write_cannot_undo_a_resume(self):
        """run_pipeline_job's last write is compare-and-set: a resume that landed while it finished must survive."""
        from app.pipelines import background

        job_id, path = self.make_job("Race", "running")

        def finishing_executor(*args, **kwargs):
            paused = mutate_state(path, lambda s: s.update(status="paused"))
            control_run(path, "resume")  # operator pressed Run meanwhile: manifest pending, row queued
            from app import db
            from app.models import PipelineJob

            db.session.get(PipelineJob, job_id).status = "queued"
            db.session.commit()
            return paused

        with patch.object(background, "execute_run", side_effect=finishing_executor):
            background.run_pipeline_job(self.app, job_id, str(path))
        with self.app.app_context():
            from app import db
            from app.models import PipelineJob

            assert db.session.get(PipelineJob, job_id).status == "queued"

    def test_reconcile_wakes_a_rate_limited_run_whose_retry_time_passed(self):
        from app.pipelines import queue

        job_id, path = self.make_job("Wake", "waiting_rate_limit")
        past = "2000-01-01T00:00:00Z"
        mutate_state(path, lambda s: (s["stages"]["discovery"].update(status="waiting_rate_limit", units=[{"seq": 1, "id": "x", "status": "waiting_rate_limit", "attempt": 1, "next_retry_at": past}]),
                                      s.update(status="waiting_rate_limit")))
        assert queue.requeue_orphans(self.app) == 1
        with self.app.app_context():
            from app import db
            from app.models import PipelineJob

            assert db.session.get(PipelineJob, job_id).status == "queued" and load_state(path)["status"] == "pending"

    def test_job_states_include_queued(self):
        assert ACTIVE_JOB_STATES == ACTIVE_RUN_STATES | {"queued"}
