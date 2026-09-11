from datetime import datetime, timezone
import json
import zlib

from . import db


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

AGENTS = [
    "gemini-cli",
    "claude-code",
    "claude",
    "codex",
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
    "Synack",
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
# (is the signal real?). Drives work-queue ordering so the autonomous loop
# tests the most promising surface first. See
# documentations/system/06-goals-and-prompts.md.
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
    program_url = db.Column(db.String(500), nullable=True)
    logo_url = db.Column(db.String(500), nullable=True)
    scope_in = db.Column(db.Text, nullable=False, default="")
    scope_out = db.Column(db.Text, nullable=False, default="")
    auth_egress = db.Column(db.Text, nullable=False, default="")
    notes = db.Column(db.Text, nullable=False, default="")
    field = db.Column(db.String(20), nullable=False, default="web")
    summary = db.Column(db.Text, nullable=False, default="")
    auto_brief = db.Column(db.Text, nullable=False, default="")
    _tech_stack = db.Column("tech_stack", db.Text, nullable=False, default="[]")
    # Off by default: creating accounts on a target can violate its ToS/scope.
    # Operator flips this on per-program before agents self-provision identities.
    self_registration_allowed = db.Column(db.Boolean, nullable=False, default=False)
    # Default autonomous-hunt config, set on the program settings page. The
    # console reads these when starting/resuming instead of picking per-run.
    agent_backend = db.Column(db.String(20), nullable=False, default="claude")
    agent_budget_usd = db.Column(db.Float, nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    @property
    def tech_stack(self):
        return _load_json(self._tech_stack, [])

    @tech_stack.setter
    def tech_stack(self, value):
        if value is None:
            value = []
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

    def stats(self):
        sev = {s: 0 for s in SEVERITIES}
        sta = {s: 0 for s in STATUSES}
        for finding in self.findings:
            sev[finding.severity] = sev.get(finding.severity, 0) + 1
            sta[finding.status] = sta.get(finding.status, 0) + 1
        return {"total": len(self.findings), "by_severity": sev, "by_status": sta}

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "workspace_slug": self.workspace_slug,
            "platform": self.platform,
            "program_url": self.program_url,
            "logo_url": self.logo_url,
            "scope_in": self.scope_in,
            "scope_out": self.scope_out,
            "auth_egress": self.auth_egress,
            "notes": self.notes,
            "field": self.field,
            "summary": self.summary,
            "auto_brief": self.auto_brief,
            "tech_stack": self.tech_stack,
            "self_registration_allowed": self.self_registration_allowed,
            "agent_backend": self.agent_backend,
            "agent_budget_usd": self.agent_budget_usd,
            "active": self.active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "stats": self.stats(),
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

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "category": self.category,
            "value": self.value,
            "notes": self.notes,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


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
        return {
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


class Hypothesis(db.Model):
    __tablename__ = "hypotheses"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    observation_id = db.Column(
        db.Integer, db.ForeignKey("observations.id"), nullable=True
    )
    title = db.Column(db.String(300), nullable=False)
    weakness_hint = db.Column(db.String(200), nullable=True)
    cwe = db.Column(db.String(50), nullable=True)
    severity_hint = db.Column(db.String(20), nullable=True)
    attack_path = db.Column(db.Text, nullable=False, default="")
    impact_hypothesis = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="open")
    agent = db.Column(db.String(50), nullable=False, default="manual")
    confidence = db.Column(db.String(20), nullable=False, default="medium")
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
        return {
            "id": self.id,
            "program_id": self.program_id,
            "observation_id": self.observation_id,
            "title": self.title,
            "weakness_hint": self.weakness_hint,
            "cwe": self.cwe,
            "severity_hint": self.severity_hint,
            "attack_path": self.attack_path,
            "impact_hypothesis": self.impact_hypothesis,
            "status": self.status,
            "agent": self.agent,
            "confidence": self.confidence,
            "claimed_by": self.claimed_by,
            "claimed_at": self.claimed_at.isoformat() if self.claimed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Finding(db.Model):
    __tablename__ = "findings"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=True)
    hypothesis_id = db.Column(
        db.Integer, db.ForeignKey("hypotheses.id"), nullable=True
    )
    title = db.Column(db.String(300), nullable=False)
    target = db.Column(db.String(300), nullable=False)
    platform = db.Column(db.String(100), nullable=False, default="private")
    field = db.Column(db.String(20), nullable=False, default="web")
    severity = db.Column(db.String(20), nullable=False, default="medium")
    status = db.Column(db.String(20), nullable=False, default="discovered")
    agent = db.Column(db.String(50), nullable=False, default="manual")
    cwe = db.Column(db.String(50), nullable=True)
    cvss = db.Column(db.Float, nullable=True)
    confidence = db.Column(db.String(20), nullable=False, default="high")
    description = db.Column(db.Text, nullable=False, default="")
    poc = db.Column(db.Text, nullable=False, default="")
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
        return {
            "id": self.id,
            "program_id": self.program_id,
            "hypothesis_id": self.hypothesis_id,
            "title": self.title,
            "target": self.target,
            "platform": self.platform,
            "field": self.field,
            "severity": self.severity,
            "status": self.status,
            "agent": self.agent,
            "cwe": self.cwe,
            "cvss": self.cvss,
            "confidence": self.confidence,
            "description": self.description,
            "poc": self.poc,
            "tags": self.tags,
            "related_finding_ids": self.related_finding_ids,
            "claimed_by": self.claimed_by,
            "claimed_at": self.claimed_at.isoformat() if self.claimed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "notes": [note.to_dict() for note in self.notes],
        }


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
    deprecated_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    program = db.relationship("Program", backref=db.backref("assets", lazy=True, cascade="all, delete-orphan"))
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
    uploaded_at = db.Column(db.DateTime, default=_now)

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
    status = db.Column(db.String(20), nullable=False, default="active")
    captured_by = db.Column(db.String(100), nullable=True)
    source = db.Column(db.String(50), nullable=False, default="har_import")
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
        return result


# Lifecycle of a self-managed target account:
#   email_ready  disposable inbox provisioned, not yet used on the target
#   registered   signup submitted, awaiting email/OTP verification
#   verified     email/OTP confirmed, credentials work
#   active       usable for hunting (session captured via bb_save_session)
#   expired      inbox/session no longer valid, re-verify before use
#   burned       account locked/banned/rate-limited — do not reuse
IDENTITY_STATUSES = ["email_ready", "registered", "verified", "active", "expired", "burned"]
IDENTITY_PROVIDERS = ["mailtm", "mailgw", "manual"]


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


class ReconJob(db.Model):
    """One row per 'Restart Automatic Scripts' run — tracks the background
    subfinder/gau pipeline triggered from the program Danger Zone. Only one
    running job per program is allowed at a time (enforced in the route,
    not here)."""

    __tablename__ = "recon_jobs"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    status = db.Column(db.String(30), nullable=False, default="running")
    triggered_by = db.Column(db.String(100), nullable=True)
    summary = db.Column(db.Text, nullable=False, default="")
    error = db.Column(db.Text, nullable=True)
    started_at = db.Column(db.DateTime, default=_now)
    finished_at = db.Column(db.DateTime, nullable=True)

    program = db.relationship("Program", backref=db.backref("recon_jobs", lazy=True, cascade="all, delete-orphan"))

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "status": self.status,
            "triggered_by": self.triggered_by,
            "summary": self.summary,
            "error": self.error,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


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
    created_at = db.Column(db.DateTime, default=_now)

    finding = db.relationship("Finding", backref=db.backref("report_drafts", lazy=True, cascade="all, delete-orphan",
                                                            order_by="ReportDraft.version.desc()"))

    def to_dict(self):
        return {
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
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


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


AGENT_SESSION_STATUSES = ["idle", "running", "stopped", "error"]
AGENT_BACKENDS = ["claude", "codex", "opencode"]


class AgentSession(db.Model):
    """One autonomous-worker session per program. Stores the backend's
    resumable session/thread id so a run resumes after a process restart, plus
    running cost/token/status for the console. `last_seq` is the per-program
    monotonic activity cursor (single-writer path — see
    documentations/system/07-sdk-harness.md)."""

    __tablename__ = "agent_sessions"

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False, unique=True)
    backend = db.Column(db.String(20), nullable=False, default="claude")
    provider_session_id = db.Column(db.String(200), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="idle")
    model = db.Column(db.String(100), nullable=True)
    total_cost_usd = db.Column(db.Float, nullable=False, default=0.0)
    total_tokens = db.Column(db.Integer, nullable=False, default=0)
    last_result_key = db.Column(db.String(100), nullable=True)
    last_seq = db.Column(db.Integer, nullable=False, default=0)
    started_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=_now)
    updated_at = db.Column(db.DateTime, default=_now, onupdate=_now)

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "backend": self.backend,
            "provider_session_id": self.provider_session_id,
            "status": self.status,
            "model": self.model,
            "total_cost_usd": self.total_cost_usd,
            "total_tokens": self.total_tokens,
            "last_seq": self.last_seq,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class RuntimeEvent(db.Model):
    """One ordered, replayable activity event for a program's worker. `seq` is
    per-program monotonic so the console (SSE) can resume with ?after=<seq>
    without gaps or duplicates. Payload must be secret-free (redacted on write)."""

    __tablename__ = "runtime_events"
    __table_args__ = (
        db.UniqueConstraint("program_id", "seq", name="uq_runtime_events_program_seq"),
        db.Index("ix_runtime_events_program_seq", "program_id", "seq"),
    )

    id = db.Column(db.Integer, primary_key=True)
    program_id = db.Column(db.Integer, db.ForeignKey("programs.id"), nullable=False)
    agent_session_id = db.Column(db.Integer, db.ForeignKey("agent_sessions.id"), nullable=True)
    seq = db.Column(db.Integer, nullable=False)
    type = db.Column(db.String(40), nullable=False)
    subtype = db.Column(db.String(40), nullable=True)
    _payload = db.Column("payload", db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=_now)

    @property
    def payload(self):
        return _load_json(self._payload, {})

    @payload.setter
    def payload(self, value):
        self._payload = _dump_json(value, {})

    def to_dict(self):
        return {
            "id": self.id,
            "program_id": self.program_id,
            "agent_session_id": self.agent_session_id,
            "seq": self.seq,
            "type": self.type,
            "subtype": self.subtype,
            "payload": self.payload,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
