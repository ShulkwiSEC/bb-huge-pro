# BB-HUGE implementation review

## Readiness recommendation

Ready with conditions for a synthetic-only integration pilot. The repository now has a working authorized SQLite retrieval path, approved shared document publication, an operator portal, a restricted MCP mode, bounded Graphify exports, and an optional FalkorDB projection of approved shared identities. Operational scoped agents and private-data activation require further work and separate approval.

## Implemented architecture

```mermaid
flowchart LR
  M["Operator-approved manifest and source revisions"] --> S["Atomic approved shared snapshot"]
  S --> F["Optional shared identity projection in FalkorDB"]
  P["SQLite program records and typed relationships"] --> R["Scoped evidence service"]
  S --> R
  F --> R
  A["Scoped bearer grant or operator session"] --> R
  R --> U["Operator portal"]
  R --> T["Restricted BB-HUGE MCP"]
  R --> G["Bounded Graphify export"]
```

Shared document IDs come from the manifest. Content digests identify revisions. Program maps associate existing private entity IDs with typed shared concept IDs. The shared corpus is published once. Approved excerpts remain on the primary path even with FalkorDB enabled. FalkorDB stores concept links, revisions and a generation marker, and the reader verifies the returned identity set against the approved snapshot before accepting it.

The private query uses a single database read transaction, program-filtered authoritative record existence, a bounded set of evidence relationships, and the existing temporal rules. Raw artifacts and arbitrary file paths are outside the new API. The citation endpoint resolves bounded text-source locators and live portal records to metadata and revision hashes. Missing sources and stale generations are reported separately from an empty result. Restricted MCP mode registers and dispatches only the new tool and sends a bearer credential to a local portal origin with proxy and redirect handling disabled.

## File and interface inventory

| Files | Changes |
|---|---|
| app/services/recon_graph.py | Remove automatic shared merge. Preserve the rebuild argument and response field for compatibility. |
| app/services/knowledge.py | Shared publish, scope grants, explicit concept links, evidence retrieval and citation resolution, scoped Graphify output. |
| app/services/knowledge_falkor.py | Lazy persistent local connection, generation replacement and verification for approved shared identities. |
| app/routes/knowledge.py, app/templates/knowledge.html, app/templates/base.html | Opt-in operator search, scoped search and citation APIs, navigation, no-store responses. |
| scripts/knowledge-mcp | Optional Linux launcher for the restricted MCP subprocess with no repository or workspace mount. |
| config.py, app/__init__.py | Disabled-by-default settings, blueprint, and explicit publication and refresh commands. |
| mcp_server.py, app/workspaces.py, app/workspace_context/MEMORY.md | Add scoped tool and transport, and document the scoped evidence workflow in both prompt paths. The original local workspace edit remains. |
| deployments/knowledge-falkor.compose.yml, deployments/knowledge-falkor-requirements.txt | Optional pinned image and client, local socket, ACL storage, health probe and resource limits. |
| tests/test_knowledge.py | Synthetic publication, retrieval, authorization, deletion, portal, stdio, optional database integration, and merge regression. |
| documentations/system/20-recon-engine.md | Document program-only Graphify rebuild behavior. |

There are no schema migrations or mandatory dependencies. The existing controlled publication path, source schemas, graph serialization, portal operator session, and default MCP tool list remain compatible. The scoped MCP process uses a separate mode.

## Reproduce the synthetic demonstration

From the repository root run:

```sh
python -m pytest -q -p no:cacheprovider tests/test_knowledge.py
```

The fixtures create a temporary SQLite database, two synthetic programs with similar labels, conflicting review events, and one approved document. Tests inspect the operator portal, restricted API, and a real MCP process talking to a loopback portal. They verify revocation, source deletion, path containment, frozen shared publication after failed builds, and denial of cross-program retrieval and export.

For a dedicated synthetic Flask configuration, enable `BB_KNOWLEDGE_ENABLED=1`. Set the shared root, manifest, and snapshot paths using `BB_KNOWLEDGE_SHARED_ROOT`, `BB_KNOWLEDGE_SHARED_MANIFEST`, and `BB_KNOWLEDGE_SHARED_SNAPSHOT`. Keep the root separate from program workspaces and keep manifest, grant, and snapshot files under operator control. The manifest shape is:

```json
[{"id":"mulch","path":"mulch.txt","concepts":["garden:mulch"],"attribution":"Synthetic garden guide"}]
```

Run `flask --app app:create_app knowledge-publish-shared` against that synthetic configuration. Set `BB_KNOWLEDGE_GRANTS_FILE` to a protected JSON object mapping SHA-256 token digests to the authorized integer program ID or the string `shared`. Removing a grant revokes subsequent search and citation requests. Set `BB_KNOWLEDGE_PRIVATE_LINKS_DIR` to a protected directory with per-program JSON files of entity ID to approved concept IDs. The operator portal is at `/knowledge`. For MCP, provide only `BB_KNOWLEDGE_TOKEN` and the loopback `BB_HUGE_URL` for the scoped server. The search API accepts `format: graphify` for a bounded export. Use scripts/knowledge-mcp on Linux with Bubblewrap to run the restricted server without repository, workspace, or home mounts. It shares the host network for the loopback portal. This launcher confines the MCP subprocess. The parent agent requires its own filesystem and network policy. Existing operator workspaces contain shared symlinks and are unsuitable for mounting into a restricted agent.

## Verification evidence

- The acceptance regression command selected the knowledge, graph ontology, graph temporal, workspaces, workspace initialization, context assembly, MCP performance, and report ratings suites. It reported 120 passed, 57 subtests passed, one optional live test skipped, and one workspace fixture test deselected. The latter failed in the earlier run because this checkout has no installed coordinator definitions under .opencode/agents. Existing SQLAlchemy and datetime deprecation warnings were also reported.
- The later focused command above passed 11 tests and skipped the optional live test. Both the direct stdio MCP process and the Bubblewrap launcher passed over local HTTP.
- With the disposable Compose service available, the optional live test passed. It exercised generation replacement, primary fallback, deletion, and matching API responses. A scoped reader recovered after restart. The configured health check reached healthy on a separate startup.
- The installed Graphify CLI loaded the synthetic export and returned its cites and references_shared edges on a local query.

The regression log is available at /var/tmp/bb-huge-implementation-acceptance.log. The runtime tests used synthetic fixtures. No sensitive program import or production activation was performed.

## FalkorDB operation and rollback

Install the optional pinned dependency in the selected application environment. Provision a protected socket directory writable by the Valkey service and accessible only to authorized applications. Provision an ACL directory and a restricted health secret. The ACL file should disable the default user, limit the writer to the approved graph and Graph.QUERY, the reader to the approved graph and Graph.RO_QUERY, and the health user to PING. The tested client also needs INFO for initialization. Keep reader and writer secrets in separate mode-0600 files and pass their paths through BB_KNOWLEDGE_FALKOR_READER_SECRET and BB_KNOWLEDGE_FALKOR_WRITER_SECRET. Set BB_KNOWLEDGE_FALKOR_READER, BB_KNOWLEDGE_FALKOR_WRITER, and BB_KNOWLEDGE_FALKOR_SOCKET. Use directory and service group ownership that permits the application to open the 0770 socket. The disposable lab used a private host parent directory to contain its test socket. Keep the ACL directory under operator control and replace credentials through an approved deployment restart.

Start and inspect the service with `docker compose -f deployments/knowledge-falkor.compose.yml up -d` and `docker compose -f deployments/knowledge-falkor.compose.yml ps`. Enable `BB_KNOWLEDGE_FALKOR_ENABLED` only for the synthetic configuration and run `flask --app app:create_app knowledge-refresh-falkor`. Refresh is explicit and reports failure. Failed reads fall back to the verified primary snapshot. Back up the ACL and approved sources separately. A projection backup is optional because the service can be rebuilt from approved inputs. Stop with the compose stop command. Roll back by disabling both feature flags as appropriate, revoking the projection credentials, and stopping the projection. Keep automatic private-to-shared merging disabled. Retest current approval and deletion state before restoring any old snapshot.

The acceptance run used the pinned image and the real client over an isolated Unix socket. The live test passed generation replacement, primary fallback, and shared deletion. After an AOF-enabled container restart the generation count was one. Container memory sampled 13.79 MiB on this tiny fixture. A separate deployment-health run sampled 13.52 MiB. A 25-request single-reader Flask test-client smoke run measured SQLite at 4.57 ms p50 and 5.09 ms p95, and the optional shared projection path at 4.84 ms p50 and 5.22 ms p95. This includes application processing and has no network client timing. This is a functional smoke test. Phase 005 remains the comparative persistent-connection benchmark at up to 48,000 synthetic rows. Its four-reader federation p95 was 2.84 ms on SQLite and 9.21 ms on FalkorDB. The implemented projection fetches shared identity metadata for verification, so those earlier figures do not characterize the new HTTP path.

## Deviations, security boundaries, and remaining work

- SQLite serves private rows directly. There is no operational private FalkorDB importer. The independent-review corrections add an explicitly synthetic private projector. The shared snapshot and private transaction pin their own generations. A cross-backend private manifest, background synchronization, and automated filesystem sandbox provisioning remain open.
- The new private source resolver supports live portal references and bounded text-source locators. It verifies the current source revision on citation reads and returns metadata without serving raw private files. Archival private revisions remain open. The shared resolver checks current manifest and source digests and will withhold a deleted or changed revision.
- Shared publication and projection refresh are explicit operator actions. Underlying program graph rebuilds still use the normal application workflow. Graphify remains an operator discovery surface. The scoped result export is bounded by its source query.
- Native Browser and MCP are operator lab surfaces. No native client is enabled in the deployment manifest. Browser session history and INFO metadata visibility remain operational blockers. The independent-review lab later verified active native MCP revocation with a synthetic credential. The repository changes do not modify or endorse upstream credential URL logging.
- Groq remains disabled. Phase 004's nine mocked scenarios remain prior evidence. There is no inference client, live call, or local model runtime in the implementation.

## Reviewer checklist

1. Follow the synthetic test commands and inspect scope checks in app/routes/knowledge.py and app/services/knowledge.py. Verify that existing operator credentials alone cannot use the scoped API.
2. Trace the rebuild response and controlled publication call sites. Compare both prompt paths and verify the existing workspace prompt change was preserved.
3. Verify the optional deployment exposes a Unix socket only. Check credential separation and stale generation fallback, then exercise deletion and restart against the synthetic projection.
4. Check private citation and generation limitations against the intended activation policy. Require automated workspace isolation, broader revision coverage and operational client acceptance before a private-data pilot.
5. Compare Phase 005 benchmark methodology and results with the implemented feature. Treat any new HTTP performance claim as unverified until measured separately.

## Independent Review Findings

| Finding | Resolution and changed symbols | Remaining limit |
|---|---|---|
| Parent-agent filesystem and process isolation | Added scripts/knowledge-offline-parent. Bubblewrap launches an explicitly selected synthetic parent script with an allowlisted environment, a separate PID and network namespace, and no home, repository, or program mounts. The parent and a subprocess both verified that the repository was inaccessible. The packet comes from the scoped export and enters through stdin. | This is an offline synthetic review path. Operational OpenCode or another general-purpose parent agent still needs its own provisioned host identity and isolation policy. The existing scoped MCP launcher serves authorized online requests separately. |
| Consistent shared and private generations | In app/services/knowledge.py, _program_read pins a SQLite transaction for the private rows and shared resolution, then checks SQLite data_version. If an independent transaction committed during assembly, the response becomes partial and both the private rows and shared hits are withheld. _shared_results rechecks the approval manifest and snapshot generation before returning. | The SQLite check is conservative and can classify unrelated concurrent database writes as stale. It does not create a distributed transaction across file, database, or remote client boundaries. |
| Revocation, deletion, caches, citations and exports | In app/routes/knowledge.py, scope_for_request verifies the program still exists and the request handlers recheck scope after resolution. Responses use no-store. Tests revoke credentials during a Graphify export, replace the approval manifest during citation resolution, and delete a private observation during federation. The affected responses withhold evidence. | Revocation controls future server responses. Files already downloaded or given to an offline parent cannot be recalled. Historical queries resolve only revisions still retained and approved, and private citation storage is not an archive. |
| Optional private FalkorDB projection | app/services/knowledge.py adds _private_snapshot and refresh_private_lab. app/services/knowledge_falkor.py adds refresh_private and verify_private. The test-only gate requires explicit lab configuration. A graph is bounded at 96 records, 96 relationships, and a 256 KiB snapshot. Existing ontology validation, IDs, predicates, validity, reviews, and citations are applied. Atomic replacement writes one scope. Read verification compares the projected payload and generation in one query. | SQLite still serves canonical retrieval and fallback. The optional private graph is a synthetic exploration projection, with no operational importer, no background worker, and no production flag. Native readers see the last refreshed snapshot, so native clients remain operator-only. |
| Shared inheritance, synchronization and recovery | The scoped graph stores canonical concept references without shared document nodes. The live fixture verifies one shared document and no copies in the private graph. Repeat refresh produced the same generation; deletion caused immediate SQLite fallback and disappeared after explicit refresh. The Browser and native MCP probed restored graphs after ACL save and restart. | Refresh remains explicit. A projection mismatch yields fallback and a sanitized warning. Private archival replay, scheduled refresh, and a production deletion SLA remain open. |
| Native exploration and credential exposure | Browser REST read known authorized graphs, resolved the private reference and shared document, and denied sibling reads and global listing. Native MCP verified a scoped read, denied sibling access, and lost access on the already-connected session after ACL revocation. The lab set RUST_LOG=warn and used disposable synthetic credentials. | Interactive graph selection with global listing denied and same-profile history isolation were not qualified. Upstream native MCP INFO credential URL logging and FalkorDB INFO metadata exposure remain blockers for operational native clients. Deployment leaves the Browser disabled, and no native client is configured for scoped agents. |
| OpenCode regression | The coordinator test was rerun without deselection. The same assertion failed because .opencode/agents is absent. The committed tree also contains no files in that directory. The test and roster are byte-for-byte identical to HEAD and the assertion only reads those files. No knowledge code runs in the assertion. | Baseline checkout dependency. The test remains in the suite. Coordinator definitions were neither generated nor installed. |
| Optional intelligence | Groq and local inference remain disabled. | No provider, credentials, or runtime integrations were added. |

### Reproduce the correction checks

The repository runner scripts/verify-knowledge-native-lab uses the existing pinned image, a locally installed FalkorDB Python client, and a locally built FalkorDB MCP v0.1.2 binary. This script is also part of the correction file inventory. It starts one network-isolated container with the approved limits, creates a reader authorized for the shared graph and one synthetic program, and uses a separate writer for both synthetic program graphs. The existing tests create all records in a temporary Flask and SQLite fixture. No operational program input is read.

```sh
BB_TEST_MCP_BINARY=/var/tmp/bb-huge-phase004/cargo-target/debug/falkordb-mcp \
PYTHONPATH=/var/tmp/bb-huge-phase005/venv/lib/python3.14/site-packages \
bash scripts/verify-knowledge-native-lab
python -m pytest -q -p no:cacheprovider tests/test_knowledge.py tests/test_graph_ontology.py tests/test_graph_temporal.py tests/test_workspaces.py tests/test_init_workspace.py tests/test_context_assembly.py tests/test_mcp_performance.py tests/test_report_ratings.py
git diff --exit-code HEAD -- tests/test_workspaces.py .opencode/coordinators.json
git ls-tree -r --name-only HEAD -- .opencode/agents
```

For the native demonstration, follow REFERENCES_SHARED from a ProgramRecord to the canonical concept in bb_synthetic_program_1, then look up the corresponding KnowledgeDocument in bb_approved_shared. The reader can open each known graph. A query to bb_synthetic_program_2 is denied. The lab Browser REST and native MCP use these same scoped credentials. The detailed synthetic log is /var/tmp/bb-knowledge-corrections.log.

### Correction test results

- The live correction run passed **17 tests** with both FalkorDB integrations enabled. It also passed the native Browser read, ACL persistence after restart, sibling, listing and write denial, and active native MCP revocation checks.
- The broader run reported **125 passed, 57 subtests passed, 2 optional live tests skipped, and 1 failed**. The one failure was the unchanged OpenCode coordinator fixture test. The run included it. See /var/tmp/bb-knowledge-corrections-regression-final.log.
- The last Flask test-client smoke run used 25 warm requests per mode. SQLite p50/p95 was 8.084/9.091 ms and the optional shared projection path was 10.028/11.510 ms. This small fixture measures the application path with its new consistency checks. It is not a production capacity estimate.

### Updated feature completion matrix

| Feature | Status |
|---|---|
| SQLite retrieval, controlled publication, portal, BB-HUGE MCP, bounded Graphify | Implemented and preserved |
| Request-time authorization, stale detection, deletion handling and citation checks | Implemented and tested with synthetic changes during reads |
| Parent-process isolation | Verified for offline synthetic parent and subprocess, operational parent provisioning pending |
| FalkorDB approved shared and bounded private projections | Verified in the disposable lab, private production mode absent |
| Native Browser and MCP | Scoped direct reads and restart verified, active MCP revocation verified, operator-only pending credential, metadata, and interactive Browser history checks |
| Archival revisions and automatic production projection refresh | Bounded out of current activation, with explicit refresh and live revision checks |
| Groq | Deferred and disabled |

**Final readiness recommendation.** Continue the synthetic-only pilot using SQLite and the bounded optional projection. Keep private operational imports, parent-agent deployment, and production native client access gated. Preserve the verified SQLite path if the optional graph service is unavailable.
