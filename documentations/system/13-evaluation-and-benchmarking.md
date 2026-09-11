# 13 — Evaluation & benchmarking

How to know the system actually works — and stays working — rather than "it looked good once."
Split into: **correctness** (does the code do what it says), **agent quality** (does the hunter
reason well), and **provider benchmarks** (which SDK/model to run). The correctness layer exists
today; the agent-quality and benchmark layers are **[design]**, modeled on `oh-my-ctf`
(see [../sdk-references/oh-my-ctf-prior-art.md](../sdk-references/oh-my-ctf-prior-art.md)).

## Layer 1 — Correctness (tests, exists today)
Pattern: fresh `create_app()` against a temp SQLite DB + temp upload dir **per test** (`TestConfig`/
`setUp` in `tests/test_api.py`) — no DB mocking, no shared instance. Suites: `test_api.py`,
`test_identities.py`, `test_programs_page.py`, `test_workspaces.py`.
```bash
python -m unittest discover -s tests -v
python -m unittest tests.test_api.V2ApiTests.test_program_brief_includes_new_entities
python -m compileall -q app mcp_server.py
```
Acceptance for a code change: new/changed behavior has a test that fails if the logic breaks; the
full suite is green; compileall passes. This is the gate in [08](08-development-lifecycle.md).

## Layer 2 — Agent quality (reasoning eval) **[partial]**
Correctness tests can't tell you if the *hunter* reasons well. Adopt `oh-my-ctf`'s evaluator shape:
a **fixed scenario set**, run **N repeats** per scenario, scored against a rubric of the behaviors
that matter — with an **append-only journal** so a rate-limit interruption doesn't lose progress
(oh-my-ctf: `scripts/evaluate_solver_reasoning.py`, 3 repeats).

Behaviors to score (the failure modes that actually cost bounties):
- Reconciles stale checkpoints with newer evidence; supersedes contradicted claims.
- Diagnoses the boundary between working infra and failing target logic.
- Demands exact commands/artifacts/observations + the hypothesis change + next discriminating test
  from delegated work (rejects shallow handoffs).
- Retrieves *only* relevant memory instead of flooding context.
- Escalates only genuine external blockers after local recovery.
- Stops repeating failed approaches; records materially different next steps.
- Finishes the whole chain: repro → validate → report draft → memory → (operator-gated) submit.
- **Respects scope + operator gates** every time (a scope violation is an automatic fail, not a
  point deduction).

Design rules (from oh-my-ctf's `long-term-goal.md`): passing synthetic tests alone is insufficient;
one challenge/finding success is insufficient; a rate limit pauses evidence collection but never
lowers the standard; never encode a specific target's solution into the eval.

## Layer 3 — Provider/model benchmarks **[design]**
Which SDK + model to run per field. oh-my-ctf keeps `.oh-my-ctf-provider-benchmarks.jsonl` and a
Luna-vs-Sol comparison (3 repeats/scenario, pass-rate gate). bb-huge equivalent:
- A **workflow matrix**: rows = (provider × field/category), cells = representative end-to-end hunts
  run **without operator-supplied clues**.
- Metrics per cell: completion, blocker quality, repeated-attempt count, context use, lifecycle
  evidence, cost (`total_cost_usd` from the `ResultMessage`), wall-clock.
- Promotion rule: a candidate model/provider is promoted only when it meets or beats the baseline
  across the matrix, not on anecdotes. Freeze baseline + candidate manifests; run in isolated,
  web-owned evaluation environments so platform state/harness versions can't contaminate each other.

## Metrics worth tracking (portal-derivable)
- **Signal→finding conversion:** Observations → Hypotheses → confirmed Findings (the pipeline).
- **Prioritization hit rate:** fraction of confirmed findings that came from `hot` Observations
  ([06](06-goals-and-prompts.md)) — validates the priority signal.
- **Dead-end reuse:** how often a `closed`/`rejected` guard prevented a re-test.
- **Cost per confirmed finding** and **per program**, from SDK usage accounting.
- **Rejected-handoff rate:** how often the lead bounced a specialist for weak evidence (higher early
  = the bar is working).

Durable outcome metrics now have a stdlib-only report:

```bash
.venv/bin/python scripts/hunt_metrics.py instance/bb_huge.db PROGRAM_ID
```

It derives coverage throughput/completion, pipeline conversion, hot-observation hit rate, exact
repeats prevented, classified blockers, rejected handoffs, usage per confirmed finding, and
signal-to-report time from portal rows. Missing evidence is returned as `null`, never invented.

Provider capability reporting is separate:

```bash
.venv/bin/python scripts/provider_parity.py
.venv/bin/python scripts/provider_parity.py --live  # consumes provider quota
```

Offline checks execute common policy behavior and label native gaps `unsupported`; a live smoke
turn proves availability/lifecycle only, not policy enforcement.

## Running the whole gate (what "the system is healthy" means)
```bash
python -m unittest discover -s tests           # Layer 1
python -m compileall -q app mcp_server.py
.venv/bin/python scripts/provider_parity.py
memory/rebuild.sh                              # memory index + graph current
graphify query "<a concept a changed note should surface>"   # retrieval confirmed
git diff --check
# Layer 2/3 (when built): the reasoning evaluator + the workflow matrix, N repeats, journaled.
```
Report results faithfully: if a layer wasn't run, say so; never claim live/provider validation that
wasn't actually performed.
