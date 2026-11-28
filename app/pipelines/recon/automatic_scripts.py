"""
Background job for the "Restart Automatic Scripts" Danger Zone button.

Runs subfinder + gau against a program's tracked domain assets and imports
the results directly through the same dedup/creation helpers the
/recon/batch and /endpoints/batch REST endpoints use (app.routes.api) —
called in-process, not over HTTP, since this already runs inside the
Flask app with its own app context.

Deliberately two tools only, matching the existing bb-import-* scripts:
subfinder for subdomains, gau for endpoint URLs. No httpx/live-host
filtering, no tech-stack fingerprinting — same scope boundary as the
manual bulk-import phase.
"""

import contextlib
import os
import signal
import subprocess
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from ... import db
from ...models import Asset, PipelineJob
from ..checkpoint.state import redact_text

SUBPROCESS_TIMEOUT = 300  # seconds, per tool invocation


def _log(job_id, text):
    """Raw audit trail of the legacy job's tools (instance/pipeline-logs/auto-<job>.log); never raises."""
    from ..queue import LOG_DIR

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with (LOG_DIR / f"auto-{job_id}.log").open("a", encoding="utf-8", errors="replace") as handle:
            handle.write(redact_text(text))
    except OSError:
        pass


def _cancelled(job_id) -> bool:
    """The operator killed/paused this job (control.py closes rows that have no manifest)."""
    return job_id is not None and db.session.query(PipelineJob.status).filter_by(id=job_id).scalar() in {"killed", "paused"}


def _run_tool(args, timeout=SUBPROCESS_TIMEOUT, job_id=None):
    """Returns (lines, error). Never raises: a missing/failing tool is a reportable job error, not a crash.

    Own process group, SIGTERM -> SIGKILL on timeout or cancel, argv/exit/stdout/stderr appended to the job's raw log."""
    started = time.monotonic()
    _log(job_id, f"==== {datetime.now(timezone.utc).isoformat()} argv={args}\n")
    try:
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
    except FileNotFoundError:
        return [], f"{args[0]} not found in PATH"
    except Exception as e:
        return [], f"{args[0]} failed: {e}"
    out = err = ""
    reason = "ok"
    try:
        while True:
            try:
                out, err = process.communicate(timeout=1.0)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() - started > timeout:
                    reason = "timeout"
                    break
                if _cancelled(job_id):
                    reason = "killed"
                    break
    finally:
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGTERM)
            try:
                out, err = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid, signal.SIGKILL)
                out, err = process.communicate()
        _log(job_id, f"stdout:\n{out or ''}\nstderr:\n{err or ''}\n---- exit={process.returncode} duration={time.monotonic() - started:.1f}s reason={reason}\n")
    if reason == "timeout":
        return [], f"{args[0]} timed out after {timeout}s"
    if reason == "killed":
        return [], f"{args[0]} stopped by the operator"
    return [line.strip() for line in (out or "").splitlines() if line.strip()], None


def _parse_url(url):
    parsed = urlparse(url)
    if not parsed.netloc or not parsed.scheme:
        return None
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    return {
        "identifier": parsed.hostname,
        "path": path,
        "protocol": parsed.scheme if parsed.scheme in ("http", "https") else "https",
    }


def run_recon_job(app, job_id):
    """Entry point for the background thread. `app` is the real Flask app
    object (not current_app — threads outside a request need their own
    context)."""
    with app.app_context():
        from ...routes.api import _import_assets, _import_recon_entries, _import_endpoints  # avoid import cycle

        job = PipelineJob.query.get(job_id)
        if job is None:
            return

        domains = [
            a.identifier for a in Asset.query.filter_by(program_id=job.program_id, kind="domain").all()
        ]
        if not domains:
            job.status = "failed"
            job.error = "No domain assets configured — add one on the Reconnaissance tab first."
            job.finished_at = datetime.now(timezone.utc)
            db.session.commit()
            return

        log_lines = []
        tool_errors = []

        try:
            for domain in domains:
                if _cancelled(job_id):
                    break
                subs, err = _run_tool(["subfinder", "-d", domain, "-silent"], job_id=job_id)
                if err:
                    tool_errors.append(err)
                else:
                    entries = [{"category": "subdomain", "value": s, "source": "subfinder"} for s in subs]
                    created, _, skipped = _import_recon_entries(job.program_id, entries)
                    asset_entries = [{"kind": "subdomain", "identifier": s, "environment": "unknown"} for s in subs]
                    _import_assets(job.program_id, asset_entries)
                    log_lines.append(
                        f"{domain}: subfinder found {len(subs)} subdomains "
                        f"({len(created)} new recon entries, {skipped} already known)"
                    )

                urls, err = _run_tool(["gau", domain, "--subs"], job_id=job_id)
                if err:
                    tool_errors.append(err)
                else:
                    endpoints = []
                    for url in urls:
                        parsed = _parse_url(url)
                        if parsed:
                            parsed["discovered_by"] = "gau"
                            endpoints.append(parsed)
                    created, _, skipped, kind_error = _import_endpoints(job.program_id, endpoints, "subdomain")
                    if kind_error:
                        tool_errors.append(kind_error)
                    else:
                        log_lines.append(
                            f"{domain}: gau found {len(urls)} URLs "
                            f"({len(created)} new endpoints, {skipped} already known)"
                        )
        except Exception as e:
            # A crash here must never leave the job stuck at status="running"
            # forever — that would silently block every future restart (see
            # the already_running guard in programs.restart_scripts) with no
            # diagnostic trail. Record what we got done before the crash and
            # report the exception as the job error.
            db.session.rollback()
            job = PipelineJob.query.get(job_id)
            job.summary = "\n".join(log_lines) if log_lines else "Crashed before finishing."
            job.error = f"Unexpected error: {e}" + (f" (also: {'; '.join(tool_errors)})" if tool_errors else "")
            job.status = "failed"
            job.finished_at = datetime.now(timezone.utc)
            db.session.commit()
            return

        db.session.refresh(job)
        if job.status in {"killed", "paused"}:  # the operator stopped it while it ran: keep that outcome
            job.summary = "\n".join(log_lines) or job.summary
            db.session.commit()
            return
        job.summary = "\n".join(log_lines) if log_lines else "No new data found."
        job.error = "; ".join(tool_errors) if tool_errors else None
        job.status = "completed_with_errors" if tool_errors and log_lines else (
            "failed" if tool_errors else "completed"
        )
        job.finished_at = datetime.now(timezone.utc)
        db.session.commit()
