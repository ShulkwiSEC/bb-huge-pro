# Reference discovery graph — continuation report

Continues BB-HUGE-IMPLEMENTATION-REVIEW.md. Local and deterministic: no LLM, no external calls, no private program data.

## What exists
- Graph `bb_reference_discovery` in the existing localhost FalkorDB (Unix socket, Browser at http://127.0.0.1:13000). Human discovery only; MCP retrieval does not read it.
- `app/services/reference_discovery.py`: pure projection of the existing `graphify-out/graph.json` (reused, not rebuilt) filtered by `deployments/reference-discovery-sources.json`.
- `scripts/publish-reference-discovery` with `--dry-run`, default publish, `--check`.
- `app/services/knowledge_falkor.py`: `_graph` takes an optional socket timeout (default unchanged, 2 s).
- `tests/test_reference_discovery.py`.

## Measured result (commit 2c5e67bb, 62 Markdown sources)
| Graph | Nodes | Relationships |
|---|---:|---:|
| bb_reference_discovery | 426 | 493 (CONTAINS + REFERENCES) |
| bb_approved_shared | 27 | 57 (unchanged) |
| bb_synthetic_program_1 / 2 | 4 / 3 | 2 / 0 (unchanged) |

Publish ~2 s end to end (including reading the 85 MB artifact); repeat publish gives the same generation hash. Container ~106 MiB / 2 GiB, ~1% CPU idle.

## Selection and safety
- Allowed: documentations/{system,identity-subsystem,agent-orchestration,agent-continuity,wiki,vulnerability-evaluation}, memory/{architecture,decisions,operations,wiki}.
- A file is projected only if it is a regular, non-symlink `.md` blob at the pinned commit **and** the working-tree bytes hash equal to that blob. `documentations/system/20-recon-engine.md` (locally modified) is excluded and reported.
- Explicitly excluded: hunt retros (program-specific, `*retro*`), `documentations/recon`, launch, tasks, performance, platform docs, all `memory/kb`, `memory/raw`, `memory/programs`, code, payload collections. `memory/kb` upstream manifest is provenance, not approval; not activated.
- Edges leaving the allowlist (171) are dropped, never imported.
- Graph name cannot equal the shared or any synthetic program graph.

## Fidelity
Node id, label, kind, source path/location, git blob revision and attribution preserved. Edge type (upper-cased relation), original relation, confidence (+score), weight, context, source location preserved; edge direction is as recorded (source graph is undirected). Parallel edges get distinct ids. Nested `frontmatter`/`metadata` stored as JSON text. Hyperedges are reported but unsupported (artifact has none). No revision or semantic data is invented.

## Lifecycle
Publish replaces the whole graph in ONE query (previous generation survives a failure). Verified by republishing a smaller allowlist: obsolete nodes disappeared (453 → 426). `--check` recomputes the projection and compares generation, counts, provenance and edge ids. An earlier bug (cartesian multiplication of edges) was caught by verification and fixed.

## ACL (state file `~/.local/share/bb-huge-knowledge-browser/access/users.acl`, backup `.bak`)
operator: read-only on the discovery graph; publisher: `+graph.query` on approved_shared and reference_discovery. Tested: operator write denied; publisher writes to synthetic graphs or any other key denied; publisher GRAPH.LIST denied. Limit: one publisher account covers both shared and discovery graphs; a separate account is a future hardening.

## Commands
    PY=$HOME/.local/share/bb-huge-knowledge-browser/venv/bin/python
    $PY scripts/publish-reference-discovery --dry-run
    $PY scripts/publish-reference-discovery            # publish/refresh + verify
    $PY scripts/publish-reference-discovery --check
    $PY scripts/publish-knowledge-browser --check      # existing shared graph
Rollback: `cp users.acl.bak users.acl`, restart `./scripts/knowledge-browser`; the discovery graph is derived and can be re-published at any time.

Example read-only Cypher (Browser, graph `bb_reference_discovery`):
    MATCH (n:ReferenceNode) RETURN n.source_path, count(*) AS c ORDER BY c DESC LIMIT 10
    MATCH (a:ReferenceNode {source_path:'memory/architecture/repo-architecture.md'})-[r]->(b) RETURN a,r,b LIMIT 50
    MATCH (a:ReferenceNode)-[r:REFERENCES]->(b:ReferenceNode) RETURN a.label,r.confidence,b.source_path LIMIT 25

## Limitations
- Browser was verified reachable (HTTP 200, loopback only) and queries verified through the SDK; interactive visual rendering was not re-tested in this session.
- Refresh is explicit; no scheduler. Projection is document structure only (headings/pages and cross-document references), not semantic concepts.
- Private operational imports remain disabled: per-program publisher, automated workspace isolation tests, and the native-client credential/metadata exposure blockers in the prior report still stand. Synthetic program graphs were not modified.
- The OpenCode coordinator test failure (missing `.opencode/agents`) is pre-existing.

---

# Milestone 2 — exploration, review workflow, freshness, access separation

## 1. Browser captions (root cause)
The FalkorDB Browser draws each node with the first existing property from its caption keys, default `name` then `title` (read from the Browser bundle; user override lives in browser localStorage `captionsKeys`, Settings → User Experience). Our nodes only had `label`, so it fell back to the internal numeric id. Fix is server-side: every `ReferenceNode` (and the generation node) now carries `name`; the stable `id` is untouched. Verified by query: 0 nodes without `name`. Not verified: the rendered canvas itself (I did not log in to the Browser UI with the credentials). The older `bb_approved_shared` nodes still lack `name`; adding it would change that graph's refresh query and was left alone. To override per user: Browser Settings → caption keys → add `name`/`source_path`.

Provenance fields per node: `source_path`, `source_location`, `revision` (git blob), `attribution` (pinned commit + path), `approval` (`prefix` or `reviewed:<date>`), `upstream` (JSON, only for `memory/kb/<name>/…`, from `memory/kb/manifest.json`). Edge fields: `relation`, `confidence`, `confidence_score`, `weight`, `context`, `source_path`, `source_location`.

## 2. Source review workflow (`scripts/publish-reference-discovery`)
    --candidates [PREFIX]   tracked Markdown in the Graphify artifact that is neither approved nor policy-denied (with upstream info)
    --approve PATH...       pins file blob + reviewer + date into deployments/reference-discovery-sources.json
    --revoke PATH...        withdraws; takes effect on next publish
    --advance-commit SHA [--confirm]   lists approved paths changed since the pinned commit; adopts SHA only with --confirm
Approval requires: indexed in Graphify, regular non-symlink `.md` at the pinned commit, work tree equal to the commit, no secret-like text, not under the hard deny list (`memory/raw|programs|inbox|observations|research`, `programs/`, `.opencode/`, PayloadsAllTheThings, Sec-88). A reviewed file whose blob later changes is excluded and shown as pending until re-approved. Upstream provenance (URL/commit/license) is metadata only and never grants approval. This milestone approved four files: `documentations/README.md`, `bb-cli-manual.md`, `referee.md`, `memory/playbooks/adding-a-platform.md`. `documentations/hunter-guide.md` was rejected by the secret scan (placeholder token lines) — sanitize, commit, then re-run. 239 other candidates exist (mostly `memory/kb/howtohunt` and `allaboutbugbounty` bug-hunting write-ups); I did not approve them: they need a human content review per file.

## 3. Freshness
`--status` prints `current | stale | unpublished` plus reasons and exits 2 unless current and nothing is pending: live generation vs fresh projection, Graphify artifact hash changed since publication, approved sources changed locally/after review, sources newer than the Graphify extraction (run `graphify update` first). Refresh = run the script with no flag (deterministic; same inputs, same generation hash). Changed revisions are never published silently; they wait for `--approve` or `--advance-commit --confirm`.

## 4. Access separation
`scripts/knowledge-program accounts` creates account `discovery` (own 0600 secret, hash in ACL) with `~bb_reference_discovery +info +graph.query`, and removes that key from `publisher`. Tested after restart: discovery cannot write shared/synthetic graphs or list graphs; old publisher cannot write the discovery graph; operator still read-only everywhere; existing graphs unchanged (27/57, 4/2, 3/0). The publish script uses `discovery` (override `BB_DISCOVERY_WRITER`).

## 5. Program compatibility (offline synthetic fixtures)
`program_artifact(root, slug)` accepts only `programs/<slug>/recon/GRAPH.graphify.json` inside its own workspace and refuses the root graph or a symlink that resolves outside; `program_graph(slug)` gives an independent name; `project_program` reuses `project()`; shared references must name canonical concepts supplied by the caller; `publish_program` raises unless the synthetic lab flags are set. Tested: colliding ids across scopes, stable generations, parallel edges, record deletion removing its edges, unknown shared concept rejection, disabled operational publish. Not tested live: writing a program graph to FalkorDB (the ACL has no key for `bb_program_*` and I did not widen it). Operational import remains disabled.

## 6. Regression reconciliation
- Codex baseline file set (knowledge, ontology, temporal, workspaces, init_workspace, context_assembly, mcp_performance, report_ratings): now **125 passed, 57 subtests, 2 skipped, 1 failed** — identical to the Codex baseline; the single failure is still the OpenCode coordinator test (`.opencode/agents` absent).
- New `tests/test_reference_discovery.py`: 11 passed, 9 subtests (run separately, so the baseline figure is not inflated).
- Whole `tests/` directory: **934 passed, 14 failed, 2 skipped, 85 subtests**. Run it as `pytest tests`; bare `pytest` crawls into `programs/*` (a kernel workspace's selftest calls `sys.exit` and aborts collection).
- The 14 failures were re-run on a clean `git worktree` of HEAD: 12 fail there too (report_export, vuln_eval_v2, api webhook, programs_page, site_build, coordinator — pre-existing, consistent with `documentations/performance/full-suite-existing-failures.txt`). The other 2 are not code regressions: `test_recon_sync::…heading_node` asserts the workspace `graphify-out/graph.json` symlink is dangling, which only holds where the repo-root graph artifact is absent (clean worktree); `test_workspaces::…mirror_missing…` passes alone and fails only in the full-suite order (order dependence). Neither touches the knowledge code.
- Uncommitted Codex change worth knowing: `recon_graph.merge_into_shared` was removed, so a recon rebuild no longer merges program graphs into the shared graph (consistent with scope isolation).

## 7. Shared graph captions
`knowledge_falkor.refresh` now sets `name` on `KnowledgeDocument` (document id), `KnowledgeConcept` (concept key) and `KnowledgeGeneration`. `bb_approved_shared` was republished with the existing publisher: same generation hash, still 27 nodes / 57 relationships, `--check` verified, 0 nodes without `name`. The synthetic private-lab refresh (`refresh_private`) was not changed.

---

# Milestone 3 — unified engine: program projection path, sync, portal

## Architecture as built
| Layer | Authority | FalkorDB graph | Reader/writer |
|---|---|---|---|
| Approved shared knowledge (11 curated docs, 15 concepts) | git blobs + SQLite approval snapshot | `bb_approved_shared` | operator ro; `publisher` rw; also served to agents by `bb_knowledge_search` (SQLite first, projection verified) |
| Reference discovery (66 reviewed docs, Graphify structure) | git blob pinned per commit + explicit approvals | `bb_reference_discovery` | operator ro; `discovery` rw; human Browser only |
| Program knowledge | the program's own `programs/<slug>/recon/GRAPH.graphify.json` + SQLite records | `bb_program_<slug>` | `prog_<slug>_ro` (own graph + shared), `prog_<slug>_rw` (own graph only) |
Shared inheritance is virtual: a program node holds `REFERENCES_SHARED` → `SharedConceptReference {id}` stubs naming canonical shared concept ids; shared content is never copied (the lab asserts zero source-bearing nodes appear in a program's view of shared). A reference to a concept not in the approved shared graph is rejected at projection time. Cross-graph traversal is by canonical id (FalkorDB graphs are separate keys), which is also what keeps scopes isolated.

## New this milestone
- `reference_discovery.publish/verify` handle `REFERENCES_SHARED` stubs; `project_program`, `publish_program`, `sync_program`, `program_acl`, `authorized_programs`.
- **Activation gate (closed):** program import runs only for slugs listed with `authorized_by`/`authorized_at` in `deployments/program-graph-authorizations.json` (file does not exist → none) **and** `BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1`; otherwise only the synthetic lab flags pass. Nothing is authorized now.
- `scripts/verify-program-projection-lab`: disposable `--network none` FalkorDB (same pinned image, 1 GiB), synthetic programs `alpha`/`beta` with colliding node ids. Live-verified: explicit per-program artifact paths; separate graphs; colliding ids; parallel edges kept (2); shared stub resolves to the real shared concept; sibling reads/writes denied, writer cannot touch shared, reader cannot write; regenerate without a record removes it and its edge; beta untouched; repeat publish stable; hash-gated sync (published → unchanged → republished); unauthorized/disabled publish and unknown concept rejected. Last run passed.
- `scripts/knowledge-sync [--apply]` + `deployments/knowledge-sync.{service,timer}`: flock-guarded, writes `sync-status.json` (no secrets). `--apply` republishes discovery when stale (only approved pinned revisions ever publish; changed sources wait for review) and, if gated on, authorized programs. Exercised live: revoke → stale → `--apply` → current; re-approve → `--apply` → current. The timer is **not installed**; to enable: `cp deployments/knowledge-sync.* ~/.config/systemd/user/ && systemctl --user enable --now knowledge-sync.timer` (adjust WorkingDirectory).
- Portal: `/knowledge` shows graph freshness, awaiting-review count and a Browser link when `BB_KNOWLEDGE_SYNC_STATUS` points at the cache (default state path: `~/.local/share/bb-huge-knowledge-browser/sync-status.json`); `BB_KNOWLEDGE_BROWSER_URL` overrides the link. Test added.
- MCP: unchanged by design. `bb_knowledge_search` stays scoped to approved shared + the caller's program; discovery is not exposed to agents until a document is promoted into the shared allowlist (`deployments/knowledge-browser-sources.json`) through the existing review path.

## Resources (measured)
Publish/check/sync processes: 2.8–4.4 s, peak RSS ≈ 709 MB (dominated by parsing the 85 MB Graphify artifact once; freed on exit; the unit caps memory at 1.5 GB). FalkorDB container: ≈124 MiB of 2 GiB, ≈2% CPU. Lab container capped at 1 GiB and removed on exit.

## Operational activation of a program — still the operator's decision
To activate program `<slug>` (not done): (1) confirm `programs/<slug>/recon/GRAPH.graphify.json` is the intended artifact; (2) create its two accounts with `rd.program_acl` (hash-based ACL lines, secrets 0600 as `prog_<slug>_{ro,rw}.secret` in the state dir) and restart the container; (3) add the authorization record; (4) export `BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1`; (5) run `scripts/knowledge-sync --apply`. Remaining reasons it stays off: native-client blockers recorded earlier (upstream FalkorDB MCP logs credential URLs at INFO; Browser query-history isolation per user is unverified), the Graphify program artifact may contain raw target data that has not been classified for retention, and there is no per-program deletion SLA/archive policy. The generic CLI/ACL provisioning step for programs (2) is documented, not scripted, so that activating a program stays a deliberate manual act.

## Milestone 3 regression
`pytest tests`: **936 passed, 14 failed, 2 skipped, 85 subtests** (+2 passed vs milestone 2: new portal and authorization tests). The 14 failures are the identical set recorded in §6 (12 fail on clean HEAD; 2 environmental/order-dependent). No new failures. `scripts/verify-program-projection-lab` passes.

---

# Milestone 4 — closing the blockers I could close

| Earlier blocker | Resolution | Status |
|---|---|---|
| Raw target data / retention unclassified | Every program authorization must now carry `retention_days` (1–365). `knowledge-sync` purges a program graph (and its marker) when the authorization is revoked, the explicit artifact disappears, or no fresh sync attested the artifact within the retention window. The purge pass runs even when import is disabled. Purge is limited to the program's own writer account. Lab-verified (revoke → purge; sibling intact; cannot purge sibling). Unit-tested reasons. | Resolved |
| No per-program deletion policy | The policy above is the deletion policy: derived graphs are deleted on revoke/missing artifact/lapsed retention; canonical data stays in SQLite and the program workspace. | Resolved |
| Upstream FalkorDB MCP client logs credential URLs | No operational config uses that client (only the disposable lab script `verify-knowledge-native-lab` references it, with synthetic credentials). Agents reach graph knowledge only through the BB-HUGE MCP (`bb_knowledge_search`, scoped bearer, no graph credentials). Policy: do not wire the upstream client to any operational account. | Resolved by exclusion |
| Browser query-history isolation | The Browser is localhost-only and used by the operator account alone; per-program accounts are never entered into it, so there is no cross-user history to isolate. Policy: do not log program accounts into the Browser. | Resolved by policy, not by a technical control |
| MCP integration | `bb_knowledge_status` (operator-mode MCP only, hidden from scoped agents): freshness of discovery/program graphs from the sync cache. Search for agents stays `bb_knowledge_search` (approved shared + own program). Discovery documents reach agents only by promotion into the shared allowlist. | Implemented |
| Sync timer not installed | Installed as a user timer (`knowledge-sync.timer`, every 15 min, `MemoryMax=1500M`, `Nice=10`); a manual service run exited 0 and refreshed `sync-status.json`. Disable: `systemctl --user disable --now knowledge-sync.timer`. | Done |
| Portal card needed an env var | `KNOWLEDGE_SYNC_STATUS` defaults to the state-dir cache. | Done |

**Still deliberately off:** operational program import (no authorization records exist). Turning it on is the operator's decision: add an authorization row (with retention), create the two accounts via `rd.program_acl`, set `BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1` for the timer unit.

**Not fixed, out of scope:** the 14 failing tests in other subsystems (report export, vulnerability evaluation, site build, webhooks, programs page, coordinator fixture); 12 fail identically on a clean HEAD checkout and 2 are environmental/order-dependent.

---

# Milestone 5 — first operational program: #83 `sca-gov-sd` (activated on explicit operator request)

**Authorization:** operator asked in-session to activate program #83 (SCA Sudan – *.gov.sd). Recorded in `deployments/program-graph-authorizations.json` (`retention_days: 30` — the operator gave no value, 30 is my default; edit the file to change it). Activation steps run: `scripts/knowledge-program provision sca-gov-sd` (originally `provision-program-graph`, now folded into `knowledge-program`) (accounts `prog_sca_gov_sd_ro` / `_rw`, 0600 secrets), container restart, `BB_KNOWLEDGE_PROGRAM_IMPORT_ENABLED=1 scripts/knowledge-sync --apply`. The graph is built from the explicit artifact `programs/sca-gov-sd/recon/GRAPH.graphify.json` (231 MB, never the root graph).

## Result
| | |
|---|---|
| Graph | `bb_program_sca_gov_sd` |
| Nodes | 155,513 (artifact has 155,537; 24 endpoints differed only by a redacted token value and merged) |
| Relationships | 338,002 (exactly the artifact's links; parallel edges kept; direction as recorded, artifact is directed) |
| Kinds | endpoint 138,389; port 10,860; host 2,099; recon_entry 2,041; observation 1,249; tech, ip, cve, … |
| Relation types | PRODUCED 139,586; SERVES 138,413; ORGANIZES 19,977; SUPPORTS 10,900; EXPOSES 10,860; RUNS 6,635; CONTAINS 4,174; IDENTIFIES 2,041; RESOLVES_TO 1,503; AFFECTED_BY 1,243; HAS_OBSERVATION 1,249; GENERATED 6 |
| Import time | ≈70–100 s end to end (streamed, batches of 1,000) |
| Memory | importer peak RSS ≈ 710 MB; FalkorDB container 609 MiB / 2 GiB (was ≈125 MiB), CPU ≈4% idle |
| Re-sync | second run `unchanged` (hash-gated); retention clock restarts on each unchanged check |

## How it differs from the small-artifact path
`import_program_stream`: streams the JSON (no full load), scrubs secret-like values (URL query values for token/secret/auth/session/sid/key/sig/code…, bearer tokens, JWTs, AWS keys, PEM headers; 409 values redacted in this graph; text capped at 2,000 chars), MERGEs nodes on an indexed id, CREATEs edges (a hub node has 138k out-edges, so MERGE would be quadratic), tags everything with the file-digest generation, verifies counts, and only then deletes data of other generations. A failed run (it happened once: my count check wrongly ignored merged ids) leaves the previous generation readable; the generation node reads `building` until `complete`. Between batches a reader can see a mixture of two generations; the small-artifact path remains single-query atomic.

## Verified live
Counts equal the artifact; every node has `name` (Browser caption); no unredacted `token=` parameters; `prog_sca_gov_sd_ro` can read its graph and `bb_approved_shared` and nothing else; `_rw` can write only its own graph; `publisher` and `discovery` cannot touch it; purge/retention logic applies to it (30-day window, revoke → purge on the next sync).

## Browser usage
Graph `bb_program_sca_gov_sd`, caption `name`. Never expand a hub without a limit (<high-fanout host> has 13,760 neighbours). Examples:
    MATCH (n:ReferenceNode {recon_kind:'host'}) RETURN n LIMIT 25
    MATCH (h:ReferenceNode {name:'<host>'})-[r]-(x) RETURN h,r,x LIMIT 50
    MATCH (e:ReferenceNode {recon_kind:'cve'})<-[r:AFFECTED_BY]-(x) RETURN e,r,x LIMIT 50
Operator access: the `operator` account currently has full `~* +@all` rights (see below), so it reads this graph.

## Incident during activation (resolved) and a security note you must decide on
- My provisioning script appended a key pattern after `~*` on the operator ACL line; Valkey rejects that, so the container crash-looped until I removed the token. No data lost; all four earlier graphs re-verified afterwards. The script now skips operators that already have `~*`.
- **Not mine, and it changes earlier guarantees:** `users.acl.before-full-admin` (22:24) shows someone gave the `operator` account full admin (`~* &* +@all`), and `knowledge-browser.compose.yml` now has `internal: false` (the backup `.bak` has `true`). I left both as found. With them, the operator account can write every graph (including the program graph) and the container has outbound network access; the earlier "operator is read-only" and "no network egress" statements no longer hold for the live Browser. To restore: use `users.acl.before-full-admin` as the operator line (add `~bb_program_sca_gov_sd`) and set `internal: true`, then `./scripts/knowledge-browser stop && start`.

---

# Milestone 6 — official FalkorDB MCP server and skills for opencode

**Why this was not done earlier:** I had only evaluated the Rust MCP client (credential-URL logging, TCP-only) and left agents on `bb_knowledge_search`. On request I evaluated the two official repos and installed them with the controls below.

## MCP server — `FalkorDB/falkordb-mcpserver` → `@falkordb/mcpserver` **1.3.0 (pinned)**
- Installed with `npm install --ignore-scripts` into `~/.local/share/bb-huge-knowledge-browser/falkordb-mcpserver` (`npm audit`: 0 vulnerabilities). No `npx @latest` at agent start-up.
- Reviewed the source: connects by TCP host/port only (no Unix socket); its connect log records host/port/TLS, not credentials; `FALKORDB_STRICT_READONLY=true` blocks writes and graph deletion.
- **TCP bridge (new listener):** `scripts/knowledge-browser start` now also runs `bb-huge-knowledge-db-bridge.service` = socat `127.0.0.1:16379` → the Unix socket (loopback only, still requires an ACL account). This is the one new TCP listener; `stop` removes it.
- **Account `agent`** (`scripts/knowledge-program accounts`, 0600 `agent.secret`): `-@all ~bb_approved_shared ~bb_reference_discovery +info +ping +graph.ro_query +graph.explain`. It cannot list graphs, write, or see any `bb_program_*` graph, because `.opencode/opencode.json` is shared by every program workspace. Agents reach a program's evidence through `bb_knowledge_search` (scoped), not this MCP.
- **Launcher `scripts/falkordb-mcp`:** reads the secret from the state dir (nothing in opencode.json), runs stdio inside bubblewrap (`--unshare-all --share-net`, read-only `/usr` and the package, tmpfs `/tmp` as HOME, no repo/home/workspaces).
- Registered in `.opencode/opencode.json` and `.mcp.json` as `falkordb`. `opencode debug config` shows the server in the merged config.
- **Tested over stdio:** handshake (falkordb 1.3.0), 7 tools listed, `query_graph_readonly` on `bb_reference_discovery` returns rows, `bb_program_sca_gov_sd` → `NOPERM`, a `CREATE` through `query_graph` is refused, `delete_graph` is refused. **Not tested:** a live opencode model session calling the tool (`opencode mcp list` printed "No MCP servers configured" even though the merged config has it, so I did not rely on it).

## Skills — `FalkorDB/skills` @ `493b0610` (MIT)
`scripts/install-falkordb-skills <checkout>` installed 25 skills as `.opencode/skills/falkordb-{cypher,udf,ingestion}-<name>/SKILL.md` (frontmatter `name` set to the directory name, body untouched; provenance and LICENSE in `deployments/falkordb-skills.*`). **Skipped:** `operations-skills` (teaches `docker run -p 6379:6379` without authentication, contrary to this deployment). Added `falkordb-bb-huge` (our own skill: graph names, schema, LIMIT habits, "program graphs are not reachable here").

## Operating notes
Start order: `./scripts/knowledge-browser start` (starts DB, Browser listener, MCP bridge). Update the pinned MCP: edit the version in the install command, re-run `npm install --prefix …`, re-test. Remove: delete the `falkordb` entries from the two JSON files and `systemctl --user stop bb-huge-knowledge-db-bridge.service`.

---

# Milestone 7 — layered semantic knowledge (raw → entities → map)

Spec and lens queries: `documentations/system/23-semantic-knowledge-layers.md`. Code: `app/services/semantic_graph.py` (derive, replace_graph, publish_layers), wired into `reference_discovery.sync_program` / `purge_program` / `program_acl`, the portal card, `bb_knowledge_status`, and the workspace-scoped `scripts/falkordb-mcp`.

## Live result for program #83 (`sca-gov-sd`)
| Layer graph | Nodes | Relationships |
|---|---:|---:|
| `bb_program_sca_gov_sd` (raw, unchanged) | 155,513 | 338,002 |
| `bb_semantic_sca_gov_sd` | 118,200 | 153,148 |
| `bb_insight_sca_gov_sd` | 171 | 598 |

Semantic classes: Endpoint 102,650; Service 10,860; Subdomain 1,616; Domain 483; Observation 1,249; Parameter 475; Technology 372; IP 251; Vulnerability 178; EvidenceSource 65; Program 1; **Finding 0** (SQLite has none for this program; none invented). Relationships include HAS_ENDPOINT 102,650, EVIDENCED_BY 12,949, EXPOSES 10,860, RUNS 6,635, HAS_PARAMETER 10,197, AFFECTED_BY 1,243, MATCHED_PRODUCT 334 (product+version, INFERRED). Derivation ≈30 s, peak RSS ≈490 MB; layer publication ≈25 s; FalkorDB container ≈650 MiB of 2 GiB. Lens queries return in 2–65 ms.

## Verified
- Unit tests `tests/test_semantic_graph.py` (6): classes, asset roles, endpoint dedupe + parameter tags + secret scrubbing, evidence/drill-down/aggregation, severity + product match, Finding only from SQLite (no description/PoC), insight hubs, determinism. Portal test extended for the program-map card.
- Live lab (`scripts/verify-program-projection-lab`, passes): both programs get a recon-shaped artifact with colliding ids → separate semantic/insight graphs; raw_id drill-down resolves in the raw graph; secret not present; sibling layers and writes denied for both accounts; layers hash-gated (`unchanged`); purge removes all three layers.
- Live on #83: drill-down subdomain → technologies/CVEs → raw node; the program account cannot read sibling or discovery graphs and cannot write.
- Workspace-scoped MCP over stdio: from `programs/sca-gov-sd` the three layers read OK and `bb_reference_discovery` is denied; from the repo root or an unauthorized program only shared/discovery is readable and the program's layers are denied.

## Defects found and fixed during the work
Parameter edges were missing (linked before nodes existed); Domain and Subdomain hub counts overwrote each other; a generic `:Asset` label would have given every asset one Browser colour (replaced by `asset:true`); label regex rejected `IP`. All caught by live verification, none shipped.

## Limits
- The Browser canvas itself was not viewed; captions rely on `name` (present on every node) and per-label colours.
- Semantic Endpoint entities are 102k nodes: use LIMITed lenses or the insight map.
- Parameter tags and `MATCHED_PRODUCT` are heuristics/inference (marked `heuristic`/`INFERRED`); `Vulnerability` ≠ validated finding.
- Layer replacement is not single-query atomic (generation-tagged; readers may briefly see a mix of two generations).
- ASNs and HTTP status codes are not in the artifact, so not modelled. The full `tests/` suite was not re-run after this milestone (last full run: 937 passed, 14 pre-existing failures); targeted suites listed above were.

## Milestone 7 addendum — official MCP + skills for Claude Code, and verification through them
- `falkordb` registered for Claude Code at **local** scope (`claude mcp add falkordb -s local -- /usr/bin/python3 scripts/falkordb-mcp`, stored in `~/.claude.json`, no approval prompt); `claude mcp list` shows ✔ Connected. The project `.mcp.json` entry of the same name stays "pending approval" (project-scope servers need an interactive approve). MCP tools attach when a Claude Code session starts: to get program-scoped tools, start `claude` from `programs/<slug>/` of an authorized program (launcher scopes by cwd); from the repo root it is the shared-only `agent` account.
- FalkorDB skills (25 upstream, operations skills excluded, plus `falkordb-bb-huge`) installed in `~/.claude/skills`.
- Verified by driving the official server over stdio from `programs/sca-gov-sd` (same launcher): 0 nodes without a `name` caption in all three layers; 11 insight hubs (CRITICAL CANDIDATES 50, SUBDOMAINS 2,099, ENDPOINTS 102,650 …) with ranked members; 11 distinct class labels in the semantic layer; critical-candidate → affected-host query works; provenance (`source_path`, `raw_id`) and edge evidence (`evidence_count`, `confidence`, `raw_relations`) present; raw evidence resolved via `raw_id`; discovery graph denied (NOPERM). The Browser's REST API also served both layers with captions and labels and denied a sibling graph. The rendered canvas was not viewed.

---

# Milestone 8 — unified knowledge ecosystem (canonical model, lifecycle automation, security validation)

Architecture, runbook, access model and limits: `documentations/system/24-unified-knowledge-ecosystem.md`; ontology and lenses: doc 23.

## What changed
- **One canonical model:** SQLite/HuntGraph is authoritative; the Graphify artifact, the three FalkorDB layers, MCP and the portal are derived. Semantic entities carry HuntGraph `hunt_kind`/`hunt_class`; edges carry `assertion`, `review_status`, `confidence_score` (HuntGraph `noisy_or`); human-rejected edges are dropped. Derivation version 3.
- **Identity, history, incremental:** stable `uid`, `first_seen`/`last_seen`, 20-generation `SUPERSEDES` history with added/removed counts on raw and layer graphs, layer-level skip when derived content is unchanged (content hash includes properties).
- **Experience and inheritance:** pointer-only `ExperienceRef` (technology → `memory/technologies/<tech>`, program → `memory/programs/<slug>/`), `SharedConceptReference` stubs for approved concepts. Live: one zimbra pointer for #83. No memory or shared text enters any graph.
- **Lifecycle:** `scripts/knowledge-program` (discover, authorize, accounts, provision, sync, status, verify, isolation, revoke, purge) over `app/services/program_lifecycle.py`; `knowledge-sync` auto-provisions authorized programs, applies a memory guard, purges revoked/expired programs including accounts, and probes isolation each run. Accounts load live via ACL LOAD through the `lifecycle` account (only `ACL LOAD`, `PING`); no restart.
- **Fixed a latent defect:** the installed timer unit lacked the import flag, so scheduled runs would never have refreshed #83 and its retention would eventually have purged it; the unit now sets the flag (authorization record still gates each program).
- **Consolidation:** `provision-program-graph`, `provision-agent-reader`, `provision-discovery-publisher` removed (folded into `knowledge-program`). Remaining deliberate duplication: `bb_approved_shared` (agent-retrievable) vs `bb_reference_discovery` (human discovery) are separate by authorization policy.
- **Portal:** program map card now shows lifecycle (provisioned/synced/retention left), evidence quality (needs-review count) and the security-probe verdict; `bb_knowledge_status` returns the same cache.

## Verified
- Full `tests/`: **953 passed, 14 failed, 2 skipped, 89 subtests** (294 s). The 14 failures are exactly the previously recorded set (12 fail identically on a clean HEAD checkout, 2 environmental/order-dependent); no new failure, none fixed. Net +16 passing tests vs the previous full run (new semantic, lifecycle, alignment tests).
- New suites: `test_semantic_graph` (10), `test_program_lifecycle` (6), `test_reference_discovery`, `test_knowledge` portal tests.
- Labs (pass): `verify-program-projection-lab`; `verify-program-lifecycle-lab` (discover → authorization gate → live provision → sync → verify → incremental + history → sibling isolation → revoke → purge/deprovision → resource guard).
- Live program #83: `knowledge-program verify sca-gov-sd` 13/13 checks; `knowledge-program isolation` 120 probes, 0 violations; the probe is shown to fail on a wrong policy (2 injected violations detected).
- Live layer facts: 118,201 semantic nodes (incl. 1 ExperienceRef), evidence quality 146,974 observed/supported, 4,070 inferred/needs_review edges.

## Not done / decisions that remain with the operator
- **Other programs:** `knowledge-program discover` lists 29 programs with artifacts; only #83 is authorized. The rest need `authorize <slug> --retention-days N`; after that everything is automatic. I did not authorize any (private recon data).
- **Operator account / container network:** `operator` is full admin and the container network is non-internal (changes made outside this work); the isolation matrix excludes `operator` for that reason. Restore steps unchanged (see Milestone 5 incident note).
- **Synthetic graphs** `bb_synthetic_program_1/2` are redundant lab leftovers in the live DB (the labs now use disposable containers). I did not delete them; to remove: `GRAPH.DELETE` them with an admin account and drop them from the operator ACL line.
- The Browser canvas was not viewed; Browser REST and the official MCP were used. `Finding` is populated per program from SQLite (empty only for programs with no findings, e.g. sca-gov-sd); see the correction in Milestone 9. Original note: it stays empty until SQLite has findings for a program.

---

# Milestone 9 — every present and future program (standing authorization)

**Operator instruction:** cover "all the initialized programs and all the programs, future and present". Recorded as a standing authorization in `deployments/program-graph-authorizations.json` (`standing: {enabled, retention_days: 30, authorized_by: "operator (standing authorization: all present and future programs)"}`). The operator named no retention period; **30 days is my default** (edit `retention_days` per program or the standing rule to change it).

## Result
28 programs have a `programs/<slug>/recon/GRAPH.graphify.json` (I earlier miscounted this as 29/"28 others": it is 28 in total, #83 plus 27). All 28 are authorized, provisioned (two scoped accounts each, loaded live), imported and verified:
- Raw graphs: 356,623 nodes in total; semantic graphs: 306,885 nodes (plus insight maps). Largest: sca-gov-sd 155.5k, hyves 92.9k, gojek 61.4k, bmc 22.3k, scout24 13.1k, ezviz 5.4k; the rest are small (2–1,033 nodes).
- `knowledge-program verify` for each of the 28: all checks pass (authorized, provisioned, artifact == published, generation counts == live counts for raw/semantic/insight, derivation current, no wildcard ACL, 5 isolation probes).
- `knowledge-program isolation`: 60 accounts × 91 graphs × read/write = **10,920 probes, 0 violations**.
- First full rollout took about 100 s for 25 programs; `hyves` (114 MB artifact) took 82 s.
- **Future programs:** every `knowledge-sync` run applies the standing authorization to programs that appeared since (`auto_authorize`), then provisions, imports, verifies and probes them. A program opts out with `knowledge-program revoke SLUG` (it joins `exclude`; `authorize SLUG` lifts it); `authorize-all --off` disables the rule. Authorization is still recorded per program in the file.

## Problems found during the rollout (all fixed)
1. `nearpay`: a malformed endpoint URL (unbalanced `[`) made `urlsplit` raise and aborted the derivation; `_ep_key` now never raises (test added).
2. `ezviz` (4.6 MB): routed to the single-query path, which is capped at 5,000 nodes; routing is now by size > 1 MB to the streaming importer (lab covers a normal → streamed transition).
3. `hyves` was correctly **deferred** by the new database-memory guard (database 1.4 GB used + ~0.46 GB needed vs a 1.74 GB budget on the 2 GiB container). Guard design: a first import needs ~4x the artifact size, a refresh ~2x, 15% headroom, programs processed smallest first; a deferral is never fatal.
4. The guard originally covered only first imports; refreshes (new generation built beside the old) are now guarded too.

## Resource decision (please review)
To fit every program, the database container limit was raised **2 GiB → 3 GiB** (`deployments/knowledge-browser.compose.yml`: `mem_limit`/`memswap_limit` 3g; `BB_KNOWLEDGE_DB_LIMIT_MB` default 3072). After the restart all 85 persisted graphs had identical node/relationship counts; only three empty `hyves` placeholder graphs (0 nodes) vanished, since FalkorDB does not persist empty graphs. Steady state now: database 2.08 GiB used of 3 GiB; host 4.1 GB available. Memory per graph is dominated by raw endpoints (sca-gov-sd raw 566 MB, semantic 269 MB). If you want the old 2 GiB boundary back, revoke the three biggest programs (`hyves`, `gojek`, `sca-gov-sd`) and set `mem_limit: 2g` and `BB_KNOWLEDGE_DB_LIMIT_MB=2048`. Headroom for more large programs is limited (~0.5 GB under the 15% budget): a program that does not fit is deferred and shown as `deferred: …` in `sync-status.json`.

## Still true
- `operator` full admin and `internal: false` (set outside this work) are unchanged; the isolation matrix excludes `operator`.
- `Finding` is populated only from SQLite findings. CORRECTION of earlier statements in this report that none exist: SQLite holds 33 findings; 16 of them (council-gov-sd 4, tpra-sudan 3, zain-app 2, attentiavdp 2, ezviz 2, ejada-ehub 1, npo-sudan 1, zero-bank 1) are in the semantic layers of those programs. Only `sca-gov-sd` has none. About 13 findings belong to programs without a recon artifact (e.g. admission-gov-sd, coderhub, everand) and are in no graph yet.
- The Browser canvas was verified through the Browser API/official MCP, not visually.
