---
title: "24 — Unified knowledge ecosystem (architecture and runbook)"
tags:
  - Knowledge Graph
  - GraphRAG
  - Memory
---

# 24 — Unified knowledge ecosystem (architecture and runbook)

One canonical model, several synchronized representations. Nothing here uses an LLM, and nothing is imported for a
program unless an operator authorized it.

## Canonical model and who is authoritative

| Concern | Authority | Representations (all derived, all rebuildable) |
|---|---|---|
| Program facts, hypotheses, findings, reviews, history | **SQLite** (HuntGraph tables, `findings`, observations) | HuntGraph ontology (`app/services/graph_ontology.py`: classes, predicate registry, derivation, confidence, review, temporal validity) |
| Exported graph | HuntGraph rebuild writes `programs/<slug>/recon/GRAPH.graphify.json` | Graphify artifact (the explicit per-program path; never the repo-root graph) |
| Global knowledge | reviewed Markdown at a pinned git commit | `bb_approved_shared` (agent-retrievable), `bb_reference_discovery` (human discovery) |
| Persistent memory / experience | `memory/` Markdown | pointer-only `ExperienceRef` nodes (path + name, never content) |
| Queries | — | FalkorDB graphs, the official FalkorDB MCP, `bb_knowledge_search`, `bb_knowledge_status`, the portal `/knowledge` page |

The semantic layer reuses HuntGraph rather than defining a second model: every semantic edge carries HuntGraph's
`assertion` (observed / inferred / structural / human), `review_status` (supported / needs_review), a `confidence_score`
aggregated with HuntGraph's own `noisy_or`, and every entity carries `hunt_kind` / `hunt_class` from `KIND_CLASS`. Edges a
human rejected (`rejected_by_human`) are dropped.

## Layers per authorized program

| Layer | Graph | Contents |
|---|---|---|
| Raw | `bb_program_<slug>` | every artifact node/edge (`ReferenceNode`), scrubbed, with `first_seen`/`last_seen` |
| Semantic | `bb_semantic_<slug>` | typed entities (`Program, Domain, Subdomain, IP, Service, Technology, Endpoint, Parameter, Vulnerability, Observation, Finding, EvidenceSource, ExperienceRef`), evidence-counted relationships, canonical `uid`, `raw_id` drill-down |
| Insight | `bb_insight_<slug>` | hubs, top members, class-level summary edges (see doc 23 for lenses) |

Identity: `uid = sha256(scope|canonical key)[:16]`, stable across syncs; hosts lower-cased, IPv6 compressed, CVEs upper-cased,
endpoints keyed by method+host+path. History: each layer keeps its last 20 generations as `LayerGeneration` /
`ReferenceGeneration` nodes (`status: superseded`, chained with `SUPERSEDES`, with `added`, `removed`, `nodes`, `edges`, `at`,
`artifact_sha`, `derivation_version`); entities keep `first_seen`/`last_seen`. A layer whose derived content is unchanged is
skipped (incremental at layer granularity). Inheritance from global knowledge is by canonical reference only:
`SharedConceptReference` stubs (approved concept ids declared on raw nodes) and `HAS_EXPERIENCE` / `HAS_MEMORY` pointers to
`memory/technologies/<tech>` and `memory/programs/<slug>/`; no shared or private text is copied into a graph.

## Lifecycle (`scripts/knowledge-program`, `scripts/knowledge-sync`)
`discover` → **`authorize` / `authorize-all` (the only manual step)** → `provision` → `sync` → `verify` → `revoke` → `purge`.
- `discover`: every program with a graph artifact, authorized or not (metadata only).
- `authorize SLUG --retention-days N`: records operator authorization in `deployments/program-graph-authorizations.json`.
- `authorize-all --retention-days N`: a **standing authorization**: every program with its own `programs/<slug>/recon/GRAPH.graphify.json`, present or future, is authorized (recorded per program, `authorized_by` says "standing authorization") each time `knowledge-sync` runs. `revoke SLUG` opts a program out permanently (it joins `exclude`); `authorize SLUG` lifts the opt-out; `authorize-all --off` disables the standing rule.
- `provision`: creates `prog_<slug>_ro` (its three layers + shared, read-only) and `prog_<slug>_rw` (its three layers only), writes hashes to the ACL file and applies them **live** with `ACL LOAD` through the `lifecycle` account (which can do only `ACL LOAD`, `INFO` and `PING`). No container restart, no wildcard keys.
- `sync`: raw → semantic → insight, hash-gated on artifact bytes + SQLite findings + memory pointers + derivation version; memory guards: the host must have >= 1.5 GB available, artifacts over 1 GiB are refused, and a first import is deferred (`deferred: database N MB used + ~M MB needed vs B MB budget`) unless the database has room: it needs about 4x the artifact size (raw + two layers) for a first import and 2x for a refresh, and keeps 15% headroom below the container limit (`BB_KNOWLEDGE_DB_LIMIT_MB`, default 3072, matching compose `mem_limit: 3g`). Programs are processed smallest first, so a big program that does not fit is deferred, never fatal.
- `verify`: generation counts vs live counts per layer, artifact vs published hash, derivation version, no wildcard ACL, and isolation probes with the program's own accounts.
- `isolation`: every service and program account × every graph × read/write against the single intended policy (`program_lifecycle.intended_policy`); exit 1 on any deviation; also run by `knowledge-sync --apply` after any account change and at least every 6 hours.
- `revoke` (+ `--purge-now`) / `purge`: removes the three graphs, accounts, secrets and markers. SQLite and the workspace are untouched. `knowledge-sync` purges automatically on revocation, missing artifact or lapsed retention (retention clock restarts at each successful unchanged check).
- `knowledge-sync --apply` (user timer every 15 min) does the whole pass for every authorized program: auto-provision, sync, purge, isolation probe, status cache for the portal and `bb_knowledge_status`.

## Continuous operation (nothing to run by hand)
`scripts/install-knowledge-services` (called by `setup.sh`) installs everything once and is safe to re-run:
| Trigger | What fires it | Latency |
|---|---|---|
| `knowledge-watch.service` | any change to `programs/*/recon/GRAPH.graphify.json` (every HuntGraph rebuild), a new program workspace, `memory/technologies` or `memory/programs`, or the authorization file | ~1 min (20 s poll + 45 s quiet) |
| git hooks (`post-commit`, `post-merge`, `post-checkout`, `post-rewrite`) | any commit, merge, checkout or rebase; a marked block is added at the top of the existing Graphify hooks | immediate, throttled to 1/min |
| opencode plugin `.opencode/plugins/bb-knowledge-sync.js` | `session.created` and `session.idle` in any opencode session (program workspaces share this `.opencode`) | immediate, throttled to 1/5 min |
| `knowledge-sync.timer` | heartbeat every 15 min, and 2 min after boot | fallback |
All of them call `scripts/knowledge-trigger`, which starts `knowledge-sync.service` (a oneshot, so overlapping requests collapse). The sync itself is idempotent and hash-gated, so a trigger with nothing to do costs seconds.
`knowledge-stack.service` starts the database, Browser (127.0.0.1:13000) and MCP bridge at login (and at boot when linger is enabled), waiting for Docker; `run.py` also asks for the stack in the background when the app starts (`BB_KNOWLEDGE_AUTOSTART=0` disables). On a fresh machine the installer creates the state directory, secrets, a read-only operator and the service accounts, pulls the pinned image, and builds the venv.
Remove: `systemctl --user disable --now knowledge-stack.service knowledge-watch.service knowledge-sync.timer`; delete the `bb-knowledge-trigger` blocks from `.git/hooks/*`; delete `.opencode/plugins/bb-knowledge-sync.js`.

## Access model
| Account | Can |
|---|---|
| `publisher` | write `bb_approved_shared` |
| `discovery` | write `bb_reference_discovery` |
| `agent` | read shared + discovery (opencode/Claude MCP outside a program workspace) |
| `lifecycle` | `ACL LOAD` and read-only `INFO` (memory use) only |
| `prog_<slug>_ro` | read its 3 layers + shared (MCP started from `programs/<slug>/`) |
| `prog_<slug>_rw` | write its 3 layers (sync only) |
| `operator` | **currently full admin by an operator decision made outside this work** (see report); it is outside the policy matrix |

## Runbook
    scripts/knowledge-browser start                       # DB, Browser (127.0.0.1:13000), MCP bridge (127.0.0.1:16379)
    scripts/knowledge-program discover
    scripts/knowledge-program authorize <slug> --retention-days 30
    BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1 scripts/knowledge-program sync <slug>     # or wait for the timer
    scripts/knowledge-program verify <slug>
    scripts/knowledge-program isolation
    scripts/knowledge-program revoke <slug> --purge-now
    systemctl --user list-timers knowledge-sync.timer
The timer's unit needs `BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1` to import programs (retention purge runs regardless).

## Validation scripts (disposable, no network, synthetic data)
`scripts/verify-program-projection-lab` (import, layers, scoping, purge), `scripts/verify-program-lifecycle-lab` (authorize →
live provision → sync → verify → incremental/history → sibling isolation → revoke → purge/deprovision),
`scripts/verify-knowledge-native-lab` (Codex's native Browser/MCP lab).

## Known limits
- Layer replacement is generation-tagged and verified, not single-query atomic; readers can briefly see two generations.
- Incremental sync is per layer (skip when unchanged), not row-level diff; an artifact change republishes the changed layer.
- Entities deleted from a program disappear from the graph; their history survives only as counts in the generation record.
- `Finding` comes only from SQLite findings (no recon observation is promoted). 16 findings across 8 programs are populated; program `sca-gov-sd` has none. About 13 findings belong to programs that have no `GRAPH.graphify.json` yet, so they are in no graph until a HuntGraph rebuild produces that artifact (the standing authorization then picks the program up automatically).
- Heuristics are labelled: parameter tags (`heuristic: true`), product-to-technology matches (`INFERRED`, `needs_review`).

## GraphRAG Builder in the ecosystem
Reviewed documents enter through one engine (`knowledge_engine.py`; see [graphrag-builder.md](graphrag-builder.md)): portal, `bb knowledge`, `bb_knowledge` (MCP) and automation share dedup, jobs, ontology and human review. Approved sources are published into `bb_approved_shared` as reviewed documents with canonical concept ids and typed `RELATES` edges (see graphrag-builder.md); program semantic layers reference those concepts by canonical identity (`REFERENCES_SHARED`, inferred, reviewable). `bb knowledge context` shows the same links at read time, labelled observed / inferred / human / structural. SQLite stays authoritative; there is no separate Builder graph.

## Reference collections, taxonomy and contextual links
One reviewed vocabulary, `deployments/knowledge-taxonomy.json`, gives shared knowledge its canonical identities: vulnerability classes (`vulnerability:server-side-request-forgery`) with their aliases, CWE and OWASP mappings, technologies (`technology:wordpress`), and the parameter heuristics that suggest a class. It is published as an approved document, so `CLASSIFIED_AS` edges (class to `cwe:` and `owasp:` concepts) are real typed relations in `bb_approved_shared`.

**Reference cards.** The approved collections in `deployments/knowledge-reference-collections.json` (pinned to a Git commit: PayloadsAllTheThings, HowToHunt, AllAboutBugBounty, Sec-88, already ingested under `memory/kb`) and the migrated skills are published as small cards: title, license, original URL, repository path, a short summary, and a section outline with line numbers. The library stays stored once; a card is a navigable, attributed pointer with canonical concepts. HackTricks is not published: its license permits curated synthesis with citations, not a mirror (`scripts/hacktricks_source.py`), so it enters only through curated notes.

**Program links** (semantic layer, `bb_semantic_<slug>`), each with its provenance class:
| Edge | From | To | Assertion |
|---|---|---|---|
| `REFERENCES_SHARED` | Technology | `technology:*` | inferred, needs_review (name match) |
| `SUGGESTS_TESTING` | Parameter | `vulnerability:*` | inferred, needs_review (name heuristic) |
| `REFERENCES_SHARED` | Vulnerability | `cwe:*` | observed, supported (CWE on the record) |
| `REFERENCES_SHARED` | Finding | `cwe:*` | human, supported (CWE entered by a reviewer) |

Inferred edges never create or confirm a Finding. A `SharedConceptReference` stub carries the concept id, label, kind, document count, top document paths, and a ready-to-run `browse` Cypher string for `bb_approved_shared`. Programs stay isolated: their account reads only their own layers plus shared knowledge. The same identities back `bb knowledge context PROGRAM_ID`, the `bb_knowledge` tool and the Settings preview, which resolve concepts from the published manifest.

Browser walk-through (FalkorDB Browser, graph `bb_approved_shared`):
    MATCH (v:KnowledgeConcept {id:'vulnerability:server-side-request-forgery'})-[r:RELATES]->(s) RETURN v,r,s
    MATCH (v:KnowledgeConcept {id:'vulnerability:server-side-request-forgery'})<-[:ABOUT]-(d:KnowledgeDocument) RETURN v,d
and in a program's semantic graph: `MATCH (p)-[r:SUGGESTS_TESTING|REFERENCES_SHARED]->(c:SharedConceptReference) RETURN p,r,c LIMIT 50`, then run the stub's `browse` string in `bb_approved_shared`.

## Traversable context (FalkorDB Browser and HuntGraph)
A stub alone is a dead end, so each program layer materialises the **bounded neighbourhood of the concepts that program actually references**, built once from the published manifest (`app/services/knowledge_neighborhood.py`):

| Node / edge in `bb_semantic_<slug>` | Meaning | Provenance |
|---|---|---|
| `SharedConceptReference` | canonical concept (id, label, kind, document count) | pointer |
| `SharedDocumentReference` -`ABOUT`-> concept | up to 4 approved documents per concept (path, attribution, `shared_graph`) | structural |
| concept -`RELATES {kind:CLASSIFIED_AS}`-> concept | standards and classes, up to 6 per concept, plus 2 documents of each | human (reviewed taxonomy) |

Everything carries `materialized: true`; no document text is copied; at most 300 knowledge nodes per program (`MATERIALISED`); the insight layer gets `KNOWLEDGE` and `REFERENCES` hubs. Programs re-derive once whenever the approved concept set changes. A path therefore continues in one graph: `Finding -> cwe:cwe-79 <- class vulnerability:xss <- documents`, with the original attribution on the last node.

**HuntGraph** (`query_graph`, `bb hunt-graph query`, `bb_graph_query`, `GET /programs/N/graph`) shows the same neighbourhood as a read-time overlay, never stored in SQLite: `REFERENCES_CONCEPT` (tech name inferred; CWE on a finding human, on a CVE observed), `SUGGESTS_TESTING` (endpoint parameter name, inferred), `CLASSIFIED_AS` and `DOCUMENTED_BY`. Virtual nodes have `metadata.virtual: true` and kinds `knowledge_concept` / `knowledge_document`; the result carries a `knowledge` summary and at most 90 virtual nodes. `knowledge=0` turns it off. Start from a concept with `ref=concept:technology:wordpress` to walk back to the program entities that reference it. Inferred edges are `needs_review` and never create or confirm a finding.

Cypher (FalkorDB Browser, program graph): `MATCH p=(f:Finding)-[:REFERENCES_SHARED]->(:SharedConceptReference)<-[:RELATES]-(:SharedConceptReference)<-[:ABOUT]-(d:SharedDocumentReference) RETURN p LIMIT 25`
