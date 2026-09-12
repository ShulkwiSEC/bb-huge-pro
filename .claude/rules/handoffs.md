# Specialist handoffs

Every specialist returns a compact, evidence-backed handoff to the lead:

1. **Item** — program, record type and ID, scope, and assigned objective.
2. **Verdict** — confirmed result, rejected hypothesis, or exact blocker.
3. **Evidence** — reproducible commands/requests, relevant responses, artifact paths,
   and the policy or scope clause used. Separate facts from inference.
   Artifact paths must be real files under `programs/<workspace_slug>/`
   (`recon/`, `findings/`, `reports/`) — not chat transcripts or portal-only
   records. If the workspace file does not exist on disk, the handoff is rejected.
4. **Mutation** — portal fields/status changed, or `none`; include draft and note IDs.
5. **Verification** — how the lead can independently check the result.
6. **Reasoning trail** — confidence level (High/Medium/Low), alternatives considered
   and why they were rejected, assumptions made, and any `[LOW_CONFIDENCE]` or
   `[UNABLE_TO_RESOLVE]` signals. This is not optional commentary; it is evidence
   of how the conclusion was reached and what might be wrong with it.
7. **Next action** — one owner and one concrete next step.

The lead rejects a handoff that lacks scope confirmation, reproducible evidence, a
verdict, reasoning trail, or mutation accounting. Raw transcripts and generic
methodology are not a handoff. A handoff without confidence scoring or alternative
consideration is incomplete — the lead sends it back for structured reasoning.
Specialists must preserve exact identifiers and redact secrets unrelated to
the proof.

For a blocked item, include attempts made, why each failed, the smallest missing fact,
and the exact action that unblocks it. The lead records that blocker before releasing
or reassigning the claim.
