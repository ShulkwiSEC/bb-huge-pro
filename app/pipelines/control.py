"""The single control service for pipelines: web routes, the REST API and MCP all call this and nothing else.

Every function updates the durable manifest (state file, the source of truth) AND the PipelineJob row (a cache of it) in the
same call, commits, and enqueues when work has to start. Each returns
    {"changed": int, "skipped": [reason, ...], "errors": [message, ...], "job_ids": [int, ...]}
and never raises for an already-terminal / already-parked / already-running run (that is a `skipped` reason): every control
is idempotent. Actions: run | pause | kill | resume (`stop` is an alias of pause; `skip` only via control_job with a stage).

Scope of an action
  job      : that run.
  program  : every run of the program (kill/pause also reach `queued` jobs, so the worker cannot start them afterwards).
  phase    : runs whose CURRENT stage is in the phase. A run that is not (yet/any more) in that phase is untouched.
  tool     : runs whose selected_tool is that tool for that stage, plus full runs currently in that stage whose running unit is
             that tool (or whose stage has one process per unit). Tool identity is (stage, tool): nuclei belongs to cve_verify
             AND misconfig_scan, and killing it in one stage never touches the other.
  Pause and kill of a phase/tool therefore act on the whole run they find (a run is a single executor); run/resume of a
  phase/tool start the matching work (`phase:<id>`, `tool:<stage>:<tool>` plans) or continue parked runs in that phase/tool.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app import db
from app.models import PipelineJob

from . import queue
from .checkpoint import (ACTIVE_JOB_STATES, PIPELINE_PHASES, PIPELINE_PLANS, STAGES, TERMINAL_STAGE_STATES, PipelineError, control_run, lease_alive, load_state)

ACTIONS = {"run", "pause", "kill", "resume", "skip"}
PARKED = {"paused", "waiting_input", "waiting_rate_limit", "blocked_drift", "blocked_scope"}
FINISHED = {"completed", "completed_with_errors", "failed"}
JOB_FINISHED = FINISHED | {"killed"}


def _result() -> dict:
    return {"changed": 0, "skipped": [], "errors": [], "job_ids": []}


def _merge(total: dict, part: dict) -> dict:
    total["changed"] += part["changed"]
    total["skipped"] += part["skipped"]
    total["errors"] += part["errors"]
    total["job_ids"] += [item for item in part["job_ids"] if item not in total["job_ids"]]
    return total


def _norm(action: str) -> str:
    action = "pause" if action == "stop" else action
    if action not in ACTIONS:
        raise ValueError(f"invalid pipeline action: {action}")
    return action


def _commit() -> None:
    from .background import _retry_busy

    _retry_busy(db.session.commit)


def current_stage(state: dict) -> str | None:
    """The stage a run is working on (or parked at): a running stage, else the armed target, else the first unfinished one."""
    stages = state.get("stages", {})
    live = next((name for name in state.get("stage_order", STAGES) if stages[name]["status"] in {"running", "waiting_rate_limit"}), None)
    return live or state.get("target_stage") or next((name for name in state.get("stage_order", STAGES) if stages[name]["status"] not in TERMINAL_STAGE_STATES), None)


def sync_job(job: PipelineJob, state: dict) -> None:
    """Mirror a manifest onto its job row (the manifest always wins)."""
    job.status = state["status"]
    job.state_seq = state["state_seq"]
    job.stage = current_stage(state) or "completed"
    stage_error = next((detail.get("error") for detail in state["stages"].values() if detail.get("error") and detail.get("status") not in TERMINAL_STAGE_STATES), None)
    job.error = "Killed by operator" if state["status"] == "killed" else stage_error if state["status"] in PARKED | {"failed"} else None
    if state["status"] in JOB_FINISHED:
        job.finished_at = job.finished_at or datetime.now(timezone.utc)
    else:
        job.finished_at = None


def _executor_alive(state: dict) -> bool:
    return lease_alive(state.get("lease_owner"))


def control_job(job: PipelineJob, action: str, *, stage: str | None = None, actor: str = "operator") -> dict:
    """Apply run|pause|kill|resume (|skip with a stage) to one run. State file and job row change together."""
    action = _norm(action)
    out = _result()
    label = job.run_id or f"job {job.id}"
    path = queue.job_state_path(job) if job.run_id else None
    if path is None or not path.is_file():
        # nothing durable to control: close the row so the worker never starts it
        if action in {"kill", "pause"} and job.status in ACTIVE_JOB_STATES:
            job.status, job.error = ("killed", "Job cancelled") if action == "kill" else ("paused", "Paused (no state file)")
            _commit()
            out["changed"] += 1
            out["job_ids"].append(job.id)
        else:
            out["skipped"].append(f"{label}: no state file")
        return out
    try:
        state = load_state(path)
        if action == "pause" and state["status"] == "paused":
            out["skipped"].append(f"{label}: already paused")
            return out
        if action in {"run", "resume", "skip"}:
            if stage:
                state = control_run(path, "run" if action != "skip" else "skip", stage, single_stage=stage in STAGES, actor=actor)
            elif action == "skip":
                raise ValueError("skip needs a stage")
            elif state["status"] in FINISHED:
                out["skipped"].append(f"{label}: already {state['status']}")
                return out
            elif state["status"] == "running" and _executor_alive(state) and not state.get("pause_requested"):
                out["skipped"].append(f"{label}: already running")
                return out
            elif job.status == "running" and state["status"] == "pending" and queue.booting(state):
                out["skipped"].append(f"{label}: starting")
                return out
            else:
                state = control_run(path, "resume", actor=actor)
            sync_job(job, state)
            live = state["status"] == "running" and _executor_alive(state)
            if live:
                job.status = "running"  # a pause that had not parked yet was withdrawn; the executor carries on
            elif state["status"] == "pending" and action != "skip":
                job.status = "pending"
            _commit()
            if state["status"] == "pending" and action != "skip":
                queue.enqueue(job.id)  # flips pending -> queued and wakes the worker (False when it already is queued/running)
        else:
            state = control_run(path, action, actor=actor)
            sync_job(job, state)
            if action == "pause" and state["status"] == "running":
                job.status, job.error = "running", "Pause requested: interrupting the current tool"
            _commit()
        out["changed"] += 1
        out["job_ids"].append(job.id)
    except ValueError as exc:  # already terminal / not resumable / nothing to do: an answer, not a failure
        db.session.rollback()
        out["skipped"].append(f"{label}: {exc}")
    except (PipelineError, OSError) as exc:
        db.session.rollback()
        out["errors"].append(f"{label}: {exc}")
    return out


def _program_jobs(program, statuses=None) -> list[PipelineJob]:
    query = PipelineJob.query.filter_by(program_id=program.id, resumable=True)
    if statuses is not None:
        query = query.filter(PipelineJob.status.in_(statuses))
    return query.order_by(PipelineJob.id).all()


def start_plan(program, plan_id: str, triggered_by: str = "web-ui") -> list[PipelineJob]:
    """Create (or attach to) the runs of a plan for every scope target and queue them. plan_id: full | lightweight |
    phase:<id> | tool:<stage>:<tool>. Parked runs found are resumed; running ones are left alone."""
    from .background import prepare_pipeline_jobs
    from .checkpoint.executor import RUNNABLE_TOOLS

    selected_tool = None
    if plan_id in PIPELINE_PLANS:
        stages = PIPELINE_PLANS[plan_id]["stages"]
    elif plan_id.startswith("phase:"):
        phase = next((item for item in PIPELINE_PHASES if item["id"] == plan_id[6:]), None)
        if phase is None:
            raise ValueError(f"unknown phase: {plan_id[6:]}")
        stages = phase["stages"]
    elif plan_id.startswith("tool:"):
        _, _, rest = plan_id.partition(":")
        stage, _, selected_tool = rest.partition(":")
        if selected_tool not in RUNNABLE_TOOLS.get(stage, ()):
            raise ValueError(f"unknown tool {selected_tool!r} for stage {stage!r}")
        stages = [stage]
    else:
        raise ValueError(f"unknown plan: {plan_id}")
    workflow = [{"name": name, "phase": "recon", "kind": "recon"} for name in stages]
    jobs = []
    for job, _, _, _ in prepare_pipeline_jobs(program, triggered_by, workflow, selected_tool=selected_tool):
        control_job(job, "run", actor=triggered_by)
        jobs.append(job)
    return jobs


def _ids(jobs) -> dict:
    out = _result()
    out["changed"] = len(jobs)
    out["job_ids"] = [job.id for job in jobs]
    return out


def control_program(program, action: str, *, actor: str = "operator") -> dict:
    """run-all / pause-all / kill-all / resume-all. run/resume continue every parked run and, when nothing is active at all,
    start the full plan. pause/kill reach every active run INCLUDING queued ones."""
    action = _norm(action)
    out = _result()
    if action in {"run", "resume"}:
        for job in _program_jobs(program, PARKED | {"pending"}):
            _merge(out, control_job(job, "resume", actor=actor))
        if not out["changed"] and not _program_jobs(program, {"queued", "running"}):
            _merge(out, _ids(start_plan(program, "full", triggered_by=actor)))
        return out
    if action == "skip":
        raise ValueError("skip needs a run and a stage")
    for job in _program_jobs(program, ACTIVE_JOB_STATES):
        _merge(out, control_job(job, action, actor=actor))
    return out


def _runs_in(program, match) -> list[tuple[PipelineJob, dict]]:
    found = []
    for job in _program_jobs(program, ACTIVE_JOB_STATES):
        path = queue.job_state_path(job) if job.run_id else None
        try:
            state = load_state(path)
        except (PipelineError, TypeError, OSError):
            continue
        if match(state):
            found.append((job, state))
    return found


def _tool_match(stage: str, tool: str):
    def match(state: dict) -> bool:
        if state.get("selected_tool"):
            return state["selected_tool"] == tool and stage in state["stages"]
        if state["status"] in JOB_FINISHED or current_stage(state) != stage:
            return False
        sources = {unit.get("source") for unit in state["stages"][stage].get("units", []) if unit.get("status") == "running"} - {None}
        return not sources or tool in sources

    return match


def control_phase(program, phase_id: str, action: str, *, actor: str = "operator") -> dict:
    action = _norm(action)
    phase = next((item for item in PIPELINE_PHASES if item["id"] == phase_id), None)
    if phase is None:
        raise ValueError(f"unknown phase: {phase_id}")
    if action == "run":
        return _ids(start_plan(program, f"phase:{phase_id}", triggered_by=actor))
    out = _result()
    for job, _ in _runs_in(program, lambda state: state["status"] not in JOB_FINISHED and current_stage(state) in phase["stages"]):
        _merge(out, control_job(job, action, actor=actor))
    if not out["changed"] and not out["errors"]:
        out["skipped"].append(f"no run is currently in phase {phase_id}")
    return out


def control_tool(program, stage: str, tool: str, action: str, *, actor: str = "operator") -> dict:
    from .checkpoint.executor import RUNNABLE_TOOLS

    action = _norm(action)
    if tool not in RUNNABLE_TOOLS.get(stage, ()):
        raise ValueError(f"unknown tool {tool!r} for stage {stage!r}")
    if action == "run":
        return _ids(start_plan(program, f"tool:{stage}:{tool}", triggered_by=actor))
    out = _result()
    for job, _ in _runs_in(program, _tool_match(stage, tool)):
        _merge(out, control_job(job, action, actor=actor))
    if not out["changed"] and not out["errors"]:
        out["skipped"].append(f"no run is currently using {tool} in {stage}")
    return out
