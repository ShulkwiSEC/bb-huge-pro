---
name: bb-evidence-triage
description: Import supplied text, HAR or JSON observations, preserve source digests, distinguish facts from hypotheses and maintain negative results. Use before promoting candidates, merging notes, compacting context or explaining why a route was closed.
---

# BB Evidence Triage
Use `bb_evidence(action="capture")` for an existing project-local text artifact. Keep an independently secured raw original when exact bytes matter: the package stores a redacted derivative plus original/stored hashes, not the raw original. Heuristic redaction is not a guarantee that every secret or personal datum was removed.

Read back the stored artifact and check provenance. Capture origin, account ownership, time, environment and relevant control response in the description or a companion note. A hash verifies a byte sequence, not the truth of its content. Worker output is analysis evidence, not a live observation.

Separate observed fact, interpretation, alternative explanation and missing proof. Merge duplicate candidates by asset, mechanism and security boundary, not by title. Do not treat the software fingerprint as a substitute for semantic duplicate checking.

For a negative route, state the exact input and precondition that failed and the observed output. Do not declare a broad mechanism exhausted after one failed input. Reopen only with genuinely new evidence and a distinct mechanism. Preserve the older result instead of deleting inconvenient evidence.
