from flask import Flask
from flask_sqlalchemy import SQLAlchemy
import os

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
    from .routes.console import console_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(findings_bp)
    app.register_blueprint(api_bp, url_prefix="/api/v1")
    app.register_blueprint(programs_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(inbox_bp)
    app.register_blueprint(console_bp)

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
        # SQLite: WAL so readers (SSE console polls) don't block the runtime
        # writer, and a busy_timeout so a momentary lock waits instead of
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
        # A web-process crash must not leave phantom running sessions or stale
        # queue ownership. Durable worker PID identity keeps genuinely live hunts.
        from .routes.api import recover_stale_state
        recover_stale_state()

    return app
