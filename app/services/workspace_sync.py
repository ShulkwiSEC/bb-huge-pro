"""Coalesce recoverable DB mirrors without holding HTTP workers on disk I/O."""
import threading
import time

from flask import current_app


class WorkspaceSyncQueue:
    def __init__(self, app):
        self.app = app
        self.pending = set()
        self.lock = threading.Lock()
        self.thread = None

    def enqueue(self, program_ids):
        with self.lock:
            self.pending.update(program_ids)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, name="workspace-sync", daemon=True)
                self.thread.start()

    def _run(self):
        from .. import db
        from ..models import Program
        from ..workspaces import sync_program_workspace
        while True:
            with self.lock:
                if not self.pending:
                    self.thread = None
                    return
                pid = self.pending.pop()
            started = time.monotonic()
            try:
                with self.app.app_context():
                    program = db.session.get(Program, pid)
                    if program is not None:
                        sync_program_workspace(program)
                self.app.logger.info("workspace sync program=%s duration_ms=%.1f", pid,
                                     (time.monotonic() - started) * 1000)
            except Exception:
                self.app.logger.exception("workspace sync failed program=%s; retry via workspace/sync", pid)


def refresh_workspaces(program_ids):
    app = current_app._get_current_object()
    if app.config.get("WORKSPACE_SYNC_ASYNC", not app.testing):
        app.extensions["workspace_sync_queue"].enqueue(program_ids)
        return "queued"
    from .. import db
    from ..models import Program
    from ..workspaces import sync_program_workspace
    for pid in program_ids:
        try:
            program = db.session.get(Program, pid)
            if program is not None:
                sync_program_workspace(program)
        except Exception:
            app.logger.exception("failed automatic workspace sync for program %s", pid)
    return "synchronous"
