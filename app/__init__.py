from flask import Flask, request
from flask_sqlalchemy import SQLAlchemy
import os
import re

db = SQLAlchemy()


def create_app(config_object="config.Config"):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)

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

    @app.after_request
    def refresh_workspace_after_api_mutation(response):
        """Keep DB→FS mirrors current for every API/MCP mutation."""
        if not request.path.startswith("/api/v1/") or request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return response
        if response.status_code >= 400 or request.path.endswith("/workspace/sync"):
            return response
        program_ids = set()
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
            from .workspaces import sync_program_workspace
            from .models import Program
            for program_id in program_ids:
                program = db.session.get(Program, program_id)
                if program is None:
                    continue
                try:
                    sync_program_workspace(program)
                except Exception:  # noqa: BLE001 - mirror failure must not change API success
                    app.logger.exception("failed automatic workspace sync for program %s", program_id)
        return response

    # Jinja helpers
    from .models import SEVERITY_COLORS, STATUS_COLORS, tag_style
    app.jinja_env.globals.update(
        severity_color=lambda s: SEVERITY_COLORS.get(s, "gray"),
        status_color=lambda s:   STATUS_COLORS.get(s, "gray"),
        tag_style=tag_style,
    )

    @app.context_processor
    def inject_sidebar_data():
        from .models import Finding, InboxMessage, Program
        return dict(
            sidebar_findings=Finding.query.order_by(Finding.created_at.desc()).limit(6).all(),
            sidebar_programs=Program.query.filter_by(active=True).order_by(Program.name).limit(6).all(),
            sidebar_total=Finding.query.count(),
            sidebar_crit=Finding.query.filter_by(severity="critical").count(),
            sidebar_confirmed=Finding.query.filter_by(status="confirmed").count(),
            sidebar_rewarded=Finding.query.filter_by(status="rewarded").count(),
            sidebar_inbox=InboxMessage.query.filter_by(status="pending").count(),
        )

    with app.app_context():
        # SQLite: WAL lets portal and MCP readers coexist with writes, and a
        # busy_timeout makes momentary contention wait instead of raising
        # raising "database is locked". No-op for non-sqlite backends.
        if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
            from sqlalchemy import event

            @event.listens_for(db.engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _rec):
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.close()

        db.create_all()
        from .migrations import run_migrations
        run_migrations()
        from .models import Program
        from .workspaces import ensure_program_workspace
        for program in Program.query.all():
            ensure_program_workspace(program)
    return app
