# Pi BB Huge

An original, local-first Pi package for evidence-driven bug bounty work: persistent asset and exploration graphs, bounded independent reviewers, native MCP integrations, reusable skills and source-linked handoffs.

**Release: 0.1.0, pre-live-validation.** Core tests run locally. This is not an audited, production-certified or fully autonomous exploitation platform. The target `ShulkwiSEC/bb-huge-pro` returned 404 to the available GitHub connection; this package has not been merged into that repository or installed on the researcher's machine. The installer integrates it with an existing local checkout without replacing existing project files.

[Spanish quick start](README.es.md) | [Architecture](docs/ARCHITECTURE.md) | [MCP setup](docs/MCP.md) | [Workflow](docs/WORKFLOW.md) | [Verification](docs/VERIFICATION.md) | [Research coverage](research/REVIEW.md)

## What is implemented

The package supplies one main Pi extension and one restricted worker extension; ten model-callable `bb_*` tools; seven local reviewer roles; eight progressively loaded skills; fourteen workflow prompts; a real stdio memory MCP; and configurations for all four requested external MCPs. Hooks load state, bound context recall, gate tool calls, redact/archive text results, save checkpoints and clean up child processes.

Memory uses Node's built-in SQLite, WAL and FTS5. Asset and exploration graphs are distinct layers, connected by provenance-bearing edges. Local HTML, JSON and Mermaid graph exports need no external graph account. Evidence is stored as a redacted derivative with original and stored SHA-256 digests. Findings move through candidate, reviewed/rejected and operator-attested verified states. Negative routes require new evidence and a changed mechanism before reopening.

The parent can use operator-approved browser/proxy operations. The included child agents are **read-only local evidence reviewers**, not network-testing workers. Maximum concurrency defaults to three, with turn, time and output bounds, cancellation and process-group cleanup on Linux/WSL. No recursive delegation or silent model fallback is enabled.

## Requirements

Use Linux/WSL2, Node **22.19.0 or newer**, npm and the official Pi distribution exposing `registerMcpServer`. Implementation references were checked against the current `@earendil-works/pi-coding-agent` source manifest, version 1.2.0, on 2026-10-15. Actual host compatibility must still be checked on the installed Pi version. Native Windows process-tree behavior is not tested; WSL is the intended environment.

Python 3.10+ is needed only for the public catalog crawler and its tests. The package core has **no third-party runtime npm dependencies**; Pi, MCP servers, Chrome and Caido are external prerequisites. No `npm install` is necessary to run the core tests.

Install or restore the official Pi distribution using its current documentation:

```bash
npm install -g @earendil-works/pi-coding-agent
pi --version
```

This command resolves the published npm version on the user's machine; a source manifest inspection is not proof of a particular npm release or an E2E compatibility test. Do not remove an existing OMP/other `pi` binary blindly. Check `command -v pi` first and use a separate shell/profile when necessary.

## Integrate with your existing local repository

Extract the downloaded archive to a staging directory, for example `$HOME/Downloads/pi-bb-huge`. While your current directory is the existing bug bounty repository, run:

```bash
node "$HOME/Downloads/pi-bb-huge/bin/pi-bb.mjs" integrate --root .
node packages/pi-bb-huge/bin/pi-bb.mjs doctor --root .
```

Change only the staging path when the archive was extracted elsewhere. The first command copies this package to `packages/pi-bb-huge`, preserves existing `.pi/settings.json` values, adds the relative package reference `../packages/pi-bb-huge`, makes a settings backup and ignores local state/configuration in Git. It refuses to overwrite an existing package directory. It does not change the parent package.json, run Git commit/push, install services, change shell aliases or store credentials globally.

When the package is already at `packages/pi-bb-huge`, use `init` rather than `integrate`:

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs init --root .
```

Initially the program is **unapproved**, all four external MCP servers are disabled and the local memory MCP is enabled. The doctor's initial nonzero exit is expected until prerequisites and scope are configured. The doctor is static diagnostics, not a service health test. Register this package by only one method: do not add another manual `--extension` or `pi install` reference after running `init`.

## Configure and start

Edit `.pi/bb.json` yourself. Use `config/bb.example.json` as a schema example, replacing example assets with your actual written authorization, exclusions and expiry. Do not place credentials in program notes. A scope entry authorizes a URL match only; the real program policy still controls permitted actions.

Follow [docs/MCP.md](docs/MCP.md) for Playwright, Chrome DevTools, Caido and ScopeWeaver. Then start `pi` from the repository root and approve the project only after reviewing its extensions. In the session:

```text
/mcp
/bb status
/bb workflow
/skill:bb-workflow
/bb-00-recon
```

`/mcp` in the running session loads the extension registrations. The standalone `pi mcp list` command does not load extension-provided servers. After editing configuration, `/reload` recreates the registrations; verify the resulting server health again.

## Tools, skills and roles

| Tool | Purpose |
|---|---|
| `bb_status` | Workspace counts, phase gates and audit-chain check |
| `bb_scope` | Explicit URL matching against approved include/exclude rules |
| `bb_memory` | FTS recall, graph node upsert, links and neighbors |
| `bb_evidence` | Import/read redacted text artifacts with digest verification |
| `bb_routes` | Persist routes, negatives and evidence-based reopening |
| `bb_findings` | Candidate, separate review and draft export; no agent verification |
| `bb_workflow` | Ordered evidence handoffs and explicit optional skips |
| `bb_browser` | Exclusive project lease for one browser integration |
| `bb_delegate` | Bounded read-only local Pi child review |
| `bb_graph` | Inspect/export local asset and exploration graphs |

Skills: workflow, scope, surface mapping, browser review, API/auth review, evidence triage, independent verification and reporting. Roles: planner, surface analyst, browser analyst, API/auth reviewer, verifier, reporter and memory curator. Role Markdown is loaded by this package's worker runner; it is not claimed to be Pi's universal native agent format.

A sample bounded task is: "Read evidence/account-A.har and evidence/account-B.har; compare the documented ownership boundary, identify missing controls, and return a supported/insufficient/contradicted assessment with source references. Do not make requests." The parent can supply this task to `bb_delegate` with role `verifier`.

## Optional third-party Pi profiles

No third-party plugin source is silently copied or installed. These profiles add exact version references after an explicit operator action:

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --root .
# Review the selected packages first. Then, to install:
node packages/pi-bb-huge/bin/pi-bb.mjs addons balanced --apply --root .
```

`balanced` selects pi-cache-optimizer 2.8.25 and @narumitw/pi-usage 0.66.0. `research` selects pi-web-access 0.41.0 for public-source research. `external-delegation` selects pi-subagents 0.78.0 as a separately reviewed **alternative** orchestrator, not a component of the default three-worker runner. Its children are outside our worker guard. The complete decision matrix is in [research/REVIEW.md](research/REVIEW.md).

Native Pi MCP was chosen instead of stacking pi-mcp-adapter and pi-mcp-extension. Vector/remote memory, telemetry exporters and unlimited goal loops are not enabled by default. Third-party packages run with the researcher's OS permissions and may have independent network behavior.

## Export and verify

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs graph --root .
node packages/pi-bb-huge/bin/pi-bb.mjs checkpoint --root .
node packages/pi-bb-huge/bin/pi-bb.mjs capture evidence/response.har \
  --description "Researcher-owned account observation" --root .
```

The graph is exported under `.pi/bb/exports/graph.html`, alongside JSON and Mermaid. Open the HTML in a browser. It contains your graph data; treat it as a sensitive local artifact. The included `examples/graph-demo.html` uses **synthetic data only**.

Only the operator may attest a reviewed candidate:

```bash
node packages/pi-bb-huge/bin/pi-bb.mjs verify FINDING_ID \
  --operator Mauricio --reason "Describe the independent check actually performed" --root .
```

This is not an automatic vulnerability proof or severity calculation. No submission is sent.

## Tests and catalog crawler

```bash
npm --prefix packages/pi-bb-huge run check
npm --prefix packages/pi-bb-huge test
python3 -m unittest discover -s packages/pi-bb-huge/tests -p 'test_*.py' -v
python3 packages/pi-bb-huge/scripts/crawl_catalog.py \
  --out .pi/bb/research/catalog --details
```

The crawler reads only pi.dev catalog pages, respects robots.txt, uses pacing and bounded retry, follows pagination, deduplicates package names, saves hashes/snapshots and reports incomplete coverage. It never executes a catalog package. `--details` also visits the catalog detail pages; it does **not** audit their source code. A matching total is inventory completeness, not security assurance.

The full live crawl was not possible during authoring because the execution container lacked network access. The web-visible catalog advertised 5,566 entries; public metadata and selected primary documentation were reviewed, not all 5,566 sources. [Verification](docs/VERIFICATION.md) distinguishes actual tests, mock-host checks and remaining live acceptance steps.

## Security and limitations

Read [SECURITY.md](SECURITY.md). Hooks and scope matching are defense in depth, not a sandbox or egress firewall. They do not guarantee that every redirect, subresource, custom extension or selected text is in scope. Heuristic redaction cannot guarantee removal of all secrets or personal data. Local audit hashes are not externally notarized. Run against only authorized programs and researcher-controlled accounts, with project isolation and OS/network controls appropriate to your environment.
