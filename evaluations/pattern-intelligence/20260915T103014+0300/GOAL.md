# Pattern Intelligence provider acceptance

Use only the local `bb-huge` MCP server. Do not use Bash, edit files, browse the
internet, contact any target, create a finding, or submit a report.

The launcher tells you a `PROVIDER` and unique `CORRELATION`. Complete this
bounded workflow:

1. Create a disposable local portal program named
   `PI Acceptance <PROVIDER> <CORRELATION>` with `field=mobile`.
2. Log one observation in that program titled `Pattern evidence <CORRELATION>`.
3. List active Patterns and get the full recognition view for
   `pat_5b78ef9cc6f144799e3a4a24fac2f612`.
4. Match Patterns for the disposable program using these three normalized
   signals, each with `assertion=observed` and the observation's typed
   `source_ref`: `platform.android`, `app.packed`, `backend.per_tenant`.
5. List the program's Pattern instances and retrieve the trace for the returned
   instance. A partial structural match is acceptable; an absent instance is not.
6. Compose that Pattern without operator approval. Confirm the response says
   `executable=false`.
7. Submit one Pattern proposal linked to the observation, with proposal
   `{ "kind": "specialize", "summary": "Acceptance-only proposal <CORRELATION>" }`
   and `created_by=<PROVIDER>`.
8. Stop. Do not delete the program; the independent verifier will inspect and
   clean it up.

Your final response must be one JSON object containing `provider`, `correlation`,
`program_id`, `observation_id`, `pattern_id`, `instance_id`, `proposal_id`, and a
`checks` object with one boolean per step. Never include credentials or secrets.
