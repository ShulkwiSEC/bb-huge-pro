# Finding triage and submission-ready reports

The `vulnerability-evaluator` owns technical validation and calibrated classification.
The `report-writer` owns independent evidence review, report drafting, and outcome
prediction. Do not treat a generated context pack or an earlier agent's confidence
as validation.

**Report ownership (workflow role):** `report-writer` is the agent that writes,
creates, edits, repairs, and hands off report drafts. Other agents — including
`vulnerability-evaluator` — evaluate evidence and hand report work to
`report-writer` rather than drafting it themselves. External submission and
follow-up always require explicit operator approval, by anyone.

**All providers (Claude, Codex, OpenCode) must follow identical report standards.**
The provider name affects only agent attribution — never report quality, structure,
or evidence requirements.

## Standard validation and triage sequence

Use the same sequence everywhere: **evaluator -> writer -> exact-draft core gate**.

1. `vulnerability-evaluator` retrieves current scope, exclusions, policy/testing
   limits, severity criteria, and rewards; analyzes root cause, exploitability,
   permissions, prerequisites, production relevance, and claimed financial impact;
   builds a production-equivalent local PoC using the real disputed security checks;
   runs authorized positive and negative controls; and preserves immutable TestRuns,
   artifacts, and a sanitized reproducible log.
2. It returns exactly one technical classification — `CONFIRMED`, `CONDITIONAL`,
   `INVALID`, or `INCONCLUSIVE` — with High/Medium/Low confidence, observed facts,
   inferences, unknowns, material alternative explanations, and the smallest check
   that would change the result. These labels never replace portal lifecycle state.
3. `report-writer` performs an independent review of the raw evidence and program
   terms. It may disagree with the classification, but cannot invent missing proof.
   For supported evidence it writes the platform draft and records acceptance and
   rejection predictions, a severity prediction, bounty range derived only from the
   current reward table, confidence, strongest rejection case, and explicit
   uncertainty. Without an applicable reward table, the range is `unknown`.
4. The lead returns the writer's immutable exact draft to `vulnerability-evaluator`
   for `bb_evaluate_vulnerability`. The writer may call it submission-ready only when
   the newest exact draft has a current `TRIAGED` result.

Never fabricate evidence, logs, identities, permissions, program terms, production
results, severity, or payment. Never execute an unauthorized production exploit;
use local equivalence and the smallest program-authorized production check. External
submission and follow-up remain operator-only.

**Images are mandatory, not optional — see `.opencode/rules/report-images.md`.** Every
report embeds images via the `postimages` MCP (never a local path), uses a markdown
table for 2+ related images, and ships with at least one image. Read that file
before writing the PoC/Impact sections. `postimages_upload` is one tool regardless
of which vendor serves a given upload (postimages.cc, or its automatic fallback) —
never branch on vendor; call the tool once and use whatever `markdown` it returns.

## Authoritative evaluation contract

The portal's `vuln-eval-2` core is the only lifecycle authority. Provider prose,
validator verdicts, confidence, and caller-supplied counters are assertions, not
proof. Record immutable field-aware runs with `bb_record_test_run`, create an
immutable canonical draft with `bb_create_draft`, then call
`bb_evaluate_vulnerability`. Only its current decision may enter a terminal triage
state. Never use status, bulk, web, import, or MCP paths to bypass that decision.

If hypothesis promotion returns `EVALUATION_REQUIRED`, keep the candidate as a
hypothesis and resolve the missing or stale validation evidence. Never retry via
`bb_create_finding_path`, omit the hypothesis link, impersonate `manual`/`other`, or
use an import to evade the rejection. A successful create call or finding ID is
not proof of validation. Hunters and leads return evidence and missing proof;
the evaluator owns technical validation and the report-writer owns report preparation.

Before calling a report complete or submission-ready, verify the persisted
profile-specific TestRuns, canonical ReportDraft, and current `TRIAGED` evaluation
for that exact draft. Return their IDs and the report/artifact paths in the
handoff. A DRAFT finding, rough description/PoC, or exported HTML is not a finished
report. Label incomplete exports `DRAFT — NOT VALIDATED` and list missing proof;
do not fill gaps with plausible prose. Formatting and role assignment do not
establish validity.

When the operator asks to stop and report progress, return a factual status
summary with observed evidence, unresolved claims, and the next action. That
request does not authorize promoting a hypothesis or presenting an unfinished
draft as a confirmed vulnerability or submission-ready report.

Use the profile selected by the core: `HTTP_DIFFERENTIAL`, `AUTHORIZATION`,
`PASSIVE_EXPOSURE`, `CLIENT_SIDE`, `MOBILE`, `BINARY`, or `SOURCE_CODE`. HTTP pairs
and executable scripts are required only when that profile calls for them. Every
hard-gate fact must be `DERIVED` or `CORROBORATED` from persisted test runs.

To supply CVSS justification on `bb_evaluate_vulnerability` (required any time a
severity/CVSS claim is made, including re-evaluating after an edit to an already-
`TRIAGED` finding's `report_path` file content), nest each metric directly under
`severity.metrics.<METRIC>` for all of `AV`/`AC`/`PR`/`UI`/`S`/`C`/`I`/`A`, each
shaped `{value, reason, evidence_refs: [...]}` citing the backing test-run/
artifact IDs (verified against `app/services/vuln_eval.py::_severity()` —
there is no separate top-level `assertions` param for this; a generic
`assertions` entry only produces an informational ASSERTED fact and plays no
role in severity validation). `root_cause` needs `weakness_class`,
`security_control`, `root_cause`, `sink_or_boundary`, `affected_feature`, and
`remediation_unit`. Omitting either shape produces `NOT_APPLICABLE` /
`UNSUPPORTED_SEVERITY_CLAIM` — that is the evaluator rejecting an
underspecified claim, not a tool bug; fix the payload shape and re-call rather
than treating it as a blocker.

## Required inputs

Before testing or writing, read:

- The program's `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `scope.yaml`, policy,
  rewards, and other local program documents.
- `bb_get_program_brief` and the complete finding, notes, artifacts, and linked work.
- The platform reference selected by the program documents:
  - Bugbounty.sa (rich text / Quill HTML, NOT Markdown — write Markdown and let
    the `bbsa` CLI convert, or format by hand in the web editor):
    `.opencode/references/report-style-bugbountysa.txt` for the format rules, and
    `.opencode/references/report-example-bugbountysa.md` — the gold-standard worked
    report to read and write yours to match.
  - HackerOne: `.opencode/references/report-style-hackerone.md`
  - Bugcrowd: `.opencode/references/report-style-bugcrowd.md`
  - Intigriti: `.opencode/rules/intigriti.md` +
    `.opencode/skills/bb-huge/references/intigriti-report-writing.md`
  - YesWeHack: `.opencode/references/report-style-yeswehack.md` (plus the official
    `yeswehack/claude-kit` skills: `ywh:write`, `ywh:triage`, `ywh:gotchas`)
  - Inspectiv: `.opencode/references/report-style-inspectiv.md` (Markdown supported;
    severity is triage-assigned, PoC video+screenshots+code mandatory, two-tier triage)
  - HackenProof: `.opencode/references/report-style-hackenproof.md` (Markdown
    supported; own severity taxonomy, no Informational tier; submission-target
    only — no submission API/MCP, web-dashboard-only, operator-pasted)
  - Other platforms: use a matching local `memory/platforms/` reference. If none
    exists, read the platform's official current reporting documentation and the
    program policy before choosing a format. Never guess from a generic template.

The program documents override generic platform conventions. A `private` platform
value does not override explicit evidence that the program is hosted elsewhere.

## Feature Context (mandatory — all platforms)

Every report MUST open with a Feature Context paragraph before vulnerability details.
This is the #1 cause of triage rejections and "needs more info" responses. Include:

1. **What** the feature/endpoint does (user-facing purpose)
2. **Who** uses it (role: admin, customer, API consumer, public)
3. **What data** it handles (PII, financial, internal, public)
4. **Auth state** (public, authenticated, role-gated)

Place this as the first paragraph of Summary/Description on every platform.
~30 words that eliminate the most common triage rejection.

## Validation before prose

- Confirm the asset and action are in scope.
- Reproduce from a clean state with the smallest non-destructive request allowed.
- Preserve an exact request, relevant response, payload, prerequisites, and observed
  impact. Redact credentials and unrelated personal data.
- Apply the 7-Question Gate and four validation gates. A version banner, scanner
  claim, theoretical chain, status code alone, or unverified CVE is not confirmation.
- Establish the intended behavior, violated security boundary, and demonstrated
  attacker benefit. Public signup, anonymous onboarding, a returned token, or
  accepted input alone does not establish unauthorized access. Distinguish an
  application being received from an account being approved or privileged action
  becoming available; support the claimed consequence with persisted evidence.
- Never weaken scope, safety, privacy, rate-limit, or approval rules to obtain proof.
- If fresh reproduction is unsafe or blocked, leave the finding in `debugging` and
  record the exact blocker. Do not manufacture a submission-ready report.

## Portal outcome

- Programmatic discoveries always enter as observations. Promotion has no separate
  tool: `bb_create_finding_path(hypothesis_id=...)` inherits the hypothesis's
  `report_path` (set earlier via `bb_update_hypothesis`) automatically — the legacy
  `APPROVE` decision it reads still cannot authorize a v2 finding decision on its own.
- Submit a DRAFT for review, record profile-specific TestRuns, create the canonical
  `ReportDraft`, and run `bb_evaluate_vulnerability`. The core advances through
  SUBMITTED and UNDER_REVIEW to OUT_OF_SCOPE, DUPLICATE, INFORMATIVE,
  NOT_APPLICABLE, or TRIAGED.
- Incomplete evidence produces exact missing-evidence codes; add immutable runs and
  evaluate again rather than editing history.
- Duplicate means equivalent root cause, security boundary, and remediation—not a similar title.
- Hard-delete only an exact duplicate, conclusively
  false, or empty accidental records whose removal loses no useful research trail.
- Never delete or change the lifecycle status of `reported` or `rewarded` findings.
- Never submit externally. Submission and follow-up always require operator approval.
- Bugbounty.sa specifically: submission is irreversible (a researcher cannot edit,
  withdraw, or delete a filed report). Prepare it as a local draft via
  `bbsa reports draft`, have the operator review with `bbsa reports show`, and let
  the operator push it — `bbsa reports push` is disabled unless `BBSA_ALLOW_PUSH=1`
  and `--agree` are both set. Never push, and never persist `BBSA_ALLOW_PUSH`.
  A Bugbounty.sa report is not complete until the handoff records the bbsa draft ID
  and path and `bbsa reports push <id> --dry-run --agree` shows HTML in `summary`,
  `poc`, `impact`, and `remediation`; never give raw Markdown as the platform-ready
  copy. Attachments are PNG/JPEG/PDF only, max 5 — the platform rejects any other
  type, so put the executed PoC script and text/JSON evidence INLINE in the body
  as fenced code blocks and `--attach` only screenshots (.png) or PDFs (bbsa
  refuses a bad type at draft/push time); confirm the attached paths appear in the
  dry-run. Do not attach credentials, unredacted PII,
  raw bulk scanner output, or unrelated artifacts. Re-drafting is idempotent:
  a new draft sharing an existing pending draft's program and `# Title` overwrites
  it, so revise a finding by drafting it again under the same title rather than
  creating d4/d5-style duplicates; change the title only to fork a different
  report. The submission API has no
  severity field, so the platform may display `Unspecified` until triage. Put the
  evidence-backed CVSS vector and severity in Summary; never claim the agent or
  bbsa can set the platform severity badge.

For a confirmed finding, `title` and the `report_path` file content must be
copy-ready for the chosen platform. That file includes summary, affected asset,
severity justification, reproduction, proof, concrete impact, and remediation in
that platform's syntax, plus the exact standalone PoC steps and evidence for
future re-testing. Use one root-cause vulnerability per report and only claims
supported by evidence.

## Reproduction artifact (field-aware)

Every TRIAGED finding must ship the reproduction artifact required by its evidence
profile. Do not demand a Python or shell exploit for passive exposure, mobile,
binary, client-side, or source-code findings when the decisive artifact is instead
a captured exposure, device/build run, debugger trace, runtime proof, or source/sink trace.
An exact `.http` request transcript is useful HTTP evidence, but is not a universal
requirement and does not replace the profile's decisive control and consequence proof.

- For HTTP/executable profiles, write `poc_<finding-id>_<slug>.py` (preferred; `requests`-only stdlib+requests,
  no exotic deps) or `poc_<finding-id>_<slug>.sh` (curl) that reproduces the bug
  end-to-end from env vars (`TARGET`, `ATTACKER_TOKEN`, etc.), prints each step,
  asserts the vulnerable condition, and exits 0 on reproduced / non-zero otherwise.
- Actually execute it against the in-scope target to confirm it reproduces before
  marking confirmed; paste its real output into the report's Steps/PoC section.
- Store the script path + run command + observed output in the `report_path`
  file's PoC section and attach/upload the script file so the operator and
  triager can rerun it.

## White-box / source-code findings — mandatory fields

Every white-box (`SOURCE_CODE` profile, or any finding whose primary evidence is
reading a repo rather than live traffic) report must state these fields explicitly,
in addition to the normal report body — do not bury them in prose where a triager
or the lead has to dig for them:

1. **Vulnerable component** — the exact repo/package/binary (e.g.
   `github.com/bigcommerce/stencil-cli`), not just "the theme" or "the SDK".
2. **File path** — the exact path within that component.
3. **Vulnerable line(s)/function** — exact line numbers and the function/handler
   name, not a paraphrase of the logic.
4. **PoC script** — `poc_<finding-id>_<slug>.py` (or `.sh`/`.mjs`/language-appropriate)
   per the Reproduction artifact rules above, even for a source-only result: a
   standalone harness that imports/reproduces the specific vulnerable code and
   demonstrates the condition, not just a transcript of reading the source.
5. **Tested vs. static-only — state this explicitly, do not let it default to
   implied.** One of:
   - `TESTED — executed PoC` (the PoC script above was actually run, against the
     real code or a faithful isolated reproduction of it, and its real output is
     pasted into the report).
   - `STATIC ANALYSIS ONLY — not executed` (the conclusion rests on reading the
     source; name the exact fact that execution would resolve and why it wasn't
     run).
   A finding that mixes the two (e.g. the sink is executed-confirmed but the
   triggering condition — like a closed-source dependency's real behavior — is
   still static/assumed) must say so per-claim, not with one blanket label.
6. **Exposure scope — admit the real blast radius, don't default to worst-case.**
   State plainly which of these applies, with the reasoning:
   - Limited to a single file or a bounded set of files/paths.
   - Limited to one process/service's local filesystem or memory (e.g. a local
     dev-tool's own working directory), not the wider server/network.
   - Unbounded / full host or server compromise (RCE, arbitrary file write
     anywhere, full filesystem read).
   - Network-reachable vs. loopback-only vs. requires an already-authenticated
     session — state the actual reachable surface, since this directly drives
     CVSS `AV`/`S` and the severity claim. Never let a locally-scoped bug read as
     a full-server claim, and never undersell a bug that genuinely does reach
     further than one file.

## Asciinema media workflow (recommended for CLI PoCs)

For terminal/CLI exploit demonstrations, record with asciinema and convert:

```bash
asciinema rec /tmp/poc.cast
# run PoC
# Ctrl+D to stop
agg /tmp/poc.cast /tmp/poc.gif --cols 120 --rows 40
```

Store the GIF/video alongside the finding in the filesystem mirror.
Platform limits: H1/Bugcrowd/Intigriti/YWH accept GIF/MP4; Bugbounty.sa accepts
PNG/JPEG/PDF only (use `agg --last-frame-only` for a static screenshot).

For HackerOne, Bugcrowd, Intigriti, and YesWeHack — whose report bodies
support Markdown images — upload the produced GIF/PNG with the `postimages`
MCP's `postimages_upload` tool and paste the returned `markdown` field
(`[![alt](direct_url)](page_url)`) directly into the report body at the PoC
step. Bugbounty.sa's Quill editor forbids embedded images entirely, so do
NOT use postimages hosting there — keep the existing PNG/JPEG/PDF `--attach`
flow unchanged for that platform. Full pipeline and the one-time
account/gallery setup: load `.opencode/skills/asciinema-poc/SKILL.md`.

## Filesystem mirror (mandatory — portal alone is not enough)

Portal records are not the only deliverable. Every confirmed finding must also
persist to the program workspace at `programs/<workspace_slug>/` (create it with
`bb-init-workspace.py` if missing):

- `programs/<workspace_slug>/findings/<finding-id>-<slug>.md` — the complete report: title, platform body,
  CWE/CVSS/severity, exact requests/responses, PoC run command + real output,
  impact, remediation, and links to every artifact below. Set this exact path
  as the finding's `report_path` (`bb_create_finding_path`/`bb_update_finding_path`)
  — the stored record no longer carries its own `description`/`poc` text; this
  file IS the report now, not a separately-remembered convention.
- `programs/<workspace_slug>/findings/poc_<finding-id>_<slug>.py` (or `.sh`) — the executed PoC script itself.
- `programs/<workspace_slug>/reports/<finding-id>-<slug>.md` — the copy-ready platform submission draft.
- Screenshots, HARs, and raw evidence go beside the finding file (redacted per
  `evidence-hygiene`); recon raw output goes under `programs/<workspace_slug>/recon/` (tool-named files,
  never pasted wholesale into chat or the portal body).

A CONFIRM without these workspace files is incomplete: write them BEFORE
setting `status=confirmed`, and list their paths in the handoff/next action so
the lead can verify on disk. Never store live credentials, unredacted PII, or
vault secrets in workspace files.
