from datetime import datetime, timezone
import json
import uuid
import zlib

from . import db
from .cwe_mapping import map_cwe


SEVERITIES = ["critical", "high", "medium", "low", "informational"]

STATUSES = [
    "discovered",
    "debugging",
    "confirmed",
    "reported",
    "rewarded",
    "denied",
    "duplicate",
    "n/a",
]

# Statuses that mean the finding was rejected/closed unsuccessfully.
NEGATIVE_STATUSES = ["denied", "duplicate", "n/a"]

# Why a finding was rejected, recorded so future similar findings can be warned.
RESOLUTION_CODES = [
    "duplicate",
    "no_impact",
    "out_of_scope",
    "informational",
    "not_reproducible",
    "known_issue",
    "other",
]

AGENTS = [
    "gemini-cli",
    "opencode",
    "emmu",
    "manual",
    "other",
]

PLATFORMS = [
    "HackerOne",
    "Bugbounty.sa",
    "Bugcrowd",
    "Intigriti",
    "YesWeHack",
    "Inspectiv",
    "Synack",
    "HackenProof",
    "private",
    "other",
]

RECON_CATEGORIES = [
    "subdomain",
    "endpoint",
    "technology",
    "parameter",
    "credential",
    "ip",
    "other",
]

WEBHOOK_EVENTS = [
    "finding.created",
    "finding.confirmed",
    "finding.reported",
    "finding.rewarded",
    "finding.denied",
    "finding.status_changed",
    "recon.added",
    "recon.changes",
    "inbox.created",
]

INBOX_KINDS = ["question", "blocker", "review", "notice"]
INBOX_STATUSES = ["pending", "answered", "dismissed"]
INBOX_PRIORITIES = ["normal", "high", "urgent"]

ASSET_KINDS = [
    "domain",
    "subdomain",
    "api_host",
    "mobile_app",
    "binary",
    "source_repo",
    "repo",
    "other",
]

ASSET_ENVIRONMENTS = ["prod", "staging", "dev", "test", "unknown"]

FIELDS = ["binary", "mobile", "source_code", "web"]

ENDPOINT_PROTOCOLS = ["http", "https", "graphql", "ws", "wss", "other"]
COVERAGE_STATUSES = ["planned", "testing", "passed", "failed", "blocked", "not_applicable"]

CONFIDENCE_LEVELS = ["low", "medium", "high"]

EVALUATION_PHASES = ["intake", "validation", "submission"]
EVALUATION_DECISIONS = [
    "APPROVE",
    "REJECT",
    "NEEDS_VALIDATION",
    "NEEDS_IMPROVEMENT",
    "POSSIBLE_CHAIN",
    "READY_FOR_SUBMISSION",
]
EVALUATION_REJECTION_REASONS = [
    "FALSE_POSITIVE",
    "OUT_OF_SCOPE",
    "POLICY_EXCLUDED",
    "EXPECTED_BEHAVIOR",
    "NOT_REPRODUCIBLE",
    "NO_SECURITY_IMPACT",
    "THEORETICAL_ONLY",
    "SELF_ONLY",
    "INSUFFICIENT_EVIDENCE",
    "DUPLICATE_INTERNAL_FINDING",
    "UNREALISTIC_ATTACK_PRECONDITIONS",
    "MISSING_AUTHORIZATION_BOUNDARY",
    "INFORMATIONAL_ONLY",
    "VERSION_DISCLOSURE_ONLY",
    "UNSUPPORTED_SEVERITY_CLAIM",
]

VULNERABILITY_STATES = [
    "DRAFT", "SUBMITTED", "UNDER_REVIEW", "OUT_OF_SCOPE", "DUPLICATE",
    "INFORMATIVE", "NOT_APPLICABLE", "TRIAGED", "REMEDIATION", "RETEST",
    "REOPENED", "RESOLVED",
]

EVIDENCE_PROVENANCE = ["ASSERTED", "OBSERVED", "DERIVED", "CORROBORATED"]
EVIDENCE_PROFILES = [
    "HTTP_DIFFERENTIAL", "AUTHORIZATION", "PASSIVE_EXPOSURE", "CLIENT_SIDE",
    "MOBILE", "BINARY", "SOURCE_CODE",
]

OBSERVATION_CATEGORIES = [
    "behavior",
    "auth",
    "access_control",
    "input_handling",
    "business_logic",
    "rate_limit",
    "recon",
    "other",
]

OBSERVATION_STATUSES = ["open", "testing", "closed", "promoted"]

# How worth-my-time a raw signal is — a different axis from `confidence`
# (is the signal real?). Drives work-queue ordering so interactive sessions
# test the most promising surface first.
OBSERVATION_PRIORITIES = ["hot", "warm", "cold"]

HYPOTHESIS_STATUSES = [
    "open",
    "testing",
    "confirmed",
    "rejected",
    "duplicate",
    "promoted",
]

EVIDENCE_TYPES = [
    "http_exchange",
    "graphql_query",
    "note",
    "screenshot",
    "file",
    "repro_step",
    "environment",
    "credential_context",
    "mobile_static_analysis",
    "mobile_dynamic_analysis",
    "mobile_network_traffic",
    "binary_analysis_output",
    "binary_ioc",
    "binary_exploit",
    "source_code_vulnerability",
    "source_code_scan",
    "source_code_review_note",
    "other",
]

SEVERITY_COLORS = {
    "critical": "red",
    "high": "orange",
    "medium": "yellow",
    "low": "blue",
    "informational": "gray",
}

STATUS_COLORS = {
    "discovered": "gray",
    "debugging": "orange",
    "confirmed": "teal",
    "reported": "purple",
    "rewarded": "green",
    "denied": "red",
    "duplicate": "gray",
    "n/a": "gray",
}

TAG_PALETTE = [
    "#7c6af5",  # violet (accent)
    "#ff5ca8",  # pink
    "#22d3ee",  # cyan
    "#06d6a0",  # green
    "#ff8c38",  # orange
    "#5ab4ff",  # blue
    "#ffc942",  # yellow
    "#ff4060",  # red
    "#a3e635",  # lime
    "#c084fc",  # lavender
]


def tag_style(tag):
    """Deterministic color per tag text, drawn from TAG_PALETTE, styled like the
    severity/status badges (rgba background/border + solid text)."""
    hex_color = TAG_PALETTE[zlib.crc32(tag.encode()) % len(TAG_PALETTE)]
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return {
        "text": hex_color,
        "bg": f"rgba({r},{g},{b},.14)",
        "border": f"rgba({r},{g},{b},.32)",
    }


def _now():
    return datetime.now(timezone.utc)


def _load_json(value, default):
    try:
        return json.loads(value) if value else default
    except Exception:
        return default


def _dump_json(value, default):
    if value is None:
        value = default
    return json.dumps(value)


class Program(db.Model):
    __tablename__ = "programs"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, unique=True)
    workspace_slug = db.Column(db.String(100), nullable=False, unique=True)
    platform = db.Column(db.String(100), nullable=False, default="private")
    folder = db.Column(db.String(100), nullable=True)
    program_url = db.Column(db.String(500), nullable=True)
    logo_url = db.Column(db.String(500), nullable=True)
    scope_in = db.Column(db.Text, nullable=False, default="")
    scope_out = db.Column(db.Text, nullable=False, default="")
    notes = db.Column(db.Text, nullable=False, default="")
    field = db.Column(db.String(20), nullable=False, default="web")
    summary = db.Column(db.Text, nullable=False, default="")
    auto_brief = db.Column(db.Text, nullable=False, default="")
    _tech_stack = db.Column("tech_stack", db.Text, nullable=False, default="[]")
    # Creating target accounts can violate program policy; enable per program.
    self_registration_allowed = db.Column(db.Boolean, nullable=False, default=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    @property
    def effective_folder(self):
        return self.folder or self.platform

    @property
    def tech_stack(self):
        return _load_json(self._tech_stack, [])

    @tech_stack.setter
    def tech_stack(self, value):
        if value is None:
            value = []
        elif isinstance(value, str) and value.strip().startswith("["):
            value = _load_json(value, [])
        elif isinstance(value, str):
            value = [item.strip() for item in value.split(",") if item.strip()]
        self._tech_stack = _dump_json(value, [])

    findings = db.relationship("Finding", backref="program", lazy=True)
    recon = db.relationship(
        "ReconEntry", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    observations = db.relationship(
        "Observation", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    hypotheses = db.relationship(
        "Hypothesis", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    artifacts = db.relationship(
        "Artifact", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    pattern_proposals = db.relationship(
        "PatternProposal", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    target_entities = db.relationship(
        "TargetEntity", backref="program", lazy=True, cascade="all, delete-orphan"
    )
    target_relationships = db.relationship(
        "TargetRelationship", backref="program", lazy=True, cascade="all, delete-orphan"
    )

    @staticmethod
    def stats_for_programs(program_ids):
        stats = {pid: {"total": 0, "by_severity": {s: 0 for s in SEVERITIES},
                       "by_status": {s: 0 for s in STATUSES}} for pid in program_ids}
        if not stats:
            return stats
        rows = db.session.query(Finding.program_id, Finding.severity, Finding.status,
                                db.func.count(Finding.id)).filter(
            Finding.program_id.in_(stats)
        ).group_by(Finding.program_id, Finding.severity, Finding.status)
        for pid, severity, status, count in rows:
            item = stats[pid]
            item["total"] += count
            item["by_severity"][severity] = item["by_severity"].get(severity, 0) + count
            item["by_status"][status] = item["by_status"].get(status, 0) + count
        return stats

    def stats(self):
        return self.stats_for_programs([self.id])[self.id]

    def to_dict(self, stats=None):
        return {
            "id": self.id,
            "name": self.name,
            "workspace_slug": self.workspace_slug,
            "platform": self.platform,
            "folder": self.folder,
            "program_url": self.program_url,
            "logo_url": self.logo_url,
            "scope_in": self.scope_in,
            "scope_out": self.scope_out,
            "notes": self.notes,
            "field": self.field,
            "summary": self.summary,
            "auto_brief": self.auto_brief,
            "tech_stack": self.tech_stack,
            "self_registration_allowed": self.self_registration_allowed,
            "active": self.active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "stats": self.stats() if stats is None else stats,
        }


class ReconEntry(db.Model):
    __tablename__ = "recon_entries"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="subdomain")
    value = db.Column(db.String(500), nullable=False)
    notes = db.Column(db.Text, nullable=False, default="")
    source = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=_now)

    def to_dict(self, include_raw=False):
        data = {
            "id": self.id,
            "program_id": self.program_id,
            "category": self.category,
            "value": self.value,
            "notes": self.notes,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        return data


class Note(db.Model):
    __tablename__ = "notes"

    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    content = db.Column(db.Text, nullable=False)
    agent = db.Column(db.String(50), nullable=False, default="manual")
    created_at = db.Column(db.DateTime, default=_now)

    def to_dict(self):
        return {
            "id": self.id,
            "finding_id": self.finding_id,
            "content": self.content,
            "agent": self.agent,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class TargetContext(db.Model):
    __tablename__ = "target_contexts"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(
        db.Integer, db.ForeignKey("programs.id"), nullable=False, unique=True
    )
    _data = db.Column("data", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    # When a Program is deleted we want the associated TargetContext removed
    # as well instead of SQLAlchemy attempting to null the foreign key which
    # would violate the NOT NULL constraint. Add cascade so the TargetContext
    # is deleted together with its Program.
    program = db.relationship(
        "Program",
        backref=db.backref("target_context", uselist=False, cascade="all, delete-orphan"),
    )

    @property
    def data(self):
        return _load_json(self._data, {})

    @data.setter
    def data(self, value):
        self._data = _dump_json(value, {})

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "data": self.data,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
class WebhookConfig(db.Model):
    __tablename__ = "webhook_configs"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    wtype = db.Column(db.String(20), nullable=False)
    url_or_token = db.Column(db.String(500), nullable=False)
    chat_id = db.Column(db.String(100), nullable=True)
    _events = db.Column("events", db.Text, nullable=False, default="[]")
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=_now)

    @property
    def events(self):
        return _load_json(self._events, [])

    @events.setter
    def events(self, value):
        self._events = _dump_json(value if isinstance(value, list) else [], [])

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "wtype": self.wtype,
            "chat_id": self.chat_id,
            "events": self.events,
            "active": self.active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ProgramWebhook(db.Model):
    """Active webhook.site endpoint for OOB testing on a program."""
    __tablename__ = "program_webhooks"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    webhook_token = db.Column(db.String(200), nullable=False, unique=True)
    webhook_url = db.Column(db.String(500), nullable=False)
    email = db.Column(db.String(200), nullable=True)
    dns = db.Column(db.String(200), nullable=True)
    label = db.Column(db.String(200), nullable=False, default="")
    purpose = db.Column(db.String(50), nullable=False, default="general")
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=True)
    created_by = db.Column(db.String(100), nullable=False, default="manual")
    status = db.Column(db.String(20), nullable=False, default="active")
    callback_count = db.Column(db.Integer, nullable=False, default=0)
    last_callback_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("webhooks", lazy=True, cascade="all, delete-orphan"))
    finding = db.relationship("Finding", backref=db.backref("webhooks", lazy=True))

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "webhook_token": self.webhook_token,
            "webhook_url": self.webhook_url,
            "email": self.email,
            "dns": self.dns,
            "label": self.label,
            "purpose": self.purpose,
            "finding_id": self.finding_id,
            "created_by": self.created_by,
            "status": self.status,
            "callback_count": self.callback_count,
            "last_callback_at": self.last_callback_at.isoformat() if self.last_callback_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class WebhookCallback(db.Model):
    """Captured callback from webhook.site."""
    __tablename__ = "webhook_callbacks"

    id = db.Column(db.Integer, primary_key=True)
    webhook_id = db.Column(db.Integer, db.ForeignKey("program_webhooks.id"), nullable=False)
    request_uuid = db.Column(db.String(200), nullable=False)
    callback_type = db.Column(db.String(20), nullable=False, default="http")
    method = db.Column(db.String(10), nullable=True)
    source_ip = db.Column(db.String(50), nullable=True)
    url = db.Column(db.String(500), nullable=True)
    identifier = db.Column(db.String(200), nullable=True)
    user_agent = db.Column(db.Text, nullable=True)
    headers_json = db.Column(db.Text, nullable=False, default="{}")
    body_preview = db.Column(db.Text, nullable=False, default="")
    raw_json = db.Column(db.Text, nullable=False, default="{}")
    received_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)

    webhook = db.relationship("ProgramWebhook", backref=db.backref("callbacks", lazy=True, cascade="all, delete-orphan"))
    __table_args__ = (db.UniqueConstraint("webhook_id", "request_uuid"),)

    def to_dict(self, include_raw=False):
        data = {
            "id": self.id,
            "webhook_id": self.webhook_id,
            "request_uuid": self.request_uuid,
            "callback_type": self.callback_type,
            "method": self.method,
            "source_ip": self.source_ip,
            "url": self.url,
            "identifier": self.identifier,
            "user_agent": self.user_agent,
            "headers": _load_json(self.headers_json, {}),
            "body": self.body_preview if include_raw else self.body_preview[:500],
            "received_at": self.received_at.isoformat() if self.received_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_raw:
            data["raw"] = _load_json(self.raw_json, {})
        return data


class InboxMessage(db.Model):
    __tablename__ = "inbox_messages"

    id = db.Column(db.String(32), primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=True)
    agent = db.Column(db.String(100), nullable=False)
    kind = db.Column(db.String(20), nullable=False, default="question")
    priority = db.Column(db.String(20), nullable=False, default="normal")
    subject = db.Column(db.String(300), nullable=False)
    message = db.Column(db.Text, nullable=False)
    _options = db.Column("options", db.Text, nullable=False, default="[]")
    recommended = db.Column(db.String(300), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending")
    answer = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    answered_at = db.Column(db.DateTime, nullable=True)

    program = db.relationship("Program", backref=db.backref("inbox_messages", lazy=True, cascade="all, delete-orphan"))
    finding = db.relationship("Finding", backref=db.backref("inbox_messages", lazy=True))

    @property
    def options(self):
        return _load_json(self._options, [])

    @options.setter
    def options(self, value):
        self._options = _dump_json(value if isinstance(value, list) else [], [])

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "program_name": self.program.name if self.program else None,
            "finding_id": self.finding_id,
            "agent": self.agent,
            "kind": self.kind,
            "priority": self.priority,
            "subject": self.subject,
            "message": self.message,
            "options": self.options,
            "recommended": self.recommended,
            "status": self.status,
            "answer": self.answer,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "answered_at": self.answered_at.isoformat() if self.answered_at else None,
        }


class Observation(db.Model):
    __tablename__ = "observations"

    __table_args__ = (db.Index("uq_observation_program_idempotency", "program_id", "idempotency_key", unique=True),)
    idempotency_key = db.Column(db.String(128), nullable=True)
    request_fingerprint = db.Column(db.String(64), nullable=True)

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    title = db.Column(db.String(300), nullable=False)
    summary = db.Column(db.Text, nullable=False, default="")
    category = db.Column(db.String(50), nullable=False, default="other")
    status = db.Column(db.String(20), nullable=False, default="open")
    agent = db.Column(db.String(50), nullable=False, default="manual")
    source_tool = db.Column(db.String(100), nullable=True)
    confidence = db.Column(db.String(20), nullable=False, default="medium")
    # Worth-my-time ranking (hot > warm > cold) + the one-line reason that must
    # survive between sessions. Orders the triage work queue.
    priority = db.Column(db.String(20), nullable=False, default="warm")
    rationale = db.Column(db.Text, nullable=False, default="")
    claimed_by = db.Column(db.String(50), nullable=True)
    claimed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    artifacts = db.relationship(
        "Artifact",
        backref="observation",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="Artifact.uploaded_at.desc()",
    )

    def to_dict(self):
        data = {
            "id": self.id,
            "program_id": self.program_id,
            "title": self.title,
            "summary": self.summary,
            "category": self.category,
            "status": self.status,
            "agent": self.agent,
            "source_tool": self.source_tool,
            "confidence": self.confidence,
            "priority": self.priority,
            "rationale": self.rationale,
            "claimed_by": self.claimed_by,
            "claimed_at": self.claimed_at.isoformat() if self.claimed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        from .services.evaluation import current_evaluation_summary
        data["current_evaluation"] = current_evaluation_summary(self)
        return data


class Hypothesis(db.Model):
    __tablename__ = "hypotheses"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    observation_id = db.Column(
        db.Integer, db.ForeignKey("observations.id"), nullable=True
    )
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=True)
    endpoint_id = db.Column(db.Integer, db.ForeignKey("endpoints.id"), nullable=True)
    title = db.Column(db.String(300), nullable=False)
    weakness_hint = db.Column(db.String(200), nullable=True)
    cwe = db.Column(db.String(50), nullable=True)
    severity_hint = db.Column(db.String(20), nullable=True)
    attack_path = db.Column(db.Text, nullable=False, default="")
    impact_hypothesis = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="open")
    agent = db.Column(db.String(50), nullable=False, default="manual")
    confidence = db.Column(db.String(20), nullable=False, default="medium")
    # Path (relative to the program workspace) to the hand-written report .md file —
    # the single source of truth for the report body once set. See resolve_report_path.
    report_path = db.Column(db.String(500), nullable=True)
    claimed_by = db.Column(db.String(50), nullable=True)
    claimed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    observation = db.relationship(
        "Observation", backref=db.backref("hypotheses", lazy=True)
    )
    artifacts = db.relationship(
        "Artifact",
        backref="hypothesis",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="Artifact.uploaded_at.desc()",
    )

    def to_dict(self):
        data = {
            "id": self.id,
            "program_id": self.program_id,
            "observation_id": self.observation_id,
            "asset_id": self.asset_id,
            "endpoint_id": self.endpoint_id,
            "title": self.title,
            "weakness_hint": self.weakness_hint,
            "cwe": self.cwe,
            "severity_hint": self.severity_hint,
            "attack_path": self.attack_path,
            "impact_hypothesis": self.impact_hypothesis,
            "status": self.status,
            "agent": self.agent,
            "confidence": self.confidence,
            "report_path": self.report_path,
            "claimed_by": self.claimed_by,
            "claimed_at": self.claimed_at.isoformat() if self.claimed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if self.report_path:
            from .workspaces import read_report_content
            content, error = read_report_content(self.program, self.report_path)
            data["report_content"] = content
            if error:
                data["report_error"] = error
        from .services.evaluation import current_evaluation_summary
        data["current_evaluation"] = current_evaluation_summary(self)
        return data


class Finding(db.Model):
    __tablename__ = "findings"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=True)
    hypothesis_id = db.Column(
        db.Integer, db.ForeignKey("hypotheses.id"), nullable=True
    )
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=True)
    endpoint_id = db.Column(db.Integer, db.ForeignKey("endpoints.id"), nullable=True)
    title = db.Column(db.String(300), nullable=False)
    target = db.Column(db.String(300), nullable=False)
    platform = db.Column(db.String(100), nullable=False, default="private")
    field = db.Column(db.String(20), nullable=False, default="web")
    severity = db.Column(db.String(20), nullable=False, default="medium")
    status = db.Column(db.String(20), nullable=False, default="discovered")
    lifecycle_state = db.Column(db.String(24), nullable=False, default="DRAFT")
    external_report_id = db.Column(db.String(200), nullable=True)
    platform_url = db.Column(db.String(1000), nullable=True)
    platform_status = db.Column(db.String(100), nullable=True)
    submitted_at = db.Column(db.DateTime, nullable=True)
    bounty_amount = db.Column(db.Float, nullable=True)
    bounty_currency = db.Column(db.String(12), nullable=True)
    awarded_at = db.Column(db.DateTime, nullable=True)
    agent = db.Column(db.String(50), nullable=False, default="manual")
    cwe = db.Column(db.String(50), nullable=True)
    cvss = db.Column(db.Float, nullable=True)
    confidence = db.Column(db.String(20), nullable=False, default="high")
    description = db.Column(db.Text, nullable=False, default="")
    poc = db.Column(db.Text, nullable=False, default="")
    # Path (relative to the program workspace) to the hand-written report .md file —
    # the single source of truth for the report body once set. See resolve_report_path.
    # `description`/`poc` remain as a legacy fallback for findings created before this.
    report_path = db.Column(db.String(500), nullable=True)
    victory_message = db.Column(db.Text, nullable=False, default="")
    resolution_code = db.Column(db.String(40), nullable=True)
    resolution_note = db.Column(db.Text, nullable=True)
    inspectiv_submission_uuid = db.Column(db.String(64), nullable=True)
    inspectiv_submitted_at = db.Column(db.DateTime, nullable=True)
    _tags = db.Column("tags", db.Text, nullable=False, default="[]")
    _related_finding_ids = db.Column("related_finding_ids", db.Text, nullable=False, default="[]")
    claimed_by = db.Column(db.String(50), nullable=True)
    claimed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    hypothesis = db.relationship(
        "Hypothesis", backref=db.backref("findings", lazy=True)
    )
    artifacts = db.relationship(
        "Artifact", backref="finding", lazy=True, cascade="all, delete-orphan"
    )
    notes = db.relationship(
        "Note",
        backref="finding",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="Note.created_at",
    )
    ratings = db.relationship(
        "ReportRating",
        backref="finding",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="ReportRating.created_at.desc()",
    )

    @property
    def tags(self):
        return _load_json(self._tags, [])

    @tags.setter
    def tags(self, value):
        if isinstance(value, str):
            value = [tag.strip() for tag in value.split(",") if tag.strip()]
        self._tags = _dump_json(value, [])

    @property
    def related_finding_ids(self):
        return _load_json(self._related_finding_ids, [])

    @related_finding_ids.setter
    def related_finding_ids(self, value):
        self._related_finding_ids = _dump_json(value if isinstance(value, list) else [], [])

    def to_dict(self):
        data = {
            "id": self.id,
            "program_id": self.program_id,
            "hypothesis_id": self.hypothesis_id,
            "asset_id": self.asset_id,
            "endpoint_id": self.endpoint_id,
            "title": self.title,
            "target": self.target,
            "platform": self.platform,
            "field": self.field,
            "severity": self.severity,
            "status": self.status,
            "lifecycle_state": self.lifecycle_state,
            "platform_outcome": {
                "external_report_id": self.external_report_id,
                "platform_url": self.platform_url,
                "status": self.platform_status,
                "submitted_at": self.submitted_at.isoformat() if self.submitted_at else None,
                "bounty_amount": self.bounty_amount,
                "currency": self.bounty_currency,
                "awarded_at": self.awarded_at.isoformat() if self.awarded_at else None,
            },
            "agent": self.agent,
            "cwe": self.cwe,
            "cwe_enrichment": map_cwe(self.cwe),
            "cvss": self.cvss,
            "confidence": self.confidence,
            "description": self.description,
            "poc": self.poc,
            "report_path": self.report_path,
            "victory_message": self.victory_message,
            "resolution_code": self.resolution_code,
            "resolution_note": self.resolution_note,
            "inspectiv_submission_uuid": self.inspectiv_submission_uuid,
            "inspectiv_submitted_at": self.inspectiv_submitted_at.isoformat() if self.inspectiv_submitted_at else None,
            "tags": self.tags,
            "related_finding_ids": self.related_finding_ids,
            "claimed_by": self.claimed_by,
            "claimed_at": self.claimed_at.isoformat() if self.claimed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "notes": [note.to_dict() for note in self.notes],
            "ratings": [r.to_dict() for r in self.ratings],
            "average_rating": (
                round(sum(r.stars for r in self.ratings) / len(self.ratings), 2)
                if self.ratings else None
            ),
        }
        if self.report_path:
            from .workspaces import read_report_content
            content, error = read_report_content(self.program, self.report_path)
            data["report_content"] = content
            if error:
                data["report_error"] = error
        from .services.evaluation import current_evaluation_summary
        data["current_evaluation"] = current_evaluation_summary(self)
        return data


class Asset(db.Model):
    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    kind = db.Column(db.String(50), nullable=False, default="other")
    identifier = db.Column(db.String(500), nullable=False)
    environment = db.Column(db.String(20), nullable=False, default="unknown")
    notes = db.Column(db.Text, nullable=False, default="")
    active = db.Column(db.Boolean, nullable=False, default=True)
    version = db.Column(db.Integer, nullable=False, default=1)
    live = db.Column(db.Boolean, nullable=True)
    last_status_code = db.Column(db.Integer, nullable=True)
    last_title = db.Column(db.String(500), nullable=True)
    technologies_json = db.Column(db.Text, nullable=False, default="[]")
    last_seen_at = db.Column(db.DateTime, nullable=True)
    first_live_at = db.Column(db.DateTime, nullable=True)
    probe_json = db.Column(db.Text, nullable=False, default="{}")  # latest fingerprint: server/ips/cdn/tls/screenshot/flags
    deprecated_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("assets", lazy=True, cascade="all, delete-orphan"))

    @property
    def probe(self):
        return _load_json(self.probe_json, {})

    @property
    def technologies(self):
        return _load_json(self.technologies_json, [])

    endpoints = db.relationship(
        "Endpoint", backref="asset", lazy=True, cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "kind": self.kind,
            "identifier": self.identifier,
            "environment": self.environment,
            "notes": self.notes,
            "active": self.active,
            "version": self.version,
            "live": self.live,
            "last_status_code": self.last_status_code,
            "last_title": self.last_title,
            "technologies": _load_json(self.technologies_json, []),
            "probe": _load_json(self.probe_json, {}),
            "first_live_at": self.first_live_at.isoformat() if self.first_live_at else None,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "deprecated_at": self.deprecated_at.isoformat() if self.deprecated_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Endpoint(db.Model):
    __tablename__ = "endpoints"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    method = db.Column(db.String(20), nullable=False, default="GET")
    path = db.Column(db.String(1000), nullable=False)
    protocol = db.Column(db.String(20), nullable=False, default="https")
    content_type = db.Column(db.String(100), nullable=True)
    auth_required = db.Column(db.Boolean, nullable=True)
    discovered_by = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=False, default="")
    status_code = db.Column(db.Integer, nullable=True)
    live = db.Column(db.Boolean, nullable=True)
    checked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    def to_dict(self):
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "method": self.method,
            "path": self.path,
            "protocol": self.protocol,
            "content_type": self.content_type,
            "auth_required": self.auth_required,
            "discovered_by": self.discovered_by,
            "notes": self.notes,
            "status_code": self.status_code,
            "live": self.live,
            "checked_at": self.checked_at.isoformat() if self.checked_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class CoverageCheck(db.Model):
    """One planned/tested vulnerability class for one endpoint and identity context."""

    __tablename__ = "coverage_checks"
    __table_args__ = (
        db.UniqueConstraint(
            "endpoint_id", "vulnerability_class", "identity_label", "request_variant",
            "asset_version", name="uq_coverage_test_identity_variant_version",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    endpoint_id = db.Column(db.Integer, db.ForeignKey("endpoints.id"), nullable=False)
    vulnerability_class = db.Column(db.String(100), nullable=False)
    identity_label = db.Column(db.String(100), nullable=False, default="unauthenticated")
    request_variant = db.Column(db.String(200), nullable=False, default="default")
    asset_version = db.Column(db.Integer, nullable=False, default=1)
    required = db.Column(db.Boolean, nullable=False, default=True)
    status = db.Column(db.String(20), nullable=False, default="planned")
    evidence = db.Column(db.Text, nullable=False, default="")
    rationale = db.Column(db.Text, nullable=False, default="")
    agent = db.Column(db.String(50), nullable=False, default="manual")
    duplicate_attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    endpoint = db.relationship(
        "Endpoint", backref=db.backref("coverage_checks", lazy=True, cascade="all, delete-orphan")
    )

    def to_dict(self):
        return {
            "id": self.id,
            "endpoint_id": self.endpoint_id,
            "vulnerability_class": self.vulnerability_class,
            "identity_label": self.identity_label,
            "request_variant": self.request_variant,
            "asset_version": self.asset_version,
            "required": self.required,
            "status": self.status,
            "evidence": self.evidence,
            "rationale": self.rationale,
            "agent": self.agent,
            "duplicate_attempts": self.duplicate_attempts,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Artifact(db.Model):
    __tablename__ = "artifacts"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=True)
    hypothesis_id = db.Column(db.Integer, db.ForeignKey("hypotheses.id"), nullable=True)
    observation_id = db.Column(db.Integer, db.ForeignKey("observations.id"), nullable=True)
    filename = db.Column(db.String(255), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    path = db.Column(db.String(500), nullable=False)
    media_type = db.Column(db.String(255), nullable=True)
    description = db.Column(db.Text, nullable=False, default="")
    source_tool = db.Column(db.String(100), nullable=True)
    sha256 = db.Column(db.String(64), nullable=True)
    _metadata_json = db.Column("metadata_json", db.Text, nullable=False, default="{}")
    uploaded_at = db.Column(db.DateTime, default=_now)

    @property
    def structured_metadata(self):
        return _load_json(self._metadata_json, {})

    @structured_metadata.setter
    def structured_metadata(self, value):
        self._metadata_json = _dump_json(value, {})

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "finding_id": self.finding_id,
            "hypothesis_id": self.hypothesis_id,
            "observation_id": self.observation_id,
            "filename": self.filename,
            "original_name": self.original_name,
            "path": self.path,
            "media_type": self.media_type,
            "description": self.description,
            "source_tool": self.source_tool,
            "sha256": self.sha256,
            "metadata": self.structured_metadata,
            "uploaded_at": self.uploaded_at.isoformat() if self.uploaded_at else None,
        }


class Credential(db.Model):
    __tablename__ = "credentials"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False)
    credential_type = db.Column(db.String(50), nullable=False, default="password")
    username_encrypted = db.Column(db.Text, nullable=True)
    secret_encrypted = db.Column(db.Text, nullable=False)
    url = db.Column(db.String(500), nullable=True)
    notes = db.Column(db.Text, nullable=False, default="")
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("credentials", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self, include_secret=False):
        result = {
            "id": self.id,
            "program_id": self.program_id,
            "label": self.label,
            "credential_type": self.credential_type,
            "url": self.url,
            "notes": self.notes,
            "active": self.active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_secret:
            result["username_encrypted"] = self.username_encrypted
            result["secret_encrypted"] = self.secret_encrypted
        return result


AUTH_SESSION_TYPES = ["cookie", "bearer", "custom_header", "mixed"]
AUTH_SESSION_STATUSES = ["active", "expired", "invalid"]


class AuthSession(db.Model):
    """A captured, reusable authenticated session (cookies/headers) for a
    program + identity label. Populated by the HAR importer once someone
    logs in via a real browser; consumed by any agent via bb_get_session
    so it never has to handle login/MFA/CSRF itself."""

    __tablename__ = "auth_sessions"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False, default="default")
    base_url = db.Column(db.String(500), nullable=True)
    auth_type = db.Column(db.String(50), nullable=False, default="cookie")
    cookies_encrypted = db.Column(db.Text, nullable=True)
    headers_encrypted = db.Column(db.Text, nullable=True)
    # Playwright storageState JSON (cookies incl. HttpOnly + localStorage).
    # Lets session-capturer restore a full browser context without re-login.
    browser_profile_encrypted = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="active")
    captured_by = db.Column(db.String(100), nullable=True)
    source = db.Column(db.String(50), nullable=False, default="browser_capture")
    captured_at = db.Column(db.DateTime, default=_now)
    expires_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("auth_sessions", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self, include_secret=False):
        result = {
            "id": self.id,
            "program_id": self.program_id,
            "label": self.label,
            "base_url": self.base_url,
            "auth_type": self.auth_type,
            "status": self.status,
            "captured_by": self.captured_by,
            "source": self.source,
            "captured_at": self.captured_at.isoformat() if self.captured_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_secret:
            result["cookies"] = _load_json(self.cookies_encrypted, None)
            result["headers"] = _load_json(self.headers_encrypted, None)
            result["browser_profile"] = _load_json(self.browser_profile_encrypted, None)
        return result


# Lifecycle of a self-managed target account:
#   email_ready  disposable inbox provisioned, not yet used on the target
#   registered   signup submitted, awaiting email/OTP verification
#   verified     email/OTP confirmed, credentials work
#   active       usable for hunting (session captured via bb_save_session)
#   expired      inbox/session no longer valid, re-verify before use
#   burned       account locked/banned/rate-limited — do not reuse
IDENTITY_STATUSES = ["email_ready", "registered", "verified", "active", "expired", "burned"]
# "oauth" = pre-created throwaway account on a provider (Google/GitHub/Apple/Microsoft).
# No disposable inbox; session captured via OAuth browser flow → session-capturer.
IDENTITY_PROVIDERS = ["mailtm", "mailgw", "manual", "oauth"]


class Identity(db.Model):
    """A self-managed account ON A TARGET — the thing agents used to stop and ask
    the operator for. Bundles the disposable email + inbox access + the target
    login secret + a lifecycle status. Program+label scoped, so a program can
    hold many (attacker/victim/admin/low-priv) for IDOR/BOLA/priv-esc testing.
    The captured cookie session lives in AuthSession under the same label;
    reusable API keys live in Credential. This is the account record itself."""

    __tablename__ = "identities"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    label = db.Column(db.String(100), nullable=False, default="default")
    email_address = db.Column(db.String(320), nullable=True)
    email_provider = db.Column(db.String(20), nullable=False, default="mailtm")
    # named *_encrypted to match the Credential/AuthSession vault convention
    # (plaintext at rest today; gated behind include_secret on read).
    email_password_encrypted = db.Column(db.Text, nullable=True)
    email_token_encrypted = db.Column(db.Text, nullable=True)
    login_username_encrypted = db.Column(db.Text, nullable=True)
    login_secret_encrypted = db.Column(db.Text, nullable=True)
    login_url = db.Column(db.String(500), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    # Set for email_provider="oauth" identities: google | github | apple | microsoft | other
    oauth_provider = db.Column(db.String(30), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="email_ready")
    created_by = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("identities", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self, include_secret=False):
        result = {
            "id": self.id,
            "program_id": self.program_id,
            "label": self.label,
            "email_address": self.email_address,
            "email_provider": self.email_provider,
            "login_username": self.login_username_encrypted if include_secret else None,
            "login_url": self.login_url,
            "phone": self.phone,
            "oauth_provider": self.oauth_provider,
            "status": self.status,
            "created_by": self.created_by,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_secret:
            result["email_password"] = self.email_password_encrypted
            result["login_secret"] = self.login_secret_encrypted
        return result


RECON_JOB_STATUSES = ["running", "completed", "completed_with_errors", "failed"]


class PipelineJob(db.Model):
    """Durable status for pipeline runs and legacy automatic-script jobs."""

    __tablename__ = "recon_jobs"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="running")
    triggered_by = db.Column(db.String(100), nullable=True)
    summary = db.Column(db.Text, nullable=False, default="")
    error = db.Column(db.Text, nullable=True)
    run_id = db.Column(db.String(120), nullable=True, unique=True)
    stage = db.Column(db.String(30), nullable=True)
    resumable = db.Column(db.Boolean, nullable=False, default=False)
    state_seq = db.Column(db.Integer, nullable=False, default=0)
    state_sha256 = db.Column(db.String(64), nullable=True)
    artifact_manifest_json = db.Column(db.Text, nullable=True)
    started_at = db.Column(db.DateTime, default=_now)
    finished_at = db.Column(db.DateTime, nullable=True)

    program = db.relationship("Program", backref=db.backref("pipeline_jobs", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "status": self.status,
            "triggered_by": self.triggered_by,
            "summary": self.summary,
            "error": self.error,
            "run_id": self.run_id,
            "stage": self.stage,
            "resumable": self.resumable,
            "state_seq": self.state_seq,
            "state_sha256": self.state_sha256,
            "artifact_manifest": _load_json(self.artifact_manifest_json, {}),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


ReconJob = PipelineJob  # Legacy import for automatic-script code and stored recon_jobs rows.


class ReportDraft(db.Model):
    __tablename__ = "report_drafts"

    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    version = db.Column(db.Integer, nullable=False, default=1)
    title = db.Column(db.String(300), nullable=True)
    description = db.Column(db.Text, nullable=False, default="")
    poc = db.Column(db.Text, nullable=False, default="")
    summary = db.Column(db.Text, nullable=False, default="")
    impact = db.Column(db.Text, nullable=False, default="")
    cwe = db.Column(db.String(50), nullable=True)
    cvss = db.Column(db.Float, nullable=True)
    _canonical = db.Column("canonical_json", db.Text, nullable=False, default="{}")
    content_hash = db.Column(db.String(71), nullable=True)
    ruleset_version = db.Column(db.String(50), nullable=False, default="vuln-eval-2")
    evaluator_version = db.Column(db.String(50), nullable=False, default="vuln-eval-core/2")
    evidence_snapshot_hash = db.Column(db.String(71), nullable=True)
    policy_snapshot_hash = db.Column(db.String(71), nullable=True)
    created_at = db.Column(db.DateTime, default=_now)

    finding = db.relationship("Finding", backref=db.backref("report_drafts", lazy=True, cascade="all, delete-orphan",
                                                            order_by="ReportDraft.version.desc()"))

    @property
    def canonical(self):
        return _load_json(self._canonical, {})

    @canonical.setter
    def canonical(self, value):
        self._canonical = _dump_json(value, {})

    def to_dict(self):
        data = {
            "id": self.id,
            "finding_id": self.finding_id,
            "version": self.version,
            "title": self.title,
            "description": self.description,
            "poc": self.poc,
            "summary": self.summary,
            "impact": self.impact,
            "cwe": self.cwe,
            "cvss": self.cvss,
            "content_hash": self.content_hash,
            "ruleset_version": self.ruleset_version,
            "evaluator_version": self.evaluator_version,
            "evidence_snapshot_hash": self.evidence_snapshot_hash,
            "policy_snapshot_hash": self.policy_snapshot_hash,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        data["canonical"] = self.canonical
        return data


class EvaluationTestRun(db.Model):
    """Immutable observed execution input to the evaluator."""

    __tablename__ = "evaluation_test_runs"

    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    profile = db.Column(db.String(30), nullable=False)
    run_kind = db.Column(db.String(50), nullable=False)
    outcome = db.Column(db.String(30), nullable=False)
    principal_label = db.Column(db.String(100), nullable=True)
    _record = db.Column("record_json", db.Text, nullable=False, default="{}")
    record_hash = db.Column(db.String(71), nullable=False)
    actor = db.Column(db.String(50), nullable=False, default="manual")
    created_at = db.Column(db.DateTime, default=_now, nullable=False)

    finding = db.relationship("Finding", backref=db.backref("test_runs", lazy=True, cascade="all, delete-orphan"))

    @property
    def record(self):
        return _load_json(self._record, {})

    @record.setter
    def record(self, value):
        self._record = _dump_json(value, {})

    def to_dict(self):
        return {
            "id": self.id, "finding_id": self.finding_id, "profile": self.profile,
            "run_kind": self.run_kind, "outcome": self.outcome,
            "principal_label": self.principal_label, "record": self.record,
            "record_hash": self.record_hash, "actor": self.actor,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class VulnerabilityLifecycleEvent(db.Model):
    """Append-only state/audit event. No update or delete endpoint exists."""

    __tablename__ = "vulnerability_lifecycle_events"

    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    event_type = db.Column(db.String(50), nullable=False)
    from_state = db.Column(db.String(24), nullable=True)
    to_state = db.Column(db.String(24), nullable=True)
    reason_code = db.Column(db.String(80), nullable=False)
    evaluation_id = db.Column(db.Integer, db.ForeignKey("vulnerability_evaluations.id"), nullable=True)
    actor = db.Column(db.String(50), nullable=False)
    origin = db.Column(db.String(30), nullable=False)
    _snapshot = db.Column("snapshot_json", db.Text, nullable=False, default="{}")
    event_hash = db.Column(db.String(71), nullable=False)
    created_at = db.Column(db.DateTime, default=_now, nullable=False)

    finding = db.relationship("Finding", backref=db.backref("lifecycle_events", lazy=True, cascade="all, delete-orphan"))

    @property
    def snapshot(self):
        return _load_json(self._snapshot, {})

    @snapshot.setter
    def snapshot(self, value):
        self._snapshot = _dump_json(value, {})

    def to_dict(self):
        snapshot = self.snapshot
        if self.event_type == "STATE_TRANSITION":
            before = (self.from_state or "unknown").replace("_", " ").title()
            after = (self.to_state or "unknown").replace("_", " ").title()
            title = f"State changed to {after}"
            detail = f"{before} → {after} · {self.reason_code.replace('_', ' ').title()}"
        elif self.event_type == "SEVERITY_ADJUSTED":
            extra = snapshot.get("extra") or {}
            after = str(extra.get("after") or snapshot.get("severity_after") or "updated").title()
            before = str(extra.get("before") or snapshot.get("severity_before") or "previous").title()
            title = f"Severity adjusted to {after}"
            detail = f"{before} → {after} · Evidence-backed CVSS calculation"
        elif self.event_type == "TEST_RUN_RECORDED":
            title, detail = "Validation evidence added", "A reproducible test run was recorded."
        elif self.event_type == "PLATFORM_OUTCOME_RECORDED":
            title, detail = "Platform outcome updated", "Submission and bounty tracking were updated."
        elif self.event_type == "TRIAGE_RESPONSE_POSTED" and self.reason_code == "VALIDATED":
            title, detail = "Devil's Advocate Check: Passed", "No decisive benign explanation remained."
        else:
            messages = {
                "REPORT_SUBMITTED": "Report submitted",
                "VALIDATION_STARTED": "Validation started",
                "VULNERABILITY_REPRODUCED": "Vulnerability reproduced",
                "IMPACT_VERIFIED": "Impact verified",
                "DUPLICATE_REVIEW_COMPLETED": "Duplicate review completed",
                "TRIAGE_RESPONSE_POSTED": "Triage response posted",
                "REMEDIATION_STARTED": "Remediation started",
                "RETEST_STARTED": "Retest started",
                "RETEST_COMPLETED": "Retest completed",
                "REPORT_REOPENED": "Report reopened",
                "REPORT_RESOLVED": "Report resolved",
            }
            title = messages.get(self.event_type, self.event_type.replace("_", " ").title())
            detail = self.reason_code.replace("_", " ").title()
            if self.event_type == "DUPLICATE_REVIEW_COMPLETED" and self.reason_code == "NOT_DUPLICATE":
                detail = "No finding with the same root cause and remediation was found."
            elif self.event_type == "TRIAGE_RESPONSE_POSTED":
                decision = str(snapshot.get("decision") or "reviewed").replace("_", " ").title()
                title, detail = f"Evaluation completed: {decision}", detail
        message = title
        return {
            "id": self.id, "finding_id": self.finding_id, "event_type": self.event_type,
            "from_state": self.from_state, "to_state": self.to_state,
            "reason_code": self.reason_code, "evaluation_id": self.evaluation_id,
            "actor": self.actor, "origin": self.origin, "snapshot": snapshot,
            "message": message, "title": title, "detail": detail,
            "event_hash": self.event_hash,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "display_time": self.created_at.strftime("%b %-d, %Y · %H:%M UTC") if self.created_at else "",
        }


class RemediationRecord(db.Model):
    __tablename__ = "remediation_records"
    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    summary = db.Column(db.Text, nullable=False)
    owner = db.Column(db.String(100), nullable=True)
    fix_reference = db.Column(db.String(1000), nullable=True)
    fixed_version_or_commit = db.Column(db.String(300), nullable=True)
    status = db.Column(db.String(30), nullable=False, default="recorded")
    artifact_refs_json = db.Column(db.Text, nullable=False, default="[]")
    actor = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=_now, nullable=False)

    @property
    def artifact_refs(self):
        return _load_json(self.artifact_refs_json, [])

    def to_dict(self):
        return {"id": self.id, "finding_id": self.finding_id, "summary": self.summary,
                "owner": self.owner, "fix_reference": self.fix_reference,
                "fixed_version_or_commit": self.fixed_version_or_commit, "status": self.status,
                "artifact_refs": self.artifact_refs, "actor": self.actor,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class RetestRecord(db.Model):
    __tablename__ = "retest_records"
    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=False)
    remediation_id = db.Column(db.Integer, db.ForeignKey("remediation_records.id"), nullable=False)
    original_evaluation_id = db.Column(db.Integer, db.ForeignKey("vulnerability_evaluations.id"), nullable=True)
    successful = db.Column(db.Boolean, nullable=False)
    test_run_ids_json = db.Column(db.Text, nullable=False, default="[]")
    original_reproducer_refs_json = db.Column(db.Text, nullable=False, default="[]")
    verdict = db.Column(db.String(30), nullable=False, default="inconclusive")
    residual_impact = db.Column(db.Text, nullable=False, default="")
    notes = db.Column(db.Text, nullable=False, default="")
    actor = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=_now, nullable=False)

    @property
    def test_run_ids(self):
        return _load_json(self.test_run_ids_json, [])

    @property
    def original_reproducer_refs(self):
        return _load_json(self.original_reproducer_refs_json, [])

    def to_dict(self):
        return {"id": self.id, "finding_id": self.finding_id,
                "remediation_id": self.remediation_id, "successful": self.successful,
                "original_evaluation_id": self.original_evaluation_id,
                "original_reproducer_refs": self.original_reproducer_refs,
                "test_run_ids": self.test_run_ids, "verdict": self.verdict,
                "residual_impact": self.residual_impact,
                "notes": self.notes, "actor": self.actor,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class VulnerabilityEvaluation(db.Model):
    __tablename__ = "vulnerability_evaluations"
    __table_args__ = (
        db.CheckConstraint(
            "(observation_id IS NOT NULL) + (hypothesis_id IS NOT NULL) + "
            "(finding_id IS NOT NULL) = 1",
            name="ck_evaluation_one_subject",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    observation_id = db.Column(db.Integer, db.ForeignKey("observations.id"), nullable=True)
    hypothesis_id = db.Column(db.Integer, db.ForeignKey("hypotheses.id"), nullable=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id"), nullable=True)
    report_draft_id = db.Column(db.Integer, db.ForeignKey("report_drafts.id"), nullable=True)
    supersedes_evaluation_id = db.Column(
        db.Integer, db.ForeignKey("vulnerability_evaluations.id"), nullable=True
    )
    review_inbox_id = db.Column(db.String(32), db.ForeignKey("inbox_messages.id"), nullable=True)
    phase = db.Column(db.String(20), nullable=False)
    decision = db.Column(db.String(40), nullable=False)
    rejection_reason = db.Column(db.String(80), nullable=True)
    confidence_score = db.Column(db.Integer, nullable=False, default=0)
    exploitability_score = db.Column(db.Integer, nullable=False, default=0)
    business_impact_score = db.Column(db.Integer, nullable=False, default=0)
    submission_readiness_score = db.Column(db.Integer, nullable=False, default=0)
    report_quality_score = db.Column(db.Integer, nullable=False, default=0)
    duplicate_risk_score = db.Column(db.Integer, nullable=False, default=0)
    na_risk_score = db.Column(db.Integer, nullable=False, default=0)
    subject_fingerprint = db.Column(db.String(71), nullable=False)
    evidence_fingerprint = db.Column(db.String(71), nullable=False)
    policy_fingerprint = db.Column(db.String(71), nullable=False)
    draft_fingerprint = db.Column(db.String(71), nullable=True)
    ruleset_version = db.Column(db.String(50), nullable=False, default="eval-rules/1")
    evaluator_type = db.Column(db.String(20), nullable=False, default="deterministic")
    actor = db.Column(db.String(50), nullable=False, default="manual")
    _result = db.Column("result_json", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now, nullable=False)

    program = db.relationship(
        "Program", backref=db.backref("vulnerability_evaluations", lazy=True, cascade="all, delete-orphan")
    )
    observation = db.relationship(
        "Observation", backref=db.backref("vulnerability_evaluations", lazy=True, cascade="all, delete-orphan")
    )
    hypothesis = db.relationship(
        "Hypothesis", backref=db.backref("vulnerability_evaluations", lazy=True, cascade="all, delete-orphan")
    )
    finding = db.relationship(
        "Finding", backref=db.backref("vulnerability_evaluations", lazy=True, cascade="all, delete-orphan")
    )
    report_draft = db.relationship(
        "ReportDraft", backref=db.backref("vulnerability_evaluations", lazy=True, cascade="all, delete-orphan")
    )

    @property
    def result(self):
        return _load_json(self._result, {})

    @result.setter
    def result(self, value):
        self._result = _dump_json(value, {})

    def to_summary(self, stale=False):
        return {
            "id": self.id,
            "phase": self.phase,
            "decision": self.decision,
            "rejection_reason_code": self.rejection_reason,
            "confidence_score": self.confidence_score,
            "submission_readiness_score": self.submission_readiness_score,
            "report_quality_score": self.report_quality_score,
            "duplicate_risk_score": self.duplicate_risk_score,
            "na_risk_score": self.na_risk_score,
            "ruleset_version": self.ruleset_version,
            "stale": stale,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def to_dict(self, stale=False):
        data = self.result
        data.update({
            "evaluation_id": self.id,
            "program_id": self.program_id,
            "observation_id": self.observation_id,
            "hypothesis_id": self.hypothesis_id,
            "finding_id": self.finding_id,
            "report_draft_id": self.report_draft_id,
            "supersedes_evaluation_id": self.supersedes_evaluation_id,
            "review_inbox_id": self.review_inbox_id,
            "phase": self.phase,
            "decision": self.decision,
            "rejection_reason_code": self.rejection_reason,
            "stale": stale,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        })
        return data


class PatternRegistryState(db.Model):
    """Singleton (id=1) pointer to the current compiled generation and the digest
    of the canonical corpus it was built from. The mechanical last-good marker:
    readers stamp the generation they observed; `bb-patterns doctor` compares the
    stored digest against the live `memory/patterns/` tree to detect staleness."""

    __tablename__ = "pattern_registry_state"

    id = db.Column(db.Integer, primary_key=True)
    registry_generation = db.Column(db.Integer, nullable=False, default=0)
    corpus_digest = db.Column(db.String(64), nullable=False, default="")
    compiler_version = db.Column(db.Integer, nullable=False, default=0)
    schema_version = db.Column(db.Integer, nullable=False, default=0)
    definition_count = db.Column(db.Integer, nullable=False, default=0)
    last_error = db.Column(db.Text, nullable=True)
    committed_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    def to_dict(self):
        return {
            "registry_generation": self.registry_generation,
            "corpus_digest": self.corpus_digest,
            "compiler_version": self.compiler_version,
            "schema_version": self.schema_version,
            "definition_count": self.definition_count,
            "last_error": self.last_error,
            "committed_at": self.committed_at.isoformat() if self.committed_at else None,
        }


class PatternDefinition(db.Model):
    """One compiled, current Pattern definition. Derived from a canonical note and
    fully rebuildable; the Markdown under `memory/patterns/` remains the source of
    truth. Only the current row per `pattern_id` is kept (no generation copies)."""

    __tablename__ = "pattern_definitions"

    pattern_id = db.Column(db.String(40), primary_key=True)
    source_path = db.Column(db.String(500), nullable=False, unique=True)
    name = db.Column(db.String(300), nullable=False)
    version = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(20), nullable=False, default="draft")
    maturity = db.Column(db.String(20), nullable=False, default="candidate")
    automation = db.Column(db.String(30), nullable=False, default="agent_reasoning")
    summary = db.Column(db.Text, nullable=False, default="")
    body = db.Column(db.Text, nullable=False, default="")
    _facets = db.Column("facets", db.Text, nullable=False, default="[]")
    _aliases = db.Column("aliases", db.Text, nullable=False, default="[]")
    _tags = db.Column("tags", db.Text, nullable=False, default="[]")
    _predicate = db.Column("predicate_json", db.Text, nullable=True)
    _provenance = db.Column("provenance_json", db.Text, nullable=False, default="[]")
    spec_hash = db.Column(db.String(64), nullable=False)
    content_hash = db.Column(db.String(64), nullable=False)
    schema_version = db.Column(db.Integer, nullable=False, default=1)
    generation = db.Column(db.Integer, nullable=False, default=0)
    review_after = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    __table_args__ = (
        db.Index("ix_pattern_definitions_status_maturity", "status", "maturity"),
        db.Index("ix_pattern_definitions_spec_hash", "spec_hash"),
    )

    terms = db.relationship("PatternTerm", backref="definition", lazy=True, cascade="all, delete-orphan")
    nodes = db.relationship("PatternNode", backref="definition", lazy=True, cascade="all, delete-orphan")
    edges = db.relationship("PatternEdge", backref="definition", lazy=True, cascade="all, delete-orphan")

    @property
    def facets(self):
        return _load_json(self._facets, [])

    @facets.setter
    def facets(self, value):
        self._facets = _dump_json(value or [], [])

    @property
    def aliases(self):
        return _load_json(self._aliases, [])

    @aliases.setter
    def aliases(self, value):
        self._aliases = _dump_json(value or [], [])

    @property
    def tags(self):
        return _load_json(self._tags, [])

    @tags.setter
    def tags(self, value):
        self._tags = _dump_json(value or [], [])

    @property
    def predicate(self):
        return _load_json(self._predicate, None) if self._predicate else None

    @predicate.setter
    def predicate(self, value):
        self._predicate = _dump_json(value, None) if value is not None else None

    @property
    def provenance(self):
        return _load_json(self._provenance, [])

    @provenance.setter
    def provenance(self, value):
        self._provenance = _dump_json(value or [], [])

    def to_dict(self, include_body=False):
        data = {
            "pattern_id": self.pattern_id,
            "source_path": self.source_path,
            "name": self.name,
            "version": self.version,
            "status": self.status,
            "maturity": self.maturity,
            "automation": self.automation,
            "summary": self.summary,
            "facets": self.facets,
            "aliases": self.aliases,
            "tags": self.tags,
            "predicate": self.predicate,
            "provenance": self.provenance,
            "spec_hash": self.spec_hash,
            "content_hash": self.content_hash,
            "schema_version": self.schema_version,
            "generation": self.generation,
            "review_after": self.review_after.isoformat() if self.review_after else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_body:
            data["body"] = self.body
        return data


class PatternTerm(db.Model):
    """Posting-list row for one definition: a signal, tag, facet, or capability.
    Signal candidate retrieval unions `(term_type, value)` lookups."""

    __tablename__ = "pattern_terms"

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.String(40), db.ForeignKey("pattern_definitions.pattern_id"), nullable=False)
    term_type = db.Column(db.String(20), nullable=False)
    value = db.Column(db.String(160), nullable=False)
    weight = db.Column(db.Integer, nullable=False, default=1)

    __table_args__ = (
        db.UniqueConstraint("pattern_id", "term_type", "value", name="uq_pattern_term"),
        db.Index("ix_pattern_terms_lookup", "term_type", "value", "pattern_id"),
    )

    def to_dict(self):
        return {"term_type": self.term_type, "value": self.value, "weight": self.weight}


class PatternNode(db.Model):
    """Typed graph node of a definition's structural fragment."""

    __tablename__ = "pattern_nodes"

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.String(40), db.ForeignKey("pattern_definitions.pattern_id"), nullable=False)
    node_key = db.Column(db.String(64), nullable=False)
    kind = db.Column(db.String(40), nullable=False)
    required = db.Column(db.Boolean, nullable=False, default=False)

    __table_args__ = (
        db.UniqueConstraint("pattern_id", "node_key", name="uq_pattern_node"),
        db.Index("ix_pattern_nodes_kind", "kind", "pattern_id"),
    )

    def to_dict(self):
        return {"key": self.node_key, "kind": self.kind, "required": self.required}


class PatternEdge(db.Model):
    """Typed graph edge with denormalized endpoint kinds for signature prefiltering."""

    __tablename__ = "pattern_edges"

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.String(40), db.ForeignKey("pattern_definitions.pattern_id"), nullable=False)
    from_key = db.Column(db.String(64), nullable=False)
    relation = db.Column(db.String(40), nullable=False)
    to_key = db.Column(db.String(64), nullable=False)
    from_kind = db.Column(db.String(40), nullable=False)
    to_kind = db.Column(db.String(40), nullable=False)
    required = db.Column(db.Boolean, nullable=False, default=False)

    __table_args__ = (
        db.Index("ix_pattern_edges_relation", "relation", "pattern_id"),
        db.Index("ix_pattern_edges_signature", "from_kind", "relation", "to_kind", "pattern_id"),
    )

    def to_dict(self):
        return {
            "from": self.from_key, "relation": self.relation, "to": self.to_key,
            "from_kind": self.from_kind, "to_kind": self.to_kind, "required": self.required,
        }


class PatternRelation(db.Model):
    """One directed pattern-to-pattern relationship (depends_on, specializes, …)."""

    __tablename__ = "pattern_relations"

    id = db.Column(db.Integer, primary_key=True)
    pattern_id = db.Column(db.String(40), db.ForeignKey("pattern_definitions.pattern_id"), nullable=False)
    relation = db.Column(db.String(30), nullable=False)
    related_id = db.Column(db.String(40), nullable=False)

    __table_args__ = (
        db.UniqueConstraint("pattern_id", "relation", "related_id", name="uq_pattern_relation"),
        db.Index("ix_pattern_relations_forward", "pattern_id", "relation"),
        db.Index("ix_pattern_relations_reverse", "related_id", "relation"),
    )

    def to_dict(self):
        return {"pattern_id": self.pattern_id, "relation": self.relation, "related_id": self.related_id}


class PatternSource(db.Model):
    """Compiler manifest: one row per successfully compiled source file. Lets
    incremental builds compare the on-disk content hash against what was compiled,
    and lets doctor detect a source file added to or removed from `memory/patterns/`."""

    __tablename__ = "pattern_sources"

    source_path = db.Column(db.String(500), primary_key=True)
    pattern_id = db.Column(db.String(40), nullable=False, unique=True)
    content_hash = db.Column(db.String(64), nullable=False)
    spec_hash = db.Column(db.String(64), nullable=False)
    schema_version = db.Column(db.Integer, nullable=False, default=1)
    compiler_version = db.Column(db.Integer, nullable=False, default=1)
    generation = db.Column(db.Integer, nullable=False, default=0)
    compiled_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    def to_dict(self):
        return {
            "source_path": self.source_path,
            "pattern_id": self.pattern_id,
            "content_hash": self.content_hash,
            "spec_hash": self.spec_hash,
            "schema_version": self.schema_version,
            "compiler_version": self.compiler_version,
            "generation": self.generation,
            "compiled_at": self.compiled_at.isoformat() if self.compiled_at else None,
        }


PATTERN_INSTANCE_STATES = ["candidate", "confirmed", "rejected", "stale"]
PATTERN_ASSERTIONS = ["observed", "confirmed", "inferred", "predicted"]
PATTERN_EVIDENCE_EFFECTS = ["supports", "contradicts"]
PATTERN_PROPOSAL_STATUSES = ["pending", "accepted", "rejected"]


class PatternInstance(db.Model):
    """Durable, version-pinned result of matching one Pattern to one program."""

    __tablename__ = "pattern_instances"
    __table_args__ = (
        db.UniqueConstraint("program_id", "pattern_id", "pattern_spec_hash", name="uq_pattern_instance_spec"),
        db.Index("ix_pattern_instances_program_state", "program_id", "state", "evaluated_at"),
    )

    id = db.Column(db.String(42), primary_key=True, default=lambda: f"pinst_{uuid.uuid4().hex}")
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    pattern_id = db.Column(db.String(40), nullable=False)
    pattern_version = db.Column(db.Integer, nullable=False)
    pattern_spec_hash = db.Column(db.String(64), nullable=False)
    registry_generation = db.Column(db.Integer, nullable=False, default=0)
    state = db.Column(db.String(20), nullable=False, default="candidate")
    match_score = db.Column(db.Float, nullable=False, default=0)
    confidence = db.Column(db.String(20), nullable=False, default="low")
    matcher_version = db.Column(db.Integer, nullable=False, default=1)
    _trace = db.Column("trace_json", db.Text, nullable=False, default="{}")
    matched_at = db.Column(db.DateTime, default=_now)
    evaluated_at = db.Column(db.DateTime, default=_now, onupdate=_now)
    confirmed_at = db.Column(db.DateTime, nullable=True)

    program = db.relationship("Program", backref=db.backref("pattern_instances", lazy=True, cascade="all, delete-orphan"))
    bindings = db.relationship("PatternInstanceBinding", backref="instance", lazy=True, cascade="all, delete-orphan")
    evidence = db.relationship("PatternInstanceEvidence", backref="instance", lazy=True, cascade="all, delete-orphan")

    @property
    def trace(self):
        return _load_json(self._trace, {})

    @trace.setter
    def trace(self, value):
        self._trace = _dump_json(value, {})

    def to_dict(self, include_trace=False):
        data = {
            "id": self.id, "program_id": self.program_id, "pattern_id": self.pattern_id,
            "pattern_version": self.pattern_version, "pattern_spec_hash": self.pattern_spec_hash,
            "registry_generation": self.registry_generation, "state": self.state,
            "match_score": self.match_score, "confidence": self.confidence,
            "matcher_version": self.matcher_version,
            "matched_at": self.matched_at.isoformat() if self.matched_at else None,
            "evaluated_at": self.evaluated_at.isoformat() if self.evaluated_at else None,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "bindings": [item.to_dict() for item in self.bindings],
            "evidence": [item.to_dict() for item in self.evidence],
        }
        if include_trace:
            data["trace"] = self.trace
        return data


class PatternInstanceBinding(db.Model):
    __tablename__ = "pattern_instance_bindings"
    __table_args__ = (db.UniqueConstraint("instance_id", "pattern_node_key", name="uq_pattern_instance_binding"),)

    id = db.Column(db.Integer, primary_key=True)
    instance_id = db.Column(db.String(42), db.ForeignKey("pattern_instances.id", ondelete="CASCADE"), nullable=False)
    pattern_node_key = db.Column(db.String(64), nullable=False)
    target_ref = db.Column(db.String(200), nullable=False)

    def to_dict(self):
        return {"pattern_node_key": self.pattern_node_key, "target_ref": self.target_ref}


class PatternInstanceEvidence(db.Model):
    __tablename__ = "pattern_instance_evidence"
    __table_args__ = (
        db.UniqueConstraint("instance_id", "source_ref", "effect", name="uq_pattern_instance_evidence"),
        db.Index("ix_pattern_evidence_source", "source_ref"),
    )

    id = db.Column(db.Integer, primary_key=True)
    instance_id = db.Column(db.String(42), db.ForeignKey("pattern_instances.id", ondelete="CASCADE"), nullable=False)
    source_ref = db.Column(db.String(200), nullable=False)
    effect = db.Column(db.String(20), nullable=False, default="supports")
    created_at = db.Column(db.DateTime, default=_now)

    def to_dict(self):
        return {"source_ref": self.source_ref, "effect": self.effect,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class PatternProposal(db.Model):
    """Untrusted learning suggestion; never mutates canonical Pattern files."""

    __tablename__ = "pattern_proposals"
    __table_args__ = (
        db.UniqueConstraint("program_id", "dedup_hash", name="uq_pattern_proposal_dedup"),
        db.Index("ix_pattern_proposals_status_created", "status", "created_at"),
    )

    id = db.Column(db.String(42), primary_key=True, default=lambda: f"pprop_{uuid.uuid4().hex}")
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    _source_refs = db.Column("source_refs_json", db.Text, nullable=False, default="[]")
    _proposal = db.Column("proposal_json", db.Text, nullable=False, default="{}")
    dedup_hash = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    created_by = db.Column(db.String(50), nullable=False, default="manual")
    created_at = db.Column(db.DateTime, default=_now)
    reviewed_at = db.Column(db.DateTime, nullable=True)

    source_refs = property(lambda self: _load_json(self._source_refs, []),
                           lambda self, value: setattr(self, "_source_refs", _dump_json(value, [])))
    proposal = property(lambda self: _load_json(self._proposal, {}),
                        lambda self, value: setattr(self, "_proposal", _dump_json(value, {})))

    def to_dict(self):
        return {"id": self.id, "program_id": self.program_id, "source_refs": self.source_refs,
                "proposal": self.proposal, "dedup_hash": self.dedup_hash, "status": self.status,
                "created_by": self.created_by,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None}


class TargetEntity(db.Model):
    __tablename__ = "target_entities"
    __table_args__ = (db.UniqueConstraint("program_id", "kind", "canonical_key", name="uq_target_entity"),)

    id = db.Column(db.String(40), primary_key=True, default=lambda: f"ent_{uuid.uuid4().hex}")
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    kind = db.Column(db.String(40), nullable=False)
    canonical_key = db.Column(db.String(200), nullable=False)
    label = db.Column(db.String(300), nullable=False)
    assertion = db.Column(db.String(20), nullable=False, default="observed")
    source_ref = db.Column(db.String(200), nullable=True)
    _details = db.Column("metadata_json", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now)

    details = property(lambda self: _load_json(self._details, {}),
                       lambda self, value: setattr(self, "_details", _dump_json(value, {})))

    def to_dict(self):
        return {"id": self.id, "program_id": self.program_id, "kind": self.kind,
                "canonical_key": self.canonical_key, "label": self.label,
                "assertion": self.assertion, "source_ref": self.source_ref,
                "metadata": self.details,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class TargetRelationship(db.Model):
    __tablename__ = "target_relationships"
    __table_args__ = (
        db.UniqueConstraint("program_id", "source_ref", "relation", "target_ref", name="uq_target_relationship"),
        db.Index("ix_target_relationship_signature", "program_id", "relation"),
    )

    id = db.Column(db.String(40), primary_key=True, default=lambda: f"rel_{uuid.uuid4().hex}")
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    source_ref = db.Column(db.String(200), nullable=False)
    relation = db.Column(db.String(40), nullable=False)
    target_ref = db.Column(db.String(200), nullable=False)
    assertion = db.Column(db.String(20), nullable=False, default="observed")
    evidence_ref = db.Column(db.String(200), nullable=True)
    _details = db.Column("details_json", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now)
    # Hunt-graph v5 typed/temporal columns (migration _migration_graph_kg_v5). All nullable so rows
    # written before v5 stay valid: NULL valid_at/invalid_at/expired_at means "always live".
    valid_at = db.Column(db.DateTime, nullable=True)       # world time the fact began to hold
    invalid_at = db.Column(db.DateTime, nullable=True)     # world time it stopped holding
    expired_at = db.Column(db.DateTime, nullable=True)     # system time we retired it
    confidence_score = db.Column(db.Float, nullable=True)  # calibrated 0..1 (legacy rows: NULL)
    _props = db.Column("props_json", db.Text, nullable=False, default="{}")  # registry-declared props only

    details = property(lambda self: _load_json(self._details, {}),
                       lambda self, value: setattr(self, "_details", _dump_json(value, {})))
    props = property(lambda self: _load_json(self._props, {}),
                     lambda self, value: setattr(self, "_props", _dump_json(value, {})))

    def to_dict(self):
        """Serialise the edge. Every pre-v5 key is kept; v5 adds the typed-fact view.

        `fact` is rendered at read time from props + ref display names so it can never be stale;
        `confidence` is the numeric score (None for legacy rows not yet rebuilt under v5).
        """
        from .services.graph_ontology import canonical_predicate, render_fact
        details, props = self.details, self.props
        iso = lambda value: value.isoformat() if value else None  # noqa: E731
        return {"id": self.id, "program_id": self.program_id, "source_ref": self.source_ref,
                "relation": self.relation, "target_ref": self.target_ref,
                "assertion": self.assertion, "evidence_ref": self.evidence_ref,
                "details": details,
                "created_at": iso(self.created_at),
                "predicate": canonical_predicate(self.relation) or self.relation,
                "derivation": details.get("derivation") or self.assertion,
                "props": props, "confidence": self.confidence_score,
                "valid_at": iso(self.valid_at), "invalid_at": iso(self.invalid_at),
                "expired_at": iso(self.expired_at),
                "fact": render_fact(self.relation, self.source_ref, self.target_ref, props)}


class HuntLearningEvent(db.Model):
    """Attributed human, agent, or tool feedback used to improve future hunt work."""
    __tablename__ = "hunt_learning_events"

    id = db.Column(db.String(40), primary_key=True, default=lambda: f"hle_{uuid.uuid4().hex}")
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    event_type = db.Column(db.String(40), nullable=False)
    actor_type = db.Column(db.String(20), nullable=False)
    actor = db.Column(db.String(100), nullable=False)
    subject_ref = db.Column(db.String(200), nullable=True)
    subject_label = db.Column(db.String(300), nullable=False, default="")
    evidence_ref = db.Column(db.String(200), nullable=True)
    rationale = db.Column(db.Text, nullable=False, default="")
    outcome = db.Column(db.String(40), nullable=False, default="")
    _details = db.Column("details_json", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now)

    details = property(lambda self: _load_json(self._details, {}),
                       lambda self, value: setattr(self, "_details", _dump_json(value, {})))

    def to_dict(self):
        return {"id": self.id, "program_id": self.program_id, "event_type": self.event_type,
                "actor_type": self.actor_type, "actor": self.actor, "subject_ref": self.subject_ref,
                "subject_label": self.subject_label, "evidence_ref": self.evidence_ref,
                "rationale": self.rationale, "outcome": self.outcome, "details": self.details,
                "created_at": self.created_at.isoformat() if self.created_at else None}


class AlertRule(db.Model):
    __tablename__ = "alert_rules"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=True)
    name = db.Column(db.String(200), nullable=False)
    trigger_event = db.Column(db.String(100), nullable=False)
    filter_expression = db.Column(db.Text, nullable=False, default="")
    webhook_url = db.Column(db.Text, nullable=True)
    discord_channel = db.Column(db.String(200), nullable=True)
    telegram_chat_id = db.Column(db.String(100), nullable=True)
    slack_webhook_url = db.Column(db.Text, nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    last_fired_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("alert_rules", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "name": self.name,
            "trigger_event": self.trigger_event,
            "filter_expression": self.filter_expression,
            "webhook_url": self.webhook_url,
            "discord_channel": self.discord_channel,
            "telegram_chat_id": self.telegram_chat_id,
            "slack_webhook_url": self.slack_webhook_url,
            "active": self.active,
            "last_fired_at": self.last_fired_at.isoformat() if self.last_fired_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ReportRating(db.Model):
    __tablename__ = "report_ratings"

    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.Integer, db.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False)
    stars = db.Column(db.Integer, nullable=False)  # 1 to 5
    reason = db.Column(db.Text, nullable=False)
    _tags = db.Column("tags", db.Text, nullable=False, default="[]")
    _section_ratings = db.Column("section_ratings", db.Text, nullable=False, default="{}")
    author = db.Column(db.String(64), nullable=False, default="operator")
    is_published_exemplar = db.Column(db.Boolean, nullable=False, default=False)
    published_at = db.Column(db.DateTime, nullable=True)
    published_memory_path = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    @property
    def tags(self):
        return _load_json(self._tags, [])

    @tags.setter
    def tags(self, value):
        if isinstance(value, str):
            value = [tag.strip() for tag in value.split(",") if tag.strip()]
        self._tags = _dump_json(value if isinstance(value, list) else [], [])

    @property
    def section_ratings(self):
        return _load_json(self._section_ratings, {})

    @section_ratings.setter
    def section_ratings(self, value):
        self._section_ratings = _dump_json(value if isinstance(value, dict) else {}, {})

    def to_dict(self):
        return {
            "id": self.id,
            "finding_id": self.finding_id,
            "stars": self.stars,
            "reason": self.reason,
            "tags": self.tags,
            "section_ratings": self.section_ratings,
            "author": self.author,
            "is_published_exemplar": self.is_published_exemplar,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "published_memory_path": self.published_memory_path,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
