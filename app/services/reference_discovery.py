"""Deterministic, allowlisted projection of existing Graphify output into one FalkorDB graph.

Human-facing discovery only: not read by MCP retrieval. SQLite/Markdown stay authoritative and the
graph is rebuildable. Nothing here calls an LLM.
"""

import collections
import datetime
import fnmatch
import hashlib
import json
import re
import subprocess
from pathlib import Path

from app.services import knowledge_falkor

TYPE = re.compile(r"[a-z][a-z_]{0,31}\Z")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\Z")
# Never approvable, whatever the allowlist says: private records, raw captures, payload collections.
DENY = ("memory/raw/", "memory/programs/", "memory/inbox/", "memory/observations/", "memory/research/",
        "programs/", ".opencode/", "memory/kb/payloadsallthethings/", "memory/kb/sec-88/")
SECRET = re.compile(r"(?i)(api[_-]?key|secret|passw(or)?d|token)\s*[:=]\s*[\"']?[^\s\"']{8,}|AKIA[0-9A-Z]{16}|-----BEGIN")
MAX_NODES, MAX_EDGES = 5000, 5000


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def record_generation(g, label, gen, ts, nodes, edges, added, removed, meta=None, keep=20):
    """Close a generation: older completed ones become `superseded` history (chained with SUPERSEDES, newest 20 kept)."""
    assert label in ("LayerGeneration", "ReferenceGeneration")
    g.query(f"MATCH (x:{label}) WHERE x.id <> $g AND x.status = 'building' DELETE x", {"g": gen})
    g.query(f"MATCH (x:{label}) WHERE x.id <> $g AND (x.status IS NULL) DETACH DELETE x", {"g": gen})  # legacy rows without history
    prior = g.query(f"MATCH (x:{label} {{status:'complete'}}) WHERE x.id <> $g RETURN x.id ORDER BY x.at DESC LIMIT 1", {"g": gen}).result_set
    g.query(f"MATCH (x:{label} {{status:'complete'}}) WHERE x.id <> $g SET x.status='superseded'", {"g": gen})
    props = {"status": "complete", "nodes": nodes, "edges": edges, "added": added, "removed": removed, "at": ts,
             **{k: v for k, v in (meta or {}).items() if isinstance(v, (str, int, float, bool))}}
    g.query(f"MATCH (x:{label} {{id:$g}}) SET x += $props", {"g": gen, "props": props})
    if prior:
        g.query(f"MATCH (a:{label} {{id:$g}}),(b:{label} {{id:$p}}) MERGE (a)-[:SUPERSEDES]->(b)", {"g": gen, "p": prior[0][0]})
    g.query(f"MATCH (x:{label} {{status:'superseded'}}) WITH x ORDER BY x.at DESC SKIP {int(keep)} DETACH DELETE x")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_allowlist(root):
    cfg = json.loads((Path(root) / "deployments/reference-discovery-sources.json").read_text())
    if not re.fullmatch(r"[0-9a-f]{40}", cfg["commit"]) or not re.fullmatch(r"bb_[a-z_]{3,40}", cfg["graph"]):
        raise ValueError("Allowlist needs an exact commit and a bb_ graph name")
    if cfg["graph"] in ("bb_approved_shared",) or cfg["graph"].startswith("bb_synthetic_program_"):
        raise ValueError("Discovery graph must not reuse a shared or program graph name")
    for prefix in cfg["prefixes"]:
        if not prefix.endswith("/") or prefix.startswith("/") or ".." in prefix.split("/"):
            raise ValueError("Invalid source prefix")
    cfg.setdefault("exclude", [])
    cfg.setdefault("exclude_patterns", [])
    cfg.setdefault("approvals", [])
    for row in cfg["prefixes"] + [a["path"] for a in cfg["approvals"]]:
        if denied(row):
            raise ValueError(f"Policy denies source {row}")
    return cfg


def denied(path):
    return any(path.startswith(d) for d in DENY)


def save_allowlist(root, cfg):
    path = Path(root) / "deployments/reference-discovery-sources.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    tmp.replace(path)


def upstream_of(root, path):
    """Public upstream provenance for ingested KB material. Never implies local approval."""
    parts = path.split("/")
    if parts[:2] != ["memory", "kb"] or len(parts) < 4:
        return None
    manifest = Path(root) / "memory/kb/manifest.json"
    row = json.loads(manifest.read_text()).get(parts[2]) if manifest.is_file() else None
    return row and {"url": row["url"], "commit": row["commit"], "license": row["license"]}


def blob_text(root, commit, path):
    return subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=root).decode(errors="replace")


def approved_files(root, cfg):
    """Return {path: blob} for regular files at the pinned commit that are unmodified in the work tree."""
    root = Path(root).resolve()
    pinned = {a["path"]: a["blob"] for a in cfg["approvals"]}
    out = subprocess.check_output(["git", "ls-tree", "-r", "-z", cfg["commit"], "--", *cfg["prefixes"], *pinned],
                                  cwd=root).decode()
    tree, drifted = {}, []
    for line in filter(None, out.split("\0")):
        meta, path = line.split("\t", 1)
        mode, kind, blob = meta.split()
        # Skip symlinks/submodules; only regular blobs can be approved.
        if path in cfg.get("exclude", []) or any(fnmatch.fnmatch(path.lower(), p) for p in cfg.get("exclude_patterns", [])):
            continue  # program-specific or operational documents are never projected
        if mode in ("100644", "100755") and kind == "blob" and path.endswith(".md"):
            if path in pinned and pinned[path] != blob:
                drifted.append(path)  # reviewed revision changed: needs a fresh explicit approval
            else:
                tree[path] = blob
    approved = {}
    for path, blob in sorted(tree.items()):
        real = (root / path).resolve()
        if (root / path).is_symlink() or root not in real.parents or not real.is_file():
            drifted.append(path)
        elif subprocess.check_output(["git", "hash-object", "--", str(real)], cwd=root).decode().strip() != blob:
            drifted.append(path)
        else:
            approved[path] = blob
    return approved, drifted


def _scalar(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return json.dumps(value, sort_keys=True)  # nested metadata kept as JSON text


def project(artifact, approved, cfg, root=None):
    """Pure function: Graphify node-link dict -> nodes, edges, report."""
    sources, nodes = {}, {}
    reviewed = {a["path"]: a for a in cfg.get("approvals", [])}
    prefix = cfg.get("attribution", f"BB-HUGE Git {cfg['commit']}")
    for n in artifact["nodes"]:
        path = n.get("source_file")
        if path in approved:
            nodes[n["id"]] = {
                "id": n["id"], "name": (n.get("label") or n["id"])[:120], "label": n.get("label", ""), "file_type": n.get("file_type", ""),
                "node_kind": n.get("node_kind", ""), "source_path": path,
                "source_location": n.get("source_location", ""), "revision": approved[path],
                "attribution": f"{prefix}:{path}",
                "approval": f"reviewed:{reviewed[path]['reviewed_at']}" if path in reviewed else "prefix",
                "upstream": _scalar(upstream_of(root, path)) if root else None,
                "extra": _scalar({k: n[k] for k in ("frontmatter", "metadata") if k in n} or None),
            }
            sources[path] = 1
    edges, seen, skipped = [], {}, {"outside_scope": 0, "bad_type": 0}
    for l in artifact["links"]:
        a, b = l["source"], l["target"]
        if a not in nodes or b not in nodes:
            if a in nodes or b in nodes:
                skipped["outside_scope"] += 1  # boundary-crossing edges are never imported
            continue
        rel = l.get("relation", "")
        if not TYPE.fullmatch(rel):
            skipped["bad_type"] += 1
            continue
        base = (a, b, rel, l.get("source_location", ""))
        seen[base] = seen.get(base, 0) + 1  # parallel edges keep distinct, stable ids
        key = digest("|".join((*base, str(seen[base]))).encode())[:24]
        edges.append({
            "id": key, "type": rel.upper(), "source": a, "target": b, "relation": rel,
            "confidence": l.get("confidence", ""), "confidence_score": l.get("confidence_score"),
            "weight": l.get("weight"), "context": l.get("context"),
            "source_path": l.get("source_file", ""), "source_location": l.get("source_location", ""),
            "extra": _scalar(l.get("metadata")),
        })
    node_rows = sorted(nodes.values(), key=lambda r: r["id"])
    edges.sort(key=lambda r: r["id"])
    if len(node_rows) > MAX_NODES or len(edges) > MAX_EDGES:
        raise ValueError("Projection exceeds the bounded size")
    report = {
        "nodes": len(node_rows), "edges": len(edges), "source_files": len(sources),
        "edge_types": {t: sum(e["type"] == t for e in edges) for t in sorted({e["type"] for e in edges})},
        "parallel_edges": len(edges) - len(seen), "skipped": skipped,
        "graph_directed": bool(artifact.get("directed")),
        "hyperedges_unsupported": len(artifact.get("hyperedges") or []),
        "edge_direction": "as recorded in Graphify source/target; source graph is undirected",
    }
    report["approved_paths"] = sorted(sources)
    report["generation"] = digest(json.dumps([node_rows, edges], sort_keys=True).encode())[:32]
    return node_rows, edges, report


def _edge_clause(types):
    parts = []
    for t in types:
        assert TYPE.fullmatch(t.lower())
        parts.append(
            f"WITH count(*) AS x UNWIND $edges_{t} AS e MATCH (a:ReferenceNode {{id:e.source}}),(b:ReferenceNode {{id:e.target}}) "
            f"CREATE (a)-[:{t} {{id:e.id, relation:e.relation, confidence:e.confidence, confidence_score:e.confidence_score, "
            "weight:e.weight, context:e.context, source_path:e.source_path, source_location:e.source_location, extra:e.extra}]->(b) ")
    return "".join(parts)


def publish(config, cfg, nodes, edges, report, artifact_digest, refs=()):
    """Replace the whole discovery graph in ONE query: a failure leaves the previous generation intact."""
    types = sorted({e["type"] for e in edges})
    params = {"generation": report["generation"], "nodes": nodes, "commit": cfg["commit"],
              "artifact": artifact_digest, "n": report["nodes"], "e": report["edges"]}
    params.update({f"edges_{t}": [e for e in edges if e["type"] == t] for t in types})
    params["refs"] = list(refs)
    query = (
        "OPTIONAL MATCH (old) WITH collect(old) AS prior FOREACH (x IN prior | DETACH DELETE x) "
        "CREATE (:ReferenceGeneration {name:$generation, id:$generation, commit:$commit, artifact_sha256:$artifact, nodes:$n, edges:$e}) "
        "FOREACH (r IN $nodes | CREATE (:ReferenceNode {id:r.id, name:r.name, label:r.label, file_type:r.file_type, "
        "node_kind:r.node_kind, source_path:r.source_path, source_location:r.source_location, "
        "revision:r.revision, attribution:r.attribution, approval:r.approval, upstream:r.upstream, extra:r.extra})) "
        # Canonical shared references are stubs by id: shared content is never copied into a scope.
        "WITH count(*) AS x UNWIND $refs AS f MATCH (a:ReferenceNode {id:f.node}) "
        "MERGE (c:SharedConceptReference {id:f.concept}) ON CREATE SET c.name=f.concept "
        "CREATE (a)-[:REFERENCES_SHARED]->(c) "
        + _edge_clause(types)
    )
    graph = knowledge_falkor._graph(config, writer=True, graph=cfg["graph"], timeout=60)
    try:
        graph.query("CREATE INDEX FOR (n:ReferenceNode) ON (n.id)")  # edge MATCH is O(n) without it
    except Exception as error:
        if "already indexed" not in str(error).lower():
            raise
    graph.query(query, params, timeout=20000)


def verify(config, cfg, nodes, edges, report, refs=()):
    g = knowledge_falkor._graph(config, graph=cfg["graph"], timeout=30)
    q = lambda s: g.ro_query(s, timeout=20000).result_set
    gens = q("MATCH (g:ReferenceGeneration) RETURN g.id")
    if gens != [[report["generation"]]]:
        raise ValueError("Discovery graph generation differs from the approved projection")
    if q("MATCH (n:ReferenceNode) RETURN count(n)")[0][0] != len(nodes) or \
            dict(q("MATCH ()-[r]->() RETURN type(r),count(r)")) != report["edge_types"]:
        raise ValueError("Discovery graph counts differ from the approved projection")
    live = {r[0]: r[1:] for r in q("MATCH (n:ReferenceNode) RETURN n.id,n.source_path,n.revision,n.attribution")}
    if live != {n["id"]: [n["source_path"], n["revision"], n["attribution"]] for n in nodes}:
        raise ValueError("Discovery graph provenance differs from the approved projection")
    if sorted(r[0] for r in q("MATCH ()-[r]->() WHERE r.id IS NOT NULL RETURN r.id")) != [e["id"] for e in edges]:
        raise ValueError("Discovery graph relationships differ from the approved projection")
    live_refs = sorted(q("MATCH (a:ReferenceNode)-[:REFERENCES_SHARED]->(c:SharedConceptReference) RETURN a.id,c.id"))
    if live_refs != sorted([f["node"], f["concept"]] for f in refs):
        raise ValueError("Shared references differ from the approved projection")


# ---- review workflow: local approval is separate from upstream provenance -------------------------

def _tracked(root, cfg):
    out = subprocess.check_output(["git", "ls-tree", "-r", "-z", cfg["commit"]], cwd=root).decode()
    tree = {}
    for line in filter(None, out.split("\0")):
        meta, path = line.split("\t", 1)
        mode, kind, blob = meta.split()
        if mode in ("100644", "100755") and kind == "blob" and path.endswith(".md"):
            tree[path] = blob
    return tree


def candidates(root, cfg, artifact, approved, prefix=""):
    """Graphify source files that are tracked Markdown but not yet approved or denied."""
    tree = _tracked(root, cfg)
    counts = {}
    for n in artifact["nodes"]:
        counts[n.get("source_file")] = counts.get(n.get("source_file"), 0) + 1
    rows = []
    for path, count in sorted(counts.items()):
        if path in tree and path not in approved and not denied(path) and path.startswith(prefix):
            rows.append({"path": path, "nodes": count, "blob": tree[path], "upstream": upstream_of(root, path)})
    return rows


def approve(root, cfg, artifact, paths, reviewer, date):
    tree, known = _tracked(root, cfg), {n.get("source_file") for n in artifact["nodes"]}
    done = {a["path"] for a in cfg["approvals"]}
    for path in paths:
        if denied(path) or path not in tree or path not in known or ".." in path.split("/"):
            raise ValueError(f"{path}: not an approvable Graphify-indexed Markdown file at the pinned commit")
        real = (Path(root) / path).resolve()
        if (Path(root) / path).is_symlink() or Path(root).resolve() not in real.parents:
            raise ValueError(f"{path}: symlinks are never approved")
        text = blob_text(root, cfg["commit"], path)
        if SECRET.search(text):
            raise ValueError(f"{path}: contains secret-like text; sanitize and commit before review")
        if subprocess.check_output(["git", "hash-object", "--", str(real)], cwd=root).decode().strip() != tree[path]:
            raise ValueError(f"{path}: work tree differs from the pinned commit")
        if path not in done:
            cfg["approvals"].append({"path": path, "blob": tree[path], "reviewer": reviewer, "reviewed_at": date})
    cfg["approvals"].sort(key=lambda a: a["path"])
    save_allowlist(root, cfg)


def revoke(root, cfg, paths):
    cfg["approvals"] = [a for a in cfg["approvals"] if a["path"] not in paths]
    save_allowlist(root, cfg)


def commit_changes(root, cfg, new):
    """Approved paths whose content differs between the pinned commit and `new`."""
    if not re.fullmatch(r"[0-9a-f]{40}", new):
        raise ValueError("Give a full 40-character commit")
    paths = cfg["prefixes"] + [a["path"] for a in cfg["approvals"]]
    out = subprocess.check_output(["git", "diff", "--name-status", cfg["commit"], new, "--", *paths], cwd=root)
    return [line for line in out.decode().splitlines() if not denied(line.split("\t")[-1])]


# ---- freshness ------------------------------------------------------------------------------------

def live_generation(config, cfg):
    g = knowledge_falkor._graph(config, graph=cfg["graph"], timeout=30)
    rows = g.ro_query("MATCH (g:ReferenceGeneration) RETURN g.id,g.commit,g.artifact_sha256").result_set
    return rows[0] if len(rows) == 1 else None


def status(root, cfg, report, drifted, live, artifact_mtime):
    """Pure freshness verdict; 'current' only when the live graph equals a fresh projection."""
    root = Path(root)
    reasons = []
    if live is None:
        state = "unpublished"
    else:
        state = "current" if live[0] == report["generation"] else "stale"
        if state == "stale":
            reasons.append("live generation differs from a fresh projection")
        if live[2] != report["artifact_sha256"]:
            reasons.append("graphify artifact changed since publication")
    if drifted:
        reasons.append(f"{len(drifted)} approved source(s) changed locally or after review; excluded until re-approved")
    newer = [p for p in report["approved_paths"] if (root / p).stat().st_mtime > artifact_mtime]
    if newer:
        reasons.append(f"{len(newer)} source(s) newer than the Graphify extraction; run graphify update first")
    return {"state": state, "reasons": reasons, "pending_review": drifted, "extraction_older_than_source": newer}


# ---- future program compatibility (synthetic fixtures only; operational import stays disabled) ----

def program_artifact(root, slug):
    """Explicit program artifact; never the repository-root graph or a symlink that leads to it."""
    if not SLUG.fullmatch(slug):
        raise ValueError("Invalid program slug")
    root = Path(root).resolve()
    path = (root / "programs" / slug / "recon" / "GRAPH.graphify.json").resolve()
    if (root / "programs" / slug).resolve() not in path.parents or not path.is_file():
        raise ValueError("Program graph artifact must live inside its own workspace")
    return path


def program_graph(slug):
    if not SLUG.fullmatch(slug):
        raise ValueError("Invalid program slug")
    return "bb_program_" + slug.replace("-", "_")


def project_program(artifact, slug, shared_concepts=frozenset()):
    """Project one program's own artifact. Ids stay scoped by graph name, so colliding ids are safe."""
    names = {n.get("source_file") for n in artifact["nodes"]}
    cfg = {"commit": "0" * 40, "attribution": f"program:{slug}"}
    nodes, edges, report = project(artifact, {p: None for p in names}, cfg)
    refs = []
    for n in artifact["nodes"]:
        for concept in n.get("shared_concepts", []):
            if concept not in shared_concepts:
                raise ValueError(f"Unknown or unauthorized shared concept {concept}")
            refs.append({"node": n["id"], "concept": concept})
    refs = sorted(refs, key=lambda r: (r["node"], r["concept"]))
    if refs:
        report["edge_types"] = {**report["edge_types"], "REFERENCES_SHARED": len(refs)}
    report.update(graph=program_graph(slug), shared_references=refs)
    return nodes, edges, report


def authorizations(root):
    """Operator authorizations keyed by slug. Each carries its retention terms. Empty by default = import disabled."""
    path = Path(root) / "deployments/program-graph-authorizations.json"
    rows = json.loads(path.read_text()).get("programs", []) if path.is_file() else []
    for row in rows:
        days = row.get("retention_days")
        if (not SLUG.fullmatch(row["slug"]) or not row.get("authorized_by") or not row.get("authorized_at")
                or type(days) is not int or not 1 <= days <= 365):
            raise ValueError("Each authorization needs slug, authorized_by, authorized_at and retention_days (1-365)")
    return {row["slug"]: row for row in rows}


def authorized_programs(root):
    return set(authorizations(root))


def program_import_allowed(config, root, slug):
    lab = config.get("TESTING") is True and config.get("KNOWLEDGE_PRIVATE_LAB") is True
    return lab or (config.get("KNOWLEDGE_PROGRAM_IMPORT_ENABLED") is True and slug in authorized_programs(root))


def layer_names(slug):
    """Derived semantic and insight graphs that sit beside a program's raw graph."""
    base = program_graph(slug)[len("bb_program_"):]
    return f"bb_semantic_{base}", f"bb_insight_{base}"


def program_acl(slug, reader_hash, writer_hash):
    """ACL lines: the program reader sees its three layer graphs plus shared; the writer sees only its own layers."""
    keys = " ".join(f"~{g}" for g in (program_graph(slug), *layer_names(slug)))
    return [
        f"user prog_{slug.replace('-', '_')}_ro on #{reader_hash} -@all ~bb_approved_shared {keys} +info +ping +graph.ro_query",
        f"user prog_{slug.replace('-', '_')}_rw on #{writer_hash} -@all {keys} +info +graph.query",
    ]


def publish_program(config, root, slug, nodes, edges, report, shared_concepts=frozenset()):
    if not program_import_allowed(config, root, slug):
        raise PermissionError("Program graph import is disabled for this program; it needs an explicit operator authorization")
    if any(f["concept"] not in shared_concepts for f in report["shared_references"]):
        raise ValueError("Shared reference is not a canonical approved concept")
    publish(config, {"graph": report["graph"], "commit": "0" * 40}, nodes, edges, report, "",
            report["shared_references"])
    verify(config, {"graph": report["graph"]}, nodes, edges, report, report["shared_references"])


STREAM_ABOVE = 1024 * 1024   # the single-query path is capped at 5,000 nodes; anything bigger streams


def artifact_changed(root, slug, state_dir):
    """True when the program's artifact differs from what was last published (or nothing was published)."""
    h = hashlib.sha256()
    with open(program_artifact(root, slug), "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    marker = Path(state_dir) / f"program-{slug}.sha256"
    return not (marker.is_file() and marker.read_text() == h.hexdigest())


def sync_program(config, root, slug, state_dir, shared_concepts, stream_above=STREAM_ABOVE, layers=True,
                 db_path=None, workspace_slug=None):
    """Republish one authorized program from its explicit artifact only when its bytes (or SQLite findings) changed.

    Raw layer first, then the derived semantic and insight layers; a failure in a derived layer never touches the raw one.
    """
    if not program_import_allowed(config, root, slug):
        raise PermissionError("Program graph import is disabled for this program; it needs an explicit operator authorization")
    path = program_artifact(root, slug)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    state = Path(state_dir)
    marker = state / f"program-{slug}.sha256"
    outcome = "unchanged"
    if marker.is_file() and marker.read_text() == h.hexdigest():
        marker.touch()  # attests the artifact is still current, restarting the retention clock
    else:
        if path.stat().st_size > stream_above:
            import_program_stream(config, slug, path)
        else:
            nodes, edges, report = project_program(json.loads(path.read_bytes()), slug, shared_concepts)
            publish_program(config, root, slug, nodes, edges, report, shared_concepts)
        marker.write_text(h.hexdigest())  # written only after a verified publish
        outcome = "published"
    if layers:
        from app.services import knowledge_neighborhood, semantic_graph
        document_metadata = knowledge_neighborhood.document_metadata(state / "approved-manifest.json")
        findings = semantic_graph.sqlite_findings(db_path, workspace_slug or slug)
        memory_root = Path(root) / "memory"
        # new or changed approved knowledge (including its document counts and pointers) must reach already-synced programs
        concepts = digest(json.dumps(shared_concepts, sort_keys=True, default=sorted).encode())
        combined = digest(f"v{semantic_graph.VERSION}:{semantic_graph.memory_digest(memory_root, slug)}:{concepts}:".encode() + h.hexdigest().encode()
                          + json.dumps(findings, sort_keys=True, default=str).encode())
        sem_marker = state / f"semantic-{slug}.sha256"
        if sem_marker.is_file() and sem_marker.read_text() == combined:
            sem_marker.touch()
        else:
            report = semantic_graph.publish_layers(config, slug, path, findings=findings, shared_concepts=shared_concepts,
                                                   memory_root=memory_root, meta={"artifact_sha": h.hexdigest()},
                                                   document_metadata=document_metadata)
            (state / f"semantic-{slug}.json").write_text(json.dumps(report, default=str))
            sem_marker.write_text(combined)
            outcome = "published" if outcome == "published" else "layers-updated"
        if document_metadata:
            for graph in layer_names(slug):
                metadata_result = semantic_graph.reconcile_document_references(config, graph, document_metadata, apply=True)
                if metadata_result["invalid"]:
                    raise ValueError("Derived document references do not match the approved snapshot")
                if metadata_result["stale"] and outcome == "unchanged":
                    outcome = "metadata-updated"
    return outcome


def purge_program(config, slug, state_dir):
    """Delete a program's derived graph and its sync marker. Always allowed; derived data is rebuildable."""
    for graph in (program_graph(slug), *layer_names(slug)):
        knowledge_falkor._graph(config, writer=True, graph=graph, timeout=120).query("MATCH (n) DETACH DELETE n")
    for name in (f"program-{slug}.sha256", f"semantic-{slug}.sha256", f"semantic-{slug}.json"):
        (Path(state_dir) / name).unlink(missing_ok=True)


def purge_reason(root, slug, state_dir, now):
    """Why a published program graph must be removed, or None. Revocation, missing artifact, or lapsed retention."""
    rows = authorizations(root)
    if slug not in rows:
        return "authorization revoked"
    try:
        program_artifact(root, slug)
    except ValueError:
        return "artifact missing"
    marker = Path(state_dir) / f"program-{slug}.sha256"
    if marker.is_file() and now - marker.stat().st_mtime > rows[slug]["retention_days"] * 86400:
        return "retention lapsed without a fresh sync"
    return None


# ---- large program artifacts: streamed, scrubbed, batched --------------------------------------------

BATCH = 1000
MAX_TEXT = 2000
_SECRET_PARAM = re.compile(r"(?i)([?&;][^=&\s#]*(?:token|secret|passw|pwd|auth|session|sid|jwt|key|sig|code|credential|bearer|otp)[^=&\s#]*=)[^&\s#\"']*")
_SECRET_INLINE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{16,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]+-----")


def scrub(value, counter=None):
    """Deterministic redaction so a credential in a URL or note never reaches the graph. Same input, same output."""
    if not isinstance(value, str):
        return value
    out = _SECRET_INLINE.sub("[redacted]", _SECRET_PARAM.sub(r"\1[redacted]", value))
    if counter is not None and out != value:
        counter["scrubbed_values"] += 1
    return out[:MAX_TEXT]


def iter_array(path, key, chunk=1 << 20):
    """Yield items of a top-level JSON array without loading the file (bounded memory)."""
    decoder = json.JSONDecoder()
    marker = f'"{key}":'
    with open(path, encoding="utf-8") as f:
        buf, found = "", False
        while True:
            data = f.read(chunk)
            buf += data
            if not found:
                at = buf.find(marker)
                if at < 0:
                    if not data:
                        return
                    buf = buf[-len(marker):]
                    continue
                buf, found = buf[at + len(marker):].lstrip(), True
                if buf[:1] != "[":
                    raise ValueError("Expected an array")
                buf = buf[1:]
            while True:
                buf = buf.lstrip(" \n\r\t,")
                if buf[:1] == "]":
                    return
                try:
                    item, end = decoder.raw_decode(buf)
                except json.JSONDecodeError:
                    break  # need more data
                yield item
                buf = buf[end:]
            if not data:
                return


def _props(row, rename, counter):
    out = {}
    for k, v in row.items():
        if k in ("source", "target"):
            continue
        if isinstance(v, (dict, list)):
            v = json.dumps(v, sort_keys=True)
        if v is not None:
            out[rename.get(k, k)] = scrub(v, counter) if isinstance(v, str) else v
    return out


def import_program_stream(config, slug, path, batch=BATCH):
    """Replace a program graph from its explicit artifact in bounded batches.

    New data carries the file digest as `gen`; stale-generation data is deleted only after the new generation
    verified, so a failed run leaves the previous generation readable. Edges are CREATEd (high-degree nodes make
    MERGE quadratic); nodes are MERGEd on the indexed id so node identity survives refreshes.
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    gen = h.hexdigest()[:32]
    graph = knowledge_falkor._graph(config, writer=True, graph=program_graph(slug), timeout=120)
    counter = collections.Counter()
    try:
        graph.query("CREATE INDEX FOR (n:ReferenceNode) ON (n.id)")
    except Exception as error:
        if "already indexed" not in str(error).lower():
            raise
    graph.query("MATCH ()-[r]->() WHERE r.gen = $g DELETE r", {"g": gen})  # clean a partial run of this same generation
    ts = now_iso()
    graph.query("MERGE (g:ReferenceGeneration {id:$g}) SET g.status='building', g.name=$g, g.at=$ts", {"g": gen, "ts": ts})
    rename = {"label": "label", "source_file": "source_path"}
    ids, nodes = set(), 0
    rows = []

    def flush_nodes():
        graph.query("UNWIND $rows AS r MERGE (n:ReferenceNode {id:r.id}) ON CREATE SET n.born=$g SET n += r.props, n.gen=$g, "
                    "n.first_seen=coalesce(n.first_seen,$ts), n.last_seen=$ts", {"rows": rows, "g": gen, "ts": ts})
        rows.clear()

    for n in iter_array(path, "nodes"):
        nid = scrub(n["id"], counter)
        props = _props({k: v for k, v in n.items() if k != "id"}, rename, counter)
        props["name"] = str(props.get("label") or nid)[:120]
        ids.add(nid); nodes += 1
        rows.append({"id": nid, "props": props})
        if len(rows) >= batch:
            flush_nodes()
    if rows:
        flush_nodes()
    seen, edge_types, outside = {}, {}, 0
    buckets = {}

    def flush_edges(rel):
        graph.query(
            f"UNWIND $rows AS e MATCH (a:ReferenceNode {{id:e.source}}),(b:ReferenceNode {{id:e.target}}) "
            f"CREATE (a)-[r:{rel} {{id:e.id}}]->(b) SET r += e.props, r.gen=$g", {"rows": buckets[rel], "g": gen})
        buckets[rel].clear()

    for l in iter_array(path, "links"):
        a, b, rel = scrub(l["source"], counter), scrub(l["target"], counter), str(l.get("relation", ""))
        if a not in ids or b not in ids:
            outside += 1
            continue
        if not TYPE.fullmatch(rel):
            outside += 1
            continue
        base = (a, b, rel, str(l.get("source_location", "")))
        seen[base] = seen.get(base, 0) + 1
        eid = digest("|".join((*base, str(seen[base]))).encode())[:24]
        t = rel.upper()
        edge_types[t] = edge_types.get(t, 0) + 1
        buckets.setdefault(t, []).append({"id": eid, "source": a, "target": b,
                                          "props": {**_props({k: v for k, v in l.items() if k != "relation"}, rename, counter),
                                                    "relation": rel}})
        if len(buckets[t]) >= batch:
            flush_edges(t)
    for t in list(buckets):
        if buckets[t]:
            flush_edges(t)
    # verify the new generation before discarding the old one
    live_nodes = graph.query("MATCH (n:ReferenceNode) WHERE n.gen=$g RETURN count(n)", {"g": gen}).result_set[0][0]
    live_edges = dict(graph.query("MATCH ()-[r]->() WHERE r.gen=$g RETURN type(r),count(r)", {"g": gen}).result_set)
    if live_nodes != len(ids) or live_edges != edge_types:
        raise ValueError("Imported generation differs from the artifact; previous generation retained")
    while graph.query("MATCH (n:ReferenceNode) WHERE n.gen IS NULL OR n.gen <> $g WITH n LIMIT 5000 DETACH DELETE n RETURN count(n)",
                      {"g": gen}).result_set[0][0]:
        pass
    graph.query("MATCH ()-[r]->() WHERE (r.gen IS NULL OR r.gen <> $g) AND type(r) <> 'SUPERSEDES' DELETE r", {"g": gen})
    added = graph.query("MATCH (n:ReferenceNode) WHERE n.gen=$g AND n.born=$g RETURN count(n)", {"g": gen, "ts": ts}).result_set[0][0]
    prior = graph.query("MATCH (x:ReferenceGeneration {status:'complete'}) WHERE x.id <> $g RETURN x.nodes LIMIT 1", {"g": gen}).result_set
    removed = max(0, (prior[0][0] or 0) + added - len(ids)) if prior else 0
    record_generation(graph, "ReferenceGeneration", gen, ts, len(ids), sum(edge_types.values()), added, removed)
    return {"generation": gen, "nodes": len(ids), "merged_after_scrub": nodes - len(ids), "edges": edge_types, "outside_scope": outside, **dict(counter)}
