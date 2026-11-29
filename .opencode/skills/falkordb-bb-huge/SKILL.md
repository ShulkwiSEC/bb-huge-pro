---
name: falkordb-bb-huge
description: How to query BB-HUGE's FalkorDB graphs through the falkordb MCP (read-only): which graphs exist, their schema, and safe query habits. Use before running any graph query.
---

# BB-HUGE FalkorDB (read-only)

The `falkordb` MCP connects as a read-only account. Use `query_graph_readonly`; writes are refused.

| Graph | Content | Notes |
|---|---|---|
| `bb_approved_shared` | 11 approved documents + 15 canonical concepts | `KnowledgeDocument`, `KnowledgeConcept`; `ABOUT`, `REFERENCES_DOCUMENT`; every node has `name` |
| `bb_reference_discovery` | reviewed docs (Graphify structure) | `ReferenceNode {id,name,label,source_path,source_location,revision,attribution,approval}`; edges `CONTAINS`, `REFERENCES` with `confidence` |

Program graphs: when this MCP is started from `programs/<slug>/` of an authorized program it is scoped to that program's three read-only layers; from anywhere else program graphs are unreachable (`NOPERM` is expected, not a bug).

| Layer (per program) | Graph | Use |
|---|---|---|
| map | `bb_insight_<slug>` | start here: `MATCH (h:Hub) OPTIONAL MATCH (h)-[r:INCLUDES]->(m) RETURN h,r,m` |
| entities | `bb_semantic_<slug>` | `Subdomain`, `Domain`, `IP`, `Service`, `Technology`, `Endpoint`, `Parameter`, `Vulnerability`, `Observation`, `Finding`, `EvidenceSource`; edges carry `evidence_count`/`confidence` |
| raw | `bb_program_<slug>` | evidence; reach it from a semantic node via `raw_id` |

Entities carry `uid`, `first_seen`/`last_seen`, `raw_id`; edges carry `assertion` (observed/inferred/structural/human), `review_status` (`needs_review` marks facts a human has not confirmed) and `confidence_score`. `ExperienceRef` nodes point at memory notes (read the note itself via the memory tools; the graph holds only its path). History: `MATCH (x:LayerGeneration) RETURN x.status,x.added,x.removed,x.at ORDER BY x.at`.

`Vulnerability` rows are version-matched recon candidates (`validated:false`), not findings; `Finding` exists only for SQLite findings. `Parameter.tags` are name-based hints, not vulnerability claims. Full ontology and lenses: `documentations/system/23-semantic-knowledge-layers.md`.

Habits:
- Always `LIMIT` (hubs have thousands of neighbours); start with `MATCH (n:ReferenceNode) RETURN n.name, n.source_path LIMIT 20`.
- Cite `source_path` + `revision`/`attribution` from the node; do not present graph text as primary evidence.
- Discovery content is a derived projection: the Markdown file at the pinned commit is authoritative.
- `list_graphs` is denied; the names above are the contract.
