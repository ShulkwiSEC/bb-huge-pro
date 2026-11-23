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
from collections import deque
from pathlib import Path

from app import db
from app.models import Asset, Endpoint, Finding, Hypothesis, Observation, Program, ReconEntry, TargetEntity, TargetRelationship
from app.workspaces import _atomic_write, ensure_program_workspace

HOST_RE = re.compile(r"^[a-z0-9_-]+(\.[a-z0-9_-]+)+$")
HOST_IN_TEXT = re.compile(r"[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9_-]+)*\.[a-z]{2,}")
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,}", re.I)
URL_SAMPLE = 25
CVE_CAP = 10  # top CVEs (by score) linked per host; the rest are only counted (cve_total)
ENDPOINT_CAP = 20  # portal endpoints per host that become nodes; hypothesis/finding-linked ones always do
DERIVED = ("observed", "inferred")  # manual assertions survive a rebuild


def _ref(kind: str, key: str) -> str:
    key = str(key)
    if len(kind) + len(key) + 1 > 190:
        key = key[:150] + "~" + hashlib.sha1(key.encode()).hexdigest()[:8]
    return f"{kind}:{key}"


def norm_host(value) -> str | None:
    """'https://*.A.com:443/x' -> 'a.com'; None when it is not host-shaped."""
    v = str(value or "").strip().lower()
    v = re.sub(r"^[a-z]+://", "", v).split("/")[0].split("?")[0]
    v = re.sub(r":\d+$", "", v).lstrip("*.")
    return v if HOST_RE.match(v) else None


class _Graph:
    def __init__(self, program: Program):
        self.slug = program.workspace_slug or str(program.id)
        self.root = _ref("program", self.slug)
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple, dict] = {}
        self.node(self.root, "program", self.slug, program.name, "observed", "program")

    def node(self, ref, kind, key, label, assertion="observed", source="", **meta):
        cur = self.nodes.get(ref)
        if cur:
            cur["metadata"].update({k: v for k, v in meta.items() if v not in (None, "", [], {})})
            cur["sources"].add(source)
            return ref
        self.nodes[ref] = {"ref": ref, "kind": kind, "key": str(key)[:190], "label": str(label)[:300],
                           "assertion": assertion, "sources": {source},
                           "metadata": {k: v for k, v in meta.items() if v not in (None, "", [], {})}}
        return ref

    def edge(self, src, rel, dst, assertion="observed", evidence=None):
        if src != dst:
            self.edges.setdefault((src, rel, dst), {"assertion": assertion, "evidence_ref": evidence})

    def host(self, name, source, **meta):
        return self.node(_ref("host", name), "host", name, name, "observed", source, **meta)

    def link_hosts(self):
        """Attach each host to its nearest known ancestor host, else the root."""
        hosts = {n["key"] for n in self.nodes.values() if n["kind"] == "host"}
        for name in hosts:
            parts = name.split(".")
            parent = next((".".join(parts[i:]) for i in range(1, len(parts) - 1) if ".".join(parts[i:]) in hosts), None)
            self.edge(_ref("host", parent) if parent else self.root, "contains", _ref("host", name))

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
                self.edge(self.root, "contains", ref, "inferred")


def _jsonl(path: Path):
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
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


def _ingest_db(g: _Graph, program: Program):
    assets = {}
    for a in Asset.query.filter_by(program_id=program.id).all():
        h = norm_host(a.identifier)
        if h:
            ref = g.host(h, "portal", live=a.live, status=a.last_status_code, title=a.last_title, env=a.environment, asset_id=a.id)
        else:
            ref = g.node(_ref("asset", a.identifier), "asset", a.identifier, a.identifier, "observed", "portal", asset_id=a.id, asset_kind=a.kind)
        assets[a.id] = ref
        for t in json.loads(a.technologies_json or "[]"):
            g.edge(ref, "runs", g.node(_ref("tech", t.lower()), "tech", t.lower(), t, "observed", "portal"))
    for r in ReconEntry.query.filter_by(program_id=program.id).all():
        if r.category in ("subdomain", "domain") and (h := norm_host(r.value)):
            g.host(h, "portal", recon_source=r.source)
        elif r.category == "ip":
            g.node(_ref("ip", r.value), "ip", r.value, r.value, "observed", "portal")
        else:
            g.node(_ref(r.category, r.value), r.category, r.value, r.value, "observed", "portal", recon_source=r.source)
    endpoints, per_asset = {}, {}
    pinned = {x for (x,) in db.session.query(Hypothesis.endpoint_id).filter(Hypothesis.program_id == program.id, Hypothesis.endpoint_id.isnot(None))} | \
             {x for (x,) in db.session.query(Finding.endpoint_id).filter(Finding.program_id == program.id, Finding.endpoint_id.isnot(None))}
    for e in Endpoint.query.join(Asset).filter(Asset.program_id == program.id).order_by(Endpoint.id).yield_per(1000):
        parent = assets.get(e.asset_id)
        if not parent:
            continue
        per_asset[parent] = per_asset.get(parent, 0) + 1
        if e.id in pinned or per_asset[parent] <= ENDPOINT_CAP:  # rest only counted on the host
            ep = g.node(_ref("endpoint", f"{e.method} {g.nodes[parent]['key']}{e.path}"), "endpoint", f"{g.nodes[parent]['key']}{e.path}",
                        f"{e.method} {g.nodes[parent]['key']}{e.path}", "observed", "portal", status=e.status_code, auth_required=e.auth_required)
            g.edge(parent, "serves", ep)
            endpoints[e.id] = ep
    for parent, n in per_asset.items():
        g.nodes[parent]["metadata"]["endpoint_count"] = n

    def hosts_in(text):
        return [_ref("host", h) for h in dict.fromkeys(HOST_IN_TEXT.findall((text or "").lower())) if _ref("host", h) in g.nodes]

    obs = {}
    for o in Observation.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("observation", o.id), "observation", o.id, o.title, "observed", "portal", status=o.status, priority=o.priority,
                     confidence=o.confidence, category=o.category)
        obs[o.id] = ref
        for h in hosts_in(f"{o.title} {o.summary}") or [g.root]:
            g.edge(h, "has_observation", ref, "inferred" if h != g.root else "observed")
        for c in CVE_RE.findall(f"{o.title} {o.summary}"):
            g.edge(ref, "references", g.node(_ref("cve", c.upper()), "cve", c.upper(), c.upper(), "inferred", "observation"), "inferred")
    hyps = {}
    for h in Hypothesis.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("hypothesis", h.id), "hypothesis", h.id, h.title, "observed", "portal", status=h.status, cwe=h.cwe, severity_hint=h.severity_hint)
        hyps[h.id] = ref
        parents = [obs[h.observation_id]] if h.observation_id in obs else []
        if h.endpoint_id in endpoints:
            parents.append(endpoints[h.endpoint_id])
        elif h.asset_id in assets:
            parents.append(assets[h.asset_id])
        for p in parents or [g.root]:
            g.edge(p, "suggests" if p in obs.values() else "targeted_by", ref)
    for f in Finding.query.filter_by(program_id=program.id).all():
        ref = g.node(_ref("finding", f.id), "finding", f.id, f.title, "observed", "portal", severity=f.severity, status=f.status,
                     lifecycle=f.lifecycle_state, cwe=f.cwe, report_path=f.report_path)
        parents = [hyps[f.hypothesis_id]] if f.hypothesis_id in hyps else []
        if f.endpoint_id in endpoints:
            parents.append(endpoints[f.endpoint_id])
        elif f.asset_id in assets:
            parents.append(assets[f.asset_id])
        parents = parents or hosts_in(f"{f.target} {f.title}")[:1] or [g.root]
        for p in parents:
            g.edge(p, "confirmed_by" if p in hyps.values() else "affected_by", ref)


def _write_artifacts(g: _Graph, recon: Path):
    nodes = sorted(g.nodes.values(), key=lambda n: n["ref"])
    lines = [json.dumps({"type": "node", **{**n, "sources": sorted(s for s in n["sources"] if s)}}, sort_keys=True, ensure_ascii=False) for n in nodes]
    lines += [json.dumps({"type": "edge", "source": s, "relation": r, "target": d, **meta}, sort_keys=True, ensure_ascii=False)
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
    nodes = [{"id": nid(n["ref"]), "label": n["key"] if n["kind"] != "endpoint" else n["label"], "norm_label": n["key"].lower(),
              "file_type": "recon", "recon_kind": n["kind"], "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl",
              "source_location": n["ref"] + (" | " + summary(n) if summary(n) else ""), "community_name": f"recon:{g.slug}", **{f"m_{k}": v for k, v in n["metadata"].items() if isinstance(v, (str, int, float, bool))}}
             for n in g.nodes.values()]
    links = [{"source": nid(s), "target": nid(d), "relation": r, "confidence": "EXTRACTED" if m["assertion"] == "observed" else "INFERRED",
              "confidence_score": 1.0 if m["assertion"] == "observed" else 0.7, "weight": 1.0, "source_file": f"{rel_root}/recon/GRAPH.generated.jsonl"}
             for (s, r, d), m in g.edges.items()]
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


def rebuild_graph(program: Program) -> dict:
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
         "source_ref": s, "relation": r, "target_ref": d, "assertion": m["assertion"], "evidence_ref": m["evidence_ref"]}
        for (s, r, d), m in g.edges.items()])
    db.session.commit()
    _write_artifacts(g, recon)
    _write_graphify(g, recon, f"programs/{g.slug}")
    return {"root": g.root, "nodes": len(g.nodes), "edges": len(g.edges), "merged_into_shared": merge_into_shared(recon)}


# ── query interface ─────────────────────────────────────────────────────────

def _load(program_id: int):
    nodes = {_ref(e.kind, e.canonical_key): e for e in TargetEntity.query.filter_by(program_id=program_id)}
    rels = TargetRelationship.query.filter_by(program_id=program_id).all()
    return nodes, rels


def resolve(nodes: dict, ref: str) -> str | None:
    """Exact ref, else a unique substring match on the ref (e.g. 'api.ezviz.com')."""
    if ref in nodes:
        return ref
    hits = [r for r in nodes if ref.lower() in r.lower()]
    exact = [r for r in hits if r.split(":", 1)[-1].lower() == ref.lower()]
    pool = exact or hits
    if len(pool) > 1 and f"host:{ref.lower()}" in pool:  # a bare hostname means the host, not its takeover/port nodes
        return f"host:{ref.lower()}"
    return pool[0] if len(pool) == 1 else None


def query_graph(program_id: int, ref: str | None = None, depth: int = 1, direction: str = "out",
                relation: str | None = None, kind: str | None = None, limit: int = 200) -> dict:
    """Traverse around `ref` (default: the root). direction: out | in | both | lineage.
    `lineage` returns the shortest path(s) back to the program root. With no `ref`,
    lists nodes of `kind`."""
    nodes, rels = _load(program_id)
    if not ref:
        found = sorted((n.to_dict() for n in nodes.values() if not kind or n.kind == kind),
                       key=lambda d: -(d["metadata"].get("tier_score") or 0))[:limit]  # most promising first
        return {"nodes": found, "edges": [], "text": "\n".join(f"{_ref(n['kind'], n['canonical_key'])}  {n['label']}  {n['metadata'].get('tier', '')}" for n in found)}
    start = resolve(nodes, ref)
    if not start:
        return {"error": f"no unique node matches {ref!r}", "nodes": [], "edges": []}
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
    return {"start": start, "nodes": [nodes[r].to_dict() for r in keep if r in nodes], "edges": [r.to_dict() for r in edges],
            "text": "\n".join(f"{r.source_ref} -{r.relation}-> {r.target_ref}" for r in edges)}
