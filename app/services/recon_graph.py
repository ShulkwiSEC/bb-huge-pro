"""Recon knowledge graph: typed nodes + directed edges anchored at the program root.

Derived index, rebuilt idempotently from the workspace `recon/` files and the
portal DB (assets, recon entries, endpoints, observations, hypotheses, findings).
Stored in the existing TargetEntity / TargetRelationship tables; mirrored to
`recon/GRAPH.generated.{jsonl,md}` for agents that only have a shell.

Edge direction is always parent -> child (away from the root), so `lineage()` is a
walk over *incoming* edges and every node has at least one path back to
`program:<slug>`. Refs are `<kind>:<key>`.

Scale ceiling: historical URLs (100k+) and bulk portal endpoints are NOT nodes; they are
counted on the host node (url_count/endpoint_count + a sample). Everything else is one node per natural key.
"""

from __future__ import annotations

import hashlib
import json
import re
import csv
import threading
from collections import deque, OrderedDict
from datetime import timezone
from pathlib import Path
from urllib.parse import urlsplit

from app import db
from app.models import (Artifact, Asset, AuthSession, Endpoint, Finding, Hypothesis,
                        HuntLearningEvent, Identity, PipelineJob, Program, ProgramWebhook, ReconEntry,
                        TargetEntity, TargetRelationship, WebhookCallback, Observation)
from app.workspaces import _atomic_write, ensure_program_workspace

HOST_RE = re.compile(r"^[a-z0-9_-]+(\.[a-z0-9_-]+)+$")
HOST_IN_TEXT = re.compile(r"[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9_-]+)*\.[a-z]{2,}")
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,}", re.I)
SECRET_ASSIGNMENT_RE = re.compile(r"(?i)\b(password|passwd|token|secret|api[_-]?key|authorization|cookie|session|credential|private[_-]?key|email|phone)\b(\s*[:=]\s*)[^\s,;&]+")
SECRET_QUERY_RE = re.compile(r"(?i)([?&](?:token|secret|password|pass|key|auth|signature|sig|session|credential|email|phone|mobile|access[_-]?token|refresh[_-]?token)=)[^&#]*")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[^\s,;]+")
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
URL_SAMPLE = 25
MAX_GENERIC_FILE_BYTES = 5 * 1024 * 1024
GRAPH_SCHEMA_VERSION = 4
CVE_CAP = 10  # top CVEs (by score) linked per host; the rest are only counted (cve_total)
DERIVED = ("observed", "inferred", "structural")  # manual assertions survive a rebuild
LEARNING_EVENT_TYPES = {"skill_recall", "knowledge_recall", "relation_review", "next_action", "action_outcome",
                        "observation_review", "hypothesis_outcome", "learning_feedback"}
LEARNING_OUTCOMES = {"used", "not_used", "helpful", "not_helpful", "correct", "incorrect", "corrected",
                     "confirmed", "inconclusive", "completed", "blocked", "false_positive", "recommended"}


def _ref(kind: str, key: str) -> str:
    key = str(key)
    if len(kind) + len(key) + 1 > 190:
        key = key[:150] + "~" + hashlib.sha1(key.encode()).hexdigest()[:8]
    return f"{kind}:{key}"


def graph_entity_dict(entity: TargetEntity) -> dict:
    data = entity.to_dict()
    data["ref"] = _ref(entity.kind, entity.canonical_key)
    return data


def norm_host(value) -> str | None:
    """'https://*.A.com:443/x' -> 'a.com'; None when it is not host-shaped."""
    v = str(value or "").strip().lower()
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split("?")[0]
    v = re.sub(r":\d+$", "", v).lstrip("*.")
    return v if HOST_RE.match(v) else None


def _safe_text(value):
    value = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(value))
    value = re.sub(r"(?i)(https?://)[^/@\s]+:[^/@\s]+@", r"\1[redacted]@", value)
    value = EMAIL_RE.sub("[redacted-email]", value)
    value = BEARER_RE.sub("Bearer [redacted]", value)
    value = JWT_RE.sub("[redacted-token]", value)
    value = SECRET_ASSIGNMENT_RE.sub(r"\1\2[redacted]", value)
    return SECRET_QUERY_RE.sub(r"\1[redacted]", value)


def create_learning_event(program: Program, data: dict, actor_type: str):
    """Persist attributed feedback; references must already belong to this program."""
    event_type = str(data.get("event_type") or "").strip()
    outcome = str(data.get("outcome") or "").strip()
    actor = _safe_text(str(data.get("actor") or ("agent" if actor_type == "agent" else "")).strip())[:100]
    rationale = _safe_text(re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", str(data.get("rationale") or "").strip()))[:4000]
    if event_type not in LEARNING_EVENT_TYPES or actor_type not in {"human", "agent", "tool"}:
        raise ValueError("unsupported learning event or actor type")
    if outcome not in LEARNING_OUTCOMES:
        raise ValueError("unsupported learning outcome")
    if not actor or not rationale:
        raise ValueError("actor and rationale are required")
    subject_ref = str(data.get("subject_ref") or "").strip()[:200] or None
    evidence_ref = str(data.get("evidence_ref") or "").strip()[:200] or None
    subject_label = _safe_text(str(data.get("subject_label") or "").strip())[:300]
    if subject_ref:
        if subject_ref.startswith("relationship:"):
            subject = TargetRelationship.query.filter_by(
                id=subject_ref.partition(":")[2], program_id=program.id).first()
            exists = bool(subject)
            if subject and not subject_label:
                subject_label = f"{subject.source_ref} —{subject.relation}→ {subject.target_ref}"
        else:
            kind, sep, key = subject_ref.partition(":")
            subject = TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first() if sep else None
            exists = bool(subject)
            if kind == "next_action" and not exists:
                subject = HuntLearningEvent.query.filter_by(
                    id=key, program_id=program.id, event_type="next_action").first()
                exists = bool(subject)
            if subject and not subject_label:
                subject_label = subject.label if isinstance(subject, TargetEntity) else subject.details.get("action", "Next action")
        if not exists:
            raise ValueError("subject reference does not exist in this program graph")
    if event_type == "relation_review" and not str(subject_ref or "").startswith("relationship:"):
        raise ValueError("relation review requires a relationship selected from this program graph")
    if event_type == "relation_review" and outcome not in {"correct", "incorrect", "corrected", "inconclusive"}:
        raise ValueError("relation review outcome must be correct, incorrect, corrected, or inconclusive")
    if event_type == "relation_review" and outcome in {"correct", "incorrect", "corrected"} and not (
        evidence_ref and (evidence_ref.startswith("recon/") or ":" in evidence_ref)
    ):
        raise ValueError("a decisive relationship review must cite a program source or graph node")
    if event_type == "next_action" and not str(data.get("action") or "").strip():
        raise ValueError("next_action requires a concrete action description")
    if event_type == "next_action" and outcome != "recommended":
        raise ValueError("next_action outcome must be recommended; record execution with action_outcome")
    if event_type == "action_outcome" and not str(subject_ref or "").startswith("next_action:"):
        raise ValueError("action_outcome must reference a next_action node")
    corrected = None
    if outcome == "corrected":
        source_ref = str(data.get("corrected_source_ref") or "").strip()[:200]
        relation = str(data.get("corrected_relation") or "").strip().lower()
        target_ref = str(data.get("corrected_target_ref") or "").strip()[:200]
        def graph_ref_exists(ref):
            kind, sep, key = ref.partition(":")
            return bool(sep and TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first())
        if not graph_ref_exists(source_ref) or not graph_ref_exists(target_ref) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", relation):
            raise ValueError("a correction needs valid source and target nodes and a relation name")
        if subject_ref and subject_ref.startswith("relationship:"):
            original = TargetRelationship.query.filter_by(id=subject_ref.partition(":")[2], program_id=program.id).first()
            if original and (source_ref, relation, target_ref) == (original.source_ref, original.relation, original.target_ref):
                raise ValueError("the correction matches the original relationship; use outcome 'correct'")
        if TargetRelationship.query.filter_by(program_id=program.id, source_ref=source_ref,
                                               relation=relation, target_ref=target_ref).first():
            raise ValueError("the corrected relationship already exists in this program graph")
        corrected = (source_ref, relation, target_ref)
    if evidence_ref and evidence_ref.startswith("recon/"):
        source_path = evidence_ref[6:].split(":", 1)[0].split("#", 1)[0]
        recon = ensure_program_workspace(program) / "recon"
        try:
            resolved = (recon / source_path).resolve(strict=True)
            resolved.relative_to(recon.resolve())
            if not resolved.is_file():
                raise ValueError
        except (OSError, ValueError):
            raise ValueError("evidence path does not exist in this program's recon workspace") from None
    elif evidence_ref and ":" in evidence_ref:
        kind, _, key = evidence_ref.partition(":")
        exists = bool(TargetEntity.query.filter_by(program_id=program.id, kind=kind, canonical_key=key).first())
        if kind == "portal":
            parts = evidence_ref.split(":")
            if len(parts) >= 3:
                source_kind, row_id = parts[1], parts[2]
                models = {"asset": Asset, "observation": Observation, "hypothesis": Hypothesis,
                          "finding": Finding, "artifact": Artifact, "identity": Identity,
                          "auth_session": AuthSession, "webhook": ProgramWebhook,
                          "recon_entry": ReconEntry, "pipeline_job": PipelineJob}
                model = models.get(source_kind)
                if source_kind == "endpoint" and row_id.isdigit():
                    exists = bool(Endpoint.query.join(Asset).filter(Endpoint.id == int(row_id), Asset.program_id == program.id).first())
                elif source_kind == "webhook_callback" and row_id.isdigit():
                    exists = bool(WebhookCallback.query.join(ProgramWebhook).filter(
                        WebhookCallback.id == int(row_id), ProgramWebhook.program_id == program.id).first())
                elif model and row_id.isdigit():
                    exists = bool(model.query.filter_by(id=int(row_id), program_id=program.id).first())
        if not exists:
            raise ValueError("evidence reference does not exist in this program")
    details = {}
    for key in ("skill_ref", "next_action_status", "review_status", "consumer", "run_ref", "owner", "action"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            details[key] = _safe_text(value.strip())[:1000 if key == "action" else 300]
    if details.get("owner") not in (None, "human", "agent", "tool"):
        raise ValueError("owner must be human, agent, or tool")
    if details.get("next_action_status") not in (None, "recommended", "queued", "started", "completed", "blocked", "skipped"):
        raise ValueError("unsupported next-action status")
    if corrected:
        details.update(corrected_source_ref=corrected[0], corrected_relation=corrected[1],
                       corrected_target_ref=corrected[2])
    event = HuntLearningEvent(program_id=program.id, event_type=event_type, actor_type=actor_type,
                              actor=actor, subject_ref=subject_ref, subject_label=subject_label,
                              evidence_ref=evidence_ref, rationale=rationale, outcome=outcome,
                              details=details)
    db.session.add(event)
    db.session.flush()
    if event_type == "next_action":
        details["action_ref"] = _ref("next_action", event.id)
        event.details = details
    if corrected:
        source_ref, relation, target_ref = corrected
        db.session.add(TargetRelationship(
            program_id=program.id, source_ref=source_ref, relation=relation, target_ref=target_ref,
            assertion="human", evidence_ref=f"learning_event:{event.id}",
            details={"derivation": "human", "review_status": "confirmed_by_human",
                     "reason": rationale, "producer": actor, "review_event": event.id},
        ))
    db.session.commit()
    return event


class _Graph:
    def __init__(self, program: Program):
        self.slug = program.workspace_slug or str(program.id)
        self.root = _ref("program", self.slug)
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}
        self.node(self.root, "program", self.slug, program.name, "observed", "program",
                  graph_schema_version=GRAPH_SCHEMA_VERSION)

    def node(self, ref, kind, key, label, assertion="observed", source="", **meta):
        ref, key, label, source = _safe_text(ref), _safe_text(key), _safe_text(label), _safe_text(source)
        meta = {k: _safe_record(v) if isinstance(v, (str, list, dict)) else v for k, v in meta.items()}
        cur = self.nodes.get(ref)
        if cur:
            cur["metadata"].update({k: v for k, v in meta.items() if v not in (None, "", [], {})})
            cur["sources"].add(source)
            return ref
        self.nodes[ref] = {"ref": ref, "kind": kind, "key": str(key)[:190], "label": str(label)[:300],
                           "assertion": assertion, "sources": {source},
                           "metadata": {k: v for k, v in meta.items() if v not in (None, "", [], {})}}
        return ref

    def edge(self, src, rel, dst, assertion="observed", evidence=None, **details):
        if src != dst:
            evidence = _safe_text(evidence) if evidence else None
            review = {"observed": "supported", "inferred": "needs_review", "structural": "structural"}.get(assertion, "unreviewed")
            reason = _safe_text(details.pop("reason", "Navigation membership only" if assertion == "structural" else f"Derived from {evidence}" if evidence else "Generated from source records"))
            edge_details = {
                "derivation": assertion, "review_status": review,
                "confidence": details.pop("confidence", "low" if assertion == "inferred" else None),
                "reason": reason,
                "evidence_refs": [evidence] if evidence else [],
                "reasons": [reason] if reason else [],
                **{k: _safe_record(v) if isinstance(v, (str, list, dict)) else v for k, v in details.items() if v not in (None, "", [], {})},
            }
            key = (src, rel, dst)
            existing = self.edges.get(key)
            if existing is None:
                self.edges[key] = {
                "assertion": assertion, "evidence_ref": evidence,
                "details": edge_details,
                }
                return
            current = existing["details"]
            if evidence and evidence not in current.setdefault("evidence_refs", []):
                current["evidence_refs"].append(evidence)
            if reason and reason not in current.setdefault("reasons", []):
                current["reasons"].append(reason)
            for name, value in edge_details.items():
                if name not in {"evidence_refs", "reasons", "derivation", "review_status", "confidence", "reason"} and value not in (None, "", [], {}):
                    current.setdefault(name, value)
            rank = {"structural": 0, "inferred": 1, "observed": 2}
            if rank.get(assertion, 0) > rank.get(existing["assertion"], 0):
                existing.update(assertion=assertion, evidence_ref=evidence)
                current.update(derivation=assertion, review_status=review,
                               confidence=edge_details["confidence"], reason=reason)

    def host(self, name, source, **meta):
        return self.node(_ref("host", name), "host", name, name, "observed", source, **meta)

    def link_hosts(self):
        """Attach each host to its nearest known ancestor host, else the root."""
        hosts = {n["key"] for n in self.nodes.values() if n["kind"] == "host"}
        for name in hosts:
            parts = name.split(".")
            parent = next((".".join(parts[i:]) for i in range(1, len(parts) - 1) if ".".join(parts[i:]) in hosts), None)
            self.edge(_ref("host", parent) if parent else self.root, "contains", _ref("host", name), "structural")

    def prioritize(self):
        """Score every host so agents work the most promising assets first: hot >= 8, warm >= 4, else cold."""
        kids: dict[str, list] = {}
        for (src, rel, dst) in self.edges:
            kids.setdefault(src, []).append((rel, dst))
        for ref, n in self.nodes.items():
            if n["kind"] != "host":
                continue
            m, out = n["metadata"], kids.get(ref, [])
            cves = [self.nodes[d]["metadata"].get("score") or 0 for r, d in out if r == "affected_by" and d.startswith("cve:")]
            ports = [d for r, d in out if r == "exposes" and not d.endswith((":80", ":443"))]
            score = (3 * bool(m.get("live")) + 3 * ("interesting-name" in str(m.get("flags")))
                     + (3 if max(cves, default=0) >= 9 else 2 if max(cves, default=0) >= 7 else 0) + min(len(ports), 3)
                     + 2 * bool(re.search(r"(^|[.-])(staging|stage|dev|test|qa|uat|admin|internal|api|sso|auth|vpn|jenkins|git)([.-]|$)", n["key"]))
                     + 2 * any(r == "has_observation" for r, _ in out) + 4 * any(r in ("targeted_by", "confirmed_by") for r, _ in out) + 4 * any(r == "takeover_candidate" for r, _ in out)
                     + 2 * (m.get("status") in (401, 403)) - 3 * (m.get("live") is False))
            n["metadata"] = {"tier": "hot" if score >= 8 else "warm" if score >= 4 else "cold", "tier_score": score, **m}

    def orphans_to_root(self):
        has_in = {d for (_s, _r, d) in self.edges}
        for ref, n in self.nodes.items():
            if ref != self.root and ref not in has_in:
                self.edge(self.root, "contains", ref, "structural")


def _jsonl(path: Path):
    if path.is_file():
        with path.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def _lines(path: Path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and not line.startswith("#"):
                yield line.strip()


SENSITIVE_FIELD = re.compile(r"(?i)(?:pass(?:word)?|token|secret|api.?key|authorization|cookie|credential|session|private.?key|email|phone|request.?body|response.?body|payload|^body$|^value$)")


def _safe_record(value, depth=0):
    if depth > 3:
        return "[nested data omitted]"
    if isinstance(value, dict):
        safe, redacted = {}, []
        for key, item in list(value.items())[:32]:
            name = str(key)[:80]
            if SENSITIVE_FIELD.search(name):
                redacted.append(name)
            else:
                safe[name] = _safe_record(item, depth + 1)
        if redacted:
            safe["redacted_fields"] = redacted[:20]
        return safe
    if isinstance(value, list):
        safe = [_safe_record(item, depth + 1) for item in value[:20]]
        if len(value) > 20:
            safe.append(f"[{len(value) - 20} additional values omitted]")
        return safe
    if isinstance(value, str):
        return _safe_text(value)[:300]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _safe_text(value)[:300]


def _bounded_safe_record(value):
    data = _safe_record(value)
    while len(json.dumps(data, ensure_ascii=True, default=str)) > 2000 and isinstance(data, dict) and data:
        data.pop("_truncated", None)
        data.pop(next(reversed(data)))
        data["_truncated"] = True
    return data


def _record_node(g: _Graph, relative: str, index: int, row: dict, source_line=None):
    raw = json.dumps({str(k): v for k, v in row.items()}, sort_keys=True, ensure_ascii=True, default=str)
    key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
    data = _bounded_safe_record(row)
    preferred = next((data.get(name) for name in ("host", "hostname", "identifier", "domain", "url", "path", "ip", "cve")
                      if isinstance(data.get(name), (str, int)) and str(data.get(name))), "record")
    label = _safe_text(f"{relative}:{source_line or f'#record={index}'} · {preferred}")[:300]
    location = f"recon/{relative}:{source_line}" if source_line else f"recon/{relative}#record={index}"
    ref = g.node(_ref("recon_record", key), "recon_record", key, label, "observed", relative,
                 source_file=relative, record_index=index, source_line=source_line,
                 source_index=index if source_line is None else None,
                 record_fields=sorted(str(k)[:80] for k in row)[:32],
                 record_data=data)
    host_value = next((row.get(name) for name in ("host", "hostname", "identifier", "domain") if row.get(name)), None)
    if host := norm_host(host_value):
        g.edge(ref, "documents_host", g.host(host, relative), evidence=location,
               reason="Structured recon record contains an explicit host field")
    elif isinstance(row.get("url"), str):
        try:
            host = norm_host(urlsplit(row["url"]).hostname)
        except ValueError:
            host = None
        if host:
            g.edge(ref, "url_host", g.host(host, relative), evidence=location,
                   reason="Host parsed from the record's URL field")


def _record_text_node(g: _Graph, relative: str, index: int, value: str):
    safe = _safe_text(value.strip())[:500]
    if not safe:
        return
    key = hashlib.sha1(f"{relative}:{index}:{value}".encode()).hexdigest()
    ref = g.node(_ref("recon_record", key), "recon_record", key,
                 f"{relative}:{index} · {safe[:180]}", "observed", relative,
                 source_file=relative, record_index=index, source_line=index, record_data={"text": safe})
    for host in dict.fromkeys(norm_host(item) for item in HOST_IN_TEXT.findall(safe.lower())):
        if host:
            g.edge(ref, "mentions_host", g.host(host, relative), "inferred",
                   evidence=f"recon/{relative}:{index}",
                   reason="Hostname pattern matched in unstructured recon text", confidence="low")


def _ingest_generic_json_records(g: _Graph, recon: Path):
    record_counts = {}
    specialized = {
        "discovery/subdomains.jsonl", "liveness/live_hosts.jsonl", "dossier.json",
        "historical/urls.jsonl", "js_miner/endpoints.jsonl", "js_miner/secrets.jsonl",
    }
    for path in sorted(recon.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(recon).as_posix()
        suffix = path.suffix.lower()
        if relative in specialized or relative.startswith("portal-") or path.name.startswith("GRAPH.") or ".generated." in path.name:
            continue
        if path.stat().st_size > MAX_GENERIC_FILE_BYTES:
            continue  # shortcut: large unstructured files stay source artifacts; add paged row nodes when opened in the portal.
        if suffix in {".jsonl", ".ndjson"}:
            count = 0
            with path.open(encoding="utf-8", errors="replace") as source:
                for line_number, line in enumerate(source, 1):
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(row, dict):
                        _record_node(g, relative, line_number, row, source_line=line_number)
                        count += 1
            record_counts[relative] = count
            continue
        if suffix == ".json":
            try:
                payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            except (OSError, json.JSONDecodeError):
                continue
            entries = payload if isinstance(payload, list) else [payload]
            count = 0
            for index, row in enumerate(entries, 1):
                if isinstance(row, dict):
                    _record_node(g, relative, index, row)
                    count += 1
            record_counts[relative] = count
        elif suffix in {".csv", ".tsv"}:
            count = 0
            with path.open(encoding="utf-8", errors="replace", newline="") as source:
                rows = csv.DictReader(source, delimiter="\t" if suffix == ".tsv" else ",")
                for index, row in enumerate(rows, 1):
                    _record_node(g, relative, index, row, source_line=rows.line_num)
                    count += 1
            record_counts[relative] = count
        elif suffix in {".txt", ".md", ".headers", ".hdr", ".meta", ".status", ".err"}:
            if relative.startswith("historical/") or relative.startswith("js/") and path.name in {"js.txt", "inline_scripts.txt", "inline_unescaped.txt"} or relative.startswith("takeover_evidence/") and ".body." in path.name:
                continue
            count = 0
            with path.open(encoding="utf-8", errors="replace") as source:
                for index, line in enumerate(source, 1):
                    if not line.strip():
                        continue
                    _record_text_node(g, relative, index, line)
                    count += 1
            record_counts[relative] = count
    return record_counts


def _ingest_files(g: _Graph, recon: Path):
    for row in _jsonl(recon / "discovery/subdomains.jsonl"):
        if h := norm_host(row.get("value")):
            g.host(h, "discovery", discovered_by=row.get("sources"))
    for row in _jsonl(recon / "liveness/live_hosts.jsonl"):
        if not (h := norm_host(row.get("identifier"))):
            continue
        hr = g.host(h, "liveness", live=row.get("live"), checked_at=row.get("checked_at"), flags=row.get("flags"))
        for ip in row.get("ips") or []:
            g.edge(hr, "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "liveness"))
        for c in row.get("cname") or []:
            if ch := norm_host(c):
                g.edge(hr, "cname_to", g.node(_ref("host", ch), "host", ch, ch, "observed", "liveness"))
        for t in row.get("tech") or []:
            g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "liveness"))
    # dossier.json: list of per-host dossiers (ports, cves, tls)
    dossier = recon / "dossier.json"
    try:
        entries = json.loads(dossier.read_text(encoding="utf-8")) if dossier.is_file() else []
    except json.JSONDecodeError:
        entries = []
    for d in entries if isinstance(entries, list) else []:
        if not (h := norm_host(d.get("host"))):
            continue
        hr = g.host(h, "dossier", status=d.get("status"), title=d.get("title"), server=d.get("server"), flags=",".join(d.get("flags") or []), live=d.get("live"),
                    tls_issuer=(d.get("tls") or {}).get("issuer"), tls_expired=(d.get("tls") or {}).get("expired"))
        for ip in d.get("ips") or []:
            g.edge(hr, "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "dossier"))
        for t in d.get("tech") or []:
            g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "dossier"))
        for p in d.get("ports") or []:
            g.edge(hr, "exposes", g.node(_ref("port", f"{h}:{p['port']}"), "port", f"{h}:{p['port']}", f"{h}:{p['port']}", "observed", "dossier",
                                          web=p.get("web")))
        cves = sorted(d.get("cves") or [], key=lambda c: -(c.get("score") or 0) if isinstance(c, dict) else 0)
        g.nodes[hr]["metadata"]["cve_total"] = len(cves)
        for cve in cves[:CVE_CAP]:  # full list stays in dossier.json
            cid = (cve if isinstance(cve, str) else cve.get("cve") or cve.get("id") or "").upper()
            if CVE_RE.fullmatch(cid):
                m = {} if isinstance(cve, str) else {k: cve.get(k) for k in ("severity", "score", "product", "version", "cwe", "verified", "poc_url", "nvd_url")}
                g.edge(hr, "affected_by", g.node(_ref("cve", cid), "cve", cid, cid, "inferred", "dossier", **m), "inferred")
    for path in sorted((recon / "exposure").glob("takeover_candidates*.jsonl")):
        for row in _jsonl(path):
            if h := norm_host(row.get("hostname")):
                t = g.node(_ref("takeover", h), "takeover", h, f"takeover candidate: {h} -> {row.get('cname_target')}", "inferred", f"exposure/{path.name}",
                           target_service=row.get("target_service"), dangling=row.get("dangling"), claimability=str(row.get("claimability"))[:80], rank=row.get("rank"))
                g.edge(g.host(h, "exposure"), "takeover_candidate", t, "inferred", f"exposure/{path.name}")
    # flat text outputs
    for line in _lines(recon / "dns/resolved.txt"):
        host, _, ips = line.partition(" ")
        if h := norm_host(host):
            for ip in filter(None, re.split(r"[,\s]+", ips)):
                g.edge(g.host(h, "dns"), "resolves_to", g.node(_ref("ip", ip), "ip", ip, ip, "observed", "dns"))
    for line in _lines(recon / "ports/ports.txt"):
        host, _, port = line.rpartition(":")
        if (h := norm_host(host)) and port.isdigit():
            g.edge(g.host(h, "ports"), "exposes", g.node(_ref("port", f"{h}:{port}"), "port", f"{h}:{port}", f"{h}:{port}", "observed", "ports"))
    for line in _lines(recon / "tech/tech.txt"):
        host, _, techs = line.partition(":")
        if h := norm_host(host):
            hr = g.host(h, "tech")
            for t in (x.strip() for x in techs.split(",")):
                if t:
                    g.edge(hr, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "tech"))
    for rel_file in ("vulns/cves.txt", "vulns/nuclei.txt", "vulns/bypass.txt"):
        for line in _lines(recon / rel_file):
            hosts = [h for t in line.split() if (h := norm_host(t))]
            cves = CVE_RE.findall(line)
            if hosts and cves:
                for c in cves:
                    g.edge(g.host(hosts[0], "vulns"), "affected_by", g.node(_ref("cve", c.upper()), "cve", c.upper(), c.upper(), "inferred", rel_file), "inferred", rel_file)
            elif hosts:  # non-CVE lead: keep it as a node so it is traversable
                lead = g.node(_ref("vuln", hashlib.sha1(line.encode()).hexdigest()[:12]), "vuln", line[:80], line[:200], "observed", rel_file)
                g.edge(g.host(hosts[0], "vulns"), "has_lead", lead, "observed", rel_file)
    # historical URLs: aggregate only (see module docstring)
    counts: dict[str, list] = {}
    for row in _jsonl(recon / "historical/urls.jsonl"):
        if h := norm_host(row.get("identifier")):
            counts.setdefault(h, []).append(row.get("path"))
    for h, paths in counts.items():
        g.host(h, "historical", url_count=len(paths), url_sample=paths[:URL_SAMPLE])
    # js_miner: bundle -> endpoints / secrets (secret VALUES never stored)
    for row in _jsonl(recon / "js_miner/endpoints.jsonl"):
        h = norm_host(row.get("host"))
        if not h or not row.get("path"):
            continue
        hr = g.host(h, "js_miner")
        ep = g.node(_ref("endpoint", f"{row.get('method', 'GET')} {h}{row['path']}"), "endpoint", f"{h}{row['path']}", f"{row.get('method', 'GET')} {h}{row['path']}",
                    "observed", "js_miner", notes=row.get("notes"), source_file=row.get("source_file"))
        g.edge(hr, "serves", ep)
        if row.get("source_file"):
            b = g.node(_ref("js_bundle", row["source_file"]), "js_bundle", row["source_file"], row["source_file"], "observed", "js_miner")
            g.edge(hr, "hosts", b)
            g.edge(b, "references", ep)
    for row in _jsonl(recon / "js_miner/secrets.jsonl"):
        src = row.get("source_file") or row.get("bundle_url")
        if not src:
            continue
        digest = hashlib.sha256(str(row.get("value") or row.get("excerpt_redacted") or "").encode()).hexdigest()[:12]
        b = g.node(_ref("js_bundle", src), "js_bundle", src, src, "observed", "js_miner")
        g.edge(b, "leaks", g.node(_ref("secret", f"{src}#{digest}"), "secret", f"{src}#{digest}", f"{row.get('kind', 'secret')} in {src}", "observed", "js_miner",
                                   secret_kind=row.get("kind"), classification=row.get("classification"), value_sha256_12=digest))
        if bh := norm_host(src):
            g.edge(g.host(bh, "js_miner"), "hosts", b)

    actions = recon / "NEXT_ACTIONS.generated.md"
    if actions.is_file():
        for i, line in enumerate(_lines(actions), 1):
            text = re.sub(r"^[-*#\d.\s]+", "", line).strip()
            if len(text) < 12:
                continue
            key = hashlib.sha1(text.encode()).hexdigest()[:16]
            action_ref = g.node(_ref("next_action", key), "next_action", key, text[:300], "observed", "next_actions",
                                action=text[:1000], status="recommended", source_file="recon/NEXT_ACTIONS.generated.md",
                                line=i, owner="agent", origin="generated")
            hosts = dict.fromkeys(h for value in HOST_IN_TEXT.findall(text.lower()) if (h := norm_host(value)) and _ref("host", h) in g.nodes)
            for host in hosts:
                g.edge(_ref("host", host), "recommends", action_ref, "inferred", f"recon/NEXT_ACTIONS.generated.md:{i}",
                       reason="Host name appears in generated recommendation", confidence="low")
            if not hosts:
                g.edge(g.root, "contains", action_ref, "structural")

    source_record_counts = _ingest_generic_json_records(g, recon)

    generated = {"GRAPH.generated.jsonl", "GRAPH.generated.md", "GRAPH.graphify.json",
                 "RECON_INDEX.generated.md", "pipeline-status.generated.md"}
    source_nodes = {}
    collections = {}
    for node_ref, node in g.nodes.items():
        source_file = node["metadata"].get("source_file")
        if source_file:
            relative_source = str(source_file).replace("\\", "/").removeprefix("recon/")
            source_nodes.setdefault(relative_source, []).append(node_ref)
    for path in sorted(recon.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name in generated or path.name.startswith("portal-") and path.name.endswith(".generated.jsonl"):
            continue
        relative = path.relative_to(recon).as_posix()
        stat = path.stat()
        collection_path = path.parent.relative_to(recon).as_posix()
        parent_ref = g.root
        if collection_path != ".":
            parts, prefix = collection_path.split("/"), ""
            for part in parts:
                prefix = f"{prefix}/{part}" if prefix else part
                collection_ref = g.node(_ref("collection", prefix), "collection", prefix, prefix,
                                        "observed", "workspace", source_path=f"recon/{prefix}")
                collections[prefix] = collection_ref
                g.edge(parent_ref, "contains", collection_ref, "structural")
                parent_ref = collection_ref
        digest = None
        if stat.st_size <= 5 * 1024 * 1024:
            h = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(65536), b""):
                    h.update(chunk)
            digest = h.hexdigest()
        artifact_ref = g.node(_ref("source_artifact", relative), "source_artifact", relative,
                              relative, "observed", "workspace", source_path=f"recon/{relative}",
                              extension=path.suffix.lower(), size_bytes=stat.st_size,
                              modified_at=stat.st_mtime, sha256=digest,
                              record_count=source_record_counts.get(relative),
                              record_coverage="row_nodes" if relative in source_record_counts else "artifact_or_typed_nodes")
        g.edge(parent_ref, "contains", artifact_ref, "structural")
        for node_ref in source_nodes.get(relative, ()):
            g.edge(artifact_ref, "supports", node_ref, evidence=f"recon/{relative}",
                   reason="Graph node names this exact source artifact")
    for node_ref, node in list(g.nodes.items()):
        for source in node["sources"]:
            if source in {"", "portal", "program", "workspace", "learning_ledger"}:
                continue
            exact = source.removeprefix("recon/")
            source_ref = _ref("source_artifact", exact) if "/" in exact or "." in exact else None
            parent_ref = _ref("collection", exact)
            if source_ref in g.nodes:
                g.edge(source_ref, "supports", node_ref, evidence=f"recon/{exact}",
                       reason="Graph node provenance names this source")
            elif parent_ref in g.nodes:
                g.edge(parent_ref, "organizes", node_ref, "structural")

def _ingest_db(g: _Graph, program: Program):
    jobs = {}
    for job in PipelineJob.query.filter_by(program_id=program.id).all():
        if job.run_id:
            jobs[job.run_id] = _ref("pipeline_job", job.id)

    def link_pipeline(provenance, target_ref, evidence, field):
        match = re.match(r"^pipeline:([^:]+):", str(provenance or ""))
        job_ref = jobs.get(match.group(1)) if match else None
        if job_ref:
            g.edge(job_ref, "produced", target_ref, evidence=evidence,
                   reason=f"{field} explicitly records pipeline run {match.group(1)}")

    assets = {}
    for a in Asset.query.filter_by(program_id=program.id).all():
        h = norm_host(a.identifier)
        if h:
            ref = g.host(h, "portal", live=a.live, status=a.last_status_code, title=a.last_title, env=a.environment, asset_id=a.id)
        else:
            ref = g.node(_ref("asset", a.identifier), "asset", a.identifier, a.identifier, "observed", "portal", asset_id=a.id, asset_kind=a.kind)
        assets[a.id] = ref
        screenshot = a.probe.get("screenshot") if isinstance(a.probe, dict) else None
        match = re.match(r"^pipelines/([^/]+)/", str(screenshot or ""))
        if match:
            link_pipeline(f"pipeline:{match.group(1)}:asset_probe", ref,
                          f"portal:asset:{a.id}", "probe screenshot path")
        for t in json.loads(a.technologies_json or "[]"):
            g.edge(ref, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "portal"))
    for r in ReconEntry.query.filter_by(program_id=program.id).all():
        record_ref = g.node(_ref("recon_entry", r.id), "recon_entry", r.id,
                            f"{r.category}: {r.value}", "observed", "portal",
                            category=r.category, value=r.value, notes=r.notes, recon_source=r.source,
                            created_at=r.created_at)
        if r.category in ("subdomain", "domain") and (h := norm_host(r.value)):
            target_ref = g.host(h, "portal", recon_source=r.source)
        elif r.category == "ip":
            target_ref = g.node(_ref("ip", r.value), "ip", r.value, r.value, "observed", "portal")
        else:
            target_ref = g.node(_ref(r.category, r.value), r.category, r.value, r.value,
                                "observed", "portal", recon_source=r.source)
        g.edge(record_ref, "identifies", target_ref, evidence=f"portal:recon_entry:{r.id}",
               reason="Recon record explicitly supplies this category and value")
        link_pipeline(r.source, record_ref, f"portal:recon_entry:{r.id}", "source")
    endpoints, per_asset = {}, {}
    for e in Endpoint.query.join(Asset).filter(Asset.program_id == program.id).order_by(Endpoint.id).yield_per(1000):
        parent = assets.get(e.asset_id)
        if not parent:
            continue
        per_asset[parent] = per_asset.get(parent, 0) + 1
        ep = g.node(_ref("endpoint", f"{e.method} {g.nodes[parent]['key']}{e.path}"), "endpoint", f"{g.nodes[parent]['key']}{e.path}",
                    f"{e.method} {g.nodes[parent]['key']}{e.path}", "observed", "portal", status=e.status_code,
                    auth_required=e.auth_required, discovered_by=e.discovered_by, checked_at=e.checked_at)
        g.edge(parent, "serves", ep, evidence=f"portal:endpoint:{e.id}", reason="Endpoint belongs to this asset")
        link_pipeline(e.discovered_by, ep, f"portal:endpoint:{e.id}", "discovered_by")
        endpoints[e.id] = ep
    for parent, n in per_asset.items():
        g.nodes[parent]["metadata"]["endpoint_count"] = n

    def hosts_in(text):
        return [_ref("host", h) for h in dict.fromkeys(HOST_IN_TEXT.findall((text or "").lower())) if _ref("host", h) in g.nodes]

    obs = {}
    for o in Observation.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("observation", o.id), "observation", o.id, o.title, "observed", "portal", status=o.status, priority=o.priority,
                     confidence=o.confidence, category=o.category, summary=o.summary, rationale=o.rationale,
                     producer=o.agent, source_tool=o.source_tool, created_at=o.created_at)
        obs[o.id] = ref
        for h in hosts_in(f"{o.title} {o.summary}") or [g.root]:
            inferred = h != g.root
            g.edge(h, "has_observation", ref, "inferred" if inferred else "structural",
                   f"portal:observation:{o.id}:text" if inferred else None,
                   reason="Hostname mentioned in observation text" if inferred else None,
                   producer=o.agent, confidence=o.confidence)
        for c in CVE_RE.findall(f"{o.title} {o.summary}"):
            g.edge(ref, "references", g.node(_ref("cve", c.upper()), "cve", c.upper(), c.upper(), "inferred", "observation"), "inferred")
    hyps = {}
    for h in Hypothesis.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("hypothesis", h.id), "hypothesis", h.id, h.title, "observed", "portal", status=h.status,
                     cwe=h.cwe, severity_hint=h.severity_hint, attack_path=h.attack_path,
                     impact_hypothesis=h.impact_hypothesis, producer=h.agent, confidence=h.confidence, created_at=h.created_at)
        hyps[h.id] = ref
        parents = [obs[h.observation_id]] if h.observation_id in obs else []
        if h.endpoint_id in endpoints:
            parents.append(endpoints[h.endpoint_id])
        elif h.asset_id in assets:
            parents.append(assets[h.asset_id])
        for p in parents or [g.root]:
            g.edge(p, "suggests" if p in obs.values() else "targeted_by", ref,
                   evidence=f"portal:hypothesis:{h.id}", producer=h.agent,
                   reason="Explicit observation, endpoint, or asset reference on hypothesis")
    for f in Finding.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("finding", f.id), "finding", f.id, f.title, "observed", "portal", severity=f.severity, status=f.status,
                     lifecycle=f.lifecycle_state, cwe=f.cwe, report_path=f.report_path)
        parents = [hyps[f.hypothesis_id]] if f.hypothesis_id in hyps else []
        if f.endpoint_id in endpoints:
            parents.append(endpoints[f.endpoint_id])
        elif f.asset_id in assets:
            parents.append(assets[f.asset_id])
        inferred_hosts = hosts_in(f"{f.target} {f.title}")[:1] if not parents else []
        parents = parents or inferred_hosts or [g.root]
        for p in parents:
            inferred = p in inferred_hosts
            g.edge(p, "confirmed_by" if p in hyps.values() else "affected_by", ref,
                   "inferred" if inferred else "observed" if p != g.root else "structural",
                   f"portal:finding:{f.id}:text" if inferred else f"portal:finding:{f.id}" if p != g.root else None,
                   reason="Hostname mentioned in finding target/title" if inferred else "Explicit finding relationship" if p != g.root else None,
                   producer=f.agent, confidence=f.confidence)

    finding_ids = {f.id for f in Finding.query.filter_by(program_id=program.id).all()}
    for identity in Identity.query.filter_by(program_id=program.id).all():
        try:
            login_host = norm_host(urlsplit(identity.login_url or "").hostname)
        except ValueError:
            login_host = None
        identity_ref = g.node(_ref("identity", identity.id), "identity", identity.id, identity.label,
                              "observed", "portal", provider=identity.email_provider,
                              oauth_provider=identity.oauth_provider, status=identity.status,
                              created_by=identity.created_by, email_present=bool(identity.email_address),
                              creation_reason=identity.notes, login_host=login_host,
                              phone_present=bool(identity.phone), created_at=identity.created_at,
                              updated_at=identity.updated_at)
        g.edge(g.root, "contains", identity_ref, "structural")
        for session in AuthSession.query.filter_by(program_id=program.id, label=identity.label).all():
            session_ref = g.node(_ref("auth_session", session.id), "auth_session", session.id,
                                 f"{session.label} ({session.auth_type})", "observed", "portal",
                                 status=session.status, captured_by=session.captured_by, source=session.source,
                                 captured_at=session.captured_at, expires_at=session.expires_at)
            g.edge(identity_ref, "has_session", session_ref, evidence=f"portal:auth_session:{session.id}",
                   reason="Session shares the program-scoped identity label", producer=session.captured_by)

    for artifact in Artifact.query.filter_by(program_id=program.id).all():
        artifact_ref = g.node(_ref("artifact", artifact.id), "artifact", artifact.id, artifact.original_name,
                              "observed", "portal", filename=artifact.filename, media_type=artifact.media_type,
                              source_tool=artifact.source_tool, sha256=artifact.sha256, uploaded_at=artifact.uploaded_at)
        links = (("finding", artifact.finding_id), ("hypothesis", artifact.hypothesis_id), ("observation", artifact.observation_id))
        linked = False
        for kind, row_id in links:
            if row_id is not None:
                g.edge(_ref(kind, row_id), "supported_by", artifact_ref,
                       evidence=f"portal:artifact:{artifact.id}",
                       reason=f"Artifact foreign key references {kind} {row_id}", producer=artifact.source_tool)
                linked = True
        if not linked:
            g.edge(g.root, "contains", artifact_ref, "structural")

    for hook in ProgramWebhook.query.filter_by(program_id=program.id).all():
        try:
            endpoint_host = norm_host(urlsplit(hook.webhook_url or "").hostname)
        except ValueError:
            endpoint_host = None
        hook_ref = g.node(_ref("webhook", hook.id), "webhook", hook.id,
                          hook.label or f"{hook.purpose} webhook #{hook.id}", "observed", "portal",
                          purpose=hook.purpose, status=hook.status, created_by=hook.created_by,
                          callback_count=hook.callback_count, last_callback_at=hook.last_callback_at,
                          endpoint_host=endpoint_host, token_present=bool(hook.webhook_token), created_at=hook.created_at)
        if hook.finding_id in finding_ids:
            g.edge(_ref("finding", hook.finding_id), "uses_webhook", hook_ref,
                   evidence=f"portal:webhook:{hook.id}", reason="Webhook is explicitly attached to finding",
                   producer=hook.created_by)
        else:
            g.edge(g.root, "contains", hook_ref, "structural")
        for callback in (WebhookCallback.query.filter_by(webhook_id=hook.id)
                         .order_by(WebhookCallback.received_at.desc()).yield_per(500)):
            callback_ref = g.node(_ref("webhook_callback", callback.id), "webhook_callback", callback.id,
                                  f"{callback.callback_type} {callback.method or 'callback'} #{callback.id}",
                                  "observed", "portal", callback_type=callback.callback_type,
                                  method=callback.method, source_ip=callback.source_ip,
                                  received_at=callback.received_at)
            g.edge(hook_ref, "received", callback_ref, evidence=f"portal:webhook_callback:{callback.id}",
                   reason="Callback foreign key references webhook", producer="webhook.site")

    for job in PipelineJob.query.filter_by(program_id=program.id).order_by(PipelineJob.started_at.desc()).yield_per(500):
        job_ref = g.node(_ref("pipeline_job", job.id), "pipeline_job", job.id,
                         f"{job.stage or 'pipeline'} #{job.id}: {job.status}", "observed", "portal",
                         status=job.status, stage=job.stage, triggered_by=job.triggered_by,
                         summary=job.summary, run_id=job.run_id, started_at=job.started_at, finished_at=job.finished_at,
                         state_seq=job.state_seq)
        g.edge(g.root, "contains", job_ref, "structural")
        for stage, info in (job.to_dict().get("artifact_manifest") or {}).items():
            if not isinstance(info, dict) or not info.get("path"):
                continue
            # Store only a run-relative display path; manifest paths may be absolute local paths.
            filename = Path(str(info["path"])).name
            relative_path = f"pipelines/{job.run_id}/{filename}" if job.run_id and filename else filename
            artifact_ref = g.node(_ref("pipeline_artifact", f"{job.id}:{stage}"),
                                  "pipeline_artifact", f"{job.id}:{stage}", relative_path,
                                  "observed", "pipeline_manifest", stage=stage,
                                  path=relative_path, sha256=info.get("sha256"),
                                  count=info.get("count"), status=info.get("status"),
                                  completed_at=info.get("completed_at"))
            g.edge(job_ref, "generated", artifact_ref,
                   evidence=f"portal:pipeline_job:{job.id}",
                   reason=f"Pipeline job manifest records the {stage} output")

    for event in (HuntLearningEvent.query.filter_by(program_id=program.id)
                  .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500)):
        event_ref = g.node(_ref("learning_event", event.id), "learning_event", event.id,
                           f"{event.event_type}: {event.subject_label or event.outcome or event.id}",
                           "observed", "learning_ledger", event_type=event.event_type,
                           actor_type=event.actor_type, actor=event.actor, subject_label=event.subject_label,
                           rationale=event.rationale, outcome=event.outcome, evidence_ref=event.evidence_ref,
                           created_at=event.created_at, **event.details)
        action_ref = None
        if event.event_type == "next_action":
            action_key = event.id
            action_ref = _ref("next_action", action_key)
            action_text = event.details.get("action") or event.rationale
            g.node(action_ref, "next_action", action_key, action_text[:300], "observed", "learning_ledger",
                   action=action_text[:1000], status=event.details.get("next_action_status", "recommended"),
                   owner=event.details.get("owner") or event.actor_type, actor=event.actor,
                   source_event=event.id, evidence_ref=event.evidence_ref, run_ref=event.details.get("run_ref"),
                   outcome=event.outcome, created_at=event.created_at)
            g.edge(event_ref, "records_action", action_ref, evidence=f"learning_event:{event.id}",
                   reason="Action record explicitly created by this learning event", producer=event.actor)
        actor_ref = g.node(_ref("actor", f"{event.actor_type}:{event.actor}"), "actor",
                           f"{event.actor_type}:{event.actor}", f"{event.actor_type}: {event.actor}",
                           "observed", "learning_ledger", actor_type=event.actor_type, actor=event.actor)
        g.edge(actor_ref, "performed", event_ref, evidence=f"learning_event:{event.id}",
               reason="Actor recorded on learning event")
        skill_ref = event.details.get("skill_ref")
        if skill_ref:
            skill_node = g.node(_ref("knowledge_source", skill_ref), "knowledge_source", skill_ref,
                                skill_ref, "observed", "learning_ledger", source_type="skill_or_knowledge")
            g.edge(event_ref, "recalled", skill_node, evidence=f"learning_event:{event.id}",
                   reason="Knowledge or skill source recorded in recall event", producer=event.actor)
        if event.subject_ref and event.subject_ref in g.nodes:
            g.edge(event_ref, "about", event.subject_ref, evidence=f"learning_event:{event.id}",
                   reason="Subject reference validated when event was recorded")
            if action_ref and event.subject_ref != action_ref:
                g.edge(event.subject_ref, "recommends", action_ref, evidence=f"learning_event:{event.id}",
                       reason="Action explicitly linked to its selected subject", producer=event.actor)
            if event.event_type == "action_outcome" and event.subject_ref.startswith("next_action:"):
                g.nodes[event.subject_ref]["metadata"].update(
                    outcome=event.outcome, result_rationale=event.rationale,
                    result_event=event.id, result_actor=event.actor)
                if event.details.get("next_action_status"):
                    g.nodes[event.subject_ref]["metadata"]["status"] = event.details["next_action_status"]
        elif event.subject_ref and event.subject_ref.startswith("relationship:"):
            relation_id = event.subject_ref.partition(":")[2]
            relation_row = TargetRelationship.query.filter_by(id=relation_id, program_id=program.id).first()
            if relation_row:
                source, relation, target = relation_row.source_ref, relation_row.relation, relation_row.target_ref
                edge_meta = g.edges.get((source, relation, target))
                relation_ref = g.node(_ref("relationship", relation_id), "relationship", relation_id,
                                      f"{source} —{relation}→ {target}", "observed", "learning_ledger",
                                      relation=relation, assertion=relation_row.assertion,
                                      evidence_ref=relation_row.evidence_ref)
                g.edge(event_ref, "reviews", relation_ref, evidence=f"learning_event:{event.id}",
                       reason="Reviewed relationship selected from this program graph")
                g.edge(relation_ref, "source_node", source, "structural")
                g.edge(relation_ref, "target_node", target, "structural")
                if action_ref:
                    g.edge(relation_ref, "recommends", action_ref, evidence=f"learning_event:{event.id}",
                           reason="Action explicitly linked to this reviewed relationship", producer=event.actor)
                review_state = {"correct": "confirmed_by_human", "incorrect": "rejected_by_human",
                                "corrected": "corrected_by_human"}.get(event.outcome)
                if event.event_type == "relation_review" and review_state and edge_meta:
                    edge_meta["details"]["review_status"] = review_state
                    edge_meta["details"]["review_event"] = event.id
                    edge_meta["details"]["reviewed_by"] = event.actor
        elif not event.subject_ref:
            g.edge(g.root, "contains", event_ref, "structural")
        if event.evidence_ref and event.evidence_ref in g.nodes:
            g.edge(event_ref, "cites", event.evidence_ref, evidence=f"learning_event:{event.id}",
                   reason="Evidence reference validated when event was recorded")

    relations = TargetRelationship.query.filter(
        TargetRelationship.program_id == program.id, ~TargetRelationship.assertion.in_(DERIVED)
    ).all()
    for relation in relations:
        if relation.source_ref not in g.nodes or relation.target_ref not in g.nodes:
            continue
        details = relation.details or {}
        g.edge(relation.source_ref, relation.relation, relation.target_ref,
               relation.assertion or "human", evidence=relation.evidence_ref,
               reason=details.get("reason", "Persisted authored relationship"),
               producer=details.get("producer"), review_status=details.get("review_status", "human_asserted"))
    relation_by_id = {relation.id: relation for relation in relations}
    latest_reviews = {}
    for event in (HuntLearningEvent.query.filter_by(program_id=program.id, event_type="relation_review")
                  .filter(HuntLearningEvent.outcome.in_(["correct", "incorrect", "corrected"]))
                  .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500)):
        if (event.subject_ref or "").startswith("relationship:"):
            latest_reviews[event.subject_ref.partition(":")[2]] = event
    review_states = {"correct": "confirmed_by_human", "incorrect": "rejected_by_human",
                     "corrected": "corrected_by_human"}
    for relation_id, event in latest_reviews.items():
        relation = relation_by_id.get(relation_id)
        if relation:
            edge = g.edges.get((relation.source_ref, relation.relation, relation.target_ref))
            if edge:
                edge["details"].update(review_status=review_states[event.outcome],
                                       review_event=event.id, reviewed_by=event.actor)


def _write_artifacts(g: _Graph, recon: Path):
    nodes = sorted(g.nodes.values(), key=lambda n: n["ref"])
    lines = [json.dumps({"type": "node", **{**n, "sources": sorted(s for s in n["sources"] if s)}}, sort_keys=True, ensure_ascii=False, default=str) for n in nodes]
    lines += [json.dumps({"type": "edge", "source": s, "relation": r, "target": d, **meta}, sort_keys=True, ensure_ascii=False, default=str)
              for (s, r, d), meta in sorted(g.edges.items())]
    _atomic_write(recon / "GRAPH.generated.jsonl", "\n".join(lines) + "\n")
    kinds: dict[str, int] = {}
    for n in nodes:
        kinds[n["kind"]] = kinds.get(n["kind"], 0) + 1
    md = ["# Recon graph", "", "<!-- Generated by app/services/recon_graph.py. Changes will be overwritten. -->", "",
          f"Root: `{g.root}`. Edges point away from the root. Query: `bb_graph_query` / `GET /api/programs/<id>/graph`.", "",
          "Nodes: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())) + f". Edges: {len(g.edges)}.", ""]
    out: dict[str, list] = {}
    for (s, r, d) in g.edges:
        out.setdefault(s, []).append((r, d))
    for ref in sorted(r for r in out if r.startswith(("host:", "program:"))):
        md.append(f"## {ref}")
        md += [f"- {r} -> `{d}`" for r, d in sorted(out[ref])[:40]]
        if len(out[ref]) > 40:
            md.append(f"- (+{len(out[ref]) - 40} more in GRAPH.generated.jsonl)")
        md.append("")
    _atomic_write(recon / "GRAPH.generated.md", "\n".join(md))


def _write_graphify(g: _Graph, recon: Path, rel_root: str):
    """Same graph in graphify's node-link schema, so `graphify query/explain/path` and
    `graphify merge-graphs` see recon entities. Node label == hostname/ip/cve id."""
    nid = lambda ref: f"recon:{g.slug}:{ref}"
    facts: dict[str, dict[str, list]] = {}  # host -> {ips: [...], ports: [...], ...} so query output carries them without a traversal
    for (src, rel, dst) in g.edges:
        field = {"resolves_to": "ips", "exposes": "ports", "runs": "tech", "cname_to": "cname", "affected_by": "cves"}.get(rel)
        if field and src.startswith("host:"):
            facts.setdefault(src, {}).setdefault(field, []).append(dst.partition(":")[2].replace(src.partition(":")[2] + ":", ""))
    summary = lambda n: " ".join(([f"tier={n['metadata']['tier']}({n['metadata']['tier_score']})"] if "tier" in n["metadata"] else []) + [f"{k}={','.join(v[:6])}{'+%d' % (len(v) - 6) if len(v) > 6 else ''}" for k, v in facts.get(n["ref"], {}).items()] +
                                  [f"{k}={str(v)[:60]}" for k, v in n["metadata"].items() if isinstance(v, (str, int, float, bool)) and not k.startswith("tier")][:8])
    included_refs = {n["ref"] for n in g.nodes.values() if n["kind"] != "recon_record"}
    nodes = [{"id": nid(n["ref"]), "label": n["key"] if n["kind"] != "endpoint" else n["label"], "norm_label": n["key"].lower(),
              "file_type": "recon", "recon_kind": n["kind"], "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl",
              "source_location": n["ref"] + (" | " + summary(n) if summary(n) else ""), "community_name": f"recon:{g.slug}", **{f"m_{k}": v for k, v in n["metadata"].items() if isinstance(v, (str, int, float, bool))}}
             for n in g.nodes.values() if n["ref"] in included_refs]
    links = [{"source": nid(s), "target": nid(d), "relation": r, "confidence": "EXTRACTED" if m["assertion"] == "observed" else "INFERRED",
              "confidence_score": 1.0 if m["assertion"] == "observed" else 0.0 if m["assertion"] == "structural" else 0.7,
              "m_assertion": m["assertion"], "m_review_status": m["details"].get("review_status"),
              "weight": 1.0, "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl"}
             for (s, r, d), m in g.edges.items() if s in included_refs and d in included_refs]
    _atomic_write(recon / "GRAPH.graphify.json", json.dumps({"directed": True, "multigraph": False, "graph": {}, "nodes": nodes, "links": links}))


def merge_into_shared(recon: Path) -> bool:
    """Union this program's recon graph into the shared graphify graph (what plain
    `graphify query` reads). Fail-open: graphify missing/broken must not break a rebuild."""
    import os
    import shutil
    import subprocess
    from flask import current_app
    exe = shutil.which("graphify")
    shared = Path(current_app.config.get("MEMORY_VAULT_ROOT", "")) / "graphify-out" / "graph.json"
    if not exe or not shared.is_file():
        return False
    tmp, base = shared.with_name("graph.recon-merge.json"), shared.with_name("graph.recon-base.json")
    try:  # idempotent: drop previously merged recon nodes, then union every program's current recon graph
        data = json.loads(shared.read_text(encoding="utf-8"))
        gone = {n["id"] for n in data["nodes"] if n.get("file_type") == "recon" or "recon:" in n["id"].split("::")[-1][:6]}
        data["nodes"] = [n for n in data["nodes"] if n["id"] not in gone]
        data["links"] = [e for e in data["links"] if e["source"] not in gone and e["target"] not in gone]
        base.write_text(json.dumps(data), encoding="utf-8")
        parts = sorted(Path(current_app.config["PROGRAMS_ROOT"]).glob("*/recon/GRAPH.graphify.json"))
        run = subprocess.run([exe, "merge-graphs", str(base), *map(str, parts), "--out", str(tmp)], capture_output=True, timeout=600, check=False)
        if run.returncode == 0 and tmp.is_file():
            os.replace(tmp, shared)  # ponytail: rewrites the whole shared graph per rebuild; batch if rebuild frequency grows
            base.unlink(missing_ok=True)
            return True
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError):
        pass
    base.unlink(missing_ok=True)
    tmp.unlink(missing_ok=True)
    return False


def rebuild_graph(program: Program, merge_shared: bool = True) -> dict:
    """Idempotent full rebuild of the derived graph; returns node/edge counts."""
    recon = ensure_program_workspace(program) / "recon"
    g = _Graph(program)
    _ingest_files(g, recon)
    _ingest_db(g, program)
    g.link_hosts()
    g.prioritize()
    g.orphans_to_root()
    TargetRelationship.query.filter(TargetRelationship.program_id == program.id, TargetRelationship.assertion.in_(DERIVED)).delete(synchronize_session=False)
    TargetEntity.query.filter(TargetEntity.program_id == program.id, TargetEntity.assertion.in_(DERIVED)).delete(synchronize_session=False)
    db.session.bulk_insert_mappings(TargetEntity, [
        {"id": f"ent_{hashlib.sha1((str(program.id) + n['ref']).encode()).hexdigest()[:32]}", "program_id": program.id, "kind": n["kind"], "canonical_key": n["ref"].partition(":")[2],
         "label": n["label"], "assertion": n["assertion"] if n["assertion"] in DERIVED else "observed",
         "source_ref": ",".join(sorted(s for s in n["sources"] if s))[:200], "_details": json.dumps(n["metadata"], default=str)}
        for n in g.nodes.values()])
    db.session.bulk_insert_mappings(TargetRelationship, [
        {"id": f"rel_{hashlib.sha1((str(program.id) + s + r + d).encode()).hexdigest()[:32]}", "program_id": program.id,
         "source_ref": s, "relation": r, "target_ref": d, "assertion": m["assertion"], "evidence_ref": m["evidence_ref"],
         "_details": json.dumps(m.get("details") or {}, default=str)}
        for (s, r, d), m in g.edges.items()])
    db.session.commit()
    _write_artifacts(g, recon)
    _write_graphify(g, recon, f"programs/{g.slug}")
    merged = merge_into_shared(recon) if merge_shared else False
    return {"root": g.root, "nodes": len(g.nodes), "edges": len(g.edges), "merged_into_shared": merged}


# ── query interface ─────────────────────────────────────────────────────────

# A hunt-graph walk (see bb-huge SKILL.md) fires many bb_graph_query calls per session;
# without this, each one reloaded every node/edge row for the whole program from scratch.
# Cache keyed by the program's current build generation (its newest TargetEntity.created_at),
# so a rebuild invalidates it automatically and callers never see stale data.
# ponytail: process-local dict, not shared across workers; a multi-process deployment just
# gets one cache per worker, which is still a net win. Bounded to a handful of programs so
# a long-running server scanning many programs doesn't grow this unboundedly.
_GRAPH_LOAD_CACHE: "OrderedDict[int, tuple]" = OrderedDict()
_GRAPH_LOAD_CACHE_MAX = 16
_GRAPH_LOAD_CACHE_LOCK = threading.Lock()


def _graph_generation(program_id: int):
    """Cheap fingerprint of the current graph build: its newest node's created_at."""
    return db.session.query(db.func.max(TargetEntity.created_at)).filter_by(program_id=program_id).scalar()


def _load(program_id: int):
    generation = _graph_generation(program_id)
    with _GRAPH_LOAD_CACHE_LOCK:
        cached = _GRAPH_LOAD_CACHE.get(program_id)
        if cached and cached[0] == generation:
            _GRAPH_LOAD_CACHE.move_to_end(program_id)
            return cached[1], cached[2]
    node_rows = TargetEntity.query.filter_by(program_id=program_id).all()
    rel_rows = TargetRelationship.query.filter_by(program_id=program_id).all()
    for row in (*node_rows, *rel_rows):
        db.session.expunge(row)  # detach so the cache outlives this request's session safely
    nodes = {_ref(e.kind, e.canonical_key): e for e in node_rows}
    with _GRAPH_LOAD_CACHE_LOCK:
        _GRAPH_LOAD_CACHE[program_id] = (generation, nodes, rel_rows)
        _GRAPH_LOAD_CACHE.move_to_end(program_id)
        while len(_GRAPH_LOAD_CACHE) > _GRAPH_LOAD_CACHE_MAX:
            _GRAPH_LOAD_CACHE.popitem(last=False)
    return nodes, rel_rows


def relationship_review_queue(program_id: int, offset: int = 0, limit: int = 100) -> dict:
    """Page inferred links that still need a human or agent review."""
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    selected, total = [], 0
    for edge in (TargetRelationship.query.filter_by(program_id=program_id, assertion="inferred")
                 .order_by(TargetRelationship.source_ref, TargetRelationship.relation, TargetRelationship.target_ref)
                 .yield_per(500)):
        state = (edge.details or {}).get("review_status", "unreviewed")
        if state in {"supported", "confirmed_by_human", "rejected_by_human", "corrected_by_human"}:
            continue
        if offset <= total < offset + limit:
            selected.append(edge)
        total += 1
    refs = {ref for edge in selected for ref in (edge.source_ref, edge.target_ref)}
    entity_ids = [f"ent_{hashlib.sha1((str(program_id) + ref).encode()).hexdigest()[:32]}" for ref in refs]
    nodes = {f"{node.kind}:{node.canonical_key}": graph_entity_dict(node)
             for node in TargetEntity.query.filter_by(program_id=program_id).filter(TargetEntity.id.in_(entity_ids)).all()} if entity_ids else {}
    items = [{"relationship": edge.to_dict(), "source": nodes.get(edge.source_ref), "target": nodes.get(edge.target_ref)}
             for edge in selected]
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": total,
            "has_more": offset + len(selected) < total,
            "start": selected[0].source_ref if selected else None,
            "nodes": [nodes[ref] for ref in refs if ref in nodes],
            "edges": [edge.to_dict() for edge in selected], "items": items,
            "queue": "needs_review"}


def unlinked_node_queue(program_id: int, offset: int = 0, limit: int = 100) -> dict:
    """Page non-root nodes without an evidence or inferred relationship."""
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    linked = set()
    for edge in (TargetRelationship.query.filter_by(program_id=program_id).yield_per(500)):
        details = edge.details or {}
        if edge.assertion == "structural" or details.get("derivation") == "structural":
            continue
        linked.add(edge.source_ref)
        linked.add(edge.target_ref)
    selected, total = [], 0
    for node in (TargetEntity.query.filter_by(program_id=program_id)
                 .filter(TargetEntity.kind != "program")
                 .order_by(TargetEntity.kind, TargetEntity.canonical_key).yield_per(500)):
        ref = _ref(node.kind, node.canonical_key)
        if ref in linked:
            continue
        if offset <= total < offset + limit:
            selected.append(graph_entity_dict(node))
        total += 1
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": total,
            "has_more": offset + len(selected) < total, "nodes": selected,
            "queue": "unlinked_nodes"}


def relationship_conflict_queue(program_id: int, offset: int = 0, limit: int = 100) -> dict:
    """Page relationships with explicitly conflicting human/agent review history."""
    if offset < 0 or not 1 <= limit <= 200:
        raise ValueError("offset must be non-negative and limit must be between 1 and 200")
    grouped = {}
    events = (HuntLearningEvent.query.filter_by(program_id=program_id, event_type="relation_review")
              .filter(HuntLearningEvent.outcome.in_(["correct", "incorrect", "corrected"]))
              .order_by(HuntLearningEvent.created_at.asc(), HuntLearningEvent.id.asc()).yield_per(500))
    for event in events:
        if not (event.subject_ref or "").startswith("relationship:"):
            continue
        bucket = grouped.setdefault(event.subject_ref, {"events": [], "outcomes": set(), "corrections": set()})
        bucket["events"].append(event)
        bucket["outcomes"].add(event.outcome)
        if event.outcome == "corrected":
            details = event.details or {}
            correction = (details.get("corrected_source_ref"), details.get("corrected_relation"),
                          details.get("corrected_target_ref"))
            if not all(correction):
                row = TargetRelationship.query.filter_by(
                    program_id=program_id, evidence_ref=f"learning_event:{event.id}").first()
                correction = (row.source_ref, row.relation, row.target_ref) if row else None
            if correction:
                bucket["corrections"].add(correction)
    conflicts = []
    for subject_ref, bucket in sorted(grouped.items()):
        reasons = []
        if "correct" in bucket["outcomes"] and bucket["outcomes"] & {"incorrect", "corrected"}:
            reasons.append("reviews disagree about whether the original relationship is correct")
        if len(bucket["corrections"]) > 1:
            reasons.append("different replacement relationships were recorded")
        if reasons:
            conflicts.append((subject_ref, bucket, reasons))
    page = conflicts[offset:offset + limit]
    relation_ids = [subject_ref.partition(":")[2] for subject_ref, _, _ in page]
    relations = {f"relationship:{row.id}": row for row in TargetRelationship.query.filter(
        TargetRelationship.program_id == program_id, TargetRelationship.id.in_(relation_ids)).all()} if relation_ids else {}
    refs = {ref for row in relations.values() for ref in (row.source_ref, row.target_ref)}
    ids = [f"ent_{hashlib.sha1((str(program_id) + ref).encode()).hexdigest()[:32]}" for ref in refs]
    nodes = {f"{node.kind}:{node.canonical_key}": graph_entity_dict(node)
             for node in TargetEntity.query.filter_by(program_id=program_id).filter(TargetEntity.id.in_(ids)).all()} if ids else {}
    items = []
    for subject_ref, bucket, reasons in page:
        relation = relations.get(subject_ref)
        reviews = bucket["events"]
        items.append({"subject_ref": subject_ref, "relationship": relation.to_dict() if relation else None,
                      "source": nodes.get(relation.source_ref) if relation else None,
                      "target": nodes.get(relation.target_ref) if relation else None,
                      "conflict_reasons": reasons, "review_count": len(reviews),
                      "reviews": [event.to_dict() for event in reviews[-20:]],
                      "latest_review": reviews[-1].to_dict()})
    return {"program_id": program_id, "offset": offset, "limit": limit, "total": len(conflicts),
            "has_more": offset + len(page) < len(conflicts), "items": items,
            "nodes": [nodes[ref] for ref in refs if ref in nodes],
            "edges": [relation.to_dict() for relation in relations.values()],
            "queue": "contradictory_reviews"}


def graph_needs_rebuild(program: Program) -> bool:
    """Compare graph generation time with persisted sources and recon file mtimes."""
    latest_node = TargetEntity.query.filter_by(program_id=program.id).order_by(TargetEntity.created_at.desc()).first()
    if not latest_node:
        return True
    root = TargetEntity.query.filter_by(program_id=program.id, kind="program",
                                        canonical_key=program.workspace_slug or str(program.id)).first()
    if not root or root.details.get("graph_schema_version") != GRAPH_SCHEMA_VERSION:
        return True
    def to_timestamp(value):
        if not value:
            return 0
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).timestamp()

    built_at = to_timestamp(latest_node.created_at)
    models = ((Asset, Asset.updated_at), (Endpoint, Endpoint.updated_at),
              (ReconEntry, ReconEntry.created_at), (Observation, Observation.updated_at),
              (Hypothesis, Hypothesis.updated_at), (Finding, Finding.updated_at),
              (Artifact, Artifact.uploaded_at), (Identity, Identity.updated_at),
              (AuthSession, AuthSession.updated_at), (ProgramWebhook, ProgramWebhook.updated_at),
              (WebhookCallback, WebhookCallback.created_at), (PipelineJob, PipelineJob.started_at),
              (PipelineJob, PipelineJob.finished_at), (Program, Program.updated_at),
              (HuntLearningEvent, HuntLearningEvent.created_at))
    for model, column in models:
        if model is Endpoint:
            latest = db.session.query(db.func.max(column)).join(Asset).filter(Asset.program_id == program.id).scalar()
        elif model is WebhookCallback:
            latest = db.session.query(db.func.max(column)).join(ProgramWebhook).filter(ProgramWebhook.program_id == program.id).scalar()
        elif model is Program:
            latest = db.session.query(db.func.max(column)).filter(Program.id == program.id).scalar()
        else:
            latest = db.session.query(db.func.max(column)).filter(model.program_id == program.id).scalar()
        if latest and to_timestamp(latest) > built_at:
            return True
    recon = ensure_program_workspace(program) / "recon"
    generated = {"GRAPH.generated.jsonl", "GRAPH.generated.md", "GRAPH.graphify.json",
                 "RECON_INDEX.generated.md", "pipeline-status.generated.md"}
    for path in recon.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.name not in generated and not (path.name.startswith("portal-") and path.name.endswith(".generated.jsonl")):
            if path.stat().st_mtime > built_at + 1:
                return True
    return False


def read_source_records(program: Program, relative: str, offset: int = 0, limit: int = 50) -> dict:
    """Read a bounded, redacted page from one program-owned recon source file."""
    relative = str(relative or "").replace("\\", "/")
    if not relative or relative.startswith("/") or ".." in Path(relative).parts:
        raise ValueError("source path must be relative to this program's recon workspace")
    root = (ensure_program_workspace(program) / "recon").resolve()
    candidate = root / relative
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        raise ValueError("source file is not inside this program's recon workspace") from None
    if candidate.is_symlink() or not resolved.is_file():
        raise ValueError("source path must refer to a regular file")
    if ".body." in relative.lower() or relative.lower().endswith(".body"):
        raise ValueError("raw HTTP response bodies are not previewed")
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("offset must be non-negative and limit must be between 1 and 100")

    suffix = resolved.suffix.lower()
    allowed = {".jsonl", ".ndjson", ".json", ".csv", ".tsv", ".txt", ".md",
               ".headers", ".hdr", ".meta", ".status", ".err"}
    if suffix not in allowed:
        raise ValueError("this source format is available as an artifact but is not previewable")

    def item(index, value, source_line=None):
        if isinstance(value, dict):
            raw = json.dumps({str(k): v for k, v in value.items()}, sort_keys=True, ensure_ascii=True, default=str)
            key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
            data = _bounded_safe_record(value)
            location = f"recon/{relative}:{source_line}" if source_line else f"recon/{relative}#record={index}"
            host_value = next((value.get(name) for name in ("host", "hostname", "identifier", "domain") if value.get(name)), None)
            host = norm_host(host_value)
            if not host and isinstance(value.get("url"), str):
                try:
                    host = norm_host(urlsplit(value["url"]).hostname)
                except ValueError:
                    host = None
            links = [{"ref": _ref("host", host), "assertion": "observed"}] if host else []
        else:
            raw = str(value)
            key = hashlib.sha1(f"{relative}:{index}:{raw}".encode()).hexdigest()
            data = {"text": _safe_text(raw.strip())[:500]}
            location = f"recon/{relative}:{source_line or index}"
            links = [{"ref": _ref("host", host), "assertion": "inferred"}
                     for host in dict.fromkeys(norm_host(token) for token in HOST_IN_TEXT.findall(raw.lower())) if host]
        return {"record_key": key, "location": location, "data": data, "links": links}

    records = []
    has_more = False
    if suffix in {".jsonl", ".ndjson"}:
        with resolved.open(encoding="utf-8", errors="replace") as source:
            for line_number, line in enumerate(source, 1):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if line_number <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(line_number, row, line_number))
    elif suffix == ".json":
        if resolved.stat().st_size > MAX_GENERIC_FILE_BYTES:
            raise ValueError("large JSON documents are available as source artifacts, but their rows are not paged yet")
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            raise ValueError("source JSON could not be parsed") from None
        entries = payload if isinstance(payload, list) else [payload]
        page = entries[offset:offset + limit + 1]
        has_more = len(page) > limit
        records = [item(index + 1, row) for index, row in enumerate(page[:limit]) if isinstance(row, dict)]
    elif suffix in {".csv", ".tsv"}:
        with resolved.open(encoding="utf-8", errors="replace", newline="") as source:
            rows = csv.DictReader(source, delimiter="\t" if suffix == ".tsv" else ",")
            for index, row in enumerate(rows, 1):
                if index <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(index, row, rows.line_num))
    else:
        with resolved.open(encoding="utf-8", errors="replace") as source:
            for line_number, line in enumerate(source, 1):
                if not line.strip() or line_number <= offset:
                    continue
                if len(records) == limit:
                    has_more = True
                    break
                records.append(item(line_number, line, line_number))
    keys = {record["record_key"] for record in records}
    stored = {row.canonical_key for row in TargetEntity.query.filter_by(program_id=program.id, kind="recon_record")
              .filter(TargetEntity.canonical_key.in_(keys)).all()} if keys else set()
    host_keys = {link["ref"].partition(":")[2] for record in records for link in record["links"]
                 if link["ref"].startswith("host:")}
    stored_hosts = {row.canonical_key for row in TargetEntity.query.filter_by(program_id=program.id, kind="host")
                    .filter(TargetEntity.canonical_key.in_(host_keys)).all()} if host_keys else set()
    for record in records:
        record["persisted"] = record["record_key"] in stored
        record["ref"] = _ref("recon_record", record["record_key"]) if record["persisted"] else None
        for link in record["links"]:
            link["available"] = link["ref"].partition(":")[2] in stored_hosts
    return {"path": relative, "offset": offset, "limit": limit, "records": records, "has_more": has_more}


def resolve_candidates(nodes: dict, ref: str) -> list[str]:
    """Return deterministic candidates; never select among ambiguous substring matches."""
    if ref in nodes:
        return [ref]
    hits = [r for r in nodes if ref.lower() in r.lower()]
    exact = [r for r in hits if r.split(":", 1)[-1].lower() == ref.lower()]
    pool = exact or hits
    if len(pool) > 1 and f"host:{ref.lower()}" in pool:  # a bare hostname means the host, not its takeover/port nodes
        return [f"host:{ref.lower()}"]
    return sorted(pool)


def resolve(nodes: dict, ref: str) -> str | None:
    """Exact ref, else a unique substring match on the ref (e.g. 'api.ezviz.com')."""
    candidates = resolve_candidates(nodes, ref)
    return candidates[0] if len(candidates) == 1 else None


def query_graph(program_id: int, ref: str | None = None, depth: int = 1, direction: str = "out",
                relation: str | None = None, kind: str | None = None, limit: int = 200) -> dict:
    """Traverse around `ref` (default: the root). direction: out | in | both | lineage.
    `lineage` returns the shortest path(s) back to the program root. With no `ref`,
    lists nodes of `kind`."""
    nodes, rels = _load(program_id)
    if not ref:
        found = sorted((graph_entity_dict(n) for n in nodes.values() if not kind or n.kind == kind),
                       key=lambda d: -(d["metadata"].get("tier_score") or 0))[:limit]  # most promising first
        return {"nodes": found, "edges": [], "text": "\n".join(f"{_ref(n['kind'], n['canonical_key'])}  {n['label']}  {n['metadata'].get('tier', '')}" for n in found)}
    start = resolve(nodes, ref)
    if not start:
        matches = resolve_candidates(nodes, ref)
        if len(matches) > 1:
            choices = matches[:limit]
            return {"start": None, "requested_ref": ref, "ambiguous": True,
                    "match_count": len(matches), "has_more_matches": len(matches) > len(choices),
                    "nodes": [graph_entity_dict(nodes[match]) for match in choices], "edges": [],
                    "text": f"{len(matches)} nodes match {ref!r}; select one explicitly."}
        return {"error": f"no node matches {ref!r}", "nodes": [], "edges": []}
    out_adj: dict[str, list] = {}
    in_adj: dict[str, list] = {}
    for r in rels:
        if not relation or r.relation == relation:
            out_adj.setdefault(r.source_ref, []).append(r)
            in_adj.setdefault(r.target_ref, []).append(r)
    # (neighbour, edge) steps from a node; lineage walks incoming edges only
    steps = {"out": lambda n: [(r.target_ref, r) for r in out_adj.get(n, [])],
             "in": lambda n: [(r.source_ref, r) for r in in_adj.get(n, [])]}
    steps["both"] = lambda n: steps["out"](n) + steps["in"](n)
    steps["lineage"] = steps["in"]
    seen, via, queue = {start: 0}, {}, deque([start])
    while queue and len(seen) < limit:
        cur = queue.popleft()
        if seen[cur] >= (10**6 if direction == "lineage" else depth):
            continue
        for nxt, r in steps.get(direction, steps["out"])(cur):
            if len(seen) >= limit:
                break
            if nxt in nodes and nxt not in seen:
                seen[nxt], via[nxt] = seen[cur] + 1, r
                queue.append(nxt)
    chosen = {}
    if direction == "lineage":  # shortest chain start -> root only
        cur = next((n for n in seen if n.startswith("program:")), None)
        while cur in via:
            chosen[via[cur].id] = via[cur]
            cur = via[cur].target_ref if via[cur].source_ref == cur else via[cur].source_ref
        keep = {start, *[x for r in chosen.values() for x in (r.source_ref, r.target_ref)]}
    else:  # every edge between visited nodes
        keep = set(seen)
        chosen = {r.id: r for n in seen for _x, r in steps.get(direction, steps["out"])(n) if r.source_ref in keep and r.target_ref in keep}
    edges = list(chosen.values()) if direction == "lineage" else sorted(chosen.values(), key=lambda r: (r.source_ref, r.relation, r.target_ref))
    return {"start": start, "nodes": [graph_entity_dict(nodes[r]) for r in keep if r in nodes], "edges": [r.to_dict() for r in edges],
            "text": "\n".join(f"{r.source_ref} -{r.relation}-> {r.target_ref}" for r in edges)}
