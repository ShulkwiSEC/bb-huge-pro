# 22 — Hunt retro: Ezviz (YesWeHack #77), 2026-11-03

Facts first: one blackbox web program, ~6h of hunting, 2 Medium findings
validated end-to-end (both TRIAGED/VALIDATED with exact-draft core gates),
~60 portal observations, ~20 dispatched lanes, 2 browser PoC recordings,
0 false positives, 0 foreign user data touched, 0 submissions (operator-gated,
YWH login wall).

This is the operator-requested feedback on bb-huge and the
`.opencode/oh-my-opencode-slim/` agent roster, written from the only vantage
point that has run a whole program through the pipeline. Every claim below is
traceable to workspace artifacts or portal records.

**Status of the recommendations (2026-11-03):** items 2–5 of §6 are now
implemented — brief generator (`scripts/make_brief.py`), report preflight
(`scripts/check_report_preflight.py`), roster validation
(`scripts/check_roster.py` + `.opencode/roster-advisory.json`), and
policy-gated tooling (`documentations/system/24-tool-driven-lanes.md`).
Three new hunting roles shipped: `contract-miner`, `oauth-session-auditor`,
`diff-hunter` (+ `tool-runner` for tool-driven lanes). See
`documentations/system/23-roster-and-brief-tooling.md`.

---

## 1. What actually produced the two findings (repeat these)

1. **Auth surfaces hide in plain sight inside bundles.** The winning endpoint
   family (`ifttt.ezvizlife.com` OAuth) surfaced in wave-1 JS mining
   (obs #571: an `OAUTHSESSIONID` cookie on every response). The highest
   severity classes (OAuth, session, token binding) are visible in the
   frontend of a mature cloud product without any recon beyond bundling.
   *Move auth-flow discovery to the front of wave 1, not after recon breadth.*
2. **Client-contract-first beats payload-first.** The upload lane burned 23
   blind requests on field-name guesses; the browser capture of the app's own
   XHR (field order, exact values, no auth header) then produced a
   byte-identical rejection and closed the lane in one request. Same
   contrast won the OAuth rounds: the client bundle carried the consent
   contract, so the very first authorize request already showed the defect.
3. **Two owned accounts turn IDOR claims into legitimate tests.** Attacker +
   victim identities (own mailboxes, OTP-verified) made every cross-account
   test defensible and reproducible for a triager. The cross-account matrix
   (read/update/delete/list, both directions) produced a clean negative that
   cost 25 requests instead of a vague claim.
4. **Family-mining after the first Medium.** One validated Medium on the
   authorize endpoint (missing `redirect_uri` allowlist) opened an adjacent,
   independent Medium on the same flow (session id never rotated). Distinct
   root causes → distinct fixes → OneFixOneReward-safe pair. *This is the
   highest-yield continuation pattern in the whole engagement.*
5. **Evidence discipline paid for itself.** Raw HTTP pairs + immutable
   artifacts + per-finding TestRuns let the evaluator reproduce every claim
   independently and let the gap reviewer byte-trace numbers, headers and
   recording beats. Twice the adversarial review found defects the author
   could not see (see §3).

## 2. Time-to-value (for planning the next program)

| Milestone | Clock |
|---|---|
| Anonymous surface established (92 live hosts, 38 endpoints) | ~1h |
| First Medium hypothesis validated (OAuth allowlist) | ~2.5h |
| Second Medium validated (session fixation) | ~5h |
| Both reports shipped-ready | ~7h |
| Everything else (SQLi, upload, WAF, debug tooling, dotfile, dealer, euauth, lapp, takeover, BizLogic) | controlled negatives |

Rule of thumb from this program: **~30% of the work produced the findings,
70% was negative coverage that a triage report can reuse.** Negative coverage
is not waste — it is what stops the next hunter from re-asking the same
question — but it must be recorded once, not rediscovered.

## 3. Friction, ranked, with the fix I would make

### P0 — Media must exist before the first draft (cost: one full rewrite cycle)
`report-writer.md` already requires "a live screen recording or animated GIF
showing active execution and concrete impact" and "packaged without internal
artifacts". Finding 35 shipped a terminal GIF anyway and the operator
rejected it, forcing a rewrite + fresh core gate + fresh gap review. The
contract was right; enforcement was missing.
**Fix:** mechanical preflight before `bb_create_draft` — assert (a) a media
URL that returns 200 with an image content-type, embedded exactly once, with
the previous media absent; (b) zero internal-path hits over the whole file;
(c) body self-contained (raw pairs inline, no external file references);
(d) every canonical field non-null. These four assertions would have caught
both the missing-media defect and the sparse canonical (drafts 67 and 69 —
two gate-failing intermediates that exist only because `bb_create_draft`
silently drops non-standard keys when `canonical` isn't passed explicitly).

### P0 — Dispatch packets must come from `bb-context assemble`
The harness rule says to assemble a bounded packet before dispatching focused
work. I hand-wrote roughly 25 packets instead. They worked, but they
diverged from the canonical packet: they omitted the harness's own mandates
(`published-no-internal-refs`, `report-images`, `references/poc-capture-by-class.md`,
media requirements, coverage expectations). That is exactly how internal
paths reached a published report body.
**Fix:** make the lead path unable to skip assembly — e.g. dispatch helper
that demands an assembled packet id and renders the mandate block.

### P0 — Requirements a cheap model can skip need a checker, not prose
Most roster agents run `mimo-v2.6-flash-free`. The gap reviewer (also cheap)
caught three real defects in my own draft — including a contradiction the
author could not see ("not a separate finding" vs. the planned separate
report). The report writer (same tier) skipped prose requirements in its
contract. So the differentiator is not model tier, it is whether a
requirement is mechanically checkable.
**Fix:** convert each prose mandate into an assertion the harness runs:
media, sanitization, canonical completeness, severity consistency across
sections, evidence-claim traceability, attachment existence.

### P1 — Roster integrity is currently guesswork
`.opencode/coordinators.json` lists **145** names; the runtime registers
**120**. The 25 unregistered names are exactly the ones I burned dispatch
attempts on: `recon-agent`, `js-recon-hunter`, `exposure-hunter`,
`identity-manager`, `oauth-sso-hunter`, `api-security-hunter`, `auth-hunter`,
`bb-librarian`, `bb-explorer`, `bb-fixer`, `bb-oracle`, `bb-designer`,
`bb-observer`, `business-logic-hunter`, `csrf-cors-clickjacking-hunter`,
`deployment-architect`, `dev-lifecycle-architect`, `combinator-hunter`,
`file-upload-traversal-hunter`, `graphql-hunter`, `injection-hunter`,
`poc-verification`, `race-condition-hunter`, `reports-management`,
`access-control-hunter`. Their prompt files exist in
`.opencode/oh-my-opencode-slim/` but are not dispatchable.
`explorer` is registered but bound to an unavailable model
(`opencode-go/deepseek-v4-flash`).
**Fix:** validate at sync time that every coordinators entry maps to a
registered agent (or is explicitly marked advisory), and that every agent's
model resolves. Fail the sync otherwise. The 26 orphaned prompt files should
either be registered or deleted — they are the definition of a trap for a
cold agent.

### P1 — Agent error taxonomy and auto-retry
Two lanes died mid-flight on `model_coming_soon`; the retry was then refused
with "a background task with the same objective already finished — retrieve
its result first". A cold agent cannot know that dance. **Fix:** dispatch
wrapper that classifies this error, acknowledges the dead session, and
re-dispatches the same brief once. Same wrapper should treat "unknown agent"
as a roster-integrity error and fail loudly with the valid-name list.

### P1 — One lead per program, and claims as ownership truth
Two lead sessions shared one PROGRESS.md and collided on `open.ys7.com`
ownership (one lane's gate verdict had to be handed across mid-flight).
Portal claims exist for exactly this, but they were used loosely.
**Fix:** one lead per program; every lane claims a stable task key before
dispatch; claims rendered into the coverage ledger so a second session sees
who owns what without reading prose.

### P2 — Per-asset coverage ledger
The same question was asked more than once (upload field names; yun redirector;
open.ys7 gate probed by two lanes before the verdict was shared). The
inventory of "what has been probed where, to what depth" existed only in my
head and in scattered observations.
**Fix:** portal-side matrix — host × class × depth × last result × next
action — written by every lane handoff. It doubles as the triager-facing
"coverage" annex and as the anti-duplication device for the next hunter.

### P2 — Program-property memo
That duplicate-checking is impossible for this program (hacktivity disabled,
reports private, disclosure prohibited) was re-derived independently by
three lanes. **Fix:** write such program facts once into the portal program
context and require hunters to cite rather than re-probe.

### P2 — Class → agent routing with explicit do-not-dispatch conditions
Ssti/xxe/graphql/race/websocket were never dispatched because no surface
justified them — the right call, but I made it case-by-case. **Fix:** encode
the trigger condition in each agent's description so a cold lead can decide
without loading the contract.

### P3 — Triage-note attachment deadlock
The assessment must exist before the draft, but `bb_add_note` needs a finding
id, and findings are created by promotion — so I wrote the assessment to a
file and attached it post-promotion. **Fix:** allow an assessment note on
the hypothesis and copy it onto the finding at promotion.

## 4. Agent-by-agent notes (only the ones actually used)

- **js-analyzer — best ROI of the engagement** (17 bundles → 38 endpoints →
  both findings' endpoints). Contract addition: always extract the client's
  exact request contract for upload/auth/OAuth endpoints (fields, order,
  headers, auth mode). That single artifact converts blind probing into one
  decisive test.
- **browser-stealth-agent — 4/4** (upload capture, both PoC recordings,
  submission attempt). Contract fixes: state CloakBrowser MCP as the first
  choice when camofox `:9377` is down (it improvised well but had to report a
  deviation), and require every frame to be visually verified before hosting.
  For browser findings, require the recording to show the *payoff* (code
  arriving at the attacker listener), not the trigger.
- **waf-profiler — excellent method, over-long on a losing shape.** It built a
  proper rule-shape map, but needed two rounds to prove a blanket-blocked
  prefix. Add: "three first-party-documented paths blocked identically ⇒
  declare blanket-blocked and park; spend one request on a real
  devtools-captured request instead of more shapes."
- **idor-hunter — exemplary honesty and marker discipline.** Contract
  addition: for Laravel/Struts families, read the real gateway base out of
  `envConfig`/config.js first (a probe was spent on a 404 host family
  because the gateway is API-supplied).
- **oauth-hunter — the find, and the right escalation discipline.** Its
  "one decisive request" framing (a sanctioned no-secret token exchange) is
  the model behaviour for the whole roster: decide the discriminating check
  before dispatching it. Contract addition: when redemption is blocked by a
  client secret, stop and report flip conditions instead of hunting siblings.
- **vulnerability-evaluator — the backbone.** Four-class verdicts, severity
  argued against the *program's* classes rather than generic CVSS, and the
  F1/F2/F3 flip-condition language became the reports' honesty spine. Keep.
  One addition: make its "no TestRuns pre-promotion" note a system invariant
  so nobody reads it as an omission.
- **gaps-hunter — best value per token in the roster.** Twelve lines of
  contract; it found my own cross-report contradiction and the missing
  policy-defense paragraph. Consider promoting its model tier, but keep the
  brevity — it stays adversarial because it is scoped, not verbose.
- **triage-assessor — strong independent scoring** (recomputed CVSS from
  scratch, correctly refused to let economics influence severity). Add the
  hypothesis-level attachment path (§P3).
- **report-writer — contract already right, execution slipped.** Needs the
  mechanical preflight (§P0), not more prose. Also invert the order: media
  first, then draft.
- **recon — good breadth (316 hosts → 92 live), shallow per host.** Contract
  addition: require per-host class coverage and an explicit "not probed"
  list, so breadth does not masquerade as depth.
- **sqli-hunter — perfect controlled-negative output** with budget
  accounting and a do-not-repeat list. Keep as the template for negative
  lanes.

## 5. Rules that earned their keep (keep them)

- `published-no-internal-refs` (file-level grep) — caught the internal-path
  defect before submission; the file-level semantics also produced the
  sidecar solution for attachment paths.
- `report-images` (postimages-first, paste returned markdown byte-for-byte) —
  zero broken embeds across two reports.
- OneFixOneReward-aware pairing, own-accounts-only, marker-only test data,
  worst-case analysis with explicit flip conditions, and the 7-question gate
  discipline — all held under pressure.

## 6. What I would change for the next program, in order

1. Wave 1 = bundle mining for auth surfaces + client-contract extraction
   (not host breadth).
2. Every dispatch packet from `bb-context assemble`; every writer dispatch
   carries the four media/sanitization assertions inline.
3. Media captured **before** the first draft, verified 200, embedded once.
4. Every lane claims a task key and writes its host×class coverage rows.
5. After the first Medium validates, immediately mine the same endpoint
   family for independent defects (rotation / state / CSRF / token binding).
6. Keep the negative-lane discipline: bounded budget, honest verdict, named
   reopen key, one do-not-repeat list.
