# Recon module
Load only when recon is needed to answer a concrete targeting question or when no testable surface exists.

## Navigation
Query `recon/{discovery,liveness,historical,js_miner,misconfigs}/*.jsonl` with `rg`, `jq`, `head`, or `tail`. Never bulk-read a JSONL corpus into model context.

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
