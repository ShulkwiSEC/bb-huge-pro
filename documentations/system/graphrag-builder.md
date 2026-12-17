---
title: "GraphRAG Builder"
tags:
  - Knowledge Graph
  - GraphRAG
  - Tooling
---

# GraphRAG Builder

**Settings → Knowledge → GraphRAG Builder** is a workspace; **GraphRAG Settings** is organised by category.

- **Add sources:** drag files onto the drop zone (up to 25; formats are detected from the name and content), paste text, fetch one public web page, or pick BB-HUGE notes from `memory/` and `documentations/`. The *Generate graphs after adding* switch queues extraction for text and PDFs.
- **Sources:** search, filter by status, select rows, then act on all of them: generate graphs, approve, return to review, reject, delete, or show the selection in the graph.
- **Jobs:** extraction runs in the background with live progress, **Cancel** and **Retry**. Jobs survive restarts.
- **Graph explorer:** an interactive force layout of approved graphs, the checked sources or the open source. Drag nodes, scroll to zoom, click a node to see its sources, verbatim excerpt and relationships, filter by entity type, find an entity by name.
- **GraphRAG Chat:** answers cite their sources; choose all approved sources or the checked ones.
- **Import / export** (advanced) is separate from ingestion.

GraphRAG Settings categories: *Providers & Models* (saved connections, switch with one click, **Test connection**, searchable model lists), *Ingestion & Extraction*, *Ontology* (visual editor), *Graph Enrichment* (cross-source entities, program context preview), *Retrieval & Chat*, *Storage & Sync* (shared knowledge publication, retention), *Agent & MCP Access*, and *Usage & Limits*. Each section saves only its own fields.

**Limits you can change:** approved sources searched per question (1–2,000, default 250 on existing installs), approved sources published to shared knowledge and exported (1–980, default 100). Fixed: 60 KB of text per source, 25 files per upload, 400 entities in the explorer.

**Extraction reliability:** each passage gets up to 3 attempts; a failed validation is sent back to the model with its reason, so repeated "valid graph JSON" failures usually resolve themselves and otherwise report the exact cause. OpenAI-compatible providers (OpenAI, Groq) use JSON mode when the model supports it. A provider 429 is retried after its Retry-After delay (up to 20 s) before the job fails with a Retry button.

**Shared knowledge publication:** *Storage & Sync* shows how many approved sources are in shared knowledge and whether publication is pending. See *Approved knowledge becomes shared knowledge* below.

Use **Settings → Knowledge → GraphRAG Builder** to build a graph from operator-supplied sources. The builder uses the portal's authenticated operator session. Its source library is shared by authenticated operators of the same BB-HUGE installation.

## Build and review a graph

In **Sources**, filter by name or select **Needs review** to find pending graphs. Filters remain applied as you page through results or open a source.

1. Upload a TXT, Markdown, CSV, JSON, or text-based PDF file, or paste content into **Add a source**. Text files use UTF-8 and support up to 60 KB. PDF import requires Poppler’s `pdftotext` on the server and supports files up to 900 KB, 20 pages, and 60 KB of extracted text. The builder stores the extracted text as the source.
2. Select the source and click **Generate graph**. Structured imports accept graph JSON with `nodes` and `edges`, Graphify node-link JSON, or CSV with `source`, `source_type`, `relationship`, `target`, and `target_type` columns. Generating a graph from text requires a provider API key and a model that supports text generation. For longer sources, the builder extracts overlapping passages and combines entities with matching types and normalized names. Review the combined graph before approving it. When the model supplies excerpts, the builder shows those that match the source verbatim next to the corresponding entity or relationship. Check that the excerpt supports the fact before approval. Excerpts stay in the builder and are excluded from Graphify exports and builder grants' client search results. Shared knowledge publishes the approved source text and reviewed facts.
3. Review the source, graph preview, and list of entities and relationships. Use **Edit entities and relationships** to correct the graph JSON before approval. The builder validates corrections against the current ontology. Click **Approve graph** to make it available to chat and Graphify export. Use **Return to review** to remove it from both surfaces.
4. Ask about an entity in **GraphRAG Chat**. The response includes links to the source behind each retrieved fact.

Chat shows up to 12 turns from your browser session for 24 hours. It hides answers when any cited source revision stops being available for search. Use **Clear chat** to delete the session transcript. New messages and scheduled sync remove expired turns. Select **Use my previous question as context** for a follow-up. The builder can use the previous question when the new question has no direct results. It searches the current graph and only offers this option when the previous turn still has approved evidence. Each question runs a fresh search against the number of recent approved sources set in **GraphRAG Settings**. Direct retrieval returns matched relationships and entities. Related-entity retrieval also checks adjacent relationships across sources using normalized labels and entity types. Matching labels can represent distinct entities, so check the linked sources before relying on a cross-source inference.

## Configure provider and retention

In **GraphRAG Settings**, choose **Local** for structured imports and evidence search. For model-assisted extraction and answers, select **OpenAI**, **Anthropic** or **Groq** (free tier, OpenAI-compatible), enter the selected provider’s key, and save. BB-HUGE stores a separate encrypted key per provider. Switching providers reuses a saved key when available. The default, extraction, and chat models are saved per provider. After changing providers, save to load its model settings, then select any new models and save again. Use **Remove saved key for the selected provider** to revoke its use in BB-HUGE. Click **Discover models**, choose a default model that supports text generation, and save again. Set separate extraction and chat models if needed. Blank overrides continue to use the default model. The selected provider receives document text during extraction and the question and selected graph facts during chat.

The ontology lists allowed entity and relationship types. Empty lists allow any type. Optionally use `relationship_patterns` to map each relationship to allowed directional pairs, such as `{"WORKS_AT":[["Person","Organization"]]}`. New extraction, corrections, and approvals use the current ontology. Existing approvals stay in effect until returned to review. The evidence limit controls the number of facts returned with each answer. Retention hides expired sources from the builder, export, and chat. To delete their stored content, expand **Remove expired data** and click **Permanently delete expired sources**. To let the existing knowledge sync timer purge expired sources and their grants, enable **Permanently delete expired sources during scheduled knowledge sync**. The timer reads the current policy on each run. A report-only sync counts eligible sources without deleting them. Check the `builder_retention` field in the sync status for the outcome. Consider retention when setting the lifetime of backups and exports.

## Roll out and verify

Install the project's Python requirements and start the updated application. If you use the existing timer, run `scripts/install-knowledge-services --dependencies-only` to upgrade the sync worker’s Python environment without modifying its systemd units or ACLs. The app creates or migrates the builder tables during startup. The credential migration moves the previous encrypted key to the record for its saved provider without decrypting it. Provider, ontology, evidence limit, and retention changes take effect on subsequent requests.

Before enabling the provider, confirm the application's existing signing key is strong and stable. BB-HUGE derives a dedicated credential encryption key from it. When rotating the signing key, re-enter the provider key in settings. Preserve the signing key separately from the database backup and restrict access to both. Documents and derived graph facts are stored in the application database.

Run the focused test suite with:

```sh
.venv/bin/python -m unittest discover -s tests -p test_graphrag_builder.py -v
```

The builder uses SQLite as its document and graph store, with Graphify JSON for interchange. Existing knowledge routes, scheduled synchronization, and program graphs have their own configuration and authorization.

## Share one approved source with an MCP client

1. Open an approved source and expand **Read-only client access**.
2. Enter a client name and a duration from 1 to 365 days, click **Create source grant**, and copy the displayed token. New grants default to 30 days. Existing grants issued before expiry was introduced remain valid until revoked or until the approved revision changes.
3. Save the token in a private file with mode `0600` and start the MCP process with `--knowledge-token-file PATH --portal-url http://127.0.0.1:5500`. Use the URL of your local portal. Existing clients can continue using `BB_KNOWLEDGE_TOKEN`. Call `bb_knowledge_search` with `scope` set to `builder` and a `query`.

Each token permits evidence search from one approved revision. BB-HUGE stores a hash of the token. To end access, click **Revoke access** on the source. Returning the source to review or deleting it also revokes its grants. Retention hides expired sources from client search.

Under **Builder MCP read access** in GraphRAG Settings, you can suspend all Builder grants and stop issuing new ones. Revocation remains available during suspension. Re-enabling access restores grants on approved revisions whose expiry has not passed. Existing installations keep access enabled after the upgrade. Shared and program-scoped MCP searches continue to use their existing credentials and endpoints.

## Approved knowledge becomes shared knowledge

GraphRAG Builder is the acquisition, extraction and review engine for BB-HUGE's one knowledge ecosystem, not a separate store. SQLite stays authoritative for sources and review. Approved, unexpired sources are published by the sync worker into the same pipeline as every other shared document: reviewed document → manifest → snapshot → `bb_approved_shared`.

- **Canonical identity.** Entities become shared concepts named `namespace:slug` (`technology:okta`, `cwe:cwe-79`) through one function, `app/services/knowledge_identity.py`, which program linking also uses. The same thing is one node everywhere, however many sources mention it.
- **Typed relations.** Reviewed relationships become `RELATES` edges between concepts (`kind`, `via` the document, `assertion: human`, `review: approved`). The document's text carries the facts and excerpts, and its attribution names the source and revision.
- **Program context.** A program's semantic layer links to shared concepts by canonical identity (technology names, CWEs, and parameter-name heuristics; see doc 24 for the edge types and their provenance), pointing at a stub resolved against shared knowledge. Inferred links are marked `inferred` and `needs_review` and never become findings. No text is copied and programs stay isolated: a program account reads only its own layers and shared knowledge. Publishing new approved knowledge re-derives programs once.
- **Lifecycle.** `scripts/knowledge-sync` runs retention, then publication, then program linking. Replacing, returning to review, rejecting or deleting a source removes it from shared knowledge on the next run. **Storage & Sync → Publish now** triggers the same sync.
- **Retrieval.** `bb_knowledge_search` (shared scope) and the `bb_knowledge` tool both return only reviewed knowledge; the FalkorDB MCP can query concepts and relations directly.

The earlier generic `bb_graphrag_builder` projection is retired. Installs that published to it were switched to *Clear*; the next sync emptied the graph (derived data only, nothing canonical was removed). The Legacy block in Storage & Sync remains for clearing and for installs that still have a writer configured.

To revise a source, return it to review if approved and use **Replace source content**. Replacement keeps the source ID and retention start date, clears its previous graph, and requires fresh generation and approval. **Review history** shows the latest 20 changes and their revision numbers. The builder stores action metadata for changes made after the upgrade.


For the legacy staging projection only, use **Sync FalkorDB now** to apply the saved mode without waiting for the timer or to force a rebuild of the projection. The web process needs access to the same socket and the pinned FalkorDB client for this action. Install the client in the web environment with `.venv/bin/python -m pip install -r deployments/knowledge-falkor-requirements.txt` or the equivalent command for that environment. Scheduled and on-demand writes use the same lock for a SQLite database file.


### Use the FalkorDB GraphRAG SDK chunker

The default paragraph-aware chunker is available in every installation. To use the SDK's fixed-size strategy, install the optional dependencies from `deployments/graphrag-sdk-requirements.txt` in the web application's Python environment. The SDK depends on PyTorch through its extraction dependencies. On CPU-only hosts you can install the CPU PyTorch distribution first. In **GraphRAG Settings**, select **FalkorDB GraphRAG SDK fixed-size chunks** and save. The SDK prepares text passages for extraction. The builder still validates, merges, and queues the resulting graph for review.

Run the focused builder test suite in that environment to exercise the SDK option with a mocked model provider.


Use **Export approved graphs** to download a Graphify bundle of the latest 100 approved, unexpired sources. The bundle keeps node IDs distinct across sources and records the source and revision for each fact. Its `truncated` field indicates when additional sources were available. Use **Import a GraphRAG workspace export** to load a bundle up to 24 MB. The Builder validates it against the current ontology and imports its documents as new sources awaiting review. Approval, raw documents, and client grants are outside the bundle. Use the per-source export for a single-source round trip.


For the legacy staging projection, **FalkorDB verification interval** limits remote checks while the approved graph is unchanged. The default of 0 checks on every worker run. Changes to the approved source set or the configured destination bypass the interval, as do Clear mode and manual sync.


GraphRAG Settings reads the latest applied retention and projection outcomes from the database. The settings page can still display the legacy sync report when the database has no outcome for that operation. Report-only runs leave the stored operational status unchanged.


Use **Provider data sharing** to pause external extraction and chat generation for the workspace. Chat falls back to local evidence search. If the selected provider cannot generate an answer, chat displays the retrieved approved evidence and a provider error. Structured imports and model discovery remain available. Existing installations keep generation enabled after migration.


### Use a local Ollama model

Run Ollama at `127.0.0.1:11434` in the same network namespace as the web app. Select **Ollama**, save, and use **Discover models** to list the models installed on that server. Choose a model and save again. The Builder sends no API key to Ollama. Extraction requests include a JSON schema with the allowed entity and relationship types. The Builder validates the result against the ontology before review. Use an installed local model with Ollama's cloud features disabled if the source must stay on the host. Provider data sharing must be enabled for generation requests to the Ollama process.


## One engine for the portal, CLI, MCP and automation

`app/services/knowledge_engine.py` is the single path for adding sources, queueing extraction, reading jobs and searching approved knowledge. The portal, `bb knowledge`, the `bb_knowledge` MCP tool and automation all call it, so validation, the 60 KB limit, ontology, review and retention are the same everywhere.

- **Dedup:** a source is identified by `sha256(kind + content)`. Submitting the same content again returns the existing source (`created: false`).
- **Jobs:** extraction runs as a persistent job (`queued → running → done | failed`, with chunk progress). Jobs survive restarts: running jobs are re-queued when the app starts. The portal shows live progress in the *Add a source* panel and polls only while a job is active. The in-process worker runs one job at a time.
- **Bulk ingestion:** *Bulk upload* takes up to 25 files and can queue extraction for all of them. `bb knowledge submit FILE...` does the same from the CLI.
- **Agent memory:** `bb knowledge remember TITLE --fact 'subject|RELATIONSHIP|object'` (or `bb_knowledge action=remember`) stores explicit facts with no model. They land in **Needs review** and become retrievable only after a human approves them.
- **Approval is human:** nothing submitted by an agent is searchable until approved in the portal.
- **External inference:** text submitted by the CLI, MCP or an agent is never sent to OpenAI, Anthropic or Groq automatically. Those jobs fail with *Awaiting operator*; open the source in the portal, check the text, and click **Generate graph**. Local and Ollama providers run automatically.
- **Providers:** Local, OpenAI, Anthropic, Groq (free tier, OpenAI-compatible) and Ollama. Keys are encrypted per provider in the database and models are discovered from the provider.

| Surface | Command |
|---|---|
| CLI | `bb knowledge search "query"`, `submit FILE...`, `remember`, `job [ID]`, `context PROGRAM_ID` |
| MCP | `bb_knowledge` with `action` = `search`, `submit`, `remember`, `job`, `context` |
| HTTP (`X-Dev-Key`) | `POST /api/v1/knowledge/builder/{sources,memory,search}`, `GET .../jobs[/ID]`, `GET .../context/PROGRAM_ID` |

### Program context

`bb knowledge context PROGRAM_ID` links a program's technologies (from asset probes) and findings (CWE and title) to approved builder entities whose normalized name matches. It is computed at read time from SQLite, so shared text is stored once and never copied into program graphs. Each link states its provenance: the program entity is `observed`; the name match is `inferred` (confidence 0.5, or 0.7 for an exact name); the related facts come from a source a human approved (`human`); `navigate` opens the source. Programs stay isolated because the view reads only that program's own assets and findings.
