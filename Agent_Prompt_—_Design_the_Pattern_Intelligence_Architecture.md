You are working inside an EXISTING bug bounty hunting agentic system with an EXISTING local-files memory architecture, Graphify integration, Obsidian-compatible knowledge base, program workspaces, hunting lifecycle, agent orchestration, and provider-specific integrations for tools/agents such as Codex, OpenCode, and Claude.

Your task is to PLAN AND DESIGN a major new capability:

# Pattern Intelligence Architecture

Do NOT implement it yet.

This phase is architecture, repository archaeology, data-model design, storage-engine evaluation, query-model design, performance analysis, and implementation planning.

The quality bar is extremely high.

This feature is intended to become one of the most valuable components in the entire system.

A weak design that merely adds more Markdown files is unacceptable.

A premature implementation is unacceptable.

A design that works for 30 patterns but becomes painful at 3,000 patterns is unacceptable.

A design that is machine-fast but destroys human readability is unacceptable.

A design that requires loading huge amounts of context into an LLM is unacceptable.

Your job is to determine the best architecture before code is written.

---

# 1. PRIMARY OBJECTIVE

Design a Pattern Intelligence subsystem that allows accumulated hunting knowledge to become:

- structured,
- searchable,
- composable,
- graph-aware,
- extremely fast to retrieve,
- cheap in tokens,
- incrementally improvable,
- human-readable,
- machine-readable,
- versionable,
- provenance-aware,
- automation-ready,
- and deeply integrated into the existing agentic architecture.

The system should make repeated hunting situations progressively cheaper to understand and execute.

The long-term transformation is:

UNKNOWN SITUATION
→ EXPENSIVE REASONING
→ EXPERIENCE
→ STRUCTURED PATTERN
→ FAST RETRIEVAL
→ REUSE
→ AUTOMATION WHERE APPROPRIATE
→ FEEDBACK
→ BETTER PATTERN

The next similar situation should require less reasoning.

---

# 2. CRITICAL CONCEPT: "PATTERN" HAS A VERY BROAD MEANING

Do NOT interpret Pattern as merely:

- a vulnerability checklist,
- a recon methodology,
- a technology fingerprint,
- a sequence of tools,
- or a security technique.

A Pattern may describe any reusable structure that helps understand or act on a future target.

Examples include:

- application architecture,
- business workflow,
- payment flow,
- ticketing flow,
- authentication architecture,
- authorization model,
- role graph,
- trust boundary,
- state machine,
- data lifecycle,
- infrastructure architecture,
- network topology,
- service relationship,
- API structure,
- event-driven workflow,
- webhook architecture,
- storage model,
- queue architecture,
- multi-tenant domain model,
- technology stack,
- vulnerability-relevant behavior,
- investigation sequence,
- reasoning strategy,
- successful technique sequence,
- failed approach,
- target-specific recurring behavior,
- or combinations of these.

Example:

```text
[ CLIENT / FRONTEND ]
         │
         │ POST /payment_intents
         ▼
┌───────────────────────────────────┐
│ PAYMENT GATEWAY                   │
│                                   │
│ Tokenization                      │
│ Authorization                     │
│ Capture                           │
└─────────────┬─────────────────────┘
              │
              ▼
       ACQUIRER / NETWORK
              │
              │ webhook
              ▼
       MERCHANT BACKEND
```

That architecture itself is a Pattern.

It may contain:

- actors,
- services,
- endpoints,
- objects,
- relationships,
- trust boundaries,
- state transitions,
- flows,
- events,
- dependencies.

Another Pattern might be:

```text
User Report Submission
→ Input Validation
→ Persistent Storage
→ Admin Rendering
→ Session Validation
→ RBAC Check
→ Privileged Admin Action
```

This is also a Pattern.

It may later activate security analysis patterns.

Therefore distinguish between:

STRUCTURAL PATTERNS
BEHAVIORAL PATTERNS
ANALYTICAL PATTERNS
TESTING PATTERNS
EXECUTION PATTERNS

Do not assume the final architecture needs these exact categories.

Determine the correct model.

---

# 3. PATTERN DEFINITIONS VS PATTERN INSTANCES

This distinction must be designed explicitly.

Example Pattern Definition:

```text
User-controlled persistent content
→ privileged internal rendering
→ privileged operator
```

Possible Pattern Instance in Program A:

```text
Customer Ticket
→ PostgreSQL
→ Support Dashboard
→ Support Agent
```

Possible Pattern Instance in Program B:

```text
Seller Dispute
→ Document Store
→ Moderation Console
→ Moderator
```

These may instantiate the same generalized Pattern.

The storage model must support both:

1. reusable Pattern definitions,
2. observed Pattern instances in individual programs.

Do not duplicate the Pattern definition for every program.

---

# 4. PATTERNS MAY BE GRAPH SHAPES

Pattern recognition should eventually work on relationships, not just text matching.

Example:

```text
User
  │ creates
  ▼
Ticket
  │ stored_in
  ▼
Database
  │ rendered_by
  ▼
Admin Dashboard
  │ consumed_by
  ▼
Administrator
```

A semantically similar target may use completely different names.

Therefore investigate whether Patterns should be representable as reusable graph fragments / subgraphs.

Potential concepts include:

nodes:
- actor
- service
- endpoint
- object
- role
- database
- event
- state
- component

edges:
- calls
- owns
- creates
- reads
- writes
- renders
- authenticates
- authorizes
- emits
- consumes
- transitions_to
- trusts
- contains
- depends_on

Do NOT invent a graph model before understanding Graphify.

Study the existing Graphify architecture first.

---

# 5. THE CENTRAL ARCHITECTURE QUESTION

The most important decision in this task is:

# What is the best data structure and storage architecture for Patterns?

The system may initially contain dozens of Patterns.

Later it may contain:

- hundreds,
- thousands,
- tens of thousands,
- large numbers of Pattern instances,
- millions of observations,
- relationships across many programs.

Queries must remain extremely fast.

Pattern matching must remain efficient.

Agent retrieval must remain token-efficient.

Writes must remain safe.

Updates must remain manageable.

Human editing must remain pleasant.

Graph relationships must remain first-class.

You must evaluate this carefully.

Do NOT default to Markdown because the existing memory uses Markdown.

Do NOT default to a database merely because databases are fast.

Design the correct hybrid architecture if necessary.

---

# 6. EXPLICITLY EVALUATE STORAGE OPTIONS

Investigate realistic candidate architectures.

At minimum compare concepts such as:

### Option A
Markdown files only.

### Option B
Markdown + YAML frontmatter + generated indexes.

### Option C
Markdown as canonical source + SQLite runtime index.

### Option D
Markdown as canonical source + JSON/JSONL compiled registry.

### Option E
SQLite as canonical storage + generated Markdown views.

### Option F
Graph database or Graphify-native representation.

### Option G
Embedded key-value/indexed storage.

### Option H
Hybrid architecture:

```text
Canonical human-readable knowledge
        ↓ compile
Structured runtime representation
        ↓ index
Fast lookup structures
        ↓ graph
Graph relationships
```

These are examples.

Evaluate other viable structures discovered from the repository or available ecosystem.

Do not select based on preference.

Select based on evidence.

---

# 7. CANONICAL STORAGE VS RUNTIME STORAGE

Explicitly determine whether one representation can satisfy every requirement.

It probably cannot.

Investigate separating:

## Canonical representation

Optimized for:

- human editing,
- Git diffs,
- Obsidian,
- history,
- provenance,
- durable knowledge,
- portability.

from:

## Runtime representation

Optimized for:

- low-latency queries,
- matching,
- ranking,
- graph traversal,
- composition,
- dependency resolution,
- filtering,
- agent retrieval.

Potential architecture:

```text
memory/patterns/**/*.md
       │
       │ compile/rebuild
       ▼
Pattern Registry
       │
       ├── exact indexes
       ├── inverted indexes
       ├── graph indexes
       ├── relationship tables
       ├── dependency indexes
       ├── tag indexes
       └── optional semantic indexes
```

Do not assume this architecture.

Evaluate it.

---

# 8. DATA STRUCTURE DESIGN

This phase must answer which data structures should back different operations.

For example, evaluate whether we need:

- hash maps,
- adjacency lists,
- inverted indexes,
- B-trees,
- relational tables,
- FTS indexes,
- trigram indexes,
- posting lists,
- DAGs,
- dependency graphs,
- sparse vectors,
- embeddings,
- bitsets,
- bloom filters,
- prefix trees,
- caches,
- materialized views,
- precomputed match indexes.

Do NOT introduce complexity without measurable benefit.

Determine the simplest structures that satisfy expected scale.

Different query classes may need different indexes.

---

# 9. DEFINE THE QUERY WORKLOAD FIRST

Do not choose a database before defining the queries.

Identify the real queries this architecture must support.

At minimum investigate queries such as:

### Direct lookup

```text
pattern_id → pattern
```

### Metadata filtering

```text
patterns where:
technology contains WordPress
AND pattern_type = architecture
AND maturity >= validated
```

### Signal matching

```text
Given:
WordPress
WooCommerce
REST API
custom plugin

Return:
top matching patterns
```

### Graph traversal

```text
Patterns related to:
multi-tenant SaaS
→ authorization
→ organization membership
```

### Dependency retrieval

```text
Pattern X
→ dependencies
→ prerequisites
→ required techniques
```

### Composition

```text
Given candidate patterns A, B, C, D:
remove redundant actions
resolve ordering
resolve dependencies
return composed plan
```

### Similarity

```text
Find patterns structurally similar to this target subgraph.
```

### Provenance

```text
Why do we believe Pattern X is useful?
```

### Historical effectiveness

```text
Patterns that performed well
for architecture Y
across programs.
```

### Program-specific retrieval

```text
Applicable patterns
for current target
that are allowed by this program's policy.
```

### Reverse lookup

```text
Which patterns reference technique X?
```

### Evolution

```text
Which pattern superseded Pattern X?
```

### Failure intelligence

```text
Which techniques repeatedly failed
under conditions matching current context?
```

### Incremental updates

```text
Observation added
→ which pattern matches need reevaluation?
```

Document the full expected query workload.

The data structure should be optimized around real queries.

---

# 10. PERFORMANCE TARGETS

Define realistic target performance.

Do not merely say "fast."

Establish target latencies for operations such as:

- lookup by ID,
- metadata filter,
- candidate retrieval,
- pattern match,
- dependency expansion,
- graph traversal,
- top-K ranking,
- incremental update,
- rebuild.

Consider scales such as:

```text
50 patterns
500 patterns
5,000 patterns
50,000 patterns
```

and potentially:

```text
100K observations
1M observations
10M observations
```

Do not over-engineer for unrealistic scale, but ensure the design does not fundamentally break as knowledge grows.

Benchmark where possible using synthetic representative data.

---

# 11. BUILD A SMALL BENCHMARK / DESIGN EXPERIMENT IF USEFUL

During planning, you may create temporary experiments or prototypes solely to validate architecture decisions.

Do NOT begin production implementation.

For example, if necessary, compare:

- Markdown scanning,
- JSON registry lookup,
- SQLite indexed lookup,
- Graphify traversal,
- semantic retrieval.

Measure representative operations.

Examples:

```text
load 10,000 Pattern metadata records
lookup by ID
filter by 3 tags
retrieve dependencies
match 10 signals
perform top-K ranking
```

Use evidence from such experiments when making architectural decisions.

Temporary experiments must not become production architecture accidentally.

---

# 12. PATTERN SCHEMA DESIGN

Design the smallest durable schema that can represent:

- identity,
- classification,
- matching conditions,
- relationships,
- execution knowledge,
- provenance,
- lifecycle,
- maturity,
- automation characteristics.

Potential metadata concepts include:

```text
pattern_id
name
aliases
version
type
status
maturity

signals
required_signals
optional_signals
negative_signals

entities
relationships
states
transitions
flows

dependencies
conflicts
parents
children
related_patterns

techniques
tools
capabilities

applicability
scope_constraints
policy_constraints

automation_level

provenance
supporting_observations
supporting_findings
supporting_failures

validation_count
success_count
failure_count

created_at
updated_at
last_validated
```

Do NOT implement this blindly.

Normalize it.

Remove fields that should instead be graph relationships.

Remove fields that can be computed.

Avoid giant frontmatter blocks.

Design for both humans and machines.

---

# 13. NORMALIZED VS DENORMALIZED DATA

Explicitly decide what should be normalized.

For example:

Should a Pattern contain:

```text
tools:
- ffuf
- feroxbuster
```

or reference capabilities:

```text
capabilities:
- content-discovery
```

with tool selection resolved elsewhere?

Should related Patterns be embedded?

Or stored as relationships?

Should success statistics live in Pattern files?

Or in generated runtime data?

Should program instances modify Pattern definitions?

Or live separately?

Do not duplicate mutable information unnecessarily.

---

# 14. STABLE IDENTIFIERS

Design stable identities.

Pattern identity must survive:

- file renames,
- directory moves,
- title changes,
- refactors,
- merges,
- splits.

Do not use path as identity.

Determine:

- ID format,
- generation strategy,
- collision handling,
- human readability,
- cross-reference format.

Also design IDs for Pattern instances if necessary.

---

# 15. PATTERN MATCHING ARCHITECTURE

Design the matching engine conceptually.

Raw evidence should not directly search every Pattern.

Consider:

```text
Raw Evidence
     ↓
Observation Normalization
     ↓
Signal Extraction
     ↓
Indexed Candidate Retrieval
     ↓
Predicate Evaluation
     ↓
Confidence Scoring
     ↓
Top Pattern Candidates
```

The expensive stage should only operate on a small candidate set.

Avoid:

```text
for every Pattern:
    ask LLM whether it matches
```

That architecture would be unacceptable.

---

# 16. DETERMINISTIC MATCHING FIRST

Pattern recognition should be deterministic wherever practical.

Potential deterministic signals:

- technology fingerprints,
- headers,
- endpoint shapes,
- object relationships,
- roles,
- states,
- protocols,
- ports,
- frameworks,
- service relationships,
- GraphQL,
- OAuth/OIDC,
- webhook behavior,
- file upload flows,
- domain objects.

Semantic/LLM reasoning should be reserved for ambiguous interpretation.

Investigate layered matching:

```text
Stage 1:
cheap exact/indexed filtering

Stage 2:
rule/predicate matching

Stage 3:
graph similarity

Stage 4:
semantic reasoning only if needed
```

Design the stages carefully.

---

# 17. PATTERN PREDICATES

Determine how applicability should be represented.

Avoid arbitrary executable code embedded in Markdown.

Consider safe structured predicates.

Conceptual example:

```text
ALL:
  - technology: wordpress
  - capability: rest-api

ANY:
  - plugin.detected
  - custom_endpoint.detected

NOT:
  - policy.disallow_active_scanning
```

More complex forms may include:

```text
role_count >= 2
```

or:

```text
graph contains:
user → creates → object → rendered_by → privileged_interface
```

Determine the appropriate predicate language.

Do NOT build a programming language unless necessary.

---

# 18. GRAPH PATTERN MATCHING

Investigate how Graphify can help match structural Patterns.

Questions to answer:

- Can Graphify represent Pattern definitions as graph fragments?
- Can it represent Pattern instances?
- Can it query subgraphs?
- Can we efficiently compare target graph vs Pattern graph?
- Does Graphify already expose suitable indexes?
- Would graph matching belong in Graphify or beside it?
- How expensive is structural matching?
- When should graph matching occur?
- Can simpler signature indexes narrow candidates first?

Avoid expensive general subgraph-isomorphism approaches unless genuinely needed.

Use constrained semantic matching where possible.

---

# 19. PATTERN COMPOSITION

Multiple Patterns may activate simultaneously.

Example:

```text
SPA
+
REST API
+
Multi-Tenant SaaS
+
OAuth
+
RBAC
+
Payment Processing
+
Webhook Consumer
```

The architecture must compose them.

Design:

- dependency ordering,
- duplicate elimination,
- conflict resolution,
- shared prerequisite elimination,
- action prioritization,
- stop conditions,
- data dependencies.

Do not require an LLM to reconstruct this from scratch every time.

Determine what composition logic can be deterministic.

---

# 20. RELATIONSHIP MODEL

Identify which relationships should be first-class.

Potential examples:

```text
Pattern DEPENDS_ON Pattern
Pattern SPECIALIZES Pattern
Pattern GENERALIZES Pattern
Pattern CONFLICTS_WITH Pattern
Pattern OFTEN_CO_OCCURS_WITH Pattern
Pattern ACTIVATES Pattern
Pattern SUPERSEDES Pattern

Pattern USES Technique
Pattern REQUIRES Capability
Pattern OBSERVED_IN Program
Pattern SUPPORTED_BY Finding
Pattern WEAKENED_BY Failure
Pattern DERIVED_FROM Lesson
```

Do not blindly implement all relationships.

Design a minimal useful ontology.

---

# 21. PATTERN LIFECYCLE

Patterns evolve.

Design a lifecycle such as:

```text
candidate
→ experimental
→ validated
→ mature
→ stale
→ deprecated
```

or a better model.

Determine:

- promotion criteria,
- validation requirements,
- automatic vs operator approval,
- stale detection,
- deprecation handling,
- resurrection,
- supersession.

One successful hunt should not automatically create "truth."

---

# 22. DEDUPLICATION

Before adding Patterns, the system must detect likely duplicates.

Design multiple layers:

### Exact identity
same ID / same canonical representation.

### Structural similarity
same relationships with different labels.

### Semantic similarity
same concept phrased differently.

### Parent/child relationship
new Pattern may actually specialize an existing Pattern.

Possible decisions:

```text
CREATE
MERGE
EXTEND
SPECIALIZE
GENERALIZE
LINK
REJECT
```

Design how candidate Patterns are compared efficiently.

Do not require pairwise comparison against every existing Pattern.

---

# 23. WRITE PATH DESIGN

Query performance is not enough.

Design the write lifecycle.

Example:

```text
new observation
→ candidate insight
→ existing Pattern lookup
→ deduplication
→ proposed mutation
→ validation
→ canonical write
→ incremental index update
→ graph update
```

Determine:

- atomicity,
- locking,
- concurrent agent writes,
- crash recovery,
- partial writes,
- conflicts,
- index consistency.

Codex/OpenCode/Claude may all interact with the same repository.

Plan accordingly.

---

# 24. INCREMENTAL UPDATES VS FULL REBUILD

Current memory contains `rebuild.sh` and Graphify-generated output.

Study the actual rebuild architecture.

Determine which operations should be:

- immediate incremental updates,
- batch rebuilds,
- lazy refreshes,
- startup rebuilds,
- background-like hooks during active agent operations.

Avoid rebuilding the entire corpus after every small observation if unnecessary.

But avoid complicated incremental state unless justified.

---

# 25. SOURCE OF TRUTH

Explicitly define source-of-truth rules.

For every data class identify whether canonical truth is:

- Markdown,
- structured file,
- SQLite,
- Graphify,
- generated cache,
- program workspace,
- observation log.

There must not be ambiguous dual truth.

Example:

```text
Markdown Pattern Definition = canonical
SQLite registry = derived
Graphify graph = derived
semantic embeddings = derived
```

or another model.

Make this explicit.

---

# 26. HUMAN READABILITY / OBSIDIAN

The local memory must remain pleasant to inspect in Obsidian.

Patterns should have concise readable notes.

A human should be able to open a Pattern and understand:

- what it represents,
- when it applies,
- its structure,
- important relationships,
- useful lessons,
- maturity,
- provenance.

Avoid machine-generated noise in canonical notes.

Machine caches should be separate.

---

# 27. AGENT CONTEXT RETRIEVAL

Agents must NOT receive entire Pattern files automatically.

Design compact runtime retrieval.

Example:

```text
Current target context
     ↓
candidate Pattern retrieval
     ↓
relevance ranking
     ↓
dependency expansion
     ↓
minimal Pattern projection
     ↓
agent context
```

A Pattern may contain far more information than an agent needs at a particular step.

Design "views" or projections such as:

- recognition view,
- planning view,
- execution view,
- reasoning view,
- learning view.

Do not necessarily use these exact names.

The goal is minimal context.

---

# 28. TOKEN COST IS AN ARCHITECTURAL METRIC

Measure or estimate:

- tokens loaded per Pattern,
- Patterns loaded per decision,
- repeated context,
- tokens saved by deterministic retrieval,
- tokens spent on semantic matching.

The Pattern subsystem should reduce LLM context cost substantially.

Do not use embeddings/LLM calls for things that indexed deterministic queries can answer.

---

# 29. AUTOMATION MODEL

Eventually some Pattern steps may be executed automatically.

Design metadata or relationships that distinguish:

```text
operator-only
agent-reasoning
agent-assisted
deterministic
conditionally automatic
```

Do not execute anything in this planning phase.

Only design how this should integrate later.

---

# 30. POLICY AND SCOPE GATING

Bug bounty scope/policy is always authoritative.

Pattern relevance must never imply permission.

Future execution path should resemble:

```text
Pattern Matched
      ↓
Applicability
      ↓
Program Policy Gate
      ↓
Scope Gate
      ↓
Risk Gate
      ↓
Execution Eligibility
```

Architecture must support this naturally.

---

# 31. PROVIDER HOOK INTEGRATION

Study how the existing system integrates:

- Codex,
- OpenCode,
- Claude.

Each may have different hooks/events.

Do NOT invent APIs.

Identify where Pattern Intelligence should connect to existing provider events.

Possible conceptual events:

```text
session_started
program_loaded
observation_added
tool_finished
technology_detected
finding_validated
hunt_checkpoint
session_finished
```

Determine which actually exist.

Design provider-specific adapters into shared internal lifecycle semantics if useful.

---

# 32. MEMORY RELATIONSHIPS

Study current directories:

```text
memory/
├── architecture/
├── decisions/
├── failures/
├── heuristics/
├── hunting/
├── inbox/
├── lessons/
├── observations/
├── operations/
├── patterns/
├── platforms/
├── playbooks/
├── programs/
├── reasoning/
├── research/
├── techniques/
├── tools/
└── wiki/
```

Do not collapse them all into Patterns.

Clarify semantic boundaries.

A likely conceptual separation is:

```text
Observation
= what happened.

Lesson
= what we learned.

Failure
= what did not work.

Technique
= how to perform a testing capability.

Tool
= implementation of a capability.

Pattern
= reusable model describing when/how structures or behavior recur.

Playbook
= broader operational procedure.
```

But verify against the repository.

---

# 33. EXISTING PATTERN KNOWLEDGE

The repository already includes:

```text
memory/patterns/patterns.md
memory/patterns/verint-cloud-wfo-mobile-client.md
```

Study these closely.

Determine what "Pattern" currently means in this repository.

Preserve backward compatibility where sensible.

Do not create an incompatible definition without migration rationale.

---

# 34. TARGET MODEL

Explore whether each active bug bounty program should maintain a structured Target Model.

Example:

```text
Program
│
├── Actors
├── Roles
├── Assets
├── Services
├── Technologies
├── APIs
├── Objects
├── Workflows
├── State Machines
├── Trust Boundaries
├── Data Flows
├── Integrations
└── Pattern Instances
```

This target model may become the input to Pattern recognition.

Investigate where this belongs in the current architecture.

Do not create it merely because it sounds elegant.

---

# 35. PATTERN RECOGNITION MAY BE BIDIRECTIONAL

The system should eventually support:

```text
observations
→ Pattern recognition
```

but also:

```text
partial Pattern recognition
→ predicted missing entities/relationships
→ targeted investigation
```

Example:

Observed:

```text
payment_intent
authorization
capture
```

Known Pattern may suggest looking for:

```text
refund
webhook
idempotency
dispute
settlement
```

These are hypotheses, not facts.

Design explicit representation for:

- observed,
- inferred,
- predicted,
- confirmed.

Do not contaminate facts with inference.

---

# 36. CONFIDENCE MODEL

Design confidence carefully.

Avoid arbitrary model-generated numbers.

Possible contributors:

- deterministic fingerprint strength,
- number of supporting signals,
- negative signals,
- graph overlap,
- historical validation,
- independent observations,
- contradictory evidence.

Determine whether confidence should be:

- numeric,
- categorical,
- evidence-based,
- or hybrid.

Confidence must be explainable.

---

# 37. EXPLAINABILITY

Every match should be explainable.

The operator should be able to ask:

```text
Why did Pattern P activate?
```

and receive:

```text
Required:
✓ WordPress

Supporting:
✓ REST API exposed
✓ plugin directory observed

Contradiction:
none

Confidence:
high

Matched evidence:
obs-182
obs-194
obs-201
```

Avoid black-box retrieval where possible.

---

# 38. CACHING STRATEGY

Determine what deserves caching.

Possible cache candidates:

- parsed Pattern metadata,
- Pattern ID lookup,
- dependency closures,
- top relationship queries,
- Pattern match candidate sets,
- compiled predicates,
- graph projections.

Avoid caching everything.

Design invalidation.

---

# 39. QUERY API

Design a clean internal API.

Agents and subsystems should not directly parse random Markdown.

Conceptual operations may include:

```text
get_pattern(id)

find_patterns(filters)

match_patterns(context)

expand_dependencies(pattern_ids)

get_related_patterns(id)

get_pattern_projection(id, view)

record_pattern_evidence(...)

propose_pattern_update(...)

get_pattern_history(id)
```

Do not implement these yet.

Define the minimum stable API surface.

---

# 40. DATA ACCESS BOUNDARY

All Pattern access should go through a defined service/module/interface.

Avoid:

```text
agent opens random files
grep patterns/
parse YAML ad hoc
```

This becomes fragile at scale.

Design a Pattern Repository / Registry abstraction.

The storage backend should be replaceable without rewriting hunting logic.

---

# 41. CONCURRENCY

Assume multiple agents may eventually operate simultaneously.

Investigate:

- concurrent reads,
- concurrent observation writes,
- simultaneous Pattern proposals,
- index updates,
- locks,
- SQLite WAL if relevant,
- atomic file replacements,
- git conflicts.

Do not over-engineer distributed systems.

But do not design something that corrupts under two writers.

---

# 42. VERSIONING AND MIGRATIONS

Pattern schema will evolve.

Design schema versioning now.

Possible concepts:

```text
schema_version: 1
```

Plan:

- migration mechanism,
- compatibility window,
- rebuild behavior,
- validation.

Avoid architecture where one schema change requires manually editing thousands of notes.

---

# 43. VALIDATION

Design schema validation.

A malformed Pattern should fail loudly before entering runtime indexes.

Validate:

- IDs,
- predicates,
- references,
- dependencies,
- relationship types,
- enum-like values,
- dates,
- cycles where illegal.

Determine suitable tooling based on the repository language.

---

# 44. OBSERVABILITY

Design debugging capabilities.

The operator should be able to inspect:

```text
pattern stats
index stats
cache stats
match trace
query timing
rebuild timing
broken references
stale patterns
duplicate candidates
```

Pattern matching must be debuggable.

---

# 45. METRICS

Plan useful metrics.

Examples:

```text
lookup latency
candidate retrieval latency
match latency
Patterns scanned per query
Patterns eliminated by index
agent tokens avoided
cache hit ratio
Pattern reuse frequency
Pattern match precision
false activation rate
duplicate prevention count
Pattern validation count
```

Do not build vanity metrics.

---

# 46. FAILURE MODES

Explicitly model likely architecture failures.

Examples:

- Pattern corpus becomes huge and noisy.
- Frontmatter becomes impossible to maintain.
- Graph relationships become inconsistent.
- Semantic matching returns irrelevant Patterns.
- Every Pattern matches everything.
- Pattern types become taxonomy hell.
- IDs drift.
- stale indexes disagree with canonical knowledge.
- incremental updates corrupt registry.
- duplicate Patterns proliferate.
- agents receive too much context.
- queries degrade to scanning every file.
- one malformed Pattern breaks rebuild.
- provider hooks produce noisy observations.
- inference becomes mistaken for fact.

Design defenses.

---

# 47. SCALING PHILOSOPHY

Optimize first for:

- dozens,
- hundreds,
- low thousands of Patterns.

But ensure the architecture can evolve beyond that.

Do not introduce distributed databases or external infrastructure unless clearly justified.

This is a local-first system.

Prefer embedded, deterministic, inspectable infrastructure where possible.

---

# 48. LOCAL-FIRST REQUIREMENT

The architecture should continue to work primarily from the local repository/filesystem.

Requirements:

- portable,
- backup-friendly,
- Git-friendly where relevant,
- no mandatory cloud service,
- no mandatory external database server,
- usable offline.

Embedded indexes/databases are acceptable if justified.

---

# 49. REPOSITORY ARCHAEOLOGY FIRST

Before proposing the architecture:

Inspect:

- repository tree,
- memory architecture,
- Graphify configuration,
- Graphify rebuild process,
- generated cache formats,
- `rebuild.sh`,
- current Pattern files,
- current Technique files,
- current observation format,
- lessons,
- failures,
- playbooks,
- hunting lifecycle,
- program workspaces,
- agent roles,
- provider hooks,
- runtime language,
- testing stack,
- dependency management.

Do not design in isolation.

---

# 50. GAP ANALYSIS

After studying the repository, classify requirements into:

```text
EXISTS
PARTIALLY EXISTS
MISSING
SHOULD NOT EXIST
DEFER
```

Avoid rebuilding functionality that already exists.

---

# 51. ARCHITECTURE DECISION RECORD

Produce a strong decision record comparing serious candidates.

For each architecture candidate evaluate:

- query speed,
- write speed,
- incremental update complexity,
- human readability,
- Obsidian compatibility,
- Git diff quality,
- Graphify compatibility,
- schema evolution,
- concurrency,
- implementation complexity,
- portability,
- corruption risk,
- rebuild cost,
- token efficiency,
- dependency footprint,
- future scalability.

Include tradeoffs.

Do not present every option as equal.

Select a recommendation.

---

# 52. BENCHMARK-DRIVEN DECISION

Where architecture choice depends on performance assumptions, test them.

For example:

If deciding between:

```text
scan Markdown every query
```

and:

```text
compile Markdown → SQLite
```

measure them.

If SQLite already gives sub-millisecond indexed lookup with trivial complexity, acknowledge that.

If generated JSON registry is sufficient, acknowledge that.

Do not build advanced infrastructure without evidence.

---

# 53. DETERMINE WHAT SHOULD BE PRECOMPUTED

Potentially precompute:

- Pattern metadata registry,
- Pattern ID map,
- signal → Pattern posting lists,
- tag → Pattern posting lists,
- dependency closure,
- graph adjacency,
- maturity buckets.

Potentially calculate dynamically:

- final confidence,
- policy eligibility,
- current target relevance,
- recent evidence.

Determine the right split.

---

# 54. INDEX DESIGN

For every important query, specify the index serving it.

Example:

```text
pattern_id lookup
→ primary key / hash index

technology → Patterns
→ inverted index

signal → Patterns
→ posting list

Pattern relationships
→ adjacency index

text search
→ FTS

semantic similarity
→ optional vector index

program-specific instances
→ program_id composite index
```

Do not leave "we will index it" vague.

---

# 55. AVOID SEMANTIC SEARCH AS THE DEFAULT

Embeddings may be useful.

They must not become the primary architecture merely because Patterns contain natural language.

Use exact structured retrieval whenever possible.

Semantic retrieval should complement, not replace, deterministic indexing.

Investigate where semantic search is genuinely valuable:

- near-duplicate detection,
- vague operator queries,
- generalized Pattern discovery,
- candidate semantic similarity.

---

# 56. SECURITY OF THE MEMORY SYSTEM

Because this system may ingest target-controlled data, consider:

- malicious strings,
- prompt injection in observed content,
- malformed metadata,
- dangerous command fragments,
- untrusted attachments.

Pattern definitions are trusted institutional knowledge.

Raw observations may not be.

Do not allow target-controlled content to silently mutate trusted Pattern definitions.

Design trust boundaries inside the memory architecture.

---

# 57. PLAN ONLY — DO NOT IMPLEMENT PRODUCTION CODE

This phase should NOT create the full Pattern Intelligence system.

Allowed:

- inspect repository,
- inspect existing data,
- write architecture/design documents,
- create temporary benchmark experiments,
- create small throwaway prototypes,
- produce schemas as proposals,
- produce API examples,
- produce migration plan,
- produce implementation phases.

Do NOT:

- migrate existing production memory,
- rewrite the hunting lifecycle,
- introduce production database files,
- modify provider hooks,
- change existing agents,
- deploy runtime matching,
- begin broad refactors.

The goal is to make the implementation phase obvious and low-risk.

---

# 58. REQUIRED FINAL DELIVERABLES

At the end of this planning phase, produce:

## A. Current Architecture Findings

Explain how the existing system actually works.

## B. Pattern Intelligence Requirements

Functional and non-functional requirements.

## C. Query Workload

List the real queries the subsystem must optimize.

## D. Candidate Storage Architectures

Compare serious options.

## E. Recommended Architecture

Select one architecture clearly.

Explain why.

## F. Canonical vs Derived Data Model

Specify exactly what lives where.

## G. Pattern Schema Proposal

Include representative examples.

## H. Pattern Instance Model

Explain how program-specific instances relate to general definitions.

## I. Index Design

List indexes and which queries they serve.

## J. Matching Pipeline

Define candidate retrieval, predicates, confidence, graph matching, semantic fallback.

## K. Graphify Integration

Explain exactly how Graphify participates.

## L. Obsidian Experience

Show what a Pattern looks like to a human.

## M. Runtime API

Define proposed access interface.

## N. Write / Update Pipeline

Explain mutations and consistency.

## O. Concurrency Model

Explain multi-agent access.

## P. Versioning / Migration Model

Plan schema evolution.

## Q. Performance Targets

Define latency goals and scale assumptions.

## R. Benchmark Results

If experiments were necessary.

## S. Failure Analysis

Describe major architectural risks.

## T. Implementation Roadmap

Break implementation into small vertical phases.

---

# 59. IMPLEMENTATION ROADMAP REQUIREMENT

The roadmap should prioritize a vertical slice.

Likely shape:

```text
Phase 1
Canonical Pattern schema

Phase 2
Compiler / parser

Phase 3
Runtime registry + indexes

Phase 4
Query API

Phase 5
Basic deterministic matcher

Phase 6
Graphify integration

Phase 7
Program Pattern instances

Phase 8
Agent retrieval integration

Phase 9
Feedback / evolution

Phase 10
More advanced graph/semantic matching
```

This is illustrative only.

Derive the correct roadmap from the repository.

Every phase should have:

- scope,
- files/modules affected,
- dependencies,
- tests,
- migration impact,
- success criteria.

---

# 60. THE MOST IMPORTANT DECISION

You must finish this planning phase able to answer this precisely:

> When an agent observes something during a hunt, how can the system find the most relevant reusable Patterns in milliseconds without scanning the entire memory tree or asking an LLM to rediscover them?

And also:

> When a human wants to inspect or improve that Pattern, where is the authoritative readable representation?

And:

> When that Pattern changes, how are all derived indexes, graph relationships, caches, and runtime representations updated safely?

If the architecture does not answer these clearly, the design is incomplete.

---

# 61. QUALITY PRINCIPLE

Do not optimize for cleverness.

Optimize for:

- simplicity where possible,
- excellent query performance,
- strong data integrity,
- low token usage,
- clean abstractions,
- observable behavior,
- human readability,
- local-first operation,
- deterministic behavior,
- future extensibility.

The best architecture may be a relatively simple hybrid system executed extremely well.

That is preferable to an impressive but fragile design.

---

# 62. EXPECTED MENTAL MODEL

The final system may resemble:

```text
                    HUMAN / OBSIDIAN
                           │
                           ▼
                Canonical Pattern Files
                           │
                     validate/compile
                           │
          ┌────────────────┴────────────────┐
          │                                 │
          ▼                                 ▼
    Runtime Registry                  Graphify Graph
          │                                 │
          ├── ID Index                      │
          ├── Signal Index                  │
          ├── Tag Index                     │
          ├── Dependency Index              │
          ├── FTS                           │
          └── Cached Projections            │
          │                                 │
          └──────────────┬──────────────────┘
                         ▼
                 Pattern Query Engine
                         │
                  Current Hunt Context
                         │
                         ▼
                Candidate Retrieval
                         │
                         ▼
                Predicate Evaluation
                         │
                         ▼
                Pattern Composition
                         │
                         ▼
                 Minimal Agent View
```

This is only a conceptual reference.

Do not force this architecture.

Prove or replace it.

---

# 63. ARCHITECTURAL NORTH STAR

We are not building a folder of methodologies.

We are building a local intelligence substrate where experience becomes structured reusable knowledge.

The ideal system eventually behaves as follows:

```text
Evidence
   ↓
Structured Target Model
   ↓
Fast Indexed Pattern Recognition
   ↓
Pattern Composition
   ↓
Minimal Relevant Knowledge
   ↓
Agent / Deterministic Execution
   ↓
Outcome
   ↓
Learning
   ↓
Pattern Evolution
```

The value comes from compounding.

A hunt performed today should increase the effectiveness of future hunts.

The Pattern architecture is the mechanism that makes that compounding cheap enough to happen continuously.

Start by studying the repository deeply.

Then design the architecture.

Do not begin production implementation until the data model, storage model, indexes, query model, write model, Graphify integration, and migration strategy are convincing.