# Hunt Graph & Attack Chains

The program hunt graph is a typed knowledge graph, not a hyperlinked wiki. A wiki link says
"these two things are related." This graph says "`GET /v2/profile/lookup` LEAKS_FIELD_FROM_INPUT
{input: username, leaks: uuid}" — a directional, named predicate with properties, a numeric
confidence, and a derivation you can judge.

**Nodes:** hosts, endpoints, data fields (`uuid`, `username`, `email`...), identities, techniques,
outcomes, hypotheses, findings, webhooks, evidence (artifacts, callbacks), recon records.

**Edges (predicates):** every edge is a registered predicate with a domain (source kind), a range
(target kind), required/optional props, and a derivation:

| Derivation | Meaning | Confidence cap |
|---|---|---|
| `observed` | Read directly from a source record (a recon row, an HTTP pair) | ≤0.95 |
| `inferred` | A join or guess the graph made — drawn **dashed amber** in the portal UI | ≤0.70 |
| `structural` | Navigation/membership only (e.g. the program root `contains` a host) — never evidence | 1.0 |
| `human` | A durable assertion a person recorded through `relation_review`/`corrected` | 1.0 |

Typed data-flow/chain predicates you'll see most: `ACCEPTS_PARAM`, `RETURNS_FIELD`,
`REQUIRES_PARAM`, `LEAKS_FIELD_FROM_INPUT`, `SATISFIES_REQUIRED_PARAM`,
`ENABLES_CROSS_HOST_CHAIN`, `ENABLES_CHAIN_STEP`, `COMPLETES_ATTACK_CHAIN`, `USES_TECHNIQUE`,
`HAS_IMPACT`, `BACKS`, `SHARES_MECHANISM_WITH`, `EVIDENCES`, `EXERCISED`, `AUTHENTICATES_TO`.
Call `bb_graph_query(mode="ontology")` for the live registry — domain, range, and required props
per predicate — rather than trusting this list to stay exhaustive.

**Never cite a `structural` or `inferred` edge as proof.** `structural` only organizes navigation.
An `inferred` edge is a guess built from observed premises — verify it against the cited source
before relying on it.

## bb_graph_query

One call is one hop (or one chain search, or the whole ontology) — `mode` picks which.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `mode` | enum | no, default `neighbors` | `chains` (attack paths — start here) \| `neighbors` (traverse) \| `ontology` (the predicate registry) |
| `ref` | string | neighbors/lineage | node ref (`host:api.example.com`) or a unique substring; ambiguous substrings return `ambiguous: true` with candidates instead of guessing |
| `direction` | enum | no | `out\|in\|both\|lineage` — `lineage` returns the shortest path back to the program root |
| `depth` | integer | no | neighbors traversal depth |
| `limit` | integer | no | neighbors: max nodes, default 200, cap 500 — pass a smaller value (30-50) or `direction="out"` on a hub node; chains: max chains, default 5, cap 50 |
| `predicate` / `relation` | string | no | registered predicate name(s), any case, comma-separated |
| `derivation` | string | no | comma list of `observed\|inferred\|structural\|human` |
| `min_confidence` | number | no | 0..1 — neighbors: edge confidence floor; chains: chain score floor |
| `typed_only` | boolean | no | drop structural/provenance (wiki-style) edges |
| `as_of` | string | no | ISO-8601 — show the graph as it was at that time |
| `include_invalid` | boolean | no | also show retired (invalidated/tombstoned) facts |
| `from_ref` | string | chains | start chains from this endpoint ref |
| `outcome` | string | chains | outcome label substring, e.g. `ato`, `rce` |
| `host` | string | chains | only chains touching this host |
| `include_inferred` | boolean | chains | `false` keeps only fully proven (all-`observed`) chains |
| `max_depth` | integer | chains | max ENABLES hops, default 6 |
| `fmt` | enum | chains | `compact` (default) returns only `count`, `truncated`, `text`, `hint`; `full` adds per-hop props and premises |
| `budget_chars` | integer | chains | compact text size budget, default 3000, max 8000 |
| `rebuild` | boolean | no | regenerate the graph from workspace files + portal first |

### Chains — start here for attack paths

```json
{"tool": "bb_graph_query", "args": {"program_id": 1, "mode": "chains", "min_confidence": 0.3}}
```

Response `text` (compact format), each chain at most 6 lines:

```
CHAIN c_7a1d90e2 score .34 proven 0/1 -> 0-Click ATO (recovery_identifier_abuse) cross-host api.acme-demo.test>account.acme-demo.test
 1 GET api.acme-demo.test/v2/profile/lookup leaks uuid from input username [obs .85]
 2 uuid satisfies required param uuid of POST account.acme-demo.test/api/account/recover/confirm (bypasses_guessability) [~inf .63]
 3 POST account.acme-demo.test/api/account/recover/confirm completes attack chain -> 0-Click ATO [~inf .60]
 NEXT verify hop 2: replay the uuid returned by hop 1 into the uuid param of hop 2, then record the verdict with bb_graph_record_learning relation_review relationship:<rel_id of the SATISFIES edge>
```

`~` marks an inferred (amber) hop. A chain with `outcome: null` is open-ended — no stated
impact; do not invent one. Chains only appear for endpoints with an attached HTTP pair
(`bb_attach_http_pair`) whose host is already a graph asset — if a chain you expect is missing,
check the pair was attached and the host exists as a node first. Narrow a noisy result with
`outcome=`, `host=`, `from_ref=`, or `min_confidence=` before reading further.

**Before reporting an inferred hop**, replay the cited HTTP pair and confirm the leaked value
really satisfies the next request, then record the verdict:

```json
{"tool": "bb_graph_record_learning", "args": {
  "program_id": 1, "event_type": "relation_review", "actor": "claude-code",
  "subject_ref": "relationship:7f3a2c91", "evidence_ref": "portal:artifact:118",
  "outcome": "correct", "rationale": "Replayed the uuid from hop 1 into hop 2's recover/confirm body; account took over as predicted."
}}
```

### Ontology — the predicate registry

```json
{"tool": "bb_graph_query", "args": {"program_id": 1, "mode": "ontology"}}
```

Returns every registered predicate with its domain, range, and required/optional props. Call
this before using `corrected_relation` in `bb_graph_record_learning` — an unregistered or
vague predicate name is refused.

### Neighbors — walk it in repeated calls

One call is one hop; reaching a node three hops away takes three successive calls, each
informed by the last response — not one deep call.

```json
// Start broad: top nodes ranked by tier/signal strength
{"tool": "bb_graph_query", "args": {"program_id": 1}}

// Center on a specific asset, both directions, two hops
{"tool": "bb_graph_query", "args": {
  "program_id": 1, "ref": "host:api.example.com", "direction": "both", "depth": 2, "limit": 50
}}

// Trace why a node is in the graph at all
{"tool": "bb_graph_query", "args": {"program_id": 1, "ref": "endpoint:GET api.example.com/v2/profile/lookup", "direction": "lineage"}}
```

If `ref` is a substring matching more than one node, the response sets `ambiguous: true` with a
`nodes` candidate list — re-query with one candidate's exact `ref`
(`"<kind>:<canonical_key>"`), never guess which one was meant.

## bb_graph_source_records

Read a bounded page of redacted rows/lines from one recon artifact the graph points at, instead
of opening the recon file directly (large historical URL exports especially). A record ref is
returned only when that row is persisted in the graph.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `path` | string | yes | the source path/artifact `bb_graph_query` cited |
| `offset` | integer | no | zero-based source line/record |
| `limit` | integer | no | capped at 100 |

```json
{"tool": "bb_graph_source_records", "args": {"program_id": 1, "path": "recon/historical_urls.jsonl", "offset": 0, "limit": 50}}
```

## bb_graph_review_queue

```json
{"tool": "bb_graph_review_queue", "args": {"program_id": 1, "limit": 50}}
```

Bounded page of `inferred` relationships still `needs_review` — this includes quarantined edges
that violate the predicate registry (`details.schema_violation` says why). Inspect the reason and
both endpoint nodes (`bb_graph_query` / `bb_graph_source_records`), then record feedback with
`bb_graph_record_learning`. Human review never rewrites the original source claim — it adds a
reviewed verdict alongside it.

## bb_graph_unlinked_nodes

```json
{"tool": "bb_graph_unlinked_nodes", "args": {"program_id": 1, "limit": 50}}
```

Nodes with no live **semantic** (typed) relationship — `structural`/provenance links
(`contains`, `supports`, `mentions_host`) don't count. Each node lists `expected` predicates that
would connect it. Treat these as possible linkage gaps and untested leads, not errors — add a
link only when a source actually supports it.

## bb_graph_contradictions

```json
{"tool": "bb_graph_contradictions", "args": {"program_id": 1, "limit": 50}}
```

Relationships whose review history has opposing verdicts or multiple corrections. This is
historical disagreement, not proof of which side is right — inspect every cited source and
preserve the full history when adding a new decision.

## bb_graph_learning_context

```json
{"tool": "bb_graph_learning_context", "args": {"program_id": 1, "limit": 30}}
```

Call before a consequential hunt-branch decision. Returns sampled human/agent/tool feedback,
accepted/rejected links, skill/knowledge usefulness, and action outcomes — prioritized so
frequent recalls don't crowd out action/review events. Treat it as prior guidance, then verify
against current evidence; it is a feedback ledger, not automatic model training.

## bb_graph_record_learning

The single write-back tool for everything the graph learns from a session.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `event_type` | enum | yes | `skill_recall\|knowledge_recall\|relation_review\|next_action\|action_outcome\|observation_review\|hypothesis_outcome\|learning_feedback` |
| `actor` | string | yes | your real agent identity, never `manual` unless a human is acting through the UI |
| `outcome` | enum | yes | `used\|recommended\|not_used\|helpful\|not_helpful\|correct\|incorrect\|corrected\|confirmed\|inconclusive\|completed\|blocked\|false_positive` |
| `rationale` | string | yes | |
| `subject_ref` | string | varies | a graph node ref, or `relationship:<id>` for `relation_review` (from `bb_graph_query`/`bb_graph_review_queue`) |
| `evidence_ref` | string | no | a graph node ref, `recon/path:line`, or `portal:<record-kind>:<id>` |
| `skill_ref` | string | no | which skill/knowledge source was recalled |
| `action` | string | required for `next_action` | a concrete bounded action; response returns `details.action_ref` |
| `corrected_source_ref` / `corrected_relation` / `corrected_target_ref` | string | required with `outcome="corrected"` | `corrected_relation` must be a **registered** predicate (check `mode="ontology"` first); both nodes must already exist and fit its domain/range |
| `corrected_props` | object | no | flat scalar props the predicate declares (e.g. `target`, `target_param`, `impact` for `SATISFIES_REQUIRED_PARAM`); required ones must be present |

**Trust boundary — read this before calling with `actor` set to an agent/tool:** an
agent/tool `correct`/`incorrect` verdict is stored as `review_status=agent_reviewed` and never
raises confidence, proves a chain, or hides an edge — only a **human** review does that.
`outcome="corrected"` (a durable `human` edge) is refused for agent/tool actors — record
`incorrect` or `inconclusive` with your evidence and let a human make the correction in the
portal. Never include credentials, tokens, session material, or raw callback contents in
`rationale`/`evidence_ref`.

```json
// Record a relation review after replaying a chain hop
{"tool": "bb_graph_record_learning", "args": {
  "program_id": 1, "event_type": "relation_review", "actor": "claude-code",
  "subject_ref": "relationship:7f3a2c91", "evidence_ref": "portal:artifact:118",
  "outcome": "correct", "rationale": "Replayed uuid from hop 1 into hop 2; takeover confirmed."
}}

// Recommend a next action discovered mid-session
{"tool": "bb_graph_record_learning", "args": {
  "program_id": 1, "event_type": "next_action", "actor": "claude-code",
  "action": "Attach an HTTP pair for POST /api/account/recover/confirm to test the SATISFIES hop",
  "outcome": "recommended", "rationale": "Chain c_7a1d90e2 hop 2 is unverified; no pair attached yet for the confirm endpoint."
}}

// Record which knowledge source was recalled and whether it helped
{"tool": "bb_graph_record_learning", "args": {
  "program_id": 1, "event_type": "skill_recall", "actor": "claude-code",
  "skill_ref": "account-takeover", "outcome": "helpful", "subject_ref": "endpoint:POST account.acme-demo.test/api/account/recover/confirm",
  "rationale": "Skill's identifier/parameter-mismatch pattern matched this exact chain."
}}
```
