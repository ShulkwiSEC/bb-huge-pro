# Pattern Intelligence provider acceptance result

Result: **PASS** for Claude Code 2.1.271 (Opus) and Codex CLI 0.154.0
(gpt-5.6-sol).

| Pattern MCP tool | Claude | Codex | Independent evidence |
|---|---|---|---|
| `bb_list_patterns` | PASS | PASS | Both providers discovered two active definitions from registry generation 1 |
| `bb_get_pattern` | PASS | PASS | Stable mobile Pattern ID returned a bounded recognition view |
| `bb_match_patterns` | PASS | PASS | Each created one program-owned partial candidate pinned to version/spec/generation |
| `bb_list_pattern_instances` | PASS | PASS | Returned the provider's durable candidate instance |
| `bb_get_pattern_trace` | PASS | PASS | Trace retained required signal sources and partial graph result |
| `bb_compose_patterns` | PASS | PASS | Both observed `executable=false` without operator approval |
| `bb_propose_pattern_change` | PASS | PASS | Each created one evidence-linked pending proposal without editing canonical files |

Independent verification confirmed each program, observation, instance, evidence
link, trace, and proposal directly in the authoritative SQLite database. The
trusted-signal API rejects missing or cross-program evidence references in the
ordinary regression suite. Both disposable programs and their dependent rows
were deleted after verification; zero acceptance rows remain.

Packaging also passed: `docker compose build` produced
`bb-huge-bb-huge:latest`, and an isolated container using the production
read-only `/app/memory` mount compiled both definitions into a fresh database.
Its live `/api/v1/patterns/health` response reported generation 1,
`digest_match=true`, and `ok=true`; the disposable container was then removed.

The Codex stop hook correctly noticed the still-active parent implementation
mission after the bounded acceptance result. The verifier interrupted that
automatic continuation before further mutations and is completing the parent
mission in this session.
