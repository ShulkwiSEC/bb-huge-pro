---
title: "23 — Semantic knowledge layers (raw → entities → map)"
tags:
  - Knowledge Graph
  - GraphRAG
  - Memory
---

# 23 — Semantic knowledge layers (raw → entities → map)

Per authorized program, three FalkorDB graphs, all derived from the program's explicit artifact
`programs/<slug>/recon/GRAPH.graphify.json` (and SQLite findings). No LLM; same input gives the same output.

| Layer | Graph | What it is |
|---|---|---|
| Raw evidence | `bb_program_<slug>` | Every Graphify node/edge as `ReferenceNode`, scrubbed, provenance intact. Source of truth for the other layers. |
| Semantic entities | `bb_semantic_<slug>` | Typed entities and relationships. Each node keeps `raw_id` (the raw layer's `ReferenceNode.id`) for drill-down; each edge keeps `evidence_count`, `raw_relations`, `confidence`. |
| Insight map | `bb_insight_<slug>` | `Hub` nodes per class, their top members, class-to-class summary edges, endpoint path groups. The "knowledge map". |

Isolation is unchanged: the program's read account sees its three graphs plus `bb_approved_shared`; its write account only its three graphs; purge (revocation, missing artifact, lapsed retention) removes all three.

## Ontology (labels)
`Program`, `Domain`, `Subdomain`, `IP` (assets carry `asset: true`; no shared label so each class gets its own Browser colour), `Service` (host:port), `Technology` (name[:version]), `Endpoint` (method + host + path, query stripped), `Parameter` (query-string name only; never values), `Vulnerability` (CVE; `validated:false`), `Observation`, `Finding`, `EvidenceSource` (`kind`: artifact, pipeline_job, tool). Insight adds `Hub`, `EndpointGroup`.

Rules that matter:
- **Finding** comes only from SQLite `findings` for the program (no description/PoC text). Recon observations are never promoted to findings. Program #83 currently has 0 findings, so `FINDINGS` is an empty hub.
- **Vulnerability** is a *version-matched candidate* from recon; severity = strongest of the CVE node and the CVSS text in citing observations. `CRITICAL CANDIDATES` is not a list of validated findings.
- **Domain vs Subdomain:** a host that contains other hosts, or hangs directly off the program, is a `Domain`.
- **Endpoint** entities merge raw rows that differ only by query string (`evidence_count` says how many); `Parameter.tags` (`redirect`, `file-path`, `identifier`, `credential-like`, `search-input`) are name-rule *hints* (`heuristic: true`), not vulnerability claims.
- **MATCHED_PRODUCT** (Vulnerability → Technology) is inferred from the observation's rationale text (`apache 2.4.6 · CVSS …`) by exact product(+version) match; `basis` says which. It is `INFERRED`.
- **DISCOVERED** (EvidenceSource job → Subdomain) is aggregated over the job's endpoints.
- Not modelled (no source): ASNs, response status codes. Collections and pipeline artifacts are structural and skipped.

## Identity, evidence, history (added in derivation version 3)
Every entity has a stable `uid`, `first_seen`/`last_seen`, `hunt_kind`/`hunt_class` (HuntGraph's class), and `raw_id`. Every
edge has `evidence_count`, `raw_relations`, `confidence`, and (from HuntGraph) `assertion`, `review_status`, `confidence_score`
(noisy-or). `ExperienceRef` nodes are pointers to `memory/technologies/<tech>` and `memory/programs/<slug>/` notes; they hold
a path and a name, never content. Full architecture and lifecycle: doc 24.

## Relationships
`HAS_ASSET`, `HAS_SUBDOMAIN`, `RESOLVES_TO`, `CNAME_TO`, `EXPOSES`, `RUNS`, `HAS_ENDPOINT`, `HAS_PARAMETER`, `HAS_OBSERVATION`, `REFERENCES`, `AFFECTED_BY`, `MATCHED_PRODUCT`, `EVIDENCED_BY`, `DISCOVERED`, `AFFECTS` (Finding → Subdomain), `HAS_EXPERIENCE` (Technology → ExperienceRef), `HAS_MEMORY` (Program → ExperienceRef), `REFERENCES_SHARED` (entity → approved shared concept stub), `INCLUDES` (Hub → member). History: `SUPERSEDES` between `LayerGeneration` nodes.

## Lenses (read-only Cypher; use the Browser caption `name`)
Insight graph `bb_insight_<slug>`:
    MATCH (h:Hub) OPTIONAL MATCH (h)-[r:INCLUDES]->(m) RETURN h,r,m                       -- the knowledge map
    MATCH (a:Hub)-[r]->(b:Hub) RETURN a,r,b                                                 -- class skeleton with counts
    MATCH (:Hub {name:'CRITICAL CANDIDATES'})-[:INCLUDES]->(v)<-[r:AFFECTED_BY]-(s) RETURN s,r,v LIMIT 60
    MATCH (v:Vulnerability)-[r:MATCHED_PRODUCT]->(t:Technology) RETURN v,r,t LIMIT 60
Semantic graph `bb_semantic_<slug>`:
    MATCH (s:Subdomain {name:'<host>'})-[r]-(x) WHERE NOT x:Endpoint RETURN s,r,x LIMIT 100
    MATCH (p:Parameter) WHERE size(p.tags)>0 MATCH (e:Endpoint)-[r:HAS_PARAMETER]->(p) RETURN p,r,e LIMIT 60
    MATCH (s:Subdomain)-[a:RUNS]->(t:Technology)<-[b:MATCHED_PRODUCT]-(v:Vulnerability {severity:'CRITICAL'}) RETURN s,a,t,b,v LIMIT 60
    MATCH (s:Subdomain {name:'<host>'})-[r:EVIDENCED_BY]->(e:EvidenceSource) RETURN s,r,e LIMIT 25
    MATCH (p:Program)-[:HAS_ASSET]->(d:Domain)-[r:HAS_SUBDOMAIN]->(s:Subdomain) RETURN p,d,r,s LIMIT 80
Drill-down: take `raw_id` from any semantic node, then in `bb_program_<slug>`: `MATCH (n:ReferenceNode {id:'<raw_id>'}) RETURN n`.
Always `LIMIT` expansions: hubs have thousands of neighbours (`Endpoint` is 100k+).

## Operations
`scripts/knowledge-sync --apply` refreshes all three layers when the artifact or SQLite findings change (marker = artifact hash + findings + derivation `VERSION`). Bump `semantic_graph.VERSION` when the derivation changes. Layer publication is batched and generation-tagged: new data is verified before the previous generation is deleted; a failed layer leaves the raw layer and the previous layer generation intact.
Opencode: `scripts/falkordb-mcp` started from `programs/<slug>/` of an authorized program uses that program's read account (its three layers + shared); from anywhere else it uses the shared-only `agent` account.
