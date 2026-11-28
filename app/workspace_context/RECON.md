# Recon module
Load only when recon is needed to answer a concrete targeting question or when no testable surface exists.

## Navigation
Query `recon/{discovery,liveness,historical,js_miner,misconfigs}/*.jsonl` with `rg`, `jq`, `head`, or `tail`. Never bulk-read a JSONL corpus into model context.

Use `bb_graph_query` to trace relationships before manually joining recon files. The program portal
graph indexes every recon file as a source artifact and projects supported records into typed nodes;
unhandled JSON/JSONL/CSV/TSV records plus text and metadata lines up to 5 MiB are also represented as
evidence nodes with sensitive fields omitted and explicit source locations. File inventory is evidence
provenance, not a claim that every raw row has been normalized: large unhandled JSON documents and
historical URL rows remain paged source records rather than persistent graph nodes; source-code bundles,
HTML response bodies, and binary captures remain artifact references. The authenticated graph source
reader returns bounded pages and host links, and marks whether a row has a persisted graph reference.
Use the source artifact path to
inspect specific rows when needed, then record useful findings or corrections through the shared graph
learning tools.

Read `recon/NEXT_ACTIONS.generated.md` first when present. When needed, refresh the same guidance with `bb_get_program_brief`; do not call it merely to duplicate an unchanged local mirror. Use `recon/RECON_INDEX.generated.md` and portal summaries to avoid rescanning already-known surface.

## Recon question discipline
Every recon action must answer one question, for example:
- Which live host exposes authentication or account state?
- Which endpoint accepts an object identifier or state-changing method?
- Which client bundle references an undocumented API or trust boundary?
- Which host differs in technology/routing from the rest?
- Which endpoint is likely to cross user/role/tenant boundaries?

If the recon result does not change target priority or create a hypothesis, do not repeat the same class of recon.

## Prioritization
Prefer live fingerprinted hosts, authenticated workflows, state-changing endpoints, identity boundaries, unusual routing, and Smart-Tip/signal matches over generic subdomain volume.

403/429 behavior is a signal about controls and rate posture. Do not turn it into indiscriminate bypass spraying.

## Automation boundary
Generic vulnerability scanning is prohibited when the program rules forbid scanner findings. Narrow automation is acceptable only when it implements a low-noise, concrete hypothesis and remains within program limits.

For the full navigation table and 403/429 handling, load the active provider's `skills/bb-huge/references/bb-recon.md` only when the concise rules above are insufficient.

## Typed hunt graph
Recon rows and attached HTTP pairs become typed facts in the program graph: endpoints accept and return
named data fields (`uuid`, `username`, ...), and `LEAKS_FIELD_FROM_INPUT` records "this response contained
that identifier for that input". Query `bb_graph_query(mode="chains")` for cross-endpoint and cross-host
paths before hand-joining recon files. Chains need real request/response pairs on in-graph hosts
(`bb_attach_http_pair`), so attach the exchanges that show an identifier being returned or required.
Dashed amber (`inferred`) links are guesses; replay the cited pair before you rely on them.
