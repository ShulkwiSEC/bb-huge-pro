"""One ingestion and retrieval path for the portal, CLI, MCP, OpenCode and automation.

Everything that adds a source, queues extraction, reads a job or searches approved knowledge goes through here, so
validation, dedup, ontology, review and retention are shared. SQLite stays authoritative; nothing becomes retrievable
until a human approves it.
"""

import hashlib
import json
from pathlib import Path
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm.exc import StaleDataError

from .. import db
from . import graphrag_builder as builder
from .knowledge_identity import concept_id

MAX_BYTES = 60_000
ACTIVE = ("queued", "running")
EXTERNAL = {"openai", "anthropic", "groq"}
ORIGINS = {"portal", "cli", "mcp", "agent", "automation"}
_worker = threading.Lock()  # ponytail: one in-process worker, jobs run serially; move to the sync worker if CPU-bound


def _now():
    return datetime.now(timezone.utc)


class GraphRAGJob(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.Integer, db.ForeignKey("graph_rag_source.id"), nullable=False, index=True)
    state = db.Column(db.String(12), nullable=False, default="queued", index=True)
    done = db.Column(db.Integer, nullable=False, default=0)
    total = db.Column(db.Integer, nullable=False, default=0)
    message = db.Column(db.String(300), nullable=False, default="")
    origin = db.Column(db.String(32), nullable=False, default="portal")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_now)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    def public(self):
        return {"id": self.id, "source_id": self.source_id, "state": self.state, "done": self.done,
                "total": self.total, "message": self.message, "origin": self.origin}


def digest(kind, content):
    return hashlib.sha256(f"{kind}\0{content}".encode()).hexdigest()


def submit(name, kind, content, origin="portal"):
    """Validate and store one source. Returns (source, created); identical content is stored once."""
    name, content = (name or "").strip(), (content or "").strip()
    if origin not in ORIGINS:
        raise ValueError("Unknown origin.")
    if kind not in {"text", "json", "csv", "pdf"} or not name or len(name) > 160 or not content or len(content.encode()) > MAX_BYTES:
        raise ValueError("Provide a source name and up to 60 KB of content.")
    if kind == "json":
        builder.read_graph(content, {})
    if kind == "csv":
        builder.read_triples(content, {})
    sha = digest(kind, content)
    existing = db.session.scalar(builder.visible_sources(builder.settings()).where(
        builder.GraphRAGSource.content_sha == sha).order_by(builder.GraphRAGSource.id).limit(1))
    if existing:
        return existing, False
    source = builder.GraphRAGSource(name=name, kind=kind, content=content, origin=origin, content_sha=sha)
    db.session.add(source)
    db.session.flush()
    return source, True


def remember(title, facts, origin="agent"):
    """Persistent agent memory without an LLM: explicit subject-relationship-object facts, queued for review."""
    ontology = builder.settings().ontology
    nodes, edges = {}, []
    if not isinstance(facts, list) or not 1 <= len(facts) <= 100:
        raise ValueError("Provide 1 to 100 facts.")
    for fact in facts:
        if not isinstance(fact, dict):
            raise ValueError("Each fact needs subject, relationship and object.")
        ends = []
        for side in ("subject", "object"):
            label = str(fact.get(side, "")).strip()
            kind = str(fact.get(f"{side}_type") or "Concept").strip()
            key = f"{kind}:{' '.join(label.casefold().split())}"
            nodes[key] = {"id": key, "label": label, "type": kind}
            ends.append(key)
        edges.append({"source": ends[0], "target": ends[1], "type": str(fact.get("relationship", "")).strip()})
    content = json.dumps(builder.validate_graph({"nodes": list(nodes.values()), "edges": edges}, ontology))
    source, created = submit(f"memory: {title}"[:160], "json", content, origin)
    if created:
        source.graph = builder.read_graph(content, ontology)
        source.state = "review"
        db.session.add(builder.GraphRAGReviewEvent(source_id=source.id, revision=source.revision, action="remember"))
    return source, created


def enqueue(source, origin="portal"):
    """Queue extraction for a source (idempotent while a job is active). Returns the job."""
    if source.state not in {"new", "rejected"}:
        raise ValueError("That action is unavailable for this source.")
    job = db.session.scalar(db.select(GraphRAGJob).where(GraphRAGJob.source_id == source.id, GraphRAGJob.state.in_(ACTIVE)))
    if job is None:
        job = GraphRAGJob(source_id=source.id, origin=origin)
        db.session.add(job)
        db.session.flush()
    return job


def start(app, job_id):
    """Run a committed job in the background (tests and the CLI call run_job directly)."""
    if not app.config.get("TESTING"):
        threading.Thread(target=run_job, args=(app, job_id), daemon=True, name=f"graphrag-job-{job_id}").start()


class Cancelled(Exception):
    pass


def cancel(job_id):
    """Queued jobs stop at once; a running job stops before its next passage."""
    result = db.session.execute(db.update(GraphRAGJob).where(GraphRAGJob.id == job_id, GraphRAGJob.state.in_(ACTIVE))
                                .values(state="cancelled", message="Cancelled"))
    return bool(result.rowcount)


def retry(job_id):
    job = db.session.get(GraphRAGJob, job_id)
    source = job and db.session.get(builder.GraphRAGSource, job.source_id)
    if job is None or source is None or job.state not in {"failed", "cancelled"}:
        raise ValueError("Only a failed or cancelled job can be retried.")
    return enqueue(source, job.origin)


def run_job(app, job_id):
    with _worker, app.app_context():
        claimed = db.session.execute(db.update(GraphRAGJob).where(GraphRAGJob.id == job_id, GraphRAGJob.state == "queued")
                                     .values(state="running", message="Extracting"))
        db.session.commit()
        if not claimed.rowcount:
            return
        job = db.session.get(GraphRAGJob, job_id)

        def progress(done, total):
            db.session.refresh(job)
            if job.state == "cancelled":
                raise Cancelled
            job.done, job.total = done, total
            db.session.commit()

        try:
            source = db.session.get(builder.GraphRAGSource, job.source_id)
            if source is None or source.state not in {"new", "rejected"}:
                raise ValueError("The source is no longer waiting for a graph.")
            config = builder.settings()
            if job.origin != "portal" and config.provider in EXTERNAL and source.kind in {"text", "pdf"}:
                # Agent-submitted text may be sensitive: an operator must queue external extraction after seeing it.
                raise ValueError("Awaiting operator: queue extraction from the portal to send this text to the external provider.")
            source.graph = builder.extract(config, source, progress)
            source.state = "review"
            db.session.flush()
            db.session.add(builder.GraphRAGReviewEvent(source_id=source.id, revision=source.revision, action="generate"))
            db.session.refresh(job)
            if job.state == "cancelled":
                raise Cancelled
            job.state, job.message = "done", "Ready for review"
            job.done = job.total = max(job.total, 1)
        except Cancelled:
            db.session.rollback()
        except (ValueError, StaleDataError) as error:
            db.session.rollback()
            job = db.session.get(GraphRAGJob, job_id)
            job.state, job.message = "failed", (str(error) if isinstance(error, ValueError) else "The source changed.")[:300]
        db.session.commit()


def recover(app):
    """After a restart: jobs that were running are re-queued, queued jobs resume."""
    with app.app_context():
        db.session.execute(db.update(GraphRAGJob).where(GraphRAGJob.state == "running").values(state="queued"))
        db.session.commit()
        ids = db.session.scalars(db.select(GraphRAGJob.id).where(GraphRAGJob.state == "queued").order_by(GraphRAGJob.id)).all()
    for job_id in ids:
        start(app, job_id)


def jobs(state=None, limit=20):
    model = builder.GraphRAGSource
    query = db.select(GraphRAGJob, model.name).join(model, model.id == GraphRAGJob.source_id, isouter=True) \
        .order_by(GraphRAGJob.id.desc()).limit(limit)
    if state:
        query = query.where(GraphRAGJob.state == state)
    return [{**job.public(), "source": name} for job, name in db.session.execute(query)]


def prune_jobs(days=30):
    cutoff = _now() - timedelta(days=days)
    db.session.execute(db.delete(GraphRAGJob).where(GraphRAGJob.state.notin_(ACTIVE), GraphRAGJob.updated_at < cutoff))


def search(question, limit=None, per_source=2):
    """Approved, unexpired knowledge only; bounded, diversified (at most `per_source` facts each), with a pointer to each source."""
    config = builder.settings()
    sources = builder.GraphRAGSource
    documents = db.session.scalars(builder.visible_sources(config).where(sources.state == "approved")
                                   .order_by(sources.id.desc()).limit(config.search_source_limit)).all()
    limit = min(limit or config.result_limit, 25)
    ranked = builder.retrieve(question, documents, 400, mode=config.retrieval_mode)
    seen, picked = {}, []
    for item in ranked:
        if seen.get(item["source_id"], 0) < per_source:
            seen[item["source_id"]] = seen.get(item["source_id"], 0) + 1
            picked.append(item)
        if len(picked) >= limit:
            break
    return bounded(picked)


def bounded(evidence, fact_chars=240, total_chars=3000):
    """Cap every fact and the whole response so a search can never flood an agent's context."""
    out, used = [], 0
    for item in evidence:
        item = {**item, "fact": item["fact"][:fact_chars]}
        used += len(item["fact"]) + len(item["name"]) + len(item.get("document_id", "")) + 30
        if used > total_chars:
            break
        out.append(item)
    return out


SKILL_PREFIX = "skill:"


def skill_section(root, name, line=1, chars=3000):
    """Progressive retrieval, step two: read one bounded slice of a migrated skill (the original file is untouched)."""
    import re as _re
    if not _re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,80}", name or ""):
        raise ValueError("Unknown skill.")
    path = (root / ".opencode" / "skills" / name / "SKILL.md").resolve()
    skills = (root / ".opencode" / "skills").resolve()
    if skills not in path.parents or not path.is_file():
        raise ValueError("Unknown skill.")
    lines = path.read_text(errors="replace").splitlines()
    line = max(1, min(int(line), len(lines) or 1))
    chars = max(200, min(int(chars), 6000))
    out, used = [], 0
    for text in lines[line - 1:]:
        used += len(text) + 1
        if used > chars and out:
            break
        out.append(text)
    end = line + len(out) - 1
    return {"skill": name, "from_line": line, "to_line": end, "total_lines": len(lines), "text": "\n".join(out),
            "next_line": end + 1 if end < len(lines) else None}


def _norm(text):
    return " ".join(str(text).casefold().replace("-", " ").replace("_", " ").split())


def _manifest_path():
    from . import program_lifecycle
    return program_lifecycle.state_dir() / "approved-manifest.json"


def shared_index(path=None):
    """concept id -> approved shared documents about it (directly, or through a typed relation), from the published manifest."""
    from .knowledge_taxonomy import TAXONOMY_ID
    try:
        entries = json.loads(Path(path or _manifest_path()).read_text())
    except (OSError, ValueError):
        return {}, {}
    direct, labels, incoming = {}, {}, {}
    for entry in entries:
        for concept, entity in entry.get("entities", {}).items():
            labels.setdefault(concept, entity)
        for source, _, target in entry.get("relations", []):
            incoming.setdefault(target, set()).add(source)
        if entry["id"] != TAXONOMY_ID:
            for concept in entry.get("concepts", []):
                direct.setdefault(concept, []).append({"id": entry["id"], "path": entry["path"], "attribution": entry["attribution"]})
    index = {}
    for concept in set(direct) | set(incoming):
        documents = list(direct.get(concept, []))
        for source in sorted(incoming.get(concept, ())):
            documents += [d for d in direct.get(source, []) if d not in documents]
        if documents:
            index[concept] = documents
    return index, labels


def _program_entities(program_id):
    """What SQLite knows about a program: technologies from probes, CWEs on findings, parameter names on endpoints."""
    from urllib.parse import parse_qsl, urlsplit
    from ..models import Asset, Endpoint, Finding, _load_json
    from . import knowledge_taxonomy as taxonomy
    from .semantic_graph import param_tags
    found = {}
    assets = db.session.scalars(db.select(Asset).where(Asset.program_id == program_id, Asset.active.is_(True))).all()
    for asset in assets:
        for tech in _load_json(asset.technologies_json, []):
            name = tech.get("name") if isinstance(tech, dict) else tech
            key = taxonomy.resolve("technologies", name) if isinstance(name, str) else None
            if key:
                found.setdefault(("tech", key), {"concept": taxonomy.tech_concept(key), "relation": "REFERENCES_SHARED", "kind": "Technology",
                                                 "label": name, "from": f"asset:{asset.id}", "assertion": "inferred", "basis": "technology-name"})
    for finding in db.session.scalars(db.select(Finding).where(Finding.program_id == program_id, Finding.cwe.is_not(None))):
        concept = taxonomy.cwe_concept(finding.cwe)
        if concept:
            found.setdefault(("cwe", concept), {"concept": concept, "relation": "REFERENCES_SHARED", "kind": "Finding", "label": finding.title,
                                                "from": f"finding:{finding.id}", "assertion": "human", "basis": "cwe"})
    ids = [a.id for a in assets]
    for endpoint in db.session.scalars(db.select(Endpoint).where(Endpoint.asset_id.in_(ids)).limit(5000)) if ids else ():
        for name, _ in parse_qsl(urlsplit(endpoint.path).query, keep_blank_values=True):
            for tag in param_tags(name):
                for cls in taxonomy.classes_for_parameter(tag, name):
                    found.setdefault(("param", name.casefold(), cls), {
                        "concept": taxonomy.class_concept(cls), "relation": "SUGGESTS_TESTING", "kind": "Parameter", "label": name,
                        "from": f"endpoint:{endpoint.id}", "assertion": "inferred", "basis": "parameter-name:" + tag})
    return list(found.values())


def program_context(program_id, limit=20, manifest=None):
    """Approved shared knowledge relevant to one program, resolved by canonical identity at read time (nothing is copied).

    The same identities the semantic layer uses: observed or human records point at a concept, a name or parameter heuristic
    only suggests one (`inferred`, `needs_review`), and no inference ever becomes a finding.
    """
    index, labels = shared_index(manifest)
    links = []
    for entity in _program_entities(program_id):
        documents = index.get(entity["concept"])
        if not documents:
            continue
        info = labels.get(entity["concept"], {})
        reviewed = entity["assertion"] != "inferred"
        links.append({
            "program_entity": {k: entity[k] for k in ("kind", "label", "from")} | {"assertion": "human" if entity["assertion"] == "human" else "observed"},
            "knowledge": {"concept": entity["concept"], "label": info.get("label", entity["concept"]), "type": info.get("type"),
                          "documents": documents[:4], "document_count": len(documents)},
            "link": {"relation": entity["relation"], "assertion": entity["assertion"], "basis": entity["basis"],
                     "review": "supported" if reviewed else "needs_review", "confidence": 0.95 if reviewed else 0.5,
                     "browse": "MATCH (c:KnowledgeConcept {id:'%s'})<-[:ABOUT]-(d:KnowledgeDocument) RETURN c,d" % entity["concept"]}})
    links.sort(key=lambda link: (-link["link"]["confidence"], link["knowledge"]["concept"], link["program_entity"]["label"]))
    return links[:min(limit, 100)]


# ── workspace listings, graph view, connectors ────────────────────────────────────────────────────────────

def detect_kind(name, content):
    """Pick a source kind from the file name and content: graph JSON, relationship CSV, or document text."""
    extension = name.rpartition(".")[2].lower() if "." in name else ""
    if extension == "pdf":
        return "pdf"
    stripped = content.lstrip()
    if extension == "json" or stripped.startswith("{"):
        try:
            builder.read_graph(content, {})
            return "json"
        except ValueError:
            return "text"
    if extension == "csv" or stripped.split("\n", 1)[0].replace(" ", "").lower().startswith("source,"):
        try:
            builder.read_triples(content, {})
            return "csv"
        except ValueError:
            return "text"
    return "text"


def listing(config, search="", status="", before=None, limit=50, collection=""):
    model = builder.GraphRAGSource
    query = builder.visible_sources(config).with_only_columns(model.id, model.name, model.kind, model.state, model.origin,
                                                              model.created_at, model.revision, model.graph)
    if search:
        query = query.where(model.name.icontains(search, autoescape=True))
    query = query.where(model.name.startswith(SKILL_PREFIX) if collection == "skills" else ~model.name.startswith(SKILL_PREFIX))
    if status:
        query = query.where(model.state == status)
    if before:
        query = query.where(model.id < before)
    rows = db.session.execute(query.order_by(model.id.desc()).limit(limit + 1)).all()
    latest = {}
    ids = [row.id for row in rows[:limit]]
    for job in db.session.scalars(db.select(GraphRAGJob).where(GraphRAGJob.source_id.in_(ids)).order_by(GraphRAGJob.id)):
        latest[job.source_id] = job.public()
    items = [{"id": row.id, "name": row.name, "kind": row.kind, "state": row.state, "origin": row.origin,
              "revision": row.revision, "created": row.created_at.isoformat() if row.created_at else None,
              "nodes": len(row.graph["nodes"]) if row.graph else 0, "edges": len(row.graph["edges"]) if row.graph else 0,
              "job": latest.get(row.id)} for row in rows[:limit]]
    return {"sources": items, "next": rows[limit - 1].id if len(rows) > limit else None}


def graph_view(config, ids=None, max_nodes=400, collection=""):
    """One merged graph for the visualisation. Entities with the same type and normalised label are drawn once."""
    model = builder.GraphRAGSource
    query = builder.visible_sources(config).where(model.graph.is_not(None))
    query = query.where(model.id.in_(ids)) if ids else query.where(model.state == "approved")
    if not ids:
        query = query.where(model.name.startswith(SKILL_PREFIX) if collection == "skills" else ~model.name.startswith(SKILL_PREFIX))
    sources = db.session.scalars(query.order_by(model.id.desc()).limit(config.search_source_limit)).all()
    nodes, edges, truncated = {}, {}, False
    for source in sources:
        local = {}
        for node in source.graph["nodes"]:
            key = f"{node['type'].casefold()}|{_norm(node['label'])}"
            if key not in nodes and len(nodes) >= max_nodes:
                truncated = True
                continue
            entry = nodes.setdefault(key, {"id": key, "label": node["label"], "type": node["type"], "sources": []})
            if source.id not in entry["sources"]:
                entry["sources"].append(source.id)
            if node.get("excerpt") and "excerpt" not in entry:
                entry["excerpt"] = node["excerpt"]
            local[node["id"]] = key
        for edge in source.graph["edges"]:
            ends = (local.get(edge["source"]), local.get(edge["target"]))
            if None in ends:
                continue
            entry = edges.setdefault((*ends, edge["type"]), {"source": ends[0], "target": ends[1], "type": edge["type"], "sources": []})
            if source.id not in entry["sources"]:
                entry["sources"].append(source.id)
    return {"nodes": list(nodes.values()), "edges": list(edges.values()), "truncated": truncated,
            "sources": [{"id": s.id, "name": s.name, "state": s.state} for s in sources]}


def stats(config):
    model = builder.GraphRAGSource
    states = dict(db.session.execute(db.select(model.state, db.func.count()).group_by(model.state)).all())
    origins = dict(db.session.execute(db.select(model.origin, db.func.count()).group_by(model.origin)).all())
    job_states = dict(db.session.execute(db.select(GraphRAGJob.state, db.func.count()).group_by(GraphRAGJob.state)).all())
    size = db.session.scalar(db.select(db.func.coalesce(db.func.sum(db.func.length(model.content)), 0)))
    return {"sources": states, "origins": origins, "jobs": job_states, "content_bytes": size,
            "limits": {"source_bytes": MAX_BYTES, "search_sources": config.search_source_limit,
                       "projection_sources": config.projection_limit, "evidence": config.result_limit}}


def bulk(ids, action, config):
    """Apply one action to selected sources; returns per-source outcomes so the UI can report what changed."""
    model = builder.GraphRAGSource
    result = {"done": [], "skipped": [], "jobs": []}
    for source in db.session.scalars(builder.visible_sources(config).where(model.id.in_(ids))):
        try:
            if action == "generate" and source.state in {"new", "rejected"} and source.kind in {"text", "pdf", "csv", "json"}:
                result["jobs"].append(enqueue(source, "portal"))
            elif action == "approve" and source.state == "review":
                builder.validate_graph(source.graph, config.ontology)
                source.state = "approved"
            elif action == "reject" and source.state == "review":
                source.state = "rejected"
            elif action == "unpublish" and source.state == "approved":
                builder.revoke_source_grants(source)
                source.state = "review"
            elif action == "delete":
                builder.revoke_source_grants(source)
                db.session.execute(db.delete(GraphRAGJob).where(GraphRAGJob.source_id == source.id))
                db.session.execute(db.delete(builder.GraphRAGReviewEvent).where(builder.GraphRAGReviewEvent.source_id == source.id))
                db.session.delete(source)
            else:
                result["skipped"].append(source.id)
                continue
            db.session.flush()
            if action not in {"delete", "generate"}:
                db.session.add(builder.GraphRAGReviewEvent(source_id=source.id, revision=source.revision, action=action))
            result["done"].append(source.id)
        except (ValueError, StaleDataError):
            result["skipped"].append(source.id)
    return result


def fetch_url(url):
    """Connector: fetch one public web page as text. Only public http(s) hosts; no redirects; 60 KB; text types."""
    import ipaddress
    import re as _re
    import socket
    from urllib.parse import urlsplit
    import requests
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password or len(url) > 2000:
        raise ValueError("Enter a public http(s) URL.")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))}
    except OSError:
        raise ValueError("The host could not be resolved.") from None
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ValueError("Only public internet hosts can be fetched.")
    try:
        with requests.Session() as session:
            session.trust_env = False
            with session.get(url.strip(), timeout=(5, 15), allow_redirects=False, stream=True,
                             headers={"User-Agent": "bb-huge-graphrag/1"}) as response:
                kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if response.status_code != 200 or kind not in {"text/html", "text/plain", "text/markdown", "application/json"}:
                    raise ValueError("The page must answer 200 with text, HTML, Markdown or JSON (redirects are not followed).")
                raw = b"".join(chunk for _, chunk in zip(range(40), response.iter_content(65536)))[:600_000]
    except requests.RequestException:
        raise ValueError("The page could not be fetched.") from None
    text = raw.decode("utf-8", errors="replace")
    if kind == "text/html":
        text = _re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", text)
        text = _re.sub(r"(?s)<[^>]+>", " ", text)
        import html
        text = html.unescape(text)
    text = _re.sub(r"[ \t]+", " ", _re.sub(r"\n\s*\n+", "\n\n", text)).strip()
    name = (parts.hostname + parts.path)[:160]
    return name, text.encode()[:MAX_BYTES].decode(errors="ignore")


WORKSPACE_ROOTS = ("memory", "documentations")


def workspace_files(root):
    """Connector: BB-HUGE's own Markdown and text notes (memory/, documentations/) that fit a source."""
    base = root.resolve()
    found = []
    for name in WORKSPACE_ROOTS:
        folder = (base / name)
        if folder.is_dir():
            for path in sorted(folder.rglob("*")):
                if path.suffix.lower() in {".md", ".txt"} and path.is_file() and not path.is_symlink() \
                        and 0 < path.stat().st_size <= MAX_BYTES and ".git" not in path.parts:
                    found.append(str(path.relative_to(base)))
    return found[:2000]


def read_workspace_file(root, relative):
    base = root.resolve()
    path = (base / relative).resolve()
    if base not in path.parents or path.relative_to(base).parts[0] not in WORKSPACE_ROOTS or path.suffix.lower() not in {".md", ".txt"} \
            or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("That file is not available to the connector.")
    return path.name, path.read_text(errors="replace")
