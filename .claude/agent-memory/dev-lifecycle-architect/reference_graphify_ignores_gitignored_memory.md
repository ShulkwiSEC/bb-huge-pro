---
name: reference-graphify-ignores-gitignored-memory
description: graphify (this box's installed CLI) does not index memory/programs/<slug>/ notes because that directory is git-ignored — a pre-existing gap, confirmed unrelated to any specific feature
metadata:
  type: reference
---

Confirmed 2026-09-18 while building `app/recon_pipeline/graph`'s required
self-check (spec `tmp/recon-engine-specs/03-Graphify-Obsidian-Knowledge-Mapping.md`).
`memory/programs/` is listed in `.gitignore` (private per-program notes, per
`.claude/rules/memory.md`) but is NOT in `.graphifyignore`. Wrote a scratch
run-summary note under `memory/programs/pipeline-selfcheck/recon/`, ran
`memory/rebuild.sh`, and `graphify query`/`graphify explain` could not find it
— then confirmed the same for a pre-existing, unrelated private program note
(`memory/programs/nournet/nournet.md`), while a tracked note
(`memory/technologies/zimbra/`) indexed fine via `graphify explain`. So: the
installed `graphify` binary appears to only walk tracked (non-git-ignored)
files, silently excluding all of `memory/programs/*` from the vault index —
this predates and is independent of the recon-pipeline work.

**Impact:** any future feature that writes to `memory/programs/<slug>/` and
expects `graphify query`/`explain` to retrieve it will hit this same gap. Flag
it rather than re-debugging it. Documented in
`documentations/system/20-recon-engine.md`'s "Known gap" section and reported
to the operator in the recon-pipeline task handoff; not something I fixed
(graphify itself is an installed external tool, out of bb-huge's ownership
boundary) or worked around (no attempt to disable gitignore-respecting
behavior repo-wide — too broad a change for what one feature needed).

See [[project_recon_pipeline_modular_split]].
