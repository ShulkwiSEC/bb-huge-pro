# Pattern Intelligence Architecture

Status: proposed design; no production implementation exists yet.

Decision: keep reviewed Pattern definitions as concise Markdown notes with typed YAML
frontmatter, compile them into indexed tables in the existing portal database, and keep
program-specific Pattern instances and evidence in that database. Graphify remains a derived
associative-discovery graph; it does not own matching or operational truth.

This design answers the three critical questions directly:

- An observation is normalized into trusted signals, which hit indexed posting lists, then a
  small candidate set is evaluated by deterministic predicates and constrained graph matching.
  No memory-tree scan and no per-Pattern LLM call occur on the query path.
- A human edits the authoritative note under `memory/patterns/` and reviews it in Git or
  Obsidian.
- A compiler validates the changed note and replaces its derived rows in one database
  transaction. The last good generation remains usable if validation fails. Graphify refresh is
  downstream and never blocks matching.

## 1. Current architecture findings

The repository already has most of the boundaries Pattern Intelligence needs:

| Concern | Current owner | Evidence |
|---|---|---|
| Structured operational truth | Flask-SQLAlchemy portal database | `app/models.py`, `app/routes/api.py` |
| Agent transport | Thin MCP-to-REST bridge | `mcp_server.py` |
| Reusable knowledge | Git-tracked Obsidian vault | `memory/MEMORY.md`, `memory/operations/knowledge-capture.md` |
| Associative recall | Derived NetworkX node-link JSON | `graphify-out/graph.json`, Graphify 0.9.61 |
| Per-program artifacts | Ignored program workspaces | `app/workspaces.py`, `memory/architecture/program-workspaces.md` |
| Execution continuity | Immutable checkpoints plus CAS `HEAD` | `app/continuity.py`, `documentations/agent-continuity/README.md` |
| Provider integration | Canonical `.claude/`, generated Codex/OpenCode harnesses | `.claude/settings.json`, `.claude/hooks/` |

The current signal lifecycle is already useful and remains unchanged:

```text
Observation -> Hypothesis -> Finding
```

`Program.tech_stack`, ReconEntry, Asset, Endpoint, Identity, CoverageCheck, and the untyped
`TargetContext.data` JSON provide pieces of a target model. They do not currently represent
arbitrary actors, objects, states, trust boundaries, or relationships.

`memory/patterns/patterns.md` currently defines a Pattern narrowly as a recon-signal-to-hypothesis
mapping. `memory/patterns/verint-cloud-wfo-mobile-client.md` is already closer to the broader model:
it combines architecture, fingerprints, negative signals, a dead end, and a next investigation.
The new model broadens rather than discards that knowledge.

Graphify 0.9.61 provides text-ranked seed selection, BFS/DFS traversal, shortest paths,
reverse traversal, clustering, and derived graph exports. Its current `graphify update` path includes
Markdown files supported by deterministic extractors and reconciles authored Markdown links. A
rebuild during this design indexed the new architecture note as 62 AST nodes. Rich semantic body
extraction is a separate optional path. Graphify does not expose a transactional Pattern registry,
typed predicate evaluation, or constrained subgraph matching, so its graph is valuable for
discovery and explanation but is not a safe runtime matcher or source of truth.

## 2. Requirements

### Functional

1. Store reusable definitions once and link any number of program instances to them.
2. Represent recognition signals, safe predicates, optional graph fragments, relationships,
   actions, constraints, provenance, lifecycle, and maturity.
3. Retrieve by ID, filters, signal overlap, dependency, reverse relationship, text, program,
   and historical outcome.
4. Match in deterministic stages and return an evidence-backed trace.
5. Compose applicable Patterns without duplicate actions or invalid dependency order.
6. Preserve observed, inferred, predicted, and confirmed facts as distinct states.
7. Accept proposals from hunts while requiring review before trusted definitions change.
8. Return compact recognition, planning, or execution projections instead of whole notes.

### Non-functional

- Local-first and offline; no required server other than the existing portal.
- Git-diffable, Obsidian-readable canonical knowledge.
- Millisecond indexed retrieval at 50,000 definitions.
- Safe with at least two concurrent agents and one database writer at a time.
- Atomic writes, deterministic rebuilds, explicit schema versions, and inspectable match traces.
- No target-controlled text can mutate trusted definitions or become executable instructions.
- Matching correctness does not depend on embeddings, an LLM, or Graphify availability.

## 3. Query workload

| Query | Input | Output | Frequency |
|---|---|---|---|
| Direct lookup | Pattern ID + projection | One definition view | Very high |
| Metadata filter | facets, maturity, status, tags | Page of Pattern IDs | High |
| Candidate retrieval | normalized signal IDs | ranked candidate IDs | Very high |
| Predicate evaluation | candidate + target facts | pass/fail/unknown trace | Very high |
| Structural match | target graph signature + candidate | bindings and missing edges | Medium |
| Dependency expansion | Pattern IDs | ordered transitive dependencies | High |
| Composition | applicable Pattern IDs + policy | deduplicated action DAG | Medium |
| Reverse lookup | related Pattern/capability/signal | referring definitions | Medium |
| Program instances | program + state/Pattern | instances and evidence | High |
| Provenance | Pattern or match ID | supporting/contradicting records | Medium |
| Historical effectiveness | Pattern + context filters | outcome aggregate | Medium |
| Supersession/history | Pattern ID/version | current replacement and Git reference | Low |
| Text discovery | vague operator phrase | FTS-ranked definitions | Medium |
| Near-duplicate proposal | proposed structured definition | likely merge/specialize candidates | Low |
| Incremental invalidation | changed fact or Pattern | affected programs/candidates | High |

The hot path is candidate retrieval, not prose search. Full-text and semantic search help a human
find a concept; they do not activate a Pattern.

## 4. Architecture decision record

### Context

One representation cannot be simultaneously pleasant to edit, transactional under concurrent
agents, indexed for many query shapes, compact for LLM context, and compatible with Graphify.

### Candidates

Scores are relative: 5 is best; for complexity, 5 means least complex.

| Candidate | Query | Human/Git | Concurrency | Graph | Evolution | Token use | Complexity | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Markdown only | 1 | 5 | 2 | 3 | 3 | 1 | 5 | Reject: query-time scans |
| Markdown + generated JSON | 4 | 5 | 2 | 3 | 3 | 4 | 4 | Viable small-system fallback |
| Markdown + SQLite index | 5 | 5 | 4 | 4 | 5 | 5 | 4 | Recommended core |
| SQLite canonical + Markdown views | 5 | 2 | 4 | 4 | 4 | 5 | 3 | Reject: poor canonical UX/diffs |
| Graphify as canonical/runtime | 2 | 3 | 1 | 5 | 2 | 2 | 2 | Reject: wrong ownership/capabilities |
| Embedded key-value store | 4 | 2 | 3 | 2 | 2 | 4 | 2 | Reject: reinvents relational indexes |
| External graph/vector database | 5 | 2 | 4 | 5 | 3 | 4 | 1 | Defer: violates local simplicity |

### Decision

Use a hybrid with three explicit layers:

```text
Trusted human knowledge                    Operational truth
memory/patterns/**/*.md                    portal observations/target facts/instances
             |                                           |
             +----------- validate + compile ------------+
                                 |
                     existing portal database
              derived registry + canonical instances
                                 |
              PatternRegistry concrete service module
                  |                           |
         compact agent projections       match traces

Canonical notes --batch refresh--> Graphify --associative discovery only
```

The derived registry belongs in the existing portal database, not a second SQLite file. This
reuses SQLAlchemy, migrations, WAL, busy timeout, backups, API authentication, and program joins.
It also preserves `DATABASE_URL` as the future escape hatch. Derived and canonical tables are
distinguished by contract, not by creating another storage engine.

The service is a concrete `app/patterns.py` module or small package, not an interface hierarchy.
Routes and MCP wrappers call it; hunting code never parses Markdown directly. A later backend can
change behind those functions if evidence requires it.

### Deployment and compiler location

The checked-out `memory/` tree is the canonical source. A Docker deployment must bind-mount it
read-only as `./memory:/app/memory:ro`; the copy baked into an image is only a build snapshot. The
compiler is an explicit local CLI operation executed with the same runtime configuration and
`DATABASE_URL` as the portal. Under Compose that means executing the command in the `bb-huge`
service, not running a host-default SQLite command against a second `instance/` directory.

The portal never edits canonical notes or compiles them implicitly at startup. For SQLite, the
compiler takes an OS `fcntl.flock` on a stable lock file beside the authoritative database, using
the existing technique in `app/continuity.py`. Supporting a non-filesystem database requires a
database-native compiler lock before concurrent builds are enabled.

### Consequences

- A compile step is mandatory after a trusted definition change.
- Runtime reads remain available from the last valid generation during a failed rebuild.
- A container deployment must expose the live canonical notes and the authoritative database to
  the same compiler runtime; `bb patterns doctor` fails on a deployment/digest mismatch.
- The portal backup contains both reconstructible registry rows and irreplaceable instances;
  restore tooling must know the distinction.
- Graphify can lag without affecting matching.

## 5. Canonical and derived data

| Data | Authority | Notes |
|---|---|---|
| Definition metadata, predicate, graph fragment, actions, narrative | `memory/patterns/**/*.md` | Git history; reviewed/trusted |
| Definition lifecycle and maturity | Same Pattern note | Operator-reviewed; never auto-promoted |
| Stable provenance references | Same note | Sanitized sources only |
| Pattern proposals | Portal | Untrusted until reviewed |
| Program Pattern instances, bindings, evidence, outcomes | Portal | Operational truth |
| Target entities/relationships not already modeled | Portal | Program-specific truth |
| Compiled definitions, terms, edges, optional FTS/projection cache | Portal registry tables | Derived; rebuildable |
| Match score and trace | Portal instance/match records | Recomputed when dirty; evidence retained |
| Aggregate success/failure counts | Query/materialized derived data | Never copied into Pattern notes |
| Graphify graph and exports | `graphify-out/` | Derived; never hand-edited |
| Execution cursor | `.bb-continuity/` | References Pattern/instance IDs; not knowledge |
| Embeddings | Optional generated cache | Deferred; always discardable |

Definitions never contain per-program mutable statistics. Program instances never copy the
definition body. They retain `pattern_id`, definition version, and spec hash so a historical match
can be explained after the definition evolves.

## 6. Canonical Pattern schema

One Markdown file is the atomic unit. YAML frontmatter holds the machine contract; Markdown holds
the explanation. PyYAML should become an explicit dependency because the current environment has
it transitively but `requirements.txt` does not declare it.

```markdown
---
schema_version: 1
pattern_id: pat_7b68ebf89276450b8b13fd1739e20f31
version: 1
name: Persistent user content reaches a privileged renderer
aliases: [stored content in admin console]
facets: [structural, behavioral, analytical]
status: active
maturity: experimental
review_after: 2027-03-01
tags: [content-flow, trust-boundary, privileged-ui]
signals:
  required: [content.user_controlled, sink.persistent, consumer.privileged]
  optional:
    - {id: render.html, weight: 2}
    - {id: role.internal_operator, weight: 1}
  negative: [render.text_only]
predicate:
  all:
    - {signal: content.user_controlled}
    - {signal: sink.persistent}
    - any:
        - {signal: render.html}
        - {edge: [object, rendered_by, privileged_interface]}
graph:
  nodes:
    - {key: actor, kind: actor, required: true}
    - {key: object, kind: object, required: true}
    - {key: privileged_interface, kind: interface, required: true}
    - {key: privileged_role, kind: role, required: false}
  edges:
    - {from: actor, relation: creates, to: object, required: true}
    - {from: object, relation: rendered_by, to: privileged_interface, required: true}
    - {from: privileged_interface, relation: used_by, to: privileged_role, required: false}
relationships:
  activates: [pat_4e901c270bf94039bb150194428cd853]
automation: agent_reasoning
required_capabilities: [passive_inspection]
provenance:
  - {kind: lesson, ref: lessons/persistent-content-boundary}
---

# Persistent user content reaches a privileged renderer

## Meaning

User-controlled content crosses a persistence boundary and is later rendered in a more
privileged context.

## Recognition

Confirm who controls the content, where it persists, how it renders, and which role consumes it.

## Implications

Treat downstream security ideas as hypotheses. The structure alone is not proof of XSS or impact.

## Human links

[[techniques/evidence-collection]] · [[hunt-lifecycle]]
```

### Schema rules

- `pattern_id` is `pat_` plus a UUIDv4 hex value generated once with the standard library. Path,
  slug, and title are never identity.
- `version` increments only when the structured matching, relationships, constraints, or actions
  change. The compiler stores both a normalized `spec_hash` and whole-file `content_hash`; prose-only
  edits do not require a semantic version bump.
- `facets` is a small controlled set and may contain several values. This avoids forcing a payment
  flow into one mutually exclusive taxonomy.
- Tags are open vocabulary. Signals, entity kinds, edge relations, capabilities, lifecycle values,
  and predicate operators are controlled registries.
- A controlled-registry change is a schema change: it is versioned in Git and requires operator
  review. Target-controlled data and hunting agents may propose a term but cannot add one.
- Frontmatter should stay compact. Large models become composed Patterns rather than unbounded
  files. A soft validation warning fires above 200 frontmatter lines; it is not a correctness gate.
- Mutable validation counts, outcomes, and program references stay out of the file.

### Lifecycle and deduplication

Lifecycle and evidence strength are separate axes. `status` is `draft`, `active`, or `deprecated`;
`maturity` is `candidate`, `experimental`, `validated`, or `mature`.

- Candidate: a reviewed abstraction with at least one cited basis.
- Experimental: exercised against a fixture or one program with a recorded outcome.
- Validated: corroborated by two independent programs, or by one program plus an independent
  authoritative source.
- Mature: repeatedly useful across materially different contexts, with known negative conditions
  and no unresolved contradiction.

These are default promotion gates, not automatic counters. The registry may recommend promotion,
but a trusted edit records it. Staleness is computed from `review_after`, contradictory outcomes,
and supersession; it is not another manually managed status. Resurrection creates a new version of
the same ID when the concept remains the same. A split creates new IDs and deprecates/supersedes the
old one; a merge selects one surviving ID and preserves redirects from the others.

Proposal deduplication runs in increasing cost order: exact ID/spec hash, overlapping signal
postings, graph-edge signatures, FTS similarity, then optional semantic review of only the small
candidate set. The review decision is one of create, merge, extend, specialize, generalize, link,
or reject. There is no pairwise comparison with the whole corpus.

### Minimal relationship ontology

Store only relationships with runtime behavior:

- `depends_on`: ordering and prerequisite expansion.
- `specializes`: inheritance/deduplication; `generalizes` is its computed inverse.
- `conflicts_with`: composition must surface a decision instead of guessing.
- `activates`: a structural/behavioral match proposes another analytical/testing Pattern.
- `supersedes`: lifecycle navigation; deprecated definitions name the replacement.

`related`, `observed_in`, `supported_by`, `weakened_by`, and co-occurrence are respectively human
links, instance/evidence rows, or computed statistics. They are not duplicated in definition rows.

### Safe predicate language

Version 1 has a data AST, not executable code:

- Boolean: `all`, `any`, `not`.
- Leaves: `signal`, `field`, `exists`, `count`, `edge`.
- Comparators: `eq`, `in`, `contains`, `prefix`, `suffix`, `gte`, `lte`.
- Values: bounded strings, numbers, booleans, and controlled identifiers.

The evaluator uses no `eval`, Jinja, shell, imports, or user-defined functions. Regex and arbitrary
expressions are deferred. An unknown operator or fact returns a validation error or `unknown`, not
a permissive match.

## 7. Pattern instance and target model

### Instance

`PatternInstance` is canonical portal data:

```text
pinst_<uuid4>
program_id
pattern_id
pattern_version
pattern_spec_hash
state: candidate | confirmed | rejected | stale
match_score
confidence: low | medium | high
matched_at / evaluated_at / confirmed_at
matcher_version
trace_json
```

`match_score` orders candidates; it is not a statement of truth. `confidence` is derived from the
evidence state and is always accompanied by the trace.

The current instance for `(program_id, pattern_id)` is the row whose `pattern_spec_hash` equals the
currently compiled definition's `spec_hash` and whose state is `candidate` or `confirmed`.
Re-evaluating the same spec upserts that row. After a definition change, older unconfirmed rows are
marked `stale`; confirmed or evidence-bearing rows remain immutable history and are excluded from
current-match queries. Explicit maintenance may delete only stale/rejected rows with no evidence,
after an operator-configured retention period. It never deletes confirmed or evidence-bearing
history.

`PatternInstanceBinding` maps a local Pattern node key to a typed target reference. It preserves
the exact structural explanation without copying the definition:

```text
instance_id + pattern_node_key -> target_ref (asset:17, endpoint:42, entity:<uuid>)
```

`PatternInstanceEvidence` links a match to Observation, Hypothesis, Finding, ReconEntry, Artifact,
or CoverageCheck with effect `supports` or `contradicts`. Foreign keys are used where tables are
known; a validated typed reference is used only for the heterogeneous link.

### Target model

Do not duplicate existing Program, Asset, Endpoint, Identity, and CoverageCheck rows. Build a
read-only target graph projection from them. Add `TargetEntity` only for concepts the portal cannot
currently express, such as domain objects, roles, events, states, queues, or trust boundaries. Add
validated `TargetRelationship` rows between typed references.

Every target fact carries one assertion state:

- `observed`: directly present in collected evidence.
- `confirmed`: independently verified or operator-confirmed.
- `inferred`: reasoned from evidence but not directly seen.
- `predicted`: missing structure suggested by a partial Pattern match.

Predicted and inferred facts may create investigation suggestions; they cannot satisfy a required
predicate unless the Pattern explicitly allows that assertion class. They never silently become
observed.

## 8. Runtime relational model and indexes

Names are illustrative and should follow surrounding SQLAlchemy conventions during implementation.

| Table | Role | Important indexes |
|---|---|---|
| `pattern_registry_state` | Singleton current build | current generation, corpus digest, compiler/schema versions, committed timestamp |
| `pattern_definitions` | Current compiled definition | PK `pattern_id`; unique `source_path`; `(status,maturity)`; `spec_hash`; last compiled generation |
| `pattern_terms` | Signal/tag/facet/capability posting lists | unique `(pattern_id,term_type,value)`; `(term_type,value,pattern_id)` |
| `pattern_nodes` | Typed graph nodes | PK `(pattern_id,node_key)`; `(kind,pattern_id)` |
| `pattern_edges` | Typed graph edges | PK definition-local edge key; `(relation,pattern_id)`; `(from_kind,relation,to_kind,pattern_id)` |
| `pattern_relations` | Pattern-to-Pattern ontology | unique `(pattern_id,relation,related_id)`; forward and reverse indexes |
| `pattern_actions` | Deferred deterministic action DAG (Phase 7) | PK `(pattern_id,action_key)`; capability index |
| `pattern_projections` | Optional measured cache, absent initially | PK `(pattern_id,view)`; spec/compiler-version key |
| `pattern_sources` | Compiler manifest/generation | unique path/ID; hashes, schema/compiler versions, last error |
| `pattern_fts` | Operator prose discovery | SQLite FTS5 over name, aliases, summary, body; not activation |
| `pattern_instances` | Program matches | unique active `(program_id,pattern_id,spec_hash)`; program/state, Pattern/state, recent indexes |
| `pattern_instance_bindings` | Match explanation | `(instance_id,pattern_node_key)`; target-ref reverse index |
| `pattern_instance_evidence` | Provenance/contradiction | instance and typed-source indexes; unique link |
| `pattern_proposals` | Untrusted review queue | status/dedup hash/recent indexes |
| `target_entities` | Missing target-model concepts | unique `(program_id,kind,canonical_key)` |
| `target_relationships` | Explicit target graph edges | program + outgoing and incoming typed-ref indexes; relation/signature index |
| `pattern_dirty_programs` | Optional measured invalidation queue, absent initially | PK `program_id`; earliest change/version |

SQLite recursive CTEs serve dependency expansion initially. The benchmark showed no reason to
materialize transitive closure. Likewise, B-trees and posting-list tables are sufficient; bitsets,
bloom filters, tries, and a vector index do not exist until measurements justify them.

The compiler precomputes:

- normalized definition rows and posting lists;
- graph edge signatures `(source_kind, relation, target_kind)`;
- cycle and broken-reference diagnostics;
- optional FTS rows.

It calculates match confidence, policy eligibility, recent evidence, and historical effectiveness
at query time because those depend on the current program.

Canonical data is normalized into terms, nodes, edges, and relationships. Compact projections are
rendered on read from those rows and hard-truncated to their view budget. Add the
`pattern_projections` cache only if measured rendering latency misses the targets; its key then
includes Pattern spec hash, projection view, and compiler version. Base rows rely on the
database/page cache; no application-wide LRU is added initially. Match results are recomputed on
explicit request at first. If caching is later justified, reuse requires equal target revision,
registry generation, matcher version, and policy revision; add a dirty-program table only if
measured recomputation volume warrants it. Dependency closures remain dynamic until measurements
justify materialization.

## 9. Matching and explainability

```text
raw portal evidence
  -> bounded normalizers
  -> typed signals with provenance
  -> indexed posting-list candidate retrieval
  -> safe predicate evaluation
  -> edge-signature filtering
  -> constrained small-graph binding
  -> deterministic ranking
  -> policy/scope/risk eligibility annotation
  -> top-K compact projections + trace
```

### Stage 0: normalization

Only explicit normalizers turn target data into controlled signals, for example
`technology.wordpress`, `protocol.graphql`, or `auth.oauth_oidc`. They retain source record IDs.
Raw target prose is stored as evidence and escaped for display; it is never treated as a predicate
or instruction.

### Stage 1: candidate retrieval

Look up each signal in `(term_type,value,pattern_id)` and union posting lists. Required-signal
counts and negative postings eliminate most candidates in SQL. Keep the top 100 by deterministic
signal weight unless the caller requests a larger diagnostic set.

### Stage 2: predicates

Evaluate the safe AST against the target fact view with three-valued results: `true`, `false`, or
`unknown`. Required `false` rejects; required `unknown` yields a partial candidate and a predicted
investigation, not activation.

### Stage 3: graph matching

Use edge signatures to select definitions sharing relevant typed relationships. For each remaining
small Pattern graph, perform bounded backtracking with kind/relation constraints and required-node
ordering. This is a constrained embedding tailored to Pattern graphs; local nodes are distinct by
default. It is not a general subgraph-isomorphism search. Defaults: at most 25 Pattern nodes, 40
edges, 100 candidates, and a per-candidate time budget. Exceeding a bound returns a traceable
`structural_match_deferred` result.

### Stage 4: ranking and confidence

Ranking combines named components rather than an opaque probability:

```text
required gate
+ weighted optional-signal coverage
+ required/optional graph-edge coverage
- explicit contradictions
```

Historical effectiveness affects action priority only; it never changes whether current evidence
matches. Confidence is categorical:

- `high`: every required fact is observed/confirmed, structural requirements bind, no contradiction.
- `medium`: required facts pass but depend on one source or permitted inference.
- `low`: partial candidate with unknown required facts; create investigation suggestions only.

Every response lists matched, missing, and contradictory facts with their source IDs, graph
bindings, definition version/hash, matcher version, and elapsed time.

### Semantic fallback

FTS handles vague operator queries first. Embeddings or an LLM may later suggest near-duplicates or
interpret an unmatched phrase, but their output is a proposal. They do not satisfy predicates,
confirm instances, select tools, or bypass policy.

SQLite FTS5 is the initial local text-search implementation. Structured matching remains ordinary
SQL and portable through SQLAlchemy. If `DATABASE_URL` later selects PostgreSQL, text discovery may
use its native full-text search or fall back to bounded normalized text matching; FTS differences do
not affect activation correctness.

## 10. Composition and automation

Composition is deterministic:

1. Expand `depends_on` with a recursive CTE and reject illegal cycles at compile time.
2. Apply `specializes` so the child overrides the same stable action key while retaining inherited
   prerequisites.
3. Deduplicate actions by `(capability, action_key)`.
4. Topologically sort action dependencies.
5. Surface `conflicts_with` pairs to the caller; never guess.
6. Apply current program policy, scope, risk, identity, and operator gates to every action.
7. Rank eligible actions by current evidence and objective, with historical yield only as a tie-break.

Automation values are `operator_only`, `agent_reasoning`, `agent_assisted`, `deterministic`, and
`conditional`. They describe execution capability, not permission. A match can recommend an action;
the existing scope/policy/approval gates remain authoritative.

## 11. Graphify and Obsidian

### Graphify's role

Graphify answers associative questions across code, rules, techniques, lessons, and Pattern prose:
“what else is connected to this architecture?” Pattern Intelligence answers typed runtime
questions: “which definitions match these facts, and why?”

Graphify receives canonical Pattern notes during a batch memory refresh and exposes their human
links and Pattern-to-Pattern relationships for browsing. The runtime registry keeps its own directed
typed edges. Do not read Graphify JSON from the matcher, inject operational instances into the
repository graph, or block a Pattern compile on clustering/semantic extraction.

Phase 6 should test that stable Pattern relationships and changed notes remain retrievable through
the existing root rebuild path. The compiler and database stay correct even if the broad graph is
temporarily stale.

### Obsidian experience

Each Pattern remains one readable note. Properties show identity, facets, status, maturity, and
tags. The body explains meaning, recognition, implications, and links without generated statistics
or match logs. Generated projections and indexes stay outside `memory/`; program instances stay in
the portal and ignored workspaces. No generated note flood is added to the vault.

## 12. Internal and external API

The minimum concrete service surface is:

```python
get_pattern(pattern_id, view="recognition")
find_patterns(filters, text=None, limit=50, cursor=None)
match_patterns(program_id, signals=None, limit=10, explain=True)
compose_patterns(program_id, pattern_ids)
list_pattern_instances(program_id, filters)
record_pattern_instance(program_id, pattern_id, evidence, expected_spec_hash)
propose_pattern_change(program_id, source_refs, proposal)
get_match_trace(instance_id)
```

`signals=None` means derive from the portal target view. Callers may add already-normalized signals;
the API rejects raw arbitrary predicate fragments.

REST follows the current ownership boundary:

```text
GET  /api/v1/patterns
GET  /api/v1/patterns/<pattern_id>?view=recognition
POST /api/v1/programs/<pid>/patterns/match
POST /api/v1/programs/<pid>/patterns/compose
GET  /api/v1/programs/<pid>/pattern-instances
GET  /api/v1/programs/<pid>/pattern-instances/<instance_id>/trace
POST /api/v1/programs/<pid>/pattern-proposals
```

MCP wrappers mirror only agent-useful operations and stay thin. Canonical compile/migrate commands
belong in a local `bb patterns validate|build|doctor` CLI, not an MCP tool available to hunting
agents.

Projections have hard budgets:

| View | Contents | Target |
|---|---|---:|
| `recognition` | identity, one-line meaning, matched/missing/negative signals | <= 250 tokens |
| `planning` | recognition + dependencies, implications, investigation questions | <= 500 tokens |
| `execution` | gated actions, inputs, expected evidence, stop conditions | <= 700 tokens |

The default match response returns at most five recognition views and no canonical body: target
budget <= 1,500 tokens including traces.

## 13. Write, update, and concurrency model

### Trusted definition update

1. Acquire the authoritative database's Pattern compile lock with `fcntl.flock`.
2. Parse the changed note, validate schema, limits, identifiers, references, cycles, and version/hash.
3. Build all replacement rows in memory or staging tables.
4. Begin one database write transaction (`BEGIN IMMEDIATE` on SQLite).
5. Replace that Pattern's derived child rows, upsert the definition, and advance one registry
   generation/watermark in `pattern_registry_state`.
6. Commit; then schedule the non-critical memory/Graphify refresh.
7. On any failure, roll back and retain the last good generation with a visible diagnostic.

`pattern_registry_state` is the mechanical last-good pointer and corpus digest. Production tables
hold only the current derived rows; full rebuilds do not retain a duplicate copy of every prior
generation. SQLite transaction snapshots make each reader observe either the complete old state or
the complete new state, including the pointer. The portal has no process-local registry cache, so
its next database transaction sees an out-of-process compiler commit. Match traces stamp the
generation read at the start of their transaction.

Deletion of an active or referenced definition fails validation. Deprecate and optionally
supersede it first. A missing source is marked unavailable in the derived registry without erasing
historical instances.

Full rebuilds parse all notes into staging tables, replace the production rows, and advance the
singleton state in one transaction. Incremental builds replace one Pattern's rows and advance the
same state atomically.
Incremental builds accept explicit changed paths and hash contents; a periodic full validation
catches missed filesystem events. File timestamps are an optimization, never correctness proof.

### Versioning and migrations

Five values have distinct jobs:

- `schema_version`: canonical file shape; the parser supports the current and immediately previous
  version during a documented migration window.
- Pattern `version`: human-reviewed semantic version for matching/actions.
- `spec_hash`: exact normalized structured content pinned by instances and optimistic writes.
- `registry_generation` plus `compiler_version`: identifies one coherent derived build.
- `matcher_version`: identifies the algorithm that produced an instance trace.

`bb patterns migrate --from N --to N+1` writes each changed note to a temporary file, validates the
whole corpus, and atomically replaces files only after success. Startup never silently rewrites
canonical knowledge. Unknown future schema versions fail closed. Database changes use the existing
additive migration mechanism; derived rows are rebuilt after migration, while operational instance
rows receive explicit additive/backfill migrations. Git retains definition history. Renames and
moves preserve IDs; split/merge/supersession follows the lifecycle rules above and never rewrites
historical instance pins.

### Hunt feedback

1. Portal mutations continue to record operational evidence without a synchronous Pattern side
   effect.
2. The next explicit match or program-brief retrieval recomputes candidates from the current
   normalized target view. Revision-based caching is added only when measurements justify it.
3. New evidence upserts an instance/evidence link idempotently.
4. A learned generalization creates a `PatternProposal`; it cannot edit trusted files.
5. A human operator resolves the proposal as create, merge, specialize, generalize, link, or reject.
   A development session may prepare the trusted edit and run the compiler only when the operator
   explicitly authorizes that repository change.

### Multi-agent behavior

- SQLite WAL permits concurrent readers and a writer; the existing portal sets WAL and a 5-second
  busy timeout. SQLite still serializes writers, so transactions stay short and retry boundedly.
- A unique proposal digest and instance/evidence constraints make repeated provider events
  idempotent.
- The compiler uses `fcntl.flock` beside the authoritative SQLite database plus optimistic
  `expected_spec_hash`, then one DB transaction. This follows `app/continuity.py`'s lock pattern.
- Canonical file replacement is atomic. Git resolves human review/history; no agent auto-commits.
- If write volume or 10-million-row behavior becomes a measured limit, the existing
  `DATABASE_URL` boundary supports PostgreSQL. No distributed coordination is added now.

SQLite's documented WAL model allows readers and a writer to proceed concurrently but still has a
single writer; FTS5 supplies local full-text search; recursive CTEs can traverse relational graphs.
See the official [WAL](https://www.sqlite.org/wal.html),
[FTS5](https://www.sqlite.org/fts5.html), and
[recursive CTE](https://www.sqlite.org/lang_with.html) documentation.

## 14. Provider integration

Provider-specific hooks are not the right trigger layer. The repository currently has:

- Claude/Codex pre-write, post-bb-tool, pre-compact, and stop hooks.
- OpenCode tool-before/tool-after, pre-compaction, compacted, and idle events.
- No shared provider event for `technology_detected`, `observation_added`, or
  `finding_validated`.

The portal sees every relevant mutation regardless of provider, so it owns dirty marking and
matching lifecycle semantics. Existing post-tool hooks continue workspace synchronization. Phase 8
adds shared `.claude/` instructions to call the compact Pattern API at program load and meaningful
checkpoints, then regenerates `.codex/` and `.opencode/`. It does not add three divergent matching
implementations.

## 15. Performance targets and benchmark

### Service targets

Targets are local warm-cache p95 unless noted:

| Operation | 5K Patterns | 50K Patterns |
|---|---:|---:|
| ID/projection lookup | < 5 ms | < 5 ms |
| Metadata filter, first 50 | < 10 ms | < 20 ms |
| Ten-signal candidate retrieval, top 50 | < 15 ms | < 25 ms |
| Dependency expansion, depth <= 5 | < 10 ms | < 25 ms |
| Predicate evaluation, <= 100 candidates | < 25 ms | < 50 ms |
| Structural match, <= 100 bounded candidates | < 75 ms | < 150 ms |
| End-to-end match excluding HTTP | < 100 ms | < 200 ms |
| One-definition compile | < 250 ms | < 500 ms |
| Full validated rebuild | < 5 s | < 60 s |

One million instances should keep indexed per-program and per-Pattern queries below 25 ms p95.
Ten million rows are a capacity test and possible PostgreSQL migration trigger, not a reason to
install distributed infrastructure now.

### Synthetic benchmark results

Run on 2026-09-14 in the repository venv with Python 3.12.13 and SQLite 3.53.1, on the local
workspace filesystem. Values are 300 warm repetitions per query; this is an architecture
experiment, not an end-to-end product benchmark.

| Dataset/operation | 10K | 50K |
|---|---:|---:|
| Read every small Markdown file once | 267.7 ms | 1,592.6 ms |
| Load JSON array | 57.6 ms | 226.4 ms |
| Build JSON ID + signal maps | 23.5 ms | 231.4 ms |
| In-memory JSON 10-signal candidates p50/p95 | 0.146/0.220 ms | 1.178/2.907 ms |
| SQLite ID lookup p50/p95 | 0.006/0.006 ms | 0.006/0.009 ms |
| SQLite metadata filter p50/p95 | 0.027/0.029 ms | 0.027/0.054 ms |
| SQLite 10-signal candidates p50/p95 | 1.263/2.506 ms | 6.601/10.669 ms |
| SQLite dependency depth 3 p50/p95 | 0.025/0.026 ms | 0.026/0.027 ms |
| SQLite size | 8.66 MiB | 45.48 MiB |

A separate one-million-instance table with three indexes measured:

- bulk insert: 2.61 s; index creation: 3.52 s; database size: 118.48 MiB;
- program+Pattern lookup: 0.005/0.010 ms p50/p95;
- recent 50 instances for a program: 0.060/0.072 ms p50/p95.

Conclusion: an in-memory JSON registry can be fastest after paying its load/build cost, but SQLite
already meets the latency target while providing transactions, concurrent readers, relational
joins, incremental writes, and no new dependency. Markdown scanning is not a query architecture.
The recursive CTE result also says to skip a materialized dependency closure until production
measurements disagree.

## 16. Validation, observability, and metrics

`bb patterns validate` fails before any runtime mutation on:

- malformed YAML, unknown schema/operator/enums, duplicate IDs or local node keys;
- missing Pattern references, invalid typed references, action/relationship cycles;
- changed structured spec without a version bump;
- impossible graph endpoints, excessive graph/predicate limits, or unsafe content types;
- active definition deletion or conflicting supersession.

`bb patterns doctor` reports registry generation, canonical digest, stale/failed sources, counts by
status/maturity/facet, broken references, cycles, duplicate candidates, optional FTS health, and
query timing. It also fails when the runtime cannot see canonical `memory/`, when a container's
digest differs from the checked-out corpus, or when the configured database is not the portal's
authoritative database. `match_patterns(..., explain=True)` returns stage timings and elimination
counts.

Keep only decision-useful metrics:

- p50/p95 query and match-stage latency;
- candidates retrieved/evaluated/eliminated;
- projection tokens returned and estimated tokens avoided;
- match confirmations, rejections, false activations, and stale instances;
- Pattern reuse across independent programs;
- proposal merge/reject rate and duplicate prevention;
- compiler duration/failures and registry generation lag.

## 17. Gap analysis

### EXISTS

- Portal operational truth, SQLite WAL, SQLAlchemy, migrations, REST/MCP boundaries.
- Observation/Hypothesis/Finding provenance chain.
- Git/Obsidian memory, Pattern folder, Graphify recall, workspaces, and continuity CAS.
- Provider-neutral portal mutations and shared canonical harness generation.

### PARTIALLY EXISTS

- Target model: tech stack, recon, assets, endpoints, identities, coverage, untyped TargetContext.
- Pattern knowledge: one map and one rich recognition note, without stable IDs or schema.
- Frontmatter conventions: generated workspace mirrors use a small YAML-compatible subset.
- Graph retrieval: useful for discovery, not typed matching; Markdown refresh paths have drift.

### MISSING

- Canonical schema and validator/compiler.
- Runtime definition/term/graph indexes and compact projection renderer.
- Predicate evaluator, deterministic matcher, composition, instances/bindings/evidence.
- Target relationship extension, proposal review queue, match traces, and compact agent API.

### SHOULD NOT EXIST

- A second canonical Pattern database.
- Per-Pattern LLM activation, arbitrary executable predicates, or raw-evidence auto-promotion.
- A mandatory graph/vector server or separate provider matching implementations.
- Copies of mutable success counts and program instances in Markdown.

### DEFER

- Embeddings/vector search, general graph isomorphism, automatic execution.
- Bitsets, bloom filters, materialized dependency closure, distributed locking.
- 10-million-row tuning or PostgreSQL migration until real measurements justify it.

## 18. Failure analysis

| Failure | Defense |
|---|---|
| Every Pattern matches | Controlled signals, required gates, negative signals, precision metrics |
| Taxonomy grows without bound | Small facets/ontologies; open tags do not affect correctness |
| Frontmatter becomes unreadable | Compact limit warning; compose smaller Patterns; mutable data stays in DB |
| Definition/index disagreement | Generation digest, transactional compile, last-good generation, doctor command |
| Host/container split-brain | Read-only live memory mount; compiler uses portal runtime/database; doctor verifies both |
| One malformed note breaks all use | Validate before transaction; retain last good registry and report the file |
| Duplicate definitions proliferate | Exact hash + indexed signal/edge signatures + FTS; review decision queue |
| General graph matching explodes | Signature prefilter, bounded Pattern graphs/backtracking/time budget |
| Inference becomes fact | Assertion states; inferred/predicted cannot satisfy required facts by default |
| Target prompt injection poisons memory | Trusted proposal boundary, normalization allowlist, escaped raw evidence |
| Graphify is stale/unavailable | No runtime dependency; visible refresh watermark |
| Two agents race | Portal constraints, idempotency keys, WAL/busy timeout, compiler lock + expected hash |
| Definition changes invalidate history | Exact current-instance selector; version/spec hash pins; evidence-bearing history retained |
| Agent context grows again | Projection/token caps and top-K defaults |
| Policy is confused with relevance | Separate eligibility gate after matching, before any action |
| SQLite write contention grows | Short transactions and metrics; move through existing DATABASE_URL when measured |

## 19. Implementation roadmap

No phase below is implemented by this document.

### Phase 1 — canonical schema and validator

- Scope: formalize schema v1, controlled terms, UUID generation, parser, validation, and two
  sanitized fixture Patterns converted from current notes.
- Files: `app/patterns/schema.py`, `scripts/bb-patterns`, `memory/patterns/`,
  `tests/test_patterns.py`, `requirements.txt`.
- Dependency: explicitly declare PyYAML.
- Migration: none; current notes remain readable until explicitly converted.
- Tests: valid parse, malformed file, duplicate ID, references, cycles, version/hash behavior.
- Success: deterministic normalized JSON from a note; no database write.

### Phase 2 — compiled registry vertical slice

- Scope: registry-state, definition, term, relation, and source-generation tables; transactional
  full and one-file build; ID/filter/signal/dependency queries. Do not create action, projection,
  dirty-program, instance, or target-model tables yet.
- Files: `app/models.py`, `app/migrations.py`, `app/patterns.py`, `scripts/bb-patterns`,
  `docker-compose.yml`, tests.
- Dependency: Phase 1; existing SQLAlchemy/SQLite only.
- Migration: additive tables and indexes.
- Tests: fresh temp app, rebuild rollback, last-good generation, concurrent compiler lock,
  idempotent rebuild, deployment/digest doctor checks, benchmark guard.
- Success: 5,000 synthetic definitions meet lookup and candidate targets; the Compose service sees
  the live read-only memory mount and compiles into the portal's database volume.

### Phase 3 — read/query API and MCP projections

- Scope: list/get/match-candidate read APIs, recognition projections rendered on read, CLI commands,
  thin MCP tools. Add a projection cache only after a measured budget miss.
- Files: `app/routes/api.py`, `mcp_server.py`, `.claude/skills/bb-huge/scripts/bb.py`, API tests,
  system docs.
- Dependency: Phase 2.
- Migration: none beyond Phase 2.
- Tests: auth, pagination, invalid filters, projection/token limits, wrapper parity.
- Success: agents retrieve top five compact candidates without opening Pattern files.

### Phase 4 — deterministic matcher

- Scope: portal fact normalizers, safe predicate AST, match trace, signature-prefiltered bounded
  graph matcher against the existing target projection.
- Files: `app/patterns.py` or `app/patterns/{match,predicates,target}.py` only if the module becomes
  unwieldy; focused tests.
- Dependency: Phases 2–3.
- Migration: graph/signature tables if not created in Phase 2.
- Tests: true/false/unknown, negatives, contradictions, bounds/timeouts, explainability.
- Success: deterministic end-to-end matching under 200 ms p95 at 50K synthetic definitions.

### Phase 5 — program instances and target relationships

- Scope: instances, bindings, evidence, proposals, extra target entities/relationships, dirty-program
  invalidation, and program workspace summaries.
- Files: models, migrations, Pattern service, API, `app/workspaces.py`, MCP/CLI, tests, docs.
- Dependency: Phase 4.
- Migration: additive operational tables; no existing record rewrite.
- Tests: idempotent evidence, typed refs, assertion-state rules, concurrent upserts, stale instances.
- Success: one observation can produce an explainable candidate instance and a safe proposal without
  mutating trusted memory.

### Phase 6 — Graphify integration hardening

- Scope: represent stable human relationships as canonical wikilinks, verify changed Pattern
  Markdown retrieval, and expose registry-vs-Graphify watermarks. Add a structured exporter only if
  measured retrieval gaps justify it.
- Files: Pattern notes, `memory/rebuild.sh` only if its contract needs adjustment, memory/system
  docs, graph retrieval checks.
- Dependency: Phase 2; no matcher dependency on completion.
- Migration: generated graphs only.
- Tests: changed note appears in targeted Graphify query; no private workspace ingestion.
- Success: the documented root rebuild retrieves a changed Pattern and its authored relationships.

### Phase 7 — composition and policy eligibility

- Scope: action DAG, dependency/specialization resolution, deduplication, conflict output, and
  capability-based policy/scope/risk annotations. Do not execute actions.
- Files: Pattern service/schema, API/MCP, tests, docs.
- Dependency: Phases 4–5.
- Migration: action rows/indexes if deferred.
- Tests: cycle rejection, stable ordering, child override, conflict, policy denial.
- Success: a multi-Pattern target returns one deterministic, gated plan.

### Phase 8 — shared agent retrieval integration

- Scope: call Pattern retrieval at program load and meaningful checkpoints; consume projections;
  record proposal feedback.
- Files: canonical `.claude/rules/memory.md`, `.claude/skills/bb-huge/` references, both harness
  generators' outputs, acceptance tests.
- Dependency: Phases 3–7.
- Migration: none.
- Tests: provider parity and one real non-interactive acceptance test per provider where available.
- Success: Claude, Codex, and OpenCode receive the same compact match semantics.

### Phase 9 — effectiveness and optional semantic assistance

- Scope: precision/reuse metrics, stale review queue, near-duplicate suggestions, then evaluate
  embeddings only if FTS/signatures miss measured cases.
- Files: Pattern service, metrics/admin UI, optional generated cache, tests, docs.
- Dependency: sufficient real instance outcomes.
- Migration: additive metrics/cache structures only if justified.
- Tests: correction loop and false-activation measurement.
- Success: data demonstrates improved retrieval or the semantic component is not added.

## 20. Acceptance decisions before implementation

Implementation should start only after the operator accepts these points:

1. Canonical definitions are trusted Markdown/YAML notes; instances are portal records.
2. The existing portal database also holds the derived runtime registry.
3. Graphify is complementary and eventually consistent, not the matcher.
4. V1 matching is deterministic; semantic assistance cannot activate a Pattern.
5. Pattern proposals require review before changing institutional knowledge.
6. The first shipped slice stops after schema, compiler, indexed lookup, and compact read API.
7. The compiler runs against the portal's authoritative database and live canonical memory mount;
   it never compiles implicitly at portal startup.
8. Current instances match the active definition spec hash; confirmed/evidence-bearing older rows
   remain historical and are never removed by routine cleanup.

That vertical slice is enough to prove the architecture. Target-graph extensions, composition,
provider behavior changes, and semantic assistance follow only after the indexed core is measured.
