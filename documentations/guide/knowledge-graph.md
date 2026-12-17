---
title: Knowledge Graph & Chain Inference
description: Deep dive into BB-Huge Pro's typed Hunt Graph (v9), 52 directional predicates, automatic cross-host exploit-chain inference, and 3-layer FalkorDB GraphRAG ecosystem.
tags:
  - Guide
  - Knowledge Graph
  - GraphRAG
  - Memory
---

# Knowledge Graph & Chain Inference

Most "knowledge graphs" in security tools are just unindexed tag clouds (`host -> related_to -> note`). **BB-Huge Pro** treats the graph as a **strictly typed, evidence-bearing security reasoning engine** — built in SQLite (`app/services/graph_ontology.py`, `app/services/graph_infer.py`) and projected into a **3-layer FalkorDB GraphRAG** ecosystem.

![Interactive Hunt Graph v9 showing thousands of typed nodes, inferred chain review controls, and workflow training bar](../assets/ui/hunt-graph.webp)

---

## 1. Strict Typed Ontology (`app/services/graph_ontology.py`)

Every edge written by a recon adapter, inference rule, agent, or human passes through a single choke point (`_Graph.edge`) checked against **52 registered directional predicates** across 7 families.

- **Vague edges are banned at the schema level:** `BANNED_PREDICATES = {"related_to", "mentions", "linked_to", "associated_with", "has", "is"}` — attempting to register a generic link is rejected so the graph never decays into noise.
- **Domain & range validation:** Every predicate declares which node classes it may join (`host`, `endpoint`, `data_field`, `identity`, `technique`, `outcome`, `claim`, `evidence`, `signal`, `webhook`, `action`) and which properties are mandatory.
- **Bi-temporal validity:** Edges carry `valid_at` / `invalid_at` timestamps; retired facts are tombstoned rather than silently erased.
- **Confidence ceilings by derivation:**

| Derivation | Default | Hard Ceiling | Merge Priority | Meaning |
|---|---:|---:|---:|---|
| `human` | `0.95` | `1.00` | **3 (highest)** | Explicit hunter confirmation — survives every rebuild |
| `observed` | `0.80` | `0.95` | **2** | Directly observed in HTTP captures, recon, or artifacts |
| `inferred` | `0.50` | `0.70` | **1** | Derived by `graph_infer.py` — rendered **dashed amber**, never outranks observed/human facts |
| `structural` | `1.00` | `1.00` | **0** | Navigation / container membership |
| `quarantine` | — | `0.30` | — | Schema-violating edge quarantined for review |

---

## 2. Key Predicate Families (Live in Code)

| Family | Key Predicates | What they model |
|---|---|---|
| **Dataflow** | `ACCEPTS_PARAM`, `RETURNS_FIELD`, `REQUIRES_PARAM`, `LEAKS_FIELD_FROM_INPUT`, `SATISFIES_REQUIRED_PARAM` | Exact parameter/field flow across endpoints (`input -> leaked field -> target param`) |
| **Attack Chains** | `ENABLES_CROSS_HOST_CHAIN`, `ENABLES_CHAIN_STEP`, `COMPLETES_ATTACK_CHAIN` | Multi-step exploit paths linking separate endpoints/subdomains to an outcome |
| **Epistemic (Proof)** | `suggests`, `targeted_by`, `confirmed_by`, `supported_by`, `has_session`, `USES_TECHNIQUE`, `HAS_IMPACT` | Links observations → hypotheses → findings → raw HTTP artifacts & test sessions |
| **Attack Surface** | `resolves_to`, `cname_to`, `runs`, `exposes`, `serves`, `hosts`, `leaks`, `has_lead`, `takeover_candidate` | Deterministic host/port/tech/JS/secret topology from the 24 recon stages |
| **Knowledge Overlay** | `REFERENCES_CONCEPT`, `SUGGESTS_TESTING`, `CLASSIFIED_AS`, `DOCUMENTED_BY` | Connects target tech & parameters to curated CWE/OWASP concepts and playbooks |

---

## 3. Automatic Exploit-Chain Inference (`app/services/graph_infer.py`)

During every graph rebuild, pure inference rules run over observed edges to surface multi-step chains **without calling an LLM**:

```mermaid
flowchart LR
    E1["GET api.../profile/lookup"] -->|"LEAKS_FIELD_FROM_INPUT<br/>observed · 0.85"| DF["data_field:uuid"]
    E2["POST account.../recover/confirm"] -->|"ACCEPTS_PARAM<br/>observed · 0.90"| DF
    DF -->|"SATISFIES_REQUIRED_PARAM<br/>inferred · 0.45"| E2
    E1 -.->|"ENABLES_CROSS_HOST_CHAIN<br/>rule: satisfy_enables_step@1 · 0.41"| E2
    E2 -.->|"COMPLETES_ATTACK_CHAIN<br/>recovery_identifier_abuse · 0.40"| OUT["outcome: Account Takeover"]
```

- **Full provenance (`rule` + `because`):** Every inferred edge records the exact rule ID (`satisfy_enables_step@1`) and the premise edge IDs that produced it — so *"why does the graph think this chains?"* is a single lookup.
- **Zero fabricated outcomes:** If no technique or hypothesis supports an outcome, the chain stays open-ended.
- **Fan-out guards:** Hub fields are capped (`MAX_LEAKERS_PER_FIELD = 20`, `MAX_CHAINS = 100`) so noisy identifiers never explode the graph.

---

## 4. The 3-Layer FalkorDB Knowledge Ecosystem

Beyond per-program SQLite graphs, **BB-Huge Pro** syncs authorized programs automatically into isolated **FalkorDB** graphs alongside curated security knowledge (`24-unified-knowledge-ecosystem.md`):

| Graph Layer | Name | What lives inside |
|---|---|---|
| **Raw** | `bb_program_<slug>` | Scrubbed artifact nodes & edges with `first_seen` / `last_seen` generation history |
| **Semantic** | `bb_semantic_<slug>` | Typed entities (`Endpoint`, `Parameter`, `Technology`, `Finding`) linked via `SUGGESTS_TESTING` (parameter heuristics) and `REFERENCES_SHARED` (CWE/OWASP) |
| **Insight** | `bb_insight_<slug>` | High-connectivity hubs, attack-chain entry points, and class-level summaries |
| **Approved Shared** | `bb_approved_shared` | Pinned curated playbooks (`PayloadsAllTheThings`, `HowToHunt`, `AllAboutBugBounty`, `Sec-88`) + canonical taxonomy, bridged into each program via bounded neighborhoods (`≤ 300` nodes) |

### Querying chains & knowledge directly (CLI, MCP, or FalkorDB Cypher)

=== "Agent MCP / CLI"

    ```bash
    # Query attack chains & neighborhood from CLI
    bb hunt-graph query <program_id> --ref "endpoint:GET api.acme-demo.test/v2/profile/lookup"

    # Search approved security knowledge with canonical source citations
    bb knowledge search "SSRF cloud metadata bypass"
    ```

=== "FalkorDB Cypher (Browser at `127.0.0.1:13000`)"

    ```cypher
    -- Walk from a target's parameters & findings straight into curated playbooks
    MATCH (p)-[r:SUGGESTS_TESTING|REFERENCES_SHARED]->(c:SharedConceptReference)
    RETURN p, r, c LIMIT 50;

    -- Trace a finding -> CWE -> vulnerability class -> cited playbook documents
    MATCH path = (f:Finding)-[:REFERENCES_SHARED]->(:SharedConceptReference)
                 <-[:RELATES]-(:SharedConceptReference)
                 <-[:ABOUT]-(d:SharedDocumentReference)
    RETURN path LIMIT 25;
    ```

*Deep engineering specs: [24 — Unified Knowledge Ecosystem](../system/24-unified-knowledge-ecosystem.md) · [GraphRAG Builder](../system/graphrag-builder.md) · [23 — Semantic Knowledge Layers](../system/23-semantic-knowledge-layers.md).*

[Next: The Agent Harness & Training Lab :material-arrow-right:](agents-and-memory.md){ .md-button .md-button--primary }
