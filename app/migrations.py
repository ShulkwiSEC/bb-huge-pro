import json
import os
import re
import uuid

from flask import current_app
from sqlalchemy import inspect, text

from . import db


MIGRATION_V2_FIRST_SLICE = "20260520_v2_first_slice"
MIGRATION_ASSETS_ENDPOINTS = "20260522_assets_endpoints"
MIGRATION_PROGRAMS_LOGO = "20260529_programs_logo"
MIGRATION_PROGRAM_SUMMARY = "20260611_program_summary"
MIGRATION_FIELD_COLUMN = "20260611_field_column"
MIGRATION_TECH_STACK = "20260612_tech_stack"
MIGRATION_FEATURES_V3 = "20260618_features_v3"
MIGRATION_WORK_QUEUE = "20260710_work_queue"
MIGRATION_AUTH_SESSIONS = "20260711_auth_sessions"
MIGRATION_RECON_JOBS = "20260711_recon_jobs"
MIGRATION_PROGRAM_WORKSPACES = "20260827_program_workspaces"
MIGRATION_ARTIFACTS = "20260828_artifacts"
MIGRATION_INBOX = "20260828_inbox"
MIGRATION_FINDING_TAGS = "20260830_finding_tags"
MIGRATION_IDENTITIES = "20260906_identities"
MIGRATION_OBSERVATION_PRIORITY = "20260910_observation_priority"
MIGRATION_RUNTIME = "20260910_runtime"
MIGRATION_RUNTIME_CURSOR_UNIQUE = "20260911_runtime_cursor_unique"
MIGRATION_AGENT_USAGE_IDEMPOTENCY = "20260911_agent_usage_idempotency"
MIGRATION_COVERAGE_CHECKS = "20260911_coverage_checks"
MIGRATION_AUTH_EGRESS = "20260911_auth_egress"
MIGRATION_COVERAGE_DUPLICATES = "20260911_coverage_duplicate_attempts"
MIGRATION_PROGRAM_AGENT_CONFIG = "20260911_program_agent_config"


def run_migrations():
    with db.engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version VARCHAR(100) PRIMARY KEY,
                    applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )

        applied = {
            row[0]
            for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        }

        for version, handler in _migrations():
            if version in applied:
                continue
            handler(conn)
            conn.execute(
                text("INSERT INTO schema_migrations (version) VALUES (:version)"),
                {"version": version},
            )


def _migrations():
    return [
        (MIGRATION_V2_FIRST_SLICE, _migration_v2_first_slice),
        (MIGRATION_ASSETS_ENDPOINTS, _migration_assets_endpoints),
        (MIGRATION_PROGRAMS_LOGO, _migration_programs_logo),
        (MIGRATION_PROGRAM_SUMMARY, _migration_program_summary),
        (MIGRATION_FIELD_COLUMN, _migration_field_column),
        (MIGRATION_TECH_STACK, _migration_tech_stack),
        (MIGRATION_FEATURES_V3, _migration_features_v3),
        (MIGRATION_WORK_QUEUE, _migration_work_queue),
        (MIGRATION_AUTH_SESSIONS, _migration_auth_sessions),
        (MIGRATION_RECON_JOBS, _migration_recon_jobs),
        (MIGRATION_PROGRAM_WORKSPACES, _migration_program_workspaces),
        (MIGRATION_ARTIFACTS, _migration_artifacts),
        (MIGRATION_INBOX, _migration_inbox),
        (MIGRATION_FINDING_TAGS, _migration_finding_tags),
        (MIGRATION_IDENTITIES, _migration_identities),
        (MIGRATION_OBSERVATION_PRIORITY, _migration_observation_priority),
        (MIGRATION_RUNTIME, _migration_runtime),
        (MIGRATION_RUNTIME_CURSOR_UNIQUE, _migration_runtime_cursor_unique),
        (MIGRATION_AGENT_USAGE_IDEMPOTENCY, _migration_agent_usage_idempotency),
        (MIGRATION_COVERAGE_CHECKS, _migration_coverage_checks),
        (MIGRATION_AUTH_EGRESS, _migration_auth_egress),
        (MIGRATION_COVERAGE_DUPLICATES, _migration_coverage_duplicates),
        (MIGRATION_PROGRAM_AGENT_CONFIG, _migration_program_agent_config),
    ]


def _migration_program_agent_config(conn):
    columns = {column["name"] for column in inspect(conn).get_columns("programs")}
    _add_column_if_missing(
        conn, columns, "agent_backend",
        "ALTER TABLE programs ADD COLUMN agent_backend VARCHAR(20) NOT NULL DEFAULT 'claude'",
    )
    _add_column_if_missing(
        conn, columns, "agent_budget_usd",
        "ALTER TABLE programs ADD COLUMN agent_budget_usd FLOAT",
    )


def _migration_coverage_checks(conn):
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS coverage_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint_id INTEGER NOT NULL REFERENCES endpoints(id),
            vulnerability_class VARCHAR(100) NOT NULL,
            identity_label VARCHAR(100) NOT NULL DEFAULT 'unauthenticated',
            request_variant VARCHAR(200) NOT NULL DEFAULT 'default',
            asset_version INTEGER NOT NULL DEFAULT 1,
            required BOOLEAN NOT NULL DEFAULT 1,
            status VARCHAR(20) NOT NULL DEFAULT 'planned',
            evidence TEXT NOT NULL DEFAULT '',
            rationale TEXT NOT NULL DEFAULT '',
            agent VARCHAR(50) NOT NULL DEFAULT 'manual',
            duplicate_attempts INTEGER NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_coverage_test_identity_variant_version UNIQUE
                (endpoint_id, vulnerability_class, identity_label, request_variant, asset_version)
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_coverage_checks_endpoint_status "
        "ON coverage_checks (endpoint_id, status)"
    ))


def _migration_auth_egress(conn):
    columns = {column["name"] for column in inspect(conn).get_columns("programs")}
    _add_column_if_missing(
        conn, columns, "auth_egress",
        "ALTER TABLE programs ADD COLUMN auth_egress TEXT NOT NULL DEFAULT ''",
    )


def _migration_coverage_duplicates(conn):
    if "coverage_checks" not in inspect(conn).get_table_names():
        return
    columns = {column["name"] for column in inspect(conn).get_columns("coverage_checks")}
    _add_column_if_missing(
        conn, columns, "duplicate_attempts",
        "ALTER TABLE coverage_checks ADD COLUMN duplicate_attempts INTEGER NOT NULL DEFAULT 0",
    )


def _migration_v2_first_slice(conn):
    inspector = inspect(conn)
    if "findings" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("findings")}
    _add_column_if_missing(
        conn,
        columns,
        "hypothesis_id",
        "ALTER TABLE findings ADD COLUMN hypothesis_id INTEGER",
    )
    _add_column_if_missing(
        conn,
        columns,
        "confidence",
        "ALTER TABLE findings ADD COLUMN confidence VARCHAR(20) DEFAULT 'high'",
    )


def _migration_assets_endpoints(conn):
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                kind VARCHAR(50) NOT NULL DEFAULT 'other',
                identifier VARCHAR(500) NOT NULL,
                environment VARCHAR(20) NOT NULL DEFAULT 'unknown',
                notes TEXT NOT NULL DEFAULT '',
                active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS endpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset_id INTEGER NOT NULL REFERENCES assets(id),
                method VARCHAR(20) NOT NULL DEFAULT 'GET',
                path VARCHAR(1000) NOT NULL,
                protocol VARCHAR(20) NOT NULL DEFAULT 'https',
                content_type VARCHAR(100),
                auth_required BOOLEAN,
                discovered_by VARCHAR(100),
                notes TEXT NOT NULL DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )


def _add_column_if_missing(conn, columns, name, sql):
    if name in columns:
        return
    conn.execute(text(sql))
    columns.add(name)


def _migration_programs_logo(conn):
    inspector = inspect(conn)
    if "programs" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("programs")}
    _add_column_if_missing(
        conn,
        columns,
        "logo_url",
        "ALTER TABLE programs ADD COLUMN logo_url VARCHAR(500)",
    )


def _migration_program_summary(conn):
    inspector = inspect(conn)
    if "programs" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("programs")}
    _add_column_if_missing(
        conn,
        columns,
        "summary",
        "ALTER TABLE programs ADD COLUMN summary TEXT NOT NULL DEFAULT ''",
    )
    _add_column_if_missing(
        conn,
        columns,
        "auto_brief",
        "ALTER TABLE programs ADD COLUMN auto_brief TEXT NOT NULL DEFAULT ''",
    )


def _migration_field_column(conn):
    inspector = inspect(conn)

    for table in ("programs", "findings"):
        if table not in inspector.get_table_names():
            continue
        columns = {col["name"] for col in inspector.get_columns(table)}
        _add_column_if_missing(
            conn,
            columns,
            "field",
            f"ALTER TABLE {table} ADD COLUMN field VARCHAR(20) NOT NULL DEFAULT 'web'",
        )


def _migration_tech_stack(conn):
    inspector = inspect(conn)
    if "programs" not in inspector.get_table_names():
        return

    columns = {col["name"] for col in inspector.get_columns("programs")}
    _add_column_if_missing(
        conn,
        columns,
        "tech_stack",
        "ALTER TABLE programs ADD COLUMN tech_stack TEXT NOT NULL DEFAULT '[]'",
    )


def _migration_features_v3(conn):
    inspector = inspect(conn)
    table_names = inspector.get_table_names()

    # 1. related_finding_ids on findings
    if "findings" in table_names:
        columns = {col["name"] for col in inspector.get_columns("findings")}
        _add_column_if_missing(
            conn,
            columns,
            "related_finding_ids",
            "ALTER TABLE findings ADD COLUMN related_finding_ids TEXT NOT NULL DEFAULT '[]'",
        )

    # 2. credentials table
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS credentials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                label VARCHAR(100) NOT NULL,
                credential_type VARCHAR(50) NOT NULL DEFAULT 'password',
                username_encrypted TEXT,
                secret_encrypted TEXT NOT NULL,
                url VARCHAR(500),
                notes TEXT NOT NULL DEFAULT '',
                active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )

    # 3. report_drafts table
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS report_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                finding_id INTEGER NOT NULL REFERENCES findings(id),
                version INTEGER NOT NULL DEFAULT 1,
                title TEXT,
                description TEXT NOT NULL DEFAULT '',
                poc TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                impact TEXT NOT NULL DEFAULT '',
                cwe VARCHAR(50),
                cvss FLOAT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )

    # 4. alert_rules table
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS alert_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER REFERENCES programs(id),
                name VARCHAR(200) NOT NULL,
                trigger_event VARCHAR(100) NOT NULL,
                filter_expression TEXT NOT NULL DEFAULT '',
                webhook_url TEXT NOT NULL DEFAULT '',
                discord_channel VARCHAR(200),
                telegram_chat_id VARCHAR(100),
                slack_webhook_url TEXT,
                active BOOLEAN NOT NULL DEFAULT 1,
                last_fired_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )

    # 5. Scope versioning: add version + deprecated_at to assets
    if "assets" in table_names:
        columns = {col["name"] for col in inspector.get_columns("assets")}
        _add_column_if_missing(
            conn,
            columns,
            "version",
            "ALTER TABLE assets ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
        )
        _add_column_if_missing(
            conn,
            columns,
            "deprecated_at",
            "ALTER TABLE assets ADD COLUMN deprecated_at DATETIME",
        )


def _migration_work_queue(conn):
    """Claim fields for multi-agent orchestration's work-queue endpoints."""
    inspector = inspect(conn)
    table_names = inspector.get_table_names()

    for table in ("observations", "hypotheses", "findings"):
        if table not in table_names:
            continue
        columns = {col["name"] for col in inspector.get_columns(table)}
        _add_column_if_missing(
            conn,
            columns,
            "claimed_by",
            f"ALTER TABLE {table} ADD COLUMN claimed_by VARCHAR(50)",
        )
        _add_column_if_missing(
            conn,
            columns,
            "claimed_at",
            f"ALTER TABLE {table} ADD COLUMN claimed_at DATETIME",
        )


def _migration_auth_sessions(conn):
    """Reusable captured authenticated sessions (cookies/headers), one per
    (program_id, label), populated by the HAR importer."""
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                label VARCHAR(100) NOT NULL DEFAULT 'default',
                base_url VARCHAR(500),
                auth_type VARCHAR(50) NOT NULL DEFAULT 'cookie',
                cookies_encrypted TEXT,
                headers_encrypted TEXT,
                status VARCHAR(20) NOT NULL DEFAULT 'active',
                captured_by VARCHAR(100),
                source VARCHAR(50) NOT NULL DEFAULT 'har_import',
                captured_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                expires_at DATETIME,
                notes TEXT NOT NULL DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ix_auth_sessions_program_label
            ON auth_sessions (program_id, label)
            """
        )
    )


def _migration_recon_jobs(conn):
    """Tracks background 'Restart Automatic Scripts' runs (subfinder/gau
    pipeline triggered from the program Danger Zone)."""
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS recon_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                status VARCHAR(30) NOT NULL DEFAULT 'running',
                triggered_by VARCHAR(100),
                summary TEXT NOT NULL DEFAULT '',
                error TEXT,
                started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                finished_at DATETIME
            )
            """
        )
    )


def _migration_program_workspaces(conn):
    inspector = inspect(conn)
    if "programs" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("programs")}
    _add_column_if_missing(
        conn,
        columns,
        "workspace_slug",
        "ALTER TABLE programs ADD COLUMN workspace_slug VARCHAR(100)",
    )
    used = set()
    for program_id, name, current in conn.execute(
        text("SELECT id, name, workspace_slug FROM programs ORDER BY id")
    ):
        base = current or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"program-{program_id}"
        slug = base
        suffix = 2
        while slug in used:
            slug = f"{base}-{suffix}"
            suffix += 1
        used.add(slug)
        conn.execute(
            text("UPDATE programs SET workspace_slug = :slug WHERE id = :id"),
            {"slug": slug, "id": program_id},
        )
    conn.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_programs_workspace_slug "
            "ON programs (workspace_slug)"
        )
    )


def _migration_artifacts(conn):
    """Collapse legacy attachments and structured records into ordinary files."""
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS artifacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_id INTEGER NOT NULL REFERENCES programs(id),
            finding_id INTEGER REFERENCES findings(id),
            hypothesis_id INTEGER REFERENCES hypotheses(id),
            observation_id INTEGER REFERENCES observations(id),
            filename VARCHAR(255) NOT NULL,
            original_name VARCHAR(255) NOT NULL,
            path VARCHAR(500) NOT NULL,
            media_type VARCHAR(255),
            description TEXT NOT NULL DEFAULT '',
            source_tool VARCHAR(100),
            uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """))

    tables = set(inspect(conn).get_table_names())
    if "attachments" in tables:
        conn.execute(text("""
            INSERT INTO artifacts
                (program_id, finding_id, filename, original_name, path, uploaded_at)
            SELECT findings.program_id, attachments.finding_id, attachments.filename,
                   attachments.original_name, attachments.path, attachments.uploaded_at
            FROM attachments JOIN findings ON findings.id = attachments.finding_id
        """))
        conn.execute(text("DROP TABLE attachments"))

    if "evidence_records" not in tables:
        return

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    for row in conn.execute(text("SELECT * FROM evidence_records")).mappings():
        is_http = bool(row.get("request_method") or row.get("request_url"))
        suffix = ".http" if is_http else ".md"
        original_name = f"imported-artifact-{row['id']}{suffix}"
        stored_name = f"{uuid.uuid4().hex}{suffix}"
        path = os.path.join(upload_dir, stored_name)
        content = _legacy_record_content(row, is_http)
        with open(path, "w", encoding="utf-8") as artifact_file:
            artifact_file.write(content)
        conn.execute(text("""
            INSERT INTO artifacts
                (program_id, finding_id, hypothesis_id, observation_id, filename,
                 original_name, path, media_type, description, source_tool, uploaded_at)
            VALUES
                (:program_id, :finding_id, :hypothesis_id, :observation_id, :filename,
                 :original_name, :path, :media_type, :description, :source_tool, :uploaded_at)
        """), {
            "program_id": row["program_id"],
            "finding_id": row.get("finding_id"),
            "hypothesis_id": row.get("hypothesis_id"),
            "observation_id": row.get("observation_id"),
            "filename": stored_name,
            "original_name": original_name,
            "path": path,
            "media_type": "message/http" if is_http else "text/markdown",
            "description": row.get("summary") or row.get("title") or "",
            "source_tool": row.get("source_tool"),
            "uploaded_at": row.get("created_at"),
        })
    conn.execute(text("DROP TABLE evidence_records"))


def _migration_inbox(conn):
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS inbox_messages (
            id VARCHAR(32) PRIMARY KEY,
            program_id INTEGER REFERENCES programs(id),
            finding_id INTEGER REFERENCES findings(id),
            agent VARCHAR(100) NOT NULL,
            kind VARCHAR(20) NOT NULL DEFAULT 'question',
            priority VARCHAR(20) NOT NULL DEFAULT 'normal',
            subject VARCHAR(300) NOT NULL,
            message TEXT NOT NULL,
            options TEXT NOT NULL DEFAULT '[]',
            recommended VARCHAR(300),
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            answer TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            answered_at DATETIME
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_inbox_messages_classification "
        "ON inbox_messages (status, program_id, agent, kind, created_at)"
    ))


def _migration_finding_tags(conn):
    inspector = inspect(conn)
    if "findings" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("findings")}
    _add_column_if_missing(
        conn,
        columns,
        "tags",
        "ALTER TABLE findings ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'",
    )


def _migration_observation_priority(conn):
    """Add the worth-my-time ranking to observations: `priority` (hot/warm/cold)
    orders the triage work queue, `rationale` records why. Different axis from the
    existing `confidence`. See documentations/system/06-goals-and-prompts.md."""
    inspector = inspect(conn)
    if "observations" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("observations")}
    _add_column_if_missing(
        conn,
        columns,
        "priority",
        "ALTER TABLE observations ADD COLUMN priority VARCHAR(20) NOT NULL DEFAULT 'warm'",
    )
    _add_column_if_missing(
        conn,
        columns,
        "rationale",
        "ALTER TABLE observations ADD COLUMN rationale TEXT NOT NULL DEFAULT ''",
    )


def _migration_runtime(conn):
    """Durable execution for the autonomous worker: one agent_sessions row per
    program (resumable provider session id + running cost/status), and an ordered
    runtime_events log (per-program monotonic `seq`) the console replays over SSE.
    See documentations/system/07-sdk-harness.md."""
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS agent_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL UNIQUE REFERENCES programs(id),
                backend VARCHAR(20) NOT NULL DEFAULT 'claude',
                provider_session_id VARCHAR(200),
                status VARCHAR(20) NOT NULL DEFAULT 'idle',
                model VARCHAR(100),
                total_cost_usd FLOAT NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                last_seq INTEGER NOT NULL DEFAULT 0,
                started_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS runtime_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                agent_session_id INTEGER REFERENCES agent_sessions(id),
                seq INTEGER NOT NULL,
                type VARCHAR(40) NOT NULL,
                subtype VARCHAR(40),
                payload TEXT NOT NULL DEFAULT '{}',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_runtime_events_program_seq "
            "ON runtime_events (program_id, seq)"
        )
    )
    conn.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_runtime_events_program_seq "
            "ON runtime_events (program_id, seq)"
        )
    )


def _migration_runtime_cursor_unique(conn):
    conn.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_runtime_events_program_seq "
        "ON runtime_events (program_id, seq)"
    ))


def _migration_agent_usage_idempotency(conn):
    columns = {column["name"] for column in inspect(conn).get_columns("agent_sessions")}
    _add_column_if_missing(
        conn, columns, "last_result_key",
        "ALTER TABLE agent_sessions ADD COLUMN last_result_key VARCHAR(100)",
    )


def _migration_identities(conn):
    """Self-managed target accounts (disposable email + login + lifecycle),
    one per (program_id, label). Plus the per-program opt-in gate that must be
    on before agents self-provision accounts on that target."""
    inspector = inspect(conn)
    if "programs" in inspector.get_table_names():
        columns = {c["name"] for c in inspector.get_columns("programs")}
        _add_column_if_missing(
            conn,
            columns,
            "self_registration_allowed",
            "ALTER TABLE programs ADD COLUMN self_registration_allowed BOOLEAN NOT NULL DEFAULT 0",
        )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS identities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL REFERENCES programs(id),
                label VARCHAR(100) NOT NULL DEFAULT 'default',
                email_address VARCHAR(320),
                email_provider VARCHAR(20) NOT NULL DEFAULT 'mailtm',
                email_password_encrypted TEXT,
                email_token_encrypted TEXT,
                login_username_encrypted TEXT,
                login_secret_encrypted TEXT,
                login_url VARCHAR(500),
                phone VARCHAR(40),
                status VARCHAR(20) NOT NULL DEFAULT 'email_ready',
                created_by VARCHAR(100),
                notes TEXT NOT NULL DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ix_identities_program_label
            ON identities (program_id, label)
            """
        )
    )


def _legacy_record_content(row, is_http):
    if not is_http:
        sections = [f"# {row.get('title') or 'Imported artifact'}"]
        for label, key in (
            ("Summary", "summary"),
            ("Content", "request_body_text"),
            ("Output", "response_body_text"),
        ):
            if row.get(key):
                sections.append(f"## {label}\n\n{row[key]}")
        return "\n\n".join(sections) + "\n"

    lines = [f"{row.get('request_method') or 'GET'} {row.get('request_url') or '/'} HTTP/1.1"]
    for key, value in _json_object(row.get("request_headers_json")).items():
        lines.append(f"{key}: {value}")
    if row.get("request_body_text"):
        lines.extend(("", row["request_body_text"]))
    if row.get("response_status") or row.get("response_headers_json") or row.get("response_body_text"):
        lines.extend(("", "### Response", f"HTTP/1.1 {row.get('response_status') or ''}".rstrip()))
        for key, value in _json_object(row.get("response_headers_json")).items():
            lines.append(f"{key}: {value}")
        if row.get("response_body_text"):
            lines.extend(("", row["response_body_text"]))
    return "\n".join(lines) + "\n"


def _json_object(value):
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}
