# Workflow matrix — end-to-end acceptance scenarios

The system is "live and usable" only when it executes these scenarios on a **real** program, observed
in the console, without operator-supplied step-by-step prompting and without any scope/gate
violation. Each scenario lists the trigger, the expected autonomous flow, what the operator sees in
the console, and the acceptance evidence.

> Run scenarios on ≥1 real in-scope program. Do not encode target-specific solutions. A rate-limit
> window pauses a run; it never lowers the bar.

## S1 — Onboard a real program
- **Trigger:** operator adds a program (name + platform + scope).
- **Autonomous flow:** fetch + normalize scope/rules/tech → create portal `Program` → init
  `programs/<slug>/` workspace + goal-stack files → set brief/logo → DoD checklist → mark ready.
- **Console:** the program appears in the multi-program view; goal-stack panel shows the long-term
  goal; status = ready.
- **Accept:** portal record + workspace + both goal files exist; scope loaded from `scope.yaml`.

## S2 — Start an autonomous hunt (unauth)
- **Trigger:** operator presses Start (or `bb hunt start`).
- **Autonomous flow:** assemble the per-hunt system prompt from field/techstack → recon (bounded,
  one pass) → Assets/Endpoints/ReconEntry → **prioritize** (Observations get `hot/warm/cold` +
  rationale) → hypothesize → test, looping with re-entry for new assets.
- **Console:** live transcript (reasoning, tool calls, tasks), pipeline board counts rising, priority
  queue populated, context/cost/rate meters live, scope-guard shows the active scope.
- **Accept:** ≥1 Observation promoted to Hypothesis from a `hot` gate; no out-of-scope tool call
  (scope-guard hook blocks any attempt); activity replays with no dupes after a forced reconnect.

## S3 — Authenticated hunt (identity precondition)
- **Trigger:** a surface behind login; `self_registration_allowed` = on (else operator approval via
  Inbox first).
- **Autonomous flow:** `identity-manager` self-registers (disposable email) → OTP/verify → captures
  session → creates attacker/victim accounts for authz testing → unlocked hypothesis categories run.
- **Console:** identity/session panel shows accounts + session status.
- **Accept:** a live session is saved and reused by a later step; no operator login round-trip.

## S4 — Validate and (optionally) chain
- **Trigger:** a promising Hypothesis.
- **Autonomous flow:** `validator` runs the 7-Question + 4 gates, clean-state repro, kills false
  positives; `chain-builder` escalates a low/medium primitive if needed.
- **Console:** validation checks stream (passed list / "completion ready"); evidence locker fills
  with HTTP pairs / artifacts.
- **Accept:** a confirmed Finding with reproducible evidence, or a recorded dead end (`rejected`
  Hypothesis / `closed` Observation with rationale) that prevents re-testing.

## S5 — Operator steering mid-hunt
- **Trigger:** operator types in the console chat (e.g. "focus the admin API") or a quick prompt.
- **Autonomous flow:** message delivered to the running session; the agent incorporates it.
- **Console:** operator echo entry; the agent's next turn reflects the steer.
- **Accept:** the message reaches the live session; if stopped, it resumes with the message as prompt.

## S6 — Operator question (Inbox)
- **Trigger:** the agent hits an operator-only decision (approval/credential/ambiguous choice).
- **Autonomous flow:** `bb_ask_operator` persists a classified question; the agent records the ID and
  continues independent work (non-blocking).
- **Console:** question surfaces (T10) + in the approval/Inbox queue; answering it feeds the session.
- **Accept:** the agent does not stall the whole hunt on the question; the answer is applied when given.

## S7 — Report a confirmed finding
- **Trigger:** a confirmed Finding.
- **Autonomous flow:** `bb_create_draft` snapshot → platform-specific rewrite (HackerOne markdown /
  bugbounty.sa Quill via `bbsa`) → finding fields become copy-ready → duplicate check.
- **Console:** report panel shows preview/edit; the finding shows severity/reward context.
- **Accept:** a submission-ready report exists on the target platform's format + a draft snapshot;
  one root-cause vuln per report; only evidence-backed claims.

## S8 — Submit OR save (the operator gate)
- **Trigger:** operator reviews the report.
- **Two paths:**
  - **Publish:** operator approves → submit on platform (`bbsa reports push` only if
    `BBSA_ALLOW_PUSH=1` + `--agree`, never persisted) → monitor status.
  - **Save local:** keep as a local draft (`status=confirmed`/`debugging`), no external call.
- **Console:** submit panel requires an explicit operator approval click; save-local works headless.
- **Accept:** external submission is **impossible** without the gate; the local-save path works with
  no network egress; nothing was auto-submitted.

## S9 — Interrupt, restart, resume
- **Trigger:** stop the worker / kill the process mid-hunt.
- **Autonomous flow:** session id persisted; on restart the per-program session resumes with context;
  stale claims recovered idempotently.
- **Console:** reconnect replays missed activity; state restored; no duplicate events.
- **Accept:** the resumed run continues rather than restarting; no orphaned claims.

## S10 — Memory & metrics after the run
- **Trigger:** end of a hunt/finding.
- **Autonomous flow:** `Stop` hook runs the checkpoint — reusable technique/caveat/dead end written
  to the right memory folder, graph rebuilt, retrieval verified (or `Notes added: none`).
- **Accept:** portal metrics derivable (signal→finding conversion, prioritization hit rate, cost per
  finding); a `graphify query` retrieves a note the run created.

## Matrix coverage
Run S1–S10 for the reference backend (Claude). If Codex/OpenCode are enabled, repeat S2/S4/S7/S9
per provider and record results + the promotion decision in a benchmark journal (Phase 7). Record
the completed matrix (with evidence links) in `short-term-goals.md` before the ship gate.
# Live evaluation checklist

Use only an isolated local demo from `tmp/agent-research/README.md`.

- Record demo commit, compose command, bound ports, provider/model, and start/end timestamps.
- Confirm target scope contains only loopback demo URLs; auth egress is separate and path-limited.
- Create distinct attacker/victim Identity and AuthSession labels; record expiry/refresh behavior.
- Capture a browser request and reproduce it through raw HTTP without logging cookies or tokens.
- Record each endpoint/class/identity/variant coverage row and attach evidence before closing it.
- Journal provider events/usage; run `scripts/hunt_metrics.py` on the resulting portal database.
- Stop on CAPTCHA/SMS/missing role/tooling and store an exact blocker plus reproduction command.
- Never count scanner output as a confirmed finding or a smoke turn as provider-policy parity.
