---
title: "08 — Development lifecycle (building bb-huge itself)"
tags:
  - Operations
  - Architecture
---

# 08 — Development lifecycle (building bb-huge itself)

Owner: **`dev-lifecycle-architect`** (`.opencode/agents/dev-lifecycle-architect.md`). This is the SDLC
for changing the *system*, not for hunting. It exists so a change can go from request to committed,
tested, documented, memory-updated code **without the operator babysitting each step.**

## The loop
```text
understand ─► design ─► smallest change ─► test ─► docs ─► memory ─► commit
     ▲                                                                  │
     └───────────────── if a gate fails, back to the failing step ──────┘
```

### 1. Understand (before touching code)
- Read the request against [01-architecture.md](01-architecture.md) ownership boundaries and the
  relevant `.opencode/rules/*`.
- `graphify query` the vault + `bb_get_*` the portal for prior art. Trace the real flow end to end
  (every file the change touches) before choosing an approach.
- If the change is speculative or already solved elsewhere in the tree, **say so and stop** — the
  best change is often none (see `.opencode/opencode.md` ponytail rules).

### 2. Design
- Pick the **smallest** change that holds: reuse an existing helper/model/route before adding one;
  stdlib/native/existing-dependency before a new dependency; a DB constraint before app code.
- Respect boundaries: `mcp_server.py` has **no logic** (thin wrappers only); `app/routes/api.py`
  owns REST + the `X-Dev-Key` gate; UI routes never serve agents; migrations are **additive**.
- Never simplify away input validation at trust boundaries, error handling that prevents data
  loss, security, or accessibility.

### 3. Implement (the common changes)
- **New/changed column or table:** edit `app/models.py` **and** add a migration function in
  `app/migrations.py` (runs on every startup; `db.create_all()` won't alter existing tables).
  Update `to_dict()` and any enum-constant list.
- **New API endpoint:** add it to `app/routes/api.py` under the `X-Dev-Key` gate; keep response
  shape consistent with siblings.
- **New MCP tool:** add a thin wrapper in `mcp_server.py` (`api_get/post/patch/put/delete`), log to
  `mcp_server.log` only, register it in the dispatch/tool list. One tool ↔ one REST endpoint.
- **New behavior rule:** edit the canonical file in `.opencode/rules/`, sync to
  `.opencode/`/`.opencode/`, then run both sync scripts with `--check`.
- Match surrounding code's naming, comment density, and idioms. Mark deliberate corner-cuts with a
  `# ponytail:` comment naming the ceiling and upgrade path.

### 4. Test
Follow the repo pattern: a fresh `create_app()` against a temp SQLite DB + temp upload dir **per
test** (`TestConfig`/`setUp` in `tests/test_api.py`) — no DB mocking, no shared instance.
```bash
python -m unittest tests/test_api.py -v                 # a file
python -m unittest tests.test_api.V2ApiTests.test_program_brief_includes_new_entities  # one test
python -m unittest discover -s tests -v                 # everything
```
Non-trivial logic leaves at least one runnable check that fails if the logic breaks. Existing
suites: `test_api.py`, `test_identities.py`, `test_programs_page.py`, `test_workspaces.py`.

### 5. Docs
Update the affected doc in this set (and the per-subsystem set if one exists). Ground every claim in
a real file or command. Mark unbuilt design **[design]**.

### 6. Memory
Run the mandatory checkpoint ([05-memory.md](05-memory.md)): if the change produced a reusable
technique/caveat/decision, write the smallest note to the right purpose folder, `memory/rebuild.sh`,
and confirm retrieval with a `graphify query`. Else record `Notes added: none`.

### 7. Commit
- Branch first if on `main`. Never commit/push unless asked.
- Conventional, specific message. End commit messages with the co-author + session trailer defined
  for this project.
- Validation gate before claiming done:
  ```bash
  python -m compileall -q app mcp_server.py
  python -m unittest discover -s tests
  memory/rebuild.sh            # if any note changed
  git diff --check
  ```
- Report outcomes faithfully: if a test fails, say so with the output; if a step was skipped, say
  that. "Done" means done and verified.

## Definition of done (a change)
Implemented at the right ownership boundary · migration added if schema changed · MCP wrapper
updated if API shape changed · tests added and green · docs updated · memory checkpoint
recorded · committed on a branch with the correct trailer · no out-of-scope files touched.
