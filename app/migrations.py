import json
import os
import re
import uuid
from pathlib import Path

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
MIGRATION_COVERAGE_CHECKS = "20260911_coverage_checks"
MIGRATION_COVERAGE_DUPLICATES = "20260911_coverage_duplicate_attempts"
MIGRATION_WEBHOOKS = "20260912_program_webhooks"
MIGRATION_FINDING_VICTORY_MESSAGE = "20260913_finding_victory_message"
MIGRATION_VULNERABILITY_EVALUATIONS = "20260914_vulnerability_evaluations"
MIGRATION_FINDING_RESOLUTION = "20260914_finding_resolution"
MIGRATION_EVALUATION_COLUMNS_BACKFILL = "20260914_evaluation_columns_backfill"
MIGRATION_PATTERN_REGISTRY = "20260915_pattern_registry"
MIGRATION_PATTERN_OPERATIONS = "20260915_pattern_operations"
MIGRATION_AUTONOMOUS_VULN_EVAL = "20260918_autonomous_vuln_eval"
MIGRATION_AUTONOMOUS_VULN_EVAL_FINAL = "20260918_autonomous_vuln_eval_final"
MIGRATION_RECON_PIPELINE = "20260918_recon_pipeline"
MIGRATION_FINDING_INSPECTIV_SUBMISSION = "20261005_finding_inspectiv_submission"
MIGRATION_REPORT_PATH = "20261011_report_path"
MIGRATION_REPORT_RATINGS = "20261012_report_ratings"
MIGRATION_SESSION_AUTH_UPGRADE = "20261101_session_auth_upgrade"
MIGRATION_PROGRAM_FOLDER = "20261102_program_folder"
MIGRATION_ASSET_PROBE = "20261117_asset_probe"
MIGRATION_ENDPOINT_PROBE = "20261121_endpoint_probe"
MIGRATION_GRAPH_EDGE_DETAILS = "20261123_graph_edge_details"
MIGRATION_HUNT_LEARNING_EVENTS = "20261124_hunt_learning_events"
MIGRATION_GRAPH_KG_V5 = "20261128_graph_kg_v5"


def _migration_endpoint_probe(conn):
    """Status code / liveness / checked-at on endpoints, so a hunter sees probe results, not just a path."""
    inspector = inspect(conn)
    if "endpoints" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("endpoints")}
        _add_column_if_missing(conn, cols, "status_code", "ALTER TABLE endpoints ADD COLUMN status_code INTEGER")
        _add_column_if_missing(conn, cols, "live", "ALTER TABLE endpoints ADD COLUMN live BOOLEAN")
        _add_column_if_missing(conn, cols, "checked_at", "ALTER TABLE endpoints ADD COLUMN checked_at DATETIME")


def _migration_graph_edge_details(conn):
    if "target_relationships" in inspect(conn).get_table_names():
        columns = {column["name"] for column in inspect(conn).get_columns("target_relationships")}
        _add_column_if_missing(conn, columns, "details_json", "ALTER TABLE target_relationships ADD COLUMN details_json TEXT NOT NULL DEFAULT '{}'")


def _migration_graph_kg_v5(conn):
    """Typed/temporal columns on target_relationships (hunt graph v5).

    Additive and idempotent: every column is nullable (props_json defaults to '{}'), so existing
    rows keep loading and mean "always live, props unknown" until the next rebuild rewrites them.
    Safe on a fresh DB (create_all already made the columns; the helper skips present ones) and
    when the table does not exist yet (older DBs create it in _migration_pattern_registry first).
    """
    if "target_relationships" not in inspect(conn).get_table_names():
        return
    columns = {column["name"] for column in inspect(conn).get_columns("target_relationships")}
    for name, definition in {
        "valid_at": "DATETIME", "invalid_at": "DATETIME", "expired_at": "DATETIME",
        "confidence_score": "FLOAT", "props_json": "TEXT NOT NULL DEFAULT '{}'",
    }.items():
        _add_column_if_missing(conn, columns, name, f"ALTER TABLE target_relationships ADD COLUMN {name} {definition}")


def _migration_hunt_learning_events(conn):
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS hunt_learning_events (
            id VARCHAR(40) PRIMARY KEY,
            program_id INTEGER NOT NULL REFERENCES programs(id),
            event_type VARCHAR(40) NOT NULL,
            actor_type VARCHAR(20) NOT NULL,
            actor VARCHAR(100) NOT NULL,
            subject_ref VARCHAR(200),
            subject_label VARCHAR(300) NOT NULL DEFAULT '',
            evidence_ref VARCHAR(200),
            rationale TEXT NOT NULL DEFAULT '',
            outcome VARCHAR(40) NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_hunt_learning_program_created ON hunt_learning_events (program_id, created_at)"))


def _migration_asset_probe(conn):
    """Rich liveness fingerprint + first-live timestamp on assets."""
    inspector = inspect(conn)
    if "assets" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("assets")}
        _add_column_if_missing(conn, cols, "probe_json", "ALTER TABLE assets ADD COLUMN probe_json TEXT NOT NULL DEFAULT '{}'")
        _add_column_if_missing(conn, cols, "first_live_at", "ALTER TABLE assets ADD COLUMN first_live_at DATETIME")


def _migration_program_folder(conn):
    """Add optional folder column to programs for custom grouping."""
    inspector = inspect(conn)
    if "programs" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("programs")}
        _add_column_if_missing(conn, cols, "folder", "ALTER TABLE programs ADD COLUMN folder VARCHAR(100)")


def _migration_finding_inspectiv_submission(conn):
    inspector = inspect(conn)
    if "findings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("findings")}
    _add_column_if_missing(conn, columns, "inspectiv_submission_uuid", "ALTER TABLE findings ADD COLUMN inspectiv_submission_uuid VARCHAR(64)")
    _add_column_if_missing(conn, columns, "inspectiv_submitted_at", "ALTER TABLE findings ADD COLUMN inspectiv_submitted_at DATETIME")


def _migration_report_path(conn):
    """Add Finding/Hypothesis.report_path and backfill it from legacy inline
    description/poc text where a workspace already exists on disk."""
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "findings" in tables:
        columns = {column["name"] for column in inspector.get_columns("findings")}
        _add_column_if_missing(conn, columns, "report_path", "ALTER TABLE findings ADD COLUMN report_path VARCHAR(500)")
    if "hypotheses" in tables:
        columns = {column["name"] for column in inspector.get_columns("hypotheses")}
        _add_column_if_missing(conn, columns, "report_path", "ALTER TABLE hypotheses ADD COLUMN report_path VARCHAR(500)")

    if "findings" not in tables or "programs" not in tables:
        return

    from flask import current_app
    from .workspaces import slugify

    programs_root = Path(current_app.config["PROGRAMS_ROOT"]).resolve()
    rows = conn.execute(text(
        "SELECT f.id, f.title, f.description, f.poc, p.workspace_slug "
        "FROM findings f JOIN programs p ON p.id = f.program_id "
        "WHERE f.report_path IS NULL AND (f.description != '' OR f.poc != '')"
    )).fetchall()
    for fid, title, description, poc, workspace_slug in rows:
        workspace = (programs_root / workspace_slug).resolve()
        if not workspace.is_dir():
            continue
        try:
            slug = slugify(title or "")
        except ValueError:
            slug = "finding"
        findings_dir = workspace / "findings"
        findings_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{fid}-{slug}.md"
        path = findings_dir / filename
        if not path.exists():
            body = description or ""
            if poc:
                body += f"\n\n## Proof of Concept\n\n{poc}"
            path.write_text(body, encoding="utf-8")
        conn.execute(
            text("UPDATE findings SET report_path = :rp WHERE id = :id"),
            {"rp": f"findings/{filename}", "id": fid},
        )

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


def _migration_graphrag_scheduled_retention(conn):
    schema = inspect(conn)
    if schema.has_table("graph_rag_settings"):
        columns = {column["name"] for column in schema.get_columns("graph_rag_settings")}
        if "scheduled_purge" not in columns:
            conn.execute(text(
                "ALTER TABLE graph_rag_settings ADD COLUMN scheduled_purge BOOLEAN NOT NULL DEFAULT FALSE"
            ))


def _migration_graphrag_projection(conn):
    schema = inspect(conn)
    if schema.has_table("graph_rag_settings"):
        columns = {column["name"] for column in schema.get_columns("graph_rag_settings")}
        if "falkor_projection" not in columns:
            conn.execute(text(
                "ALTER TABLE graph_rag_settings ADD COLUMN falkor_projection VARCHAR(16) NOT NULL DEFAULT 'off'"
            ))



def _migration_graphrag_projection_socket(conn):
    schema = inspect(conn)
    table = "graph_rag_projection_credential"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "socket_path" not in columns:
            conn.execute(text("ALTER TABLE graph_rag_projection_credential ADD COLUMN socket_path VARCHAR(512)"))



def _migration_graphrag_retrieval(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "retrieval_mode" not in columns:
            conn.execute(text(
                "ALTER TABLE graph_rag_settings ADD COLUMN retrieval_mode VARCHAR(16) NOT NULL DEFAULT 'neighbors'"
            ))
        if "search_source_limit" not in columns:
            conn.execute(text(
                "ALTER TABLE graph_rag_settings ADD COLUMN search_source_limit INTEGER NOT NULL DEFAULT 250"
            ))



def _migration_graphrag_models(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "extraction_model" not in columns:
            conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN extraction_model VARCHAR(160)"))
        if "chat_model" not in columns:
            conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN chat_model VARCHAR(160)"))



def _migration_graphrag_grant_expiry(conn):
    schema = inspect(conn)
    table = "graph_rag_read_grant"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "expires_at" not in columns:
            conn.execute(text("ALTER TABLE graph_rag_read_grant ADD COLUMN expires_at TIMESTAMP"))



def _migration_graphrag_provider_credentials(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if not schema.has_table(table) or "credential" not in {col["name"] for col in schema.get_columns(table)}:
        return
    conn.execute(text("""
        INSERT INTO graph_rag_provider_credential (provider, ciphertext)
        SELECT s.provider, s.credential FROM graph_rag_settings s
        WHERE s.id = 1 AND s.provider IN ('openai', 'anthropic') AND s.credential IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM graph_rag_provider_credential c WHERE c.provider = s.provider)
    """))
    conn.execute(text("UPDATE graph_rag_settings SET credential = NULL WHERE id = 1"))



def _migration_graphrag_provider_models(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "provider_models" not in columns:
            conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN provider_models JSON NOT NULL DEFAULT '{}'"))



def _migration_graphrag_chunking_mode(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table):
        columns = {column["name"] for column in schema.get_columns(table)}
        if "chunking_mode" not in columns:
            conn.execute(text(
                "ALTER TABLE graph_rag_settings ADD COLUMN chunking_mode VARCHAR(16) NOT NULL DEFAULT 'native'"
            ))



def _migration_graphrag_projection_interval(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table) and "projection_minutes" not in {col["name"] for col in schema.get_columns(table)}:
        conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN projection_minutes INTEGER NOT NULL DEFAULT 0"))



def _migration_graphrag_mcp_policy(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table) and "mcp_read_enabled" not in {col["name"] for col in schema.get_columns(table)}:
        conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN mcp_read_enabled BOOLEAN NOT NULL DEFAULT TRUE"))



def _migration_graphrag_provider_generation(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if schema.has_table(table) and "provider_generation_enabled" not in {
        col["name"] for col in schema.get_columns(table)
    }:
        conn.execute(text(
            "ALTER TABLE graph_rag_settings ADD COLUMN provider_generation_enabled BOOLEAN NOT NULL DEFAULT TRUE"
        ))



def _migration_graphrag_source_origin(conn):
    schema = inspect(conn)
    table = "graph_rag_source"
    if not schema.has_table(table):
        return
    columns = {col["name"] for col in schema.get_columns(table)}
    if "origin" not in columns:
        conn.execute(text("ALTER TABLE graph_rag_source ADD COLUMN origin VARCHAR(32) NOT NULL DEFAULT 'portal'"))
    if "content_sha" not in columns:
        conn.execute(text("ALTER TABLE graph_rag_source ADD COLUMN content_sha VARCHAR(64)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_graph_rag_source_content_sha ON graph_rag_source (content_sha)"))
        import hashlib
        for row in conn.execute(text("SELECT id, kind, content FROM graph_rag_source")).all():
            digest = hashlib.sha256(f"{row.kind}\0{row.content}".encode()).hexdigest()
            conn.execute(text("UPDATE graph_rag_source SET content_sha = :d WHERE id = :i"), {"d": digest, "i": row.id})


def _migration_graphrag_limits_and_models(conn):
    schema = inspect(conn)
    table = "graph_rag_settings"
    if not schema.has_table(table):
        return
    columns = {col["name"] for col in schema.get_columns(table)}
    if "projection_limit" not in columns:
        conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN projection_limit INTEGER NOT NULL DEFAULT 100"))
    if "discovered_models" not in columns:
        conn.execute(text("ALTER TABLE graph_rag_settings ADD COLUMN discovered_models JSON NOT NULL DEFAULT '{}'"))


def _migration_graphrag_retire_generic_projection(conn):
    """Approved Builder knowledge now publishes into bb_approved_shared. The generic staging graph is derived data, so
    installs that still publish to it switch to Clear, and the next sync empties it (nothing canonical is touched)."""
    if inspect(conn).has_table("graph_rag_settings"):
        conn.execute(text("UPDATE graph_rag_settings SET falkor_projection = 'clear' WHERE falkor_projection = 'publish'"))


def _migration_graphrag_watch_policy(conn):
    schema = inspect(conn)
    if not schema.has_table("graph_rag_settings"):
        return
    fields = {col["name"] for col in schema.get_columns("graph_rag_settings")}
    for field in ("watch_poll_seconds", "watch_quiet_seconds"):
        if field not in fields:
            conn.execute(text(f"ALTER TABLE graph_rag_settings ADD COLUMN {field} INTEGER"))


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
        (MIGRATION_COVERAGE_CHECKS, _migration_coverage_checks),
        (MIGRATION_COVERAGE_DUPLICATES, _migration_coverage_duplicates),
        (MIGRATION_WEBHOOKS, _migration_program_webhooks),
        (MIGRATION_FINDING_VICTORY_MESSAGE, _migration_finding_victory_message),
        (MIGRATION_VULNERABILITY_EVALUATIONS, _migration_vulnerability_evaluations),
        (MIGRATION_FINDING_RESOLUTION, _migration_finding_resolution),
        (MIGRATION_EVALUATION_COLUMNS_BACKFILL, _migration_evaluation_columns_backfill),
        (MIGRATION_PATTERN_REGISTRY, _migration_pattern_registry),
        (MIGRATION_PATTERN_OPERATIONS, _migration_pattern_operations),
        (MIGRATION_AUTONOMOUS_VULN_EVAL, _migration_autonomous_vuln_eval),
        (MIGRATION_AUTONOMOUS_VULN_EVAL_FINAL, _migration_autonomous_vuln_eval_final),
        (MIGRATION_RECON_PIPELINE, _migration_recon_pipeline),
        (MIGRATION_FINDING_INSPECTIV_SUBMISSION, _migration_finding_inspectiv_submission),
        ("20261003_portal_write_performance", _migration_portal_write_performance),
        (MIGRATION_REPORT_PATH, _migration_report_path),
        (MIGRATION_REPORT_RATINGS, _migration_report_ratings),
        (MIGRATION_SESSION_AUTH_UPGRADE, _migration_session_auth_upgrade),
        (MIGRATION_PROGRAM_FOLDER, _migration_program_folder),
        (MIGRATION_ASSET_PROBE, _migration_asset_probe),
        (MIGRATION_ENDPOINT_PROBE, _migration_endpoint_probe),
        (MIGRATION_GRAPH_EDGE_DETAILS, _migration_graph_edge_details),
        (MIGRATION_HUNT_LEARNING_EVENTS, _migration_hunt_learning_events),
        (MIGRATION_GRAPH_KG_V5, _migration_graph_kg_v5),
        ("20261130_graphrag_scheduled_retention", _migration_graphrag_scheduled_retention),
        ("20261130_graphrag_source_origin", _migration_graphrag_source_origin),
        ("20261130_graphrag_limits_and_models", _migration_graphrag_limits_and_models),
        ("20261130_graphrag_falkor_projection", _migration_graphrag_projection),
        ("20261130_graphrag_projection_socket", _migration_graphrag_projection_socket),
        ("20261130_graphrag_retrieval", _migration_graphrag_retrieval),
        ("20261130_graphrag_models", _migration_graphrag_models),
        ("20261130_graphrag_grant_expiry", _migration_graphrag_grant_expiry),
        ("20261130_graphrag_provider_credentials", _migration_graphrag_provider_credentials),
        ("20261130_graphrag_provider_models", _migration_graphrag_provider_models),
        ("20261130_graphrag_chunking_mode", _migration_graphrag_chunking_mode),
        ("20261130_graphrag_projection_interval", _migration_graphrag_projection_interval),
        ("20261130_graphrag_mcp_policy", _migration_graphrag_mcp_policy),
        ("20261130_graphrag_provider_generation", _migration_graphrag_provider_generation),
        ("20261130_graphrag_retire_generic_projection", _migration_graphrag_retire_generic_projection),
        ("20261203_graphrag_watch_policy", _migration_graphrag_watch_policy),
    ]


def _migration_recon_pipeline(conn):
    """Add observational pipeline fields without changing the original recon migration."""
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "recon_jobs" in tables:
        columns = {column["name"] for column in inspector.get_columns("recon_jobs")}
        for name, definition in {
            "run_id": "VARCHAR(120)",
            "stage": "VARCHAR(30)",
            "resumable": "BOOLEAN NOT NULL DEFAULT 0",
            "state_seq": "INTEGER NOT NULL DEFAULT 0",
            "state_sha256": "VARCHAR(64)",
            "artifact_manifest_json": "TEXT",
        }.items():
            _add_column_if_missing(conn, columns, name, f"ALTER TABLE recon_jobs ADD COLUMN {name} {definition}")
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_recon_jobs_run_id ON recon_jobs (run_id)"))
    if "assets" in tables:
        columns = {column["name"] for column in inspector.get_columns("assets")}
        for name, definition in {
            "live": "BOOLEAN",
            "last_status_code": "INTEGER",
            "last_title": "VARCHAR(500)",
            "technologies_json": "TEXT NOT NULL DEFAULT '[]'",
            "last_seen_at": "DATETIME",
        }.items():
            _add_column_if_missing(conn, columns, name, f"ALTER TABLE assets ADD COLUMN {name} {definition}")


def _migration_autonomous_vuln_eval_final(conn):
    """Complete remediation/retest provenance without rewriting v2 history."""
    remediation_columns = {column["name"] for column in inspect(conn).get_columns("remediation_records")}
    for name, definition in {
        "owner": "VARCHAR(100)",
        "fix_reference": "VARCHAR(1000)",
        "fixed_version_or_commit": "VARCHAR(300)",
        "status": "VARCHAR(30) NOT NULL DEFAULT 'recorded'",
    }.items():
        if name not in remediation_columns:
            conn.execute(text(f"ALTER TABLE remediation_records ADD COLUMN {name} {definition}"))

    retest_columns = {column["name"] for column in inspect(conn).get_columns("retest_records")}
    for name, definition in {
        "original_evaluation_id": "INTEGER REFERENCES vulnerability_evaluations(id)",
        "original_reproducer_refs_json": "TEXT NOT NULL DEFAULT '[]'",
        "verdict": "VARCHAR(30) NOT NULL DEFAULT 'inconclusive'",
        "residual_impact": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if name not in retest_columns:
            conn.execute(text(f"ALTER TABLE retest_records ADD COLUMN {name} {definition}"))


def _migration_autonomous_vuln_eval(conn):
    """Add the v2 lifecycle without rewriting or deleting legacy history."""
    columns = {column["name"] for column in inspect(conn).get_columns("findings")}
    finding_columns = {
        "lifecycle_state": "VARCHAR(24) NOT NULL DEFAULT 'DRAFT'",
        "external_report_id": "VARCHAR(200)", "platform_url": "VARCHAR(1000)",
        "platform_status": "VARCHAR(100)", "submitted_at": "DATETIME",
        "bounty_amount": "FLOAT", "bounty_currency": "VARCHAR(12)", "awarded_at": "DATETIME",
    }
    for name, definition in finding_columns.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE findings ADD COLUMN {name} {definition}"))
    conn.execute(text("""
        UPDATE findings SET lifecycle_state = CASE status
            WHEN 'debugging' THEN 'UNDER_REVIEW'
            WHEN 'confirmed' THEN 'TRIAGED'
            WHEN 'reported' THEN 'TRIAGED'
            WHEN 'rewarded' THEN 'RESOLVED'
            WHEN 'duplicate' THEN 'DUPLICATE'
            WHEN 'denied' THEN 'NOT_APPLICABLE'
            WHEN 'n/a' THEN 'NOT_APPLICABLE'
            ELSE 'DRAFT' END
        WHERE lifecycle_state = 'DRAFT' AND status != 'discovered'
    """))
    conn.execute(text("""
        UPDATE findings SET platform_status = status
        WHERE platform_status IS NULL AND status IN ('reported', 'rewarded', 'denied')
    """))

    columns = {column["name"] for column in inspect(conn).get_columns("report_drafts")}
    draft_columns = {
        "canonical_json": "TEXT NOT NULL DEFAULT '{}'", "content_hash": "VARCHAR(71)",
        "ruleset_version": "VARCHAR(50) NOT NULL DEFAULT 'vuln-eval-2'",
        "evaluator_version": "VARCHAR(50) NOT NULL DEFAULT 'vuln-eval-core/2'",
        "evidence_snapshot_hash": "VARCHAR(71)", "policy_snapshot_hash": "VARCHAR(71)",
    }
    for name, definition in draft_columns.items():
        if name not in columns:
            conn.execute(text(f"ALTER TABLE report_drafts ADD COLUMN {name} {definition}"))

    for statement in (
        """CREATE TABLE IF NOT EXISTS evaluation_test_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id INTEGER NOT NULL REFERENCES findings(id),
            profile VARCHAR(30) NOT NULL, run_kind VARCHAR(50) NOT NULL,
            outcome VARCHAR(30) NOT NULL, principal_label VARCHAR(100),
            record_json TEXT NOT NULL DEFAULT '{}', record_hash VARCHAR(71) NOT NULL,
            actor VARCHAR(50) NOT NULL DEFAULT 'manual', created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        "CREATE INDEX IF NOT EXISTS ix_test_runs_finding_profile ON evaluation_test_runs (finding_id, profile, created_at)",
        """CREATE TABLE IF NOT EXISTS vulnerability_lifecycle_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id INTEGER NOT NULL REFERENCES findings(id),
            event_type VARCHAR(50) NOT NULL, from_state VARCHAR(24), to_state VARCHAR(24),
            reason_code VARCHAR(80) NOT NULL, evaluation_id INTEGER REFERENCES vulnerability_evaluations(id),
            actor VARCHAR(50) NOT NULL, origin VARCHAR(30) NOT NULL,
            snapshot_json TEXT NOT NULL DEFAULT '{}', event_hash VARCHAR(71) NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        "CREATE INDEX IF NOT EXISTS ix_lifecycle_finding_created ON vulnerability_lifecycle_events (finding_id, created_at)",
        """CREATE TABLE IF NOT EXISTS remediation_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id INTEGER NOT NULL REFERENCES findings(id),
            summary TEXT NOT NULL, artifact_refs_json TEXT NOT NULL DEFAULT '[]',
            actor VARCHAR(50) NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS retest_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, finding_id INTEGER NOT NULL REFERENCES findings(id),
            remediation_id INTEGER NOT NULL REFERENCES remediation_records(id),
            successful BOOLEAN NOT NULL, test_run_ids_json TEXT NOT NULL DEFAULT '[]',
            notes TEXT NOT NULL DEFAULT '', actor VARCHAR(50) NOT NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    ):
        conn.execute(text(statement))


def _migration_pattern_operations(conn):
    """Durable per-program Pattern matches, evidence, proposals, and target graph."""
    statements = [
        """CREATE TABLE IF NOT EXISTS pattern_instances (
            id VARCHAR(42) PRIMARY KEY, program_id INTEGER NOT NULL REFERENCES programs(id),
            pattern_id VARCHAR(40) NOT NULL, pattern_version INTEGER NOT NULL,
            pattern_spec_hash VARCHAR(64) NOT NULL, registry_generation INTEGER NOT NULL DEFAULT 0,
            state VARCHAR(20) NOT NULL DEFAULT 'candidate', match_score FLOAT NOT NULL DEFAULT 0,
            confidence VARCHAR(20) NOT NULL DEFAULT 'low', matcher_version INTEGER NOT NULL DEFAULT 1,
            trace_json TEXT NOT NULL DEFAULT '{}', matched_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            evaluated_at DATETIME DEFAULT CURRENT_TIMESTAMP, confirmed_at DATETIME,
            CONSTRAINT uq_pattern_instance_spec UNIQUE (program_id, pattern_id, pattern_spec_hash))""",
        "CREATE INDEX IF NOT EXISTS ix_pattern_instances_program_state ON pattern_instances (program_id, state, evaluated_at)",
        """CREATE TABLE IF NOT EXISTS pattern_instance_bindings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, instance_id VARCHAR(42) NOT NULL REFERENCES pattern_instances(id) ON DELETE CASCADE,
            pattern_node_key VARCHAR(64) NOT NULL, target_ref VARCHAR(200) NOT NULL,
            CONSTRAINT uq_pattern_instance_binding UNIQUE (instance_id, pattern_node_key))""",
        """CREATE TABLE IF NOT EXISTS pattern_instance_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT, instance_id VARCHAR(42) NOT NULL REFERENCES pattern_instances(id) ON DELETE CASCADE,
            source_ref VARCHAR(200) NOT NULL, effect VARCHAR(20) NOT NULL DEFAULT 'supports',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_pattern_instance_evidence UNIQUE (instance_id, source_ref, effect))""",
        "CREATE INDEX IF NOT EXISTS ix_pattern_evidence_source ON pattern_instance_evidence (source_ref)",
        """CREATE TABLE IF NOT EXISTS pattern_proposals (
            id VARCHAR(42) PRIMARY KEY, program_id INTEGER NOT NULL REFERENCES programs(id),
            source_refs_json TEXT NOT NULL DEFAULT '[]', proposal_json TEXT NOT NULL DEFAULT '{}',
            dedup_hash VARCHAR(64) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending',
            created_by VARCHAR(50) NOT NULL DEFAULT 'manual', created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            reviewed_at DATETIME, CONSTRAINT uq_pattern_proposal_dedup UNIQUE (program_id, dedup_hash))""",
        "CREATE INDEX IF NOT EXISTS ix_pattern_proposals_status_created ON pattern_proposals (status, created_at)",
        """CREATE TABLE IF NOT EXISTS target_entities (
            id VARCHAR(40) PRIMARY KEY, program_id INTEGER NOT NULL REFERENCES programs(id),
            kind VARCHAR(40) NOT NULL, canonical_key VARCHAR(200) NOT NULL, label VARCHAR(300) NOT NULL,
            assertion VARCHAR(20) NOT NULL DEFAULT 'observed', source_ref VARCHAR(200),
            metadata_json TEXT NOT NULL DEFAULT '{}', created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_target_entity UNIQUE (program_id, kind, canonical_key))""",
        """CREATE TABLE IF NOT EXISTS target_relationships (
            id VARCHAR(40) PRIMARY KEY, program_id INTEGER NOT NULL REFERENCES programs(id),
            source_ref VARCHAR(200) NOT NULL, relation VARCHAR(40) NOT NULL, target_ref VARCHAR(200) NOT NULL,
            assertion VARCHAR(20) NOT NULL DEFAULT 'observed', evidence_ref VARCHAR(200),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_target_relationship UNIQUE (program_id, source_ref, relation, target_ref))""",
        "CREATE INDEX IF NOT EXISTS ix_target_relationship_signature ON target_relationships (program_id, relation)",
    ]
    for statement in statements:
        conn.execute(text(statement))


def _migration_pattern_registry(conn):
    """Pattern Intelligence compiled-registry tables (Phase 2 core). All derived
    from canonical `memory/patterns/*.md`; additive and rebuildable."""
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_registry_state (
            id INTEGER PRIMARY KEY,
            registry_generation INTEGER NOT NULL DEFAULT 0,
            corpus_digest VARCHAR(64) NOT NULL DEFAULT '',
            compiler_version INTEGER NOT NULL DEFAULT 0,
            schema_version INTEGER NOT NULL DEFAULT 0,
            definition_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            committed_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_definitions (
            pattern_id VARCHAR(40) PRIMARY KEY,
            source_path VARCHAR(500) NOT NULL UNIQUE,
            name VARCHAR(300) NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            maturity VARCHAR(20) NOT NULL DEFAULT 'candidate',
            automation VARCHAR(30) NOT NULL DEFAULT 'agent_reasoning',
            summary TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            facets TEXT NOT NULL DEFAULT '[]',
            aliases TEXT NOT NULL DEFAULT '[]',
            tags TEXT NOT NULL DEFAULT '[]',
            predicate_json TEXT,
            provenance_json TEXT NOT NULL DEFAULT '[]',
            spec_hash VARCHAR(64) NOT NULL,
            content_hash VARCHAR(64) NOT NULL,
            schema_version INTEGER NOT NULL DEFAULT 1,
            generation INTEGER NOT NULL DEFAULT 0,
            review_after DATE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_definitions_status_maturity "
        "ON pattern_definitions (status, maturity)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_definitions_spec_hash "
        "ON pattern_definitions (spec_hash)"
    ))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_terms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern_id VARCHAR(40) NOT NULL REFERENCES pattern_definitions(pattern_id),
            term_type VARCHAR(20) NOT NULL,
            value VARCHAR(160) NOT NULL,
            weight INTEGER NOT NULL DEFAULT 1,
            CONSTRAINT uq_pattern_term UNIQUE (pattern_id, term_type, value)
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_terms_lookup "
        "ON pattern_terms (term_type, value, pattern_id)"
    ))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_nodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern_id VARCHAR(40) NOT NULL REFERENCES pattern_definitions(pattern_id),
            node_key VARCHAR(64) NOT NULL,
            kind VARCHAR(40) NOT NULL,
            required BOOLEAN NOT NULL DEFAULT 0,
            CONSTRAINT uq_pattern_node UNIQUE (pattern_id, node_key)
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_nodes_kind ON pattern_nodes (kind, pattern_id)"
    ))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_edges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern_id VARCHAR(40) NOT NULL REFERENCES pattern_definitions(pattern_id),
            from_key VARCHAR(64) NOT NULL,
            relation VARCHAR(40) NOT NULL,
            to_key VARCHAR(64) NOT NULL,
            from_kind VARCHAR(40) NOT NULL,
            to_kind VARCHAR(40) NOT NULL,
            required BOOLEAN NOT NULL DEFAULT 0
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_edges_relation ON pattern_edges (relation, pattern_id)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_edges_signature "
        "ON pattern_edges (from_kind, relation, to_kind, pattern_id)"
    ))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_relations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern_id VARCHAR(40) NOT NULL REFERENCES pattern_definitions(pattern_id),
            relation VARCHAR(30) NOT NULL,
            related_id VARCHAR(40) NOT NULL,
            CONSTRAINT uq_pattern_relation UNIQUE (pattern_id, relation, related_id)
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_relations_forward "
        "ON pattern_relations (pattern_id, relation)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_pattern_relations_reverse "
        "ON pattern_relations (related_id, relation)"
    ))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS pattern_sources (
            source_path VARCHAR(500) PRIMARY KEY,
            pattern_id VARCHAR(40) NOT NULL UNIQUE,
            content_hash VARCHAR(64) NOT NULL,
            spec_hash VARCHAR(64) NOT NULL,
            schema_version INTEGER NOT NULL DEFAULT 1,
            compiler_version INTEGER NOT NULL DEFAULT 1,
            generation INTEGER NOT NULL DEFAULT 0,
            compiled_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """))


def _migration_evaluation_columns_backfill(conn):
    """Self-heal DBs where 20260914_vulnerability_evaluations was recorded as applied before
    its handler added these columns (the migration body was edited after the version was
    already recorded, so it can never re-run). Idempotent: a no-op where the columns exist."""
    inspector = inspect(conn)
    tables = inspector.get_table_names()
    for table in ("hypotheses", "findings"):
        if table not in tables:
            continue
        columns = {column["name"] for column in inspector.get_columns(table)}
        _add_column_if_missing(conn, columns, "asset_id", f"ALTER TABLE {table} ADD COLUMN asset_id INTEGER REFERENCES assets(id)")
        _add_column_if_missing(conn, columns, "endpoint_id", f"ALTER TABLE {table} ADD COLUMN endpoint_id INTEGER REFERENCES endpoints(id)")
    if "artifacts" in tables:
        columns = {column["name"] for column in inspector.get_columns("artifacts")}
        _add_column_if_missing(conn, columns, "sha256", "ALTER TABLE artifacts ADD COLUMN sha256 VARCHAR(64)")
        _add_column_if_missing(conn, columns, "metadata_json", "ALTER TABLE artifacts ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")


def _migration_finding_resolution(conn):
    inspector = inspect(conn)
    if "findings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("findings")}
    _add_column_if_missing(conn, columns, "resolution_code", "ALTER TABLE findings ADD COLUMN resolution_code VARCHAR(40)")
    _add_column_if_missing(conn, columns, "resolution_note", "ALTER TABLE findings ADD COLUMN resolution_note TEXT")


def _migration_vulnerability_evaluations(conn):
    inspector = inspect(conn)
    for table in ("hypotheses", "findings"):
        if table not in inspector.get_table_names():
            continue
        columns = {column["name"] for column in inspector.get_columns(table)}
        _add_column_if_missing(conn, columns, "asset_id", f"ALTER TABLE {table} ADD COLUMN asset_id INTEGER REFERENCES assets(id)")
        _add_column_if_missing(conn, columns, "endpoint_id", f"ALTER TABLE {table} ADD COLUMN endpoint_id INTEGER REFERENCES endpoints(id)")
    if "artifacts" in inspector.get_table_names():
        columns = {column["name"] for column in inspector.get_columns("artifacts")}
        _add_column_if_missing(conn, columns, "sha256", "ALTER TABLE artifacts ADD COLUMN sha256 VARCHAR(64)")
        _add_column_if_missing(conn, columns, "metadata_json", "ALTER TABLE artifacts ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")

    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS vulnerability_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_id INTEGER NOT NULL REFERENCES programs(id),
            observation_id INTEGER REFERENCES observations(id),
            hypothesis_id INTEGER REFERENCES hypotheses(id),
            finding_id INTEGER REFERENCES findings(id),
            report_draft_id INTEGER REFERENCES report_drafts(id),
            supersedes_evaluation_id INTEGER REFERENCES vulnerability_evaluations(id),
            review_inbox_id VARCHAR(32) REFERENCES inbox_messages(id),
            phase VARCHAR(20) NOT NULL,
            decision VARCHAR(40) NOT NULL,
            rejection_reason VARCHAR(80),
            confidence_score INTEGER NOT NULL DEFAULT 0,
            exploitability_score INTEGER NOT NULL DEFAULT 0,
            business_impact_score INTEGER NOT NULL DEFAULT 0,
            submission_readiness_score INTEGER NOT NULL DEFAULT 0,
            report_quality_score INTEGER NOT NULL DEFAULT 0,
            duplicate_risk_score INTEGER NOT NULL DEFAULT 0,
            na_risk_score INTEGER NOT NULL DEFAULT 0,
            subject_fingerprint VARCHAR(71) NOT NULL,
            evidence_fingerprint VARCHAR(71) NOT NULL,
            policy_fingerprint VARCHAR(71) NOT NULL,
            draft_fingerprint VARCHAR(71),
            ruleset_version VARCHAR(50) NOT NULL DEFAULT 'eval-rules/1',
            evaluator_type VARCHAR(20) NOT NULL DEFAULT 'deterministic',
            actor VARCHAR(50) NOT NULL DEFAULT 'manual',
            result_json TEXT NOT NULL DEFAULT '{}',
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT ck_evaluation_one_subject CHECK (
                (observation_id IS NOT NULL) + (hypothesis_id IS NOT NULL) +
                (finding_id IS NOT NULL) = 1
            )
        )
    """))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_evaluations_program_decision "
        "ON vulnerability_evaluations (program_id, decision, created_at)"
    ))
    for column in ("observation_id", "hypothesis_id", "finding_id", "report_draft_id"):
        conn.execute(text(
            f"CREATE INDEX IF NOT EXISTS ix_evaluations_{column} "
            f"ON vulnerability_evaluations ({column}, created_at)"
        ))


def _migration_finding_victory_message(conn):
    if "findings" not in inspect(conn).get_table_names():
        return
    columns = {column["name"] for column in inspect(conn).get_columns("findings")}
    _add_column_if_missing(
        conn,
        columns,
        "victory_message",
        "ALTER TABLE findings ADD COLUMN victory_message TEXT NOT NULL DEFAULT ''",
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
    existing `confidence`."""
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


def _migration_program_webhooks(conn):
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS program_webhooks (
                id INTEGER PRIMARY KEY,
                program_id INTEGER NOT NULL,
                webhook_token VARCHAR(200) NOT NULL UNIQUE,
                webhook_url VARCHAR(500) NOT NULL,
                email VARCHAR(200),
                dns VARCHAR(200),
                label VARCHAR(200) NOT NULL DEFAULT '',
                purpose VARCHAR(50) NOT NULL DEFAULT 'general',
                finding_id INTEGER,
                created_by VARCHAR(100) NOT NULL DEFAULT 'manual',
                status VARCHAR(20) NOT NULL DEFAULT 'active',
                callback_count INTEGER NOT NULL DEFAULT 0,
                last_callback_at DATETIME,
                created_at DATETIME,
                updated_at DATETIME,
                FOREIGN KEY (program_id) REFERENCES programs(id),
                FOREIGN KEY (finding_id) REFERENCES findings(id)
            )
            """
        )
    )
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS webhook_callbacks (
                id INTEGER PRIMARY KEY,
                webhook_id INTEGER NOT NULL,
                request_uuid VARCHAR(200) NOT NULL,
                callback_type VARCHAR(20) NOT NULL DEFAULT 'http',
                method VARCHAR(10),
                source_ip VARCHAR(50),
                url VARCHAR(500),
                identifier VARCHAR(200),
                user_agent TEXT,
                headers_json TEXT NOT NULL DEFAULT '{}',
                body_preview TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                received_at DATETIME,
                created_at DATETIME,
                FOREIGN KEY (webhook_id) REFERENCES program_webhooks(id),
                UNIQUE (webhook_id, request_uuid)
            )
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


def _migration_portal_write_performance(conn):
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "observations" in tables:
        columns = {column["name"] for column in inspector.get_columns("observations")}
        for name, kind in (("idempotency_key", "VARCHAR(128)"), ("request_fingerprint", "VARCHAR(64)")):
            if name not in columns:
                conn.execute(text(f"ALTER TABLE observations ADD COLUMN {name} {kind}"))
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_observation_program_idempotency "
                          "ON observations (program_id, idempotency_key)"))
    # Equality by parent followed by ordering: avoid scans as program inventories grow.
    for table, columns in {
        "observations": "program_id, updated_at",
        "hypotheses": "program_id, updated_at",
        "findings": "program_id, created_at",
        "recon_entries": "program_id, created_at",
        "assets": "program_id, id",
        "endpoints": "asset_id, id",
        "artifacts": "finding_id, uploaded_at",
    }.items():
        if table in tables:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_parent_order ON {table} ({columns})"))


def _migration_report_ratings(conn):
    """Add report_ratings table to capture stars, qualitative reasons, tags,
    and exemplar publication metadata for continuous report quality feedback."""
    inspector = inspect(conn)
    tables = set(inspector.get_table_names())
    if "report_ratings" not in tables:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS report_ratings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    finding_id INTEGER NOT NULL,
                    stars INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    tags TEXT DEFAULT '[]',
                    section_ratings TEXT DEFAULT '{}',
                    author VARCHAR(64) DEFAULT 'operator',
                    is_published_exemplar BOOLEAN NOT NULL DEFAULT 0,
                    published_at DATETIME,
                    published_memory_path VARCHAR(500),
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(finding_id) REFERENCES findings(id) ON DELETE CASCADE
                )
                """
            )
        )
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_report_ratings_finding_id ON report_ratings (finding_id)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_report_ratings_stars ON report_ratings (stars)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_report_ratings_exemplar ON report_ratings (is_published_exemplar)"))


def _migration_session_auth_upgrade(conn):
    """Automated session capture upgrade:
    - auth_sessions gains browser_profile_encrypted (Playwright storageState JSON).
    - identities gains oauth_provider (google/github/apple/microsoft/other).
    - programs.self_registration_allowed flipped to 1 for all existing rows
      (new default is enabled; operator can disable per-program).
    """
    inspector = inspect(conn)

    if "auth_sessions" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("auth_sessions")}
        _add_column_if_missing(
            conn, cols,
            "browser_profile_encrypted",
            "ALTER TABLE auth_sessions ADD COLUMN browser_profile_encrypted TEXT",
        )

    if "identities" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("identities")}
        _add_column_if_missing(
            conn, cols,
            "oauth_provider",
            "ALTER TABLE identities ADD COLUMN oauth_provider VARCHAR(30)",
        )

    # Flip existing programs to enabled — new default is on, operator disables explicitly.
    if "programs" in inspector.get_table_names():
        conn.execute(text("UPDATE programs SET self_registration_allowed = 1 WHERE self_registration_allowed = 0"))
