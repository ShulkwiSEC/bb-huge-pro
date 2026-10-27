# Specialist handoffs

Every specialist returns a compact, evidence-backed handoff to the lead:

1. **Item** — program, record type and ID, scope, and assigned objective.
2. **Verdict** — confirmed result, rejected hypothesis, or exact blocker.
3. **Evidence** — reproducible commands/requests, relevant responses, artifact paths,
   and the policy or scope clause used. Separate facts from inference.
   Artifact paths must be real files under `programs/<workspace_slug>/`
   (`recon/`, `findings/`, `reports/`) — not chat transcripts or portal-only
   records. If the workspace file does not exist on disk, the handoff is rejected.
   Write this field as observed facts only — what was done and what came back.
   Verdict words (`likely`, `probably`, `vulnerable`, `confirmed`, and similar;
   see `.opencode/rules/comment-checker.md` for the banned-phrase pattern this
   reuses) belong only in the Verdict field below, never here. A conclusion
   sitting inside Evidence gives the next reader something to anchor on before
   they have seen the rest of the batch.
4. **Mutation** — portal fields/status changed, or `none`; include draft and note IDs.
5. **Verification** — how the lead can independently check the result.
6. **Decision context** — confidence level (High/Medium/Low), any material
   assumption or alternative explanation that changes how the evidence should be
   read, and any `[LOW_CONFIDENCE]` or `[UNABLE_TO_RESOLVE]` signal. Keep this to
   the rationale needed to verify the verdict; do not reproduce detailed reasoning.
7. **Next action** — one owner and one concrete next step.

The lead rejects a handoff that lacks scope confirmation, reproducible evidence, a
verdict, decision context, or mutation accounting. Raw transcripts and generic
methodology are not a handoff. A handoff without confidence scoring or alternative
consideration is incomplete — the lead sends it back for structured reasoning.
Specialists must preserve exact identifiers and redact secrets unrelated to
the proof.

For a blocked item, include the smallest missing fact, evidence for the blocker, and
the exact action that unblocks it. Mention a failed attempt only when it produced a
reusable lesson or changes the next action. The lead records the blocker before
releasing or reassigning the claim.
