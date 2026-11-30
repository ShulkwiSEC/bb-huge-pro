from flask import Flask, request, g, jsonify
from flask_sqlalchemy import SQLAlchemy
import os
import re

db = SQLAlchemy()


def create_app(config_object="config.Config"):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    app.jinja_env.auto_reload = True

    # ── Validation: warn on missing env vars, never crash ─────────────────────
    import importlib
    if isinstance(config_object, str):
        cfg_module, cfg_class = config_object.rsplit(".", 1)
        cfg = getattr(importlib.import_module(cfg_module), cfg_class)
    else:
        cfg = config_object
    if hasattr(cfg, "validate"):
        cfg.validate()

    # Ensure instance and uploads folders exist
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)

    from .services.workspace_sync import WorkspaceSyncQueue
    app.extensions["workspace_sync_queue"] = WorkspaceSyncQueue(app)

    # Register blueprints
    from .routes.auth     import auth_bp
    from .routes.findings import findings_bp
    from .routes.api      import api_bp
    from .routes.programs import programs_bp
    from .routes.settings import settings_bp
    from .routes.inbox import inbox_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(findings_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")
    app.register_blueprint(programs_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(inbox_bp)

    from .routes.knowledge import bp as knowledge_bp
    app.register_blueprint(knowledge_bp)
    from .routes.graphrag import bp as graphrag_bp, read_bp as graphrag_read_bp
    app.register_blueprint(graphrag_bp)
    app.register_blueprint(graphrag_read_bp)
    from .routes.graphrag import api_bp as graphrag_api_bp
    app.register_blueprint(graphrag_api_bp)

    @app.cli.command("knowledge-publish-shared")
    def knowledge_publish_shared():
        import click
        from .services.knowledge import publish_shared
        try:
            click.echo(publish_shared())
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise click.ClickException(str(error)) from error

    @app.cli.command("knowledge-refresh-falkor")
    def knowledge_refresh_falkor():
        import click
        from .services.knowledge import refresh_shared_projection
        try:
            refresh_shared_projection()
        except Exception:
            raise click.ClickException("Approved shared projection refresh failed") from None
        click.echo("Approved shared projection refreshed.")

    @app.after_request
    def refresh_workspace_after_api_mutation(response):
        """Keep DB→FS mirrors current for every API/MCP mutation."""
        if not request.path.startswith("/api/v1/") or request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return response
        if response.status_code >= 400 or request.path.endswith("/workspace/sync"):
            return response
        program_ids = set(getattr(g, "workspace_program_ids", ()))
        match = re.search(r"/programs/(\d+)(?:/|$)", request.path)
        if match:
            program_ids.add(int(match.group(1)))
        try:
            payload = response.get_json(silent=True) or {}
            stack = [payload]
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    if item.get("program_id") is not None:
                        program_ids.add(int(item["program_id"]))
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
        except (TypeError, ValueError):
            pass
        if program_ids:
            from .services.workspace_sync import refresh_workspaces
            response.headers["X-Workspace-Sync"] = refresh_workspaces(program_ids)
        return response

    @app.after_request
    def ui_action_response(response):
        if not request.path.startswith("/api/"):
            response.vary.add("X-BB-Fragment")
            if request.method == "POST" and request.headers.get("X-BB-Action") == "1" and response.status_code in {302, 303}:
                from flask import get_flashed_messages
                response = jsonify({"redirect": response.headers.get("Location"),
                                    "messages": get_flashed_messages(with_categories=True)})
                response.cache_control.no_store = True
        return response

    from sqlalchemy.exc import OperationalError

    @app.errorhandler(OperationalError)
    def database_operational_error(error):
        # A bounded wait must end in a retryable response, with the failed transaction cleared.
        if db.engine.dialect.name != "sqlite" or not any(
            text in str(error.orig).lower() for text in ("database is locked", "database table is locked")
        ):
            raise error
        db.session.rollback()
        app.logger.warning("SQLite contention method=%s path=%s", request.method, request.path)
        return jsonify({"error": "database_busy", "message": "Retry the request after one second."}), 503, {"Retry-After": "1"}

    # Jinja helpers
    from .models import SEVERITY_COLORS, STATUS_COLORS, tag_style
    app.jinja_env.globals.update(
        severity_color=lambda s: SEVERITY_COLORS.get(s, "gray"),
        status_color=lambda s:   STATUS_COLORS.get(s, "gray"),
        tag_style=tag_style,
    )

    @app.context_processor
    def inject_sidebar_data():
        if getattr(g, "ui_fragment", False):
            return {}
        from .models import Finding, InboxMessage, Program
        from sqlalchemy import case, func
        totals = db.session.query(
            func.count(Finding.id),
            func.sum(case((Finding.severity == "critical", 1), else_=0)),
            func.sum(case((Finding.status == "confirmed", 1), else_=0)),
            func.sum(case((Finding.status == "rewarded", 1), else_=0)),
        ).one()
        programs = Program.query.filter_by(active=True).order_by(Program.name).limit(6).all()
        return dict(
            sidebar_program_stats=Program.stats_for_programs([p.id for p in programs]),
            sidebar_findings=Finding.query.order_by(Finding.created_at.desc()).limit(6).all(),
            sidebar_programs=programs,
            sidebar_total=totals[0],
            sidebar_crit=totals[1] or 0,
            sidebar_confirmed=totals[2] or 0,
            sidebar_rewarded=totals[3] or 0,
            sidebar_inbox=InboxMessage.query.filter_by(status="pending").count(),
        )

    with app.app_context():
        # SQLite: WAL lets portal and MCP readers coexist with writes, and a
        # busy_timeout makes momentary contention wait instead of raising
        # "database is locked". Keep it short so a contended write fails fast
        # with the retryable 503 instead of stalling a worker child for 5s.
        if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
            from sqlalchemy import event

            @event.listens_for(db.engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _rec):
                cur = dbapi_conn.cursor()
                timeout = max(1, min(int(app.config.get("SQLITE_BUSY_TIMEOUT_MS", 2000)), 5000))
                cur.execute(f"PRAGMA busy_timeout={timeout}")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()

        db.create_all()
        from .migrations import run_migrations
        run_migrations()
        from .models import Program
        from .workspaces import ensure_program_workspace
        # A scan worker process (BB_WORKER_CHILD) needs only the DB: skip the portal-only start-up work.
        if os.environ.get("BB_WORKER_CHILD") != "1":
            programs = Program.query.all()
            for program in programs:
                ensure_program_workspace(program)
            if app.config.get("WORKSPACE_SYNC_ASYNC", not app.testing):
                # Recover mirrors after a restart, including writes committed before a crash.
                app.extensions["workspace_sync_queue"].enqueue([program.id for program in programs])
    if os.environ.get("BB_WORKER_CHILD") != "1":
        from .pipelines import queue as scan_queue, scheduler
        if not app.testing:
            try:
                scan_queue.recover_and_kick(app)
                scan_queue.watch_worker(app)
            except Exception:
                app.logger.exception("could not recover interrupted pipelines")
            try:
                from .services import knowledge_engine
                knowledge_engine.recover(app)
            except Exception:
                app.logger.exception("could not recover knowledge jobs")
        scheduler.start(app)
    return app
