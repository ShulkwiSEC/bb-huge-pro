"""Layered semantic knowledge derived from a program's raw Graphify artifact. No LLM, fully deterministic.

Layers (one FalkorDB graph each, all scoped to one program):
  raw      bb_program_<slug>   ReferenceNode/evidence graph (reference_discovery.import_program_stream)
  semantic bb_semantic_<slug>  typed entities + relationships; every node keeps `raw_id` for drill-down to the raw layer
  insight  bb_insight_<slug>   hubs + top members + class-level summary edges ("the knowledge map")
Nothing is invented: a class is populated only from evidence in the artifact (or SQLite findings, which are authoritative).
"""

import collections
import hashlib
import ipaddress
import json
import re
import sqlite3
import urllib.parse as urlparse
from pathlib import Path

from app.services import graph_ontology as hunt
from app.services import knowledge_taxonomy as taxonomy
from app.services import knowledge_falkor, knowledge_neighborhood
from app.services import reference_discovery as rd

CLASSES = ("Program", "Domain", "Subdomain", "IP", "Service", "Technology", "Endpoint", "Parameter",
           "Vulnerability", "Observation", "Finding", "EvidenceSource", "ExperienceRef", "SharedConceptReference", "SharedDocumentReference")
MATERIALISED = 300   # most knowledge nodes a program layer may carry; the shared graph keeps the rest
ASSET = ("Domain", "Subdomain", "IP")           # supertype Asset = property asset:true (no shared label, so Browser colors differ per class)
VERSION = 7                                     # bump when derivation changes: sync republishes layers automatically (7: bounded materialised knowledge neighbourhoods)
REL = re.compile(r"[A-Z][A-Z_]{1,40}\Z")
SEVERITY = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}
CVSS = re.compile(r"CVSS ([\d.]+) \((CRITICAL|HIGH|MEDIUM|LOW)\)")
PRODUCT = re.compile(r"^([a-z0-9._+-]+(?: [a-z0-9._+-]+)*?) (\d[\w.]*) ·")
WELL_KNOWN = {21: "ftp", 22: "ssh", 25: "smtp", 53: "dns", 80: "http", 110: "pop3", 143: "imap", 443: "https",
              465: "smtps", 587: "submission", 993: "imaps", 995: "pop3s", 3306: "mysql", 8080: "http-alt", 8443: "https-alt"}
# Heuristic parameter classes by NAME only (never values). These are hints for exploration, not vulnerability claims.
PARAM_RULES = (
    ("redirect", re.compile(r"(?i)^(url|redirect\w*|return\w*|next|continue|dest\w*|goto|callback|back|success_redirect_url)$")),
    ("file-path", re.compile(r"(?i)^(file\w*|path|template|include|dir|folder|doc\w*|download|page)$")),
    ("identifier", re.compile(r"(?i)^(id|uid|uuid|user\w*|account\w*|order|cat\w*|\w+_id|\w+id)$")),
    ("credential-like", re.compile(r"(?i)^(token|key|secret|pass\w*|pwd|session\w*|sid|auth\w*|jwt|code|otp)$")),
    ("search-input", re.compile(r"(?i)^(q|s|search|query|keyword|lang|locale)$")),
)
NUM = re.compile(r"^(\d+|[0-9a-f]{8,}|[0-9a-f-]{32,})$", re.I)


def param_tags(name):
    return [tag for tag, rule in PARAM_RULES if rule.fullmatch(name)]


def _sev(*values):
    best = max((SEVERITY.get(str(v).upper(), 0) for v in values if v), default=0)
    return next((k for k, v in SEVERITY.items() if v == best), None) if best else None


def _tool(discovered_by):
    # 'pipeline:<run>:<tool>' -> tool
    return str(discovered_by or "").rsplit(":", 1)[-1] or None


def _ep_key(label):
    """Parse 'METHOD host/path?query'. Never raises: hostile or malformed URLs fall back to a manual split."""
    method, _, rest = label.partition(" ")
    try:
        parts = urlparse.urlsplit("//" + rest)
        host, path, query = (parts.hostname or "").lower(), parts.path or "/", parts.query
    except ValueError:  # e.g. an unbalanced '[' makes urlsplit think it is an IPv6 literal
        before, _, query = rest.partition("?")
        before = before.split("#", 1)[0]
        host, _, tail = before.partition("/")
        host, path = host.rsplit("@", 1)[-1].split(":", 1)[0].lower(), "/" + tail
    try:
        params = sorted({k.lower() for k, _ in urlparse.parse_qsl(query, keep_blank_values=True) if k})
    except ValueError:
        params = []
    return method.upper() or "GET", host, path, params


ASSERT_ORDER = ("human", "observed", "inferred", "structural")


def memory_digest(memory_root, slug):
    """Cheap fingerprint of the experience/memory pointers (names and sizes only, never content)."""
    h = hashlib.sha256()
    root = Path(memory_root) if memory_root else None
    if root:
        for sub in (root / "technologies", root / "programs" / slug):
            if sub.is_dir():
                for p in sorted(sub.rglob("*.md")):
                    st = p.stat()
                    h.update(f"{p.relative_to(root)}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()[:16]


def derive(path, findings=(), scope="", shared_concepts=frozenset(), memory_root=None, document_metadata=None):
    """Stream the artifact once for nodes and once for links. Returns (semantic, insight, report)."""
    cnt = collections.Counter()
    sc = rd.scrub
    nodes = {}        # sem id -> {"labels": [...], "props": {...}}
    raw_to_sem = {}   # raw id -> sem id
    ep_by_raw = {}
    endpoints = {}    # sem id -> record
    kinds_raw = {}
    raw_shared = {}   # raw id -> declared canonical shared concept ids
    for n in rd.iter_array(path, "nodes"):
        rid, kind, label = sc(n["id"]), n.get("recon_kind"), sc(n.get("label") or "")
        kinds_raw[rid] = kind
        if n.get("shared_concepts"):
            raw_shared[rid] = list(n["shared_concepts"])
        cnt[f"raw_{kind}"] += 1
        if kind == "program":
            nodes["program:" + label] = {"labels": ["Program"], "props": {"name": label, "raw_id": rid}}
            raw_to_sem[rid] = "program:" + label
        elif kind == "host":
            sid = "host:" + label.lower()
            nodes[sid] = {"labels": ["Subdomain"], "props": {
                "asset": True, "name": label.lower(), "raw_id": rid, "tier": n.get("m_tier"), "live": n.get("m_live") == "True",
                "environment": n.get("m_env"), "checked_at": n.get("m_checked_at"), "source_path": n.get("source_file")}}
            raw_to_sem[rid] = sid
        elif kind == "ip":
            try:
                label = ipaddress.ip_address(label).compressed.lower()  # identity resolution: one IP, one id
            except ValueError:
                pass
            sid = "ip:" + label
            nodes[sid] = {"labels": ["IP"], "props": {"asset": True, "name": label, "raw_id": rid}}
            raw_to_sem[rid] = sid
        elif kind == "port":
            host, _, port = label.rpartition(":")
            if port.isdigit():
                sid = f"service:{host.lower()}:{port}"
                nodes[sid] = {"labels": ["Service"], "props": {
                    "name": f"{host.lower()}:{port}", "host": host.lower(), "port": int(port),
                    "service": WELL_KNOWN.get(int(port)), "raw_id": rid}}
                raw_to_sem[rid] = sid
        elif kind == "tech":
            name, _, version = label.partition(":")
            sid = "tech:" + label.lower()
            nodes[sid] = {"labels": ["Technology"], "props": {"name": label, "product": name.lower(),
                                                              "version": version or None, "raw_id": rid}}
            raw_to_sem[rid] = sid
        elif kind == "cve":
            sid = "vuln:" + label.upper()
            nodes[sid] = {"labels": ["Vulnerability"], "props": {
                "name": label.upper(), "raw_id": rid, "severity": _sev(n.get("m_severity")), "cvss": n.get("m_score"),
                "cwe": n.get("m_cwe"), "product": n.get("m_product"), "version": n.get("m_version"),
                "has_public_poc": bool(n.get("m_poc_url")), "nvd_url": n.get("m_nvd_url"), "validated": False}}
            raw_to_sem[rid] = sid
        elif kind == "observation":
            sid = "obs:" + label
            rationale = sc(n.get("m_rationale") or "")
            m = CVSS.search(rationale)
            cve = re.search(r"CVE-\d{4}-\d+", rationale)
            pm = PRODUCT.match(rationale)
            caption = f"{cve.group(0)} on {pm.group(1)} {pm.group(2)}" if cve and pm else (n.get("m_summary") or f"observation {label}")[:90]
            nodes[sid] = {"labels": ["Observation"], "props": {
                "name": caption, "raw_id": rid, "status": n.get("m_status"),
                "priority": n.get("m_priority"), "confidence": n.get("m_confidence"), "category": n.get("m_category"),
                "producer": n.get("m_producer"), "summary": sc(n.get("m_summary") or ""),
                "cvss": float(m.group(1)) if m else None, "severity": m.group(2) if m else None,
                "rationale": rationale[:300], "_product": pm}}
            raw_to_sem[rid] = sid
        elif kind == "source_artifact":
            sid = "src:artifact:" + label
            nodes[sid] = {"labels": ["EvidenceSource"], "props": {"name": label, "kind": "artifact", "raw_id": rid,
                                                                  "path": n.get("m_source_path")}}
            raw_to_sem[rid] = sid
        elif kind == "pipeline_job":
            sid = "src:job:" + label
            nodes[sid] = {"labels": ["EvidenceSource"], "props": {
                "name": f"{n.get('m_stage') or 'job'} #{label}", "kind": "pipeline_job", "raw_id": rid,
                "stage": n.get("m_stage"), "status": n.get("m_status")}}
            raw_to_sem[rid] = sid
        elif kind == "endpoint":
            method, host, p, params = _ep_key(label)
            sid = f"endpoint:{method} {host}{p}"
            rec = endpoints.get(sid)
            if rec is None:
                rec = endpoints[sid] = {"method": method, "host": host, "path": p, "params": set(), "raw_id": rid,
                                        "raw_count": 0, "tools": set(),
                                        "template": "/".join("{n}" if NUM.match(s) else s for s in p.split("/"))}
            rec["raw_count"] += 1
            rec["params"].update(params)
            if tool := _tool(n.get("m_discovered_by")):
                rec["tools"].add(tool)
            raw_to_sem[rid] = sid
            ep_by_raw[rid] = host
        elif kind == "recon_entry":
            tool = n.get("m_recon_source")
            raw_to_sem[rid] = ("entry", n.get("m_value"), tool)
    # recon entries and discovery tools become EvidenceSources of kind "tool"
    for rec in endpoints.values():
        for tool in rec["tools"]:
            nodes.setdefault("src:tool:" + tool, {"labels": ["EvidenceSource"], "props": {"name": tool, "kind": "tool"}})
    for sid, rec in endpoints.items():
        nodes[sid] = {"labels": ["Endpoint"], "props": {
            "name": f"{rec['method']} {rec['host']}{rec['path']}"[:140], "method": rec["method"], "host": rec["host"],
            "path": rec["path"], "path_template": rec["template"], "raw_id": rec["raw_id"],
            "evidence_count": rec["raw_count"], "discovered_by": sorted(rec["tools"]), "param_count": len(rec["params"])}}
    edges = collections.OrderedDict()   # (src, rel, dst) -> props

    ctx = {"score": None, "assertion": None, "review": None}   # HuntGraph facts of the raw edge being folded

    def link(a, rel, b, raw_rel, conf=None, **extra):
        if a not in nodes or b not in nodes or a == b:
            return
        e = edges.setdefault((a, rel, b), {"evidence_count": 0, "raw_relations": set(), "confidence": None,
                                           "_scores": [], "_assert": set(), "_review": set(), **extra})
        e["evidence_count"] += 1
        e["raw_relations"].add(raw_rel)
        if isinstance(ctx["score"], (int, float)) and ctx["score"] > 0:
            e["_scores"].append(float(ctx["score"]))
        if ctx["assertion"]:
            e["_assert"].add(ctx["assertion"])
        if ctx["review"]:
            e["_review"].add(ctx["review"])
        order = {"EXTRACTED": 2, "INFERRED": 1}
        if order.get(conf, 0) > order.get(e["confidence"], 0):
            e["confidence"] = conf

    children = collections.defaultdict(list)
    for l in rd.iter_array(path, "links"):
        a, b, rel = sc(l["source"]), sc(l["target"]), str(l.get("relation", ""))
        ka, kb = kinds_raw.get(a), kinds_raw.get(b)
        sa, sb = raw_to_sem.get(a), raw_to_sem.get(b)
        conf = l.get("confidence")
        if l.get("m_review_status") == "rejected_by_human":  # HuntGraph: a human rejected this fact
            cnt["links_rejected"] += 1
            continue
        ctx.update(score=l.get("confidence_score"), assertion=l.get("m_assertion"), review=l.get("m_review_status"))
        if ka is None or kb is None:
            cnt["links_outside"] += 1
            continue
        if isinstance(sa, tuple) or isinstance(sb, tuple):  # recon_entry identifies host: tool evidence
            ent, host = (sa, sb) if isinstance(sa, tuple) else (sb, sa)
            if ent[2] and host in nodes:
                nodes.setdefault("src:tool:" + ent[2], {"labels": ["EvidenceSource"], "props": {"name": ent[2], "kind": "tool"}})
                link(host, "EVIDENCED_BY", "src:tool:" + ent[2], rel, conf)
            continue
        if not sa or not sb:
            continue
        t = (ka, rel, kb)
        if t == ("host", "serves", "endpoint"):
            link(sa, "HAS_ENDPOINT", sb, rel, conf)
        elif t == ("host", "exposes", "port"):
            link(sa, "EXPOSES", sb, rel, conf)
        elif t == ("host", "runs", "tech"):
            link(sa, "RUNS", sb, rel, conf)
        elif t == ("host", "contains", "host"):
            link(sa, "HAS_SUBDOMAIN", sb, rel, conf)
            children[sa].append(sb)
        elif t == ("host", "resolves_to", "ip"):
            link(sa, "RESOLVES_TO", sb, rel, conf)
        elif t == ("host", "cname_to", "host"):
            link(sa, "CNAME_TO", sb, rel, conf)
        elif t == ("host", "has_observation", "observation"):
            link(sa, "HAS_OBSERVATION", sb, rel, conf)
        elif t == ("host", "affected_by", "cve"):
            link(sa, "AFFECTED_BY", sb, rel, conf)
        elif t == ("observation", "references", "cve"):
            link(sa, "REFERENCES", sb, rel, conf)
        elif ka == "source_artifact" and rel == "supports" and kb in ("host", "cve"):
            link(sb, "EVIDENCED_BY", sa, rel, conf)
        elif t == ("pipeline_job", "produced", "endpoint"):
            host = "host:" + ep_by_raw.get(b, "")
            link(sa, "DISCOVERED", host, rel, conf)        # job -> host, aggregated over its endpoints
        elif t == ("pipeline_job", "produced", "host"):
            link(sa, "DISCOVERED", sb, rel, conf)
        elif ka == "program" and rel == "contains" and kb == "host":
            link(sa, "HAS_ASSET", sb, rel, conf)
    # roots: a host that has subdomains, or hangs directly off the program, is a Domain
    for (a, rel, b) in list(edges):
        if rel == "HAS_ASSET" or rel == "HAS_SUBDOMAIN":
            if nodes[a]["labels"][0] == "Subdomain" and rel == "HAS_SUBDOMAIN":
                nodes[a]["labels"][0] = "Domain"
            if rel == "HAS_ASSET" and nodes[b]["labels"][0] == "Subdomain":
                nodes[b]["labels"][0] = "Domain"
    ctx.update(score=None, assertion="observed", review="supported")
    # endpoints -> parameters (parameter nodes must exist before they can be linked)
    for rec in endpoints.values():
        for p in rec["params"]:
            nodes.setdefault("param:" + p, {"labels": ["Parameter"], "props": {"name": p, "tags": param_tags(p), "heuristic": True}})
    for sid, rec in endpoints.items():
        for p in rec["params"]:
            link(sid, "HAS_PARAMETER", "param:" + p, "query-string", "EXTRACTED")
    pcount = collections.Counter(b for (a, r, b) in edges if r == "HAS_PARAMETER")
    for pid, c in pcount.items():
        nodes[pid]["props"]["endpoint_count"] = c
    # Vulnerability severity: strongest of the CVE node and the observations citing it; product match to technology
    techs = {v["props"]["name"].lower(): k for k, v in nodes.items() if v["labels"] == ["Technology"]}
    ctx.update(score=None, assertion="inferred", review="needs_review")
    for (a, rel, b), e in list(edges.items()):
        if rel == "REFERENCES" and nodes[a]["labels"] == ["Observation"]:
            ov, vv = nodes[a]["props"], nodes[b]["props"]
            vv["severity"] = _sev(vv.get("severity"), ov.get("severity"))
            if ov.get("cvss") and not vv.get("cvss"):
                vv["cvss"] = ov["cvss"]
            m = ov.get("_product")
            if m:
                exact, base = techs.get(f"{m.group(1)}:{m.group(2)}"), techs.get(m.group(1))
                if exact:
                    link(b, "MATCHED_PRODUCT", exact, "observation-rationale", "INFERRED", basis="product+version")
                elif base:
                    link(b, "MATCHED_PRODUCT", base, "observation-rationale", "INFERRED", basis="product")
    for v in nodes.values():
        v["props"].pop("_product", None)
    # Findings come from SQLite (authoritative), never from recon observations
    ctx.update(score=None, assertion="human", review="supported")
    for f in findings:
        sid = f"finding:{f['id']}"
        nodes[sid] = {"labels": ["Finding"], "props": {k: f[k] for k in ("id", "title", "severity", "status", "cwe", "cvss", "confidence") if k in f} | {"name": f["title"][:90]}}
        host = _ep_key("GET " + str(f.get("target") or ""))[1]
        if host and "host:" + host.lower() in nodes:
            link(sid, "AFFECTS", "host:" + host.lower(), "sqlite-findings", "EXTRACTED")
    # shared inheritance: canonical concept ids declared on raw nodes become pointer stubs (no shared content copied)
    ctx.update(score=None, assertion="observed", review="supported")
    for rid, concepts in raw_shared.items():
        sid = raw_to_sem.get(rid)
        for concept in concepts:
            if sid in nodes and concept in shared_concepts:
                nodes.setdefault("shared:" + concept, {"labels": ["SharedConceptReference"], "props": {"name": concept}})
                link(sid, "REFERENCES_SHARED", "shared:" + concept, "shared_concepts")
    # canonical identity: program entities point at approved shared concepts. Nothing is copied: a stub carries the concept id plus
    # navigation pointers, and resolves against bb_approved_shared. Inference stays inference: it never becomes a Finding.
    def known(concept):   # evidence-backed only: a concept with no approved document behind it is not linked
        info = shared_concepts.get(concept) if isinstance(shared_concepts, dict) else None
        return bool(info.get("documents")) if isinstance(info, dict) else concept in shared_concepts

    def shared_stub(concept):
        info = shared_concepts.get(concept) if isinstance(shared_concepts, dict) else None
        info = info or {}
        nodes.setdefault("shared:" + concept, {"labels": ["SharedConceptReference"], "props": {
            "name": info.get("name") or concept, "id": concept, "kind": info.get("kind"), "documents": info.get("documents"),
            "top_documents": info.get("top", []), "shared_graph": "bb_approved_shared",
            "browse": "MATCH (c:KnowledgeConcept {id:'%s'})<-[:ABOUT]-(d:KnowledgeDocument) RETURN c,d" % concept}})
        return "shared:" + concept

    for sid, v in list(nodes.items()):
        props, labels = v["props"], v["labels"]
        if labels == ["Technology"]:
            key = taxonomy.resolve("technologies", props.get("product") or props.get("name") or "")
            concept = taxonomy.tech_concept(key) if key else None
            if concept and known(concept):
                ctx.update(score=None, assertion="inferred", review="needs_review")
                link(sid, "REFERENCES_SHARED", shared_stub(concept), "canonical-identity", "INFERRED", basis="technology-name")
        elif labels == ["Parameter"]:
            for tag in props.get("tags", []):
                for cls in taxonomy.classes_for_parameter(tag, props.get("name", "")):
                    concept = taxonomy.class_concept(cls)
                    if known(concept):
                        ctx.update(score=None, assertion="inferred", review="needs_review")
                        link(sid, "SUGGESTS_TESTING", shared_stub(concept), "parameter-heuristic", "INFERRED", basis="parameter-name:" + tag)
        elif labels in (["Vulnerability"], ["Finding"]) and props.get("cwe"):
            concept = taxonomy.cwe_concept(props["cwe"])
            if concept and known(concept):   # the CWE is data on the record (recon match or human-entered), so this link is not a guess
                ctx.update(score=None, assertion="human" if labels == ["Finding"] else "observed", review="supported")
                link(sid, "REFERENCES_SHARED", shared_stub(concept), "cwe-identity", "EXTRACTED", basis="cwe")
    # contextual materialisation: the bounded neighbourhood of every concept this program references (its documents, the typed
    # relations to standards or classes, and those concepts' documents), so exploration continues past the stub. Reference nodes
    # mirror bb_approved_shared; the source stays there, and the budget keeps big programs small.
    def materialise():
        budget = MATERIALISED
        stubs = sorted((k for k in nodes if k.startswith("shared:")), key=lambda k: -((shared_concepts.get(k[7:]) or {}).get("documents") or 0))

        def doc_nodes(stub, docs):
            nonlocal budget
            for doc in docs:
                did = "shareddoc:" + doc["id"]
                if did not in nodes:
                    if budget <= 0:
                        return
                    budget -= 1
                    display = knowledge_neighborhood.display_metadata(doc, document_metadata or {})
                    nodes[did] = {"labels": ["SharedDocumentReference"], "props": {
                        "name": display.get("title") or doc["path"].rsplit("/", 1)[-1],
                        "id": doc["id"], "path": doc["path"], "attribution": doc["attribution"][:240],
                        "shared_graph": "bb_approved_shared", "materialized": True,
                        **({"revision": display["revision"]} if display else {})}}
                ctx.update(score=None, assertion="structural", review="supported")
                link(did, "ABOUT", stub, "shared-membership", "EXTRACTED")

        for stub in stubs:
            info = shared_concepts.get(stub[7:]) or {}
            nodes[stub]["props"]["materialized"] = True
            doc_nodes(stub, info.get("docs", []))
            for rel in info.get("related", []):
                other = "shared:" + rel["id"]
                if other not in nodes:
                    if budget <= 0:
                        continue
                    budget -= 1
                    shared_stub(rel["id"])
                    nodes[other]["props"]["materialized"] = True
                a, b = (stub, other) if rel["direction"] == "out" else (other, stub)
                ctx.update(score=None, assertion="human", review="supported")   # typed relations come from the reviewed taxonomy
                link(a, "RELATES", b, "shared-relation", "EXTRACTED", kind=rel["relation"])
                doc_nodes(other, rel.get("docs", []))

    if isinstance(shared_concepts, dict):
        materialise()
    # experience / memory pointers (names and paths only, never content)
    ctx.update(score=None, assertion="inferred", review="needs_review")
    mem = Path(memory_root) if memory_root else None
    if mem and (mem / "technologies").is_dir():
        known = {p.name.lower(): p for p in (mem / "technologies").iterdir() if p.is_dir()}
        for tid, tv in [(k, v) for k, v in nodes.items() if v["labels"] == ["Technology"]]:
            hit = known.get(tv["props"]["product"])
            if hit:
                eid = "exp:technology:" + hit.name.lower()
                nodes.setdefault(eid, {"labels": ["ExperienceRef"], "props": {
                    "name": f"{hit.name} experience", "kind": "technology-experience", "path": f"memory/technologies/{hit.name}",
                    "notes": sum(1 for _ in hit.rglob("*.md"))}})
                link(tid, "HAS_EXPERIENCE", eid, "name-match", basis="technology name equals memory/technologies directory")
    if mem and scope and (mem / "programs" / scope).is_dir():
        for note in sorted((mem / "programs" / scope).rglob("*.md")):
            eid = f"exp:program:{note.relative_to(mem / 'programs')}"
            nodes.setdefault(eid, {"labels": ["ExperienceRef"], "props": {
                "name": note.stem[:80], "kind": "program-memory", "path": f"memory/programs/{note.relative_to(mem / 'programs')}",
                "bytes": note.stat().st_size}})
            for p in [x for x, y in nodes.items() if y["labels"] == ["Program"]]:
                link(p, "HAS_MEMORY", eid, "memory-file")
    # canonical identity + HuntGraph class mapping for every entity
    for sid, v in nodes.items():
        v["props"]["uid"] = hashlib.sha256(f"{scope}|{sid}".encode()).hexdigest()[:16]
        kind = kinds_raw.get(v["props"].get("raw_id"))
        if kind:
            v["props"]["hunt_kind"] = kind
            v["props"]["hunt_class"] = hunt.KIND_CLASS.get(kind, "other")
    semantic_nodes = {k: v for k, v in nodes.items()}
    # Program -> root assets that no one contains
    ctx.update(score=None, assertion="inferred", review="supported")
    contained = {b for (a, r, b) in edges if r == "HAS_SUBDOMAIN"}
    programs = [x for x, y in semantic_nodes.items() if y["labels"] == ["Program"]]
    for k, v in semantic_nodes.items():
        if v["labels"][0] == "Domain" and k not in contained:
            for p in programs:
                link(p, "HAS_ASSET", k, "derived-root", "INFERRED")
    quality = collections.Counter()
    for e in edges.values():
        scores, asserts, reviews = e.pop("_scores"), e.pop("_assert"), e.pop("_review")
        if scores:
            e["confidence_score"] = round(hunt.noisy_or(scores), 3)   # same aggregation HuntGraph uses
        if asserts:
            e["assertion"] = next((a for a in ASSERT_ORDER if a in asserts), sorted(asserts)[0])
            quality[f"assertion_{e['assertion']}"] += 1
        if reviews:
            e["review_status"] = "needs_review" if "needs_review" in reviews else sorted(reviews)[0]
            quality[f"review_{e['review_status']}"] += 1
    sem = {"nodes": semantic_nodes, "edges": edges}
    insight = _insight(sem)
    by_class = collections.Counter(v["labels"][0] for v in semantic_nodes.values())
    report = {"classes": dict(by_class), "relationships": dict(collections.Counter(r for (_, r, _) in edges)),
              "semantic_edges": len(edges), "raw_nodes": {k[4:]: v for k, v in cnt.items() if k.startswith("raw_")},
              "insight": {"nodes": len(insight["nodes"]), "edges": len(insight["edges"])},
              "tops": insight["tops"], "quality": dict(quality), "rejected_links": cnt.get("links_rejected", 0),
              "generation": hashlib.sha256(json.dumps(
                  [sorted(semantic_nodes), sorted(map(str, edges))]).encode()).hexdigest()[:32]}
    return sem, insight, report


HUBS = (("Subdomain", "SUBDOMAINS"), ("Technology", "TECH STACK"), ("Parameter", "PARAMETERS"),
        ("Endpoint", "ENDPOINTS"), ("Service", "SERVICES"), ("IP", "IPS"), ("EvidenceSource", "EVIDENCE SOURCES"),
        ("Observation", "OBSERVATIONS"), ("Finding", "FINDINGS"), ("Vulnerability", "CVE MATCHES"),
        ("ExperienceRef", "EXPERIENCE"), ("SharedConceptReference", "KNOWLEDGE"), ("SharedDocumentReference", "REFERENCES"))
TOP = {"Subdomain": 30, "Technology": 20, "Parameter": 25, "Service": 15, "IP": 10, "EvidenceSource": 15,
       "Observation": 10, "Finding": 20, "Vulnerability": 20, "ExperienceRef": 15, "SharedConceptReference": 20, "SharedDocumentReference": 20}


def _insight(sem):
    nodes, edges = sem["nodes"], sem["edges"]
    deg = collections.Counter()
    for (a, r, b), e in edges.items():
        deg[a] += e["evidence_count"]
        deg[b] += e["evidence_count"]
    out_n, out_e, tops = {}, {}, {}
    cls = collections.defaultdict(list)
    for k, v in nodes.items():
        cls[v["labels"][0]].append(k)
    cls["Subdomain"] += cls.get("Domain", [])
    crit = [k for k in cls["Vulnerability"] if nodes[k]["props"].get("severity") == "CRITICAL"]

    def score(k):
        p = nodes[k]["props"]
        return (SEVERITY.get(p.get("severity"), 0), deg[k], k)

    def hub(hid, name, cls_name, count, desc=""):
        out_n[hid] = {"labels": ["Hub"], "props": {"name": name, "class": cls_name, "count": count, "description": desc}}

    hub("hub:critical", "CRITICAL CANDIDATES", "Vulnerability", len(crit),
        "version-matched CVEs rated CRITICAL; candidates from recon, NOT validated findings")
    for k in sorted(crit, key=score, reverse=True)[:TOP["Vulnerability"]]:
        out_n[k] = nodes[k]
        out_e[("hub:critical", "INCLUDES", k)] = {"rank": len(out_e) + 1}
    for cname, hname in HUBS:
        members = cls.get(cname, [])
        hid = "hub:" + hname.lower().replace(" ", "-")
        hub(hid, hname, cname, len(members))
        if cname == "Vulnerability":
            continue
        ranked = sorted(members, key=score, reverse=True)
        if cname == "Parameter":  # keep security-relevant names visible even if rare
            ranked = sorted(members, key=lambda k: (bool(nodes[k]["props"]["tags"]), deg[k], k), reverse=True)
        keep = ranked[:TOP.get(cname, 0)]
        tops[hname] = [nodes[k]["props"]["name"] for k in keep[:5]]
        for i, k in enumerate(keep, 1):
            out_n[k] = nodes[k]
            out_e[(hid, "INCLUDES", k)] = {"rank": i, "score": deg[k]}
    # class-level summary edges (counts of evidence-backed semantic relationships)
    meta = collections.Counter()
    hubid = {c: "hub:" + h.lower().replace(" ", "-") for c, h in HUBS}
    hubid["Domain"] = hubid["Subdomain"]
    for (a, r, b), e in edges.items():
        ha, hb = hubid.get(nodes[a]["labels"][0]), hubid.get(nodes[b]["labels"][0])
        if ha and hb and ha != hb:
            meta[(ha, r, hb)] += 1
    for (ha, r, hb), c in meta.items():
        out_e[(ha, r, hb)] = {"count": c}
    # concrete cross-links between kept members
    for (a, r, b), e in edges.items():
        if a in out_n and b in out_n and r in ("RUNS", "EXPOSES", "AFFECTED_BY", "HAS_SUBDOMAIN", "MATCHED_PRODUCT",
                                              "RESOLVES_TO", "CNAME_TO", "EVIDENCED_BY", "AFFECTS", "HAS_EXPERIENCE", "HAS_MEMORY",
                                              "REFERENCES_SHARED", "SUGGESTS_TESTING", "RELATES", "ABOUT"):
            out_e[(a, r, b)] = {"evidence_count": e["evidence_count"]}
    # endpoint path groups: first path segment per host class, aggregated
    groups = collections.Counter()
    for k in cls.get("Endpoint", []):
        seg = "/" + (nodes[k]["props"]["path"].strip("/").split("/")[0] if nodes[k]["props"]["path"].strip("/") else "")
        groups[seg] += 1
    for seg, c in groups.most_common(15):
        gid = "group:" + seg
        out_n[gid] = {"labels": ["EndpointGroup"], "props": {"name": f"{seg}/ ({c})", "prefix": seg, "endpoints": c}}
        out_e[("hub:endpoints", "INCLUDES", gid)] = {"count": c}
    tops["ENDPOINTS"] = [f"{s}/" for s, _ in groups.most_common(5)]
    return {"nodes": out_n, "edges": out_e, "tops": tops}


# ---- publication: batched, generation-tagged, verified before old data is dropped -------------------

BATCH = 1000


def _clean(props):
    out = {}
    for k, v in props.items():
        if v is None:
            continue
        out[k] = json.dumps(v, sort_keys=True) if isinstance(v, (dict, set)) else v
    return out


def _content_hash(nodes, edges):
    """Hash of everything a reader can see (ids, labels, properties, edge properties): property-only changes republish."""
    h = hashlib.sha256()
    for k in sorted(nodes):
        labels, props = nodes[k]["labels"], nodes[k]["props"]
        if labels == ["SharedDocumentReference"]:
            props = {**props, "name": props["path"].rsplit("/", 1)[-1]}
            props.pop("revision", None)
        h.update(json.dumps([k, labels, props], sort_keys=True, default=str).encode())
    for k in sorted(edges, key=str):
        h.update(json.dumps([k, {a: (sorted(v) if isinstance(v, set) else v) for a, v in edges[k].items()}], sort_keys=True, default=str).encode())
    return h.hexdigest()[:32]


def replace_graph(config, graph_name, layer, nodes, edges, meta=None, batch=BATCH):
    """Replace one derived layer graph. Same safety model as the raw importer: new generation first, verify, then delete the old.

    Skips entirely when the live generation already equals the derived content. Entity identity is stable across
    generations (MERGE on id), so first_seen persists and last_seen advances; superseded generations stay as history.
    """
    gen = _content_hash(nodes, edges)
    g = knowledge_falkor._graph(config, writer=True, graph=graph_name, timeout=120)
    prev = g.query("MATCH (x:LayerGeneration {status:'complete'}) RETURN x.id,x.nodes ORDER BY x.at DESC LIMIT 1").result_set
    if prev and prev[0][0] == gen:
        return {"generation": gen, "skipped": True}
    ts = rd.now_iso()
    labels = sorted({l for v in nodes.values() for l in v["labels"]})
    for label in labels:
        assert re.fullmatch(r"[A-Za-z]{2,24}", label)
        try:
            g.query(f"CREATE INDEX FOR (n:{label}) ON (n.id)")
        except Exception as error:
            if "already indexed" not in str(error).lower():
                raise
    g.query("MATCH ()-[r]->() WHERE r.gen = $g DELETE r", {"g": gen})
    g.query("MERGE (x:LayerGeneration {id:$g}) SET x.status='building', x.name=$g, x.layer=$l, x.at=$ts",
            {"g": gen, "l": layer, "ts": ts})
    by_label = collections.defaultdict(list)
    for k, v in nodes.items():
        by_label[tuple(v["labels"])].append({"id": k, "props": _clean({**v["props"], "id": k})})
    for labels_t, rows in by_label.items():
        primary, extra = labels_t[0], labels_t[1:]
        set_extra = "".join(f" SET n:{l}" for l in extra)
        for i in range(0, len(rows), batch):
            g.query(f"UNWIND $rows AS r MERGE (n:{primary} {{id:r.id}}){set_extra} ON CREATE SET n.born=$g SET n += r.props, n.gen=$g, "
                    "n.first_seen=coalesce(n.first_seen,$ts), n.last_seen=$ts",
                    {"rows": rows[i:i + batch], "g": gen, "ts": ts})
    by_rel = collections.defaultdict(list)
    for (a, r, b), props in edges.items():
        assert REL.fullmatch(r)
        p = {k: (sorted(v) if isinstance(v, set) else v) for k, v in props.items() if v is not None}
        if "raw_relations" in p:
            p["raw_relations"] = ",".join(p["raw_relations"])
        by_rel[(nodes[a]["labels"][0], r, nodes[b]["labels"][0])].append({"a": a, "b": b, "props": p})
    totals = collections.Counter()
    for (la, r, lb), rows in by_rel.items():
        for i in range(0, len(rows), batch):
            g.query(f"UNWIND $rows AS e MATCH (a:{la} {{id:e.a}}),(b:{lb} {{id:e.b}}) CREATE (a)-[x:{r}]->(b) SET x += e.props, x.gen=$g",
                    {"rows": rows[i:i + batch], "g": gen})
        totals[r] += len(rows)
    live_n = g.query("MATCH (n) WHERE n.gen=$g RETURN count(n)", {"g": gen}).result_set[0][0]
    live_e = dict(g.query("MATCH ()-[r]->() WHERE r.gen=$g RETURN type(r),count(r)", {"g": gen}).result_set)
    if live_n != len(nodes) or live_e != dict(totals):
        raise ValueError(f"{layer} layer differs from derivation; previous generation retained")
    added = g.query("MATCH (n) WHERE n.gen=$g AND n.born=$g RETURN count(n)", {"g": gen, "ts": ts}).result_set[0][0]
    while g.query("MATCH (n) WHERE (n.gen IS NULL OR n.gen <> $g) AND NOT n:LayerGeneration WITH n LIMIT 5000 DETACH DELETE n RETURN count(n)",
                  {"g": gen}).result_set[0][0]:
        pass
    g.query("MATCH ()-[r]->() WHERE (r.gen IS NULL OR r.gen <> $g) AND type(r) <> 'SUPERSEDES' DELETE r", {"g": gen})
    g.query("MATCH (n:Asset) REMOVE n:Asset")  # retired generic label (version 1 layers)
    removed = max(0, (prev[0][1] or 0) + added - len(nodes)) if prev else 0
    rd.record_generation(g, "LayerGeneration", gen, ts, len(nodes), sum(totals.values()), added, removed, meta)
    return {"generation": gen, "nodes": len(nodes), "edges": dict(totals), "added": added, "removed": removed}


def sqlite_findings(db_path, workspace_slug):
    """Real findings for this program from SQLite (authoritative), read-only; no description/poc text."""
    if not db_path or not Path(db_path).is_file():
        return []
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        row = con.execute("select id from programs where workspace_slug=?", (workspace_slug,)).fetchone()
        if not row:
            return []
        cur = con.execute("select id,title,target,severity,status,cwe,cvss,confidence from findings where program_id=? order by id", (row[0],))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def publish_layers(config, slug, path, findings=(), shared_concepts=frozenset(), memory_root=None, meta=None,
                   document_metadata=None):
    sem, insight, report = derive(path, findings, scope=slug, shared_concepts=shared_concepts, memory_root=memory_root,
                                  document_metadata=document_metadata)
    sg, ig = rd.layer_names(slug)
    meta = {**(meta or {}), "derivation_version": VERSION}
    report["semantic_import"] = replace_graph(config, sg, "semantic", sem["nodes"], sem["edges"], meta)
    report["insight_import"] = replace_graph(config, ig, "insight", insight["nodes"], insight["edges"], meta)
    report["findings_from_sqlite"] = len(findings)
    report["layers"] = {"raw": rd.program_graph(slug), "semantic": sg, "insight": ig}
    return report


def reconcile_document_references(config, graph_name, metadata, *, apply=False):
    """Compare a single scoped layer with the approved snapshot; update display metadata only."""
    reader = knowledge_falkor._graph(config, graph=graph_name)
    rows = reader.ro_query(
        "MATCH (d:SharedDocumentReference) "
        "RETURN d.id,d.name,d.path,d.attribution,d.revision,d.shared_graph LIMIT $limit",
        {"limit": MATERIALISED + 1}, timeout=1500,
    ).result_set
    if len(rows) > MATERIALISED or len({row[0] for row in rows}) != len(rows):
        raise ValueError("Derived document references exceed their identity or size budget")
    invalid, updates = 0, []
    for key, title, path, attribution, revision, graph in rows:
        doc_id = key.removeprefix("shareddoc:") if isinstance(key, str) and key.startswith("shareddoc:") else None
        doc = metadata.get(doc_id)
        if (not doc or graph != knowledge_falkor.GRAPH or
                (path, attribution) != (doc["path"], doc["attribution"])):
            invalid += 1
            continue
        if (title, revision) != (doc["title"], doc["revision"]):
            updates.append({"id": key, **doc})
    if updates and apply:
        writer = knowledge_falkor._graph(config, writer=True, graph=graph_name)
        result = writer.query(
            "UNWIND $rows AS row MATCH (d:SharedDocumentReference {id:row.id,path:row.path,"
            "attribution:row.attribution,shared_graph:$shared_graph}) "
            "SET d.name=row.title,d.revision=row.revision RETURN count(d)",
            {"rows": updates, "shared_graph": knowledge_falkor.GRAPH}, timeout=1500,
        ).result_set
        if result != [[len(updates)]]:
            raise ValueError("Derived document references changed during metadata reconciliation")
    return {"references": len(rows), "stale": len(updates), "invalid": invalid}
