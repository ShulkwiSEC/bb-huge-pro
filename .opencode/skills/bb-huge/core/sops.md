---
name: bb-huge/sops
description: >
  Load this sub-skill when you need the Standard Operating Procedures for
  bb-huge — session start, vulnerability found, resume finding, end of session,
  pre-hunt questioning, report preparation, or scheduled mission initialization.
---

# Standard Operating Procedures

## SOP-0 · Scheduled Mission Initialization

If activated via automated schedule or cron job:

1. Load `<skill-base-path>/references/im-scheduled.md` immediately.
2. Read and ingest the system prompt and mission constraints.
3. Proceed with the assigned mission per those instructions only.

---

## SOP-1 · New Target / Session Start

1. `bb_list_programs()` — check if target already has a program entry.
2. If not found: `bb_create_program({name, platform})` — create it.
3. `bb_get_program_brief(program_id)` — pull compact briefing.
4. **Check for un-recorded platform reports**: if the program's platform has a
   connected reports API (e.g. Bugbounty.sa via `bbsa`/`mcp__bugbounty_sa__*`),
   list reports already submitted for that program (`bbsa reports list` /
   `mcp__bugbounty_sa__list_reports`, filter by the program's `program_id` in
   its `notes`) and diff against `bb_list_findings(program_id)`. If any
   submitted report has no matching finding in the portal, ask the user
   whether to import it (title + one-line summary per missing report) before
   continuing — do not import silently.
5. Check `bb_list_inbox(program_id, agent=<identity>, status="answered")` for
   replies to pending Inbox IDs recorded in continuity.
6. Run `graphify query "<program> <assigned task>" --graph graphify-out/graph.json`,
   open only the relevant notes it cites, and record the query/notes in
   `.bb-hunt-progress`.
7. Apply `.opencode/rules/scriptkid.md`: fingerprint the target, query the relevant
   `memory/tools/` playbook, and reuse installed specialist tools for repetitive
   coverage. Scanner results remain hypotheses until manually verified.
8. **Determine Field Setup**:
   - **Web**: existing flow (DNS recon → subdomains → spidering).
   - **Mobile**: Download APK/IPA → decompile (JADX) → set up proxy/Frida.
   - **Binary**: Load binary in Ghidra/IDA → strings analysis → initial triage.
   - **Source Code**: Clone repo → run SAST scanners (Semgrep/Snyk) → dependency check.
9. `bb_get_context(program_id)` — check if SOP-5 Q&A already done.
   If empty → run SOP-5 before continuing.
10. If prior work exists: read recent findings + open observations/hypotheses.
11. **Auto-Summarize**: run **Program Auto-Summarization Protocol** (see below).
12. Report a one-paragraph status summary before starting any testing.

---

## Program Auto-Summarization Protocol

When first starting a program, the agent MUST auto-populate the program's
summary and tech stack to help future sessions.

1. **Web**: Check `Wappalyzer`, headers, `robots.txt`, and homepage content.
2. **Mobile**: Identify platform (Android/iOS), SDKs, and main frameworks.
3. **Binary**: identify architecture (x64/ARM), compiler, and packing (UPX).
4. **Source Code**: Identify primary languages and package manager.
5. **Update**: Use `bb_update_program({ program_id, summary, tech_stack })`.

---

## SOP-2 · Vulnerability / Anomaly Found

1. `bb_get_program_brief(program_id)` — get current target state.
2. `bb_check_existing_work()` — avoid duplicates.
3. Choose the right record type:

   | Confidence | Action |
   |------------|--------|
   | Low — odd behavior | `bb_log_observation()` |
   | Medium — looks real, testing | `bb_log_hypothesis()` |
   | High — confirmed, reproducible | `bb_create_finding()` |

4. **Attach Evidence Immediately**:
   - **Web**: `bb_attach_http_pair` (request/response) or screenshot.
   - **Mobile**: Frida hook logs, decompile snippet, or screenshot of app.
   - **Binary**: disassembly dump, hex dump, or debugger stack trace.
   - **Source Code**: code snippet with file:line reference.
5. Continue enriching; promote when confidence grows.
6. Persist actual attempts with `bb_record_test_run`; never supply a trusted attempt
   count. Create the canonical draft and call `bb_evaluate_vulnerability`. Only its
   `TRIAGED` decision confirms the finding.

---

## SOP-3 · Resume a Previous Finding

1. `bb_get_finding(X)` — current state and notes.
2. `bb_get_program_brief(program_id)` + `bb_list_drafts(X)` — program rules and history.
3. Read linked evidence and run `bb-dump-attachments.py X` only when file evidence is needed.
4. Give a one-paragraph summary before continuing:
   - Current status and severity
   - What evidence exists
   - What gaps remain
   - Suggested next step

---

## SOP-4 · End of Session

1. `bb_get_stats()` — confirm everything is logged.
2. For any `debugging` finding: add progress note.
3. For any `confirmed` finding not yet `reported`: dispatch `report-writer`.
4. For any open observation/hypothesis being abandoned: add note, close it.
5. Apply `.opencode/rules/memory.md`: record whether durable knowledge was produced;
   if a reusable tool invocation, caveat, false-positive pattern, or fallback was
   learned, update `memory/tools/<tool>.md`; if a note changed, run
   `memory/rebuild.sh` and a targeted retrieval query.
6. Flag next-session priorities.

---

## SOP-5 · Pre-Hunt Questioning Layer

**Most important step for a new target.** Collect context once, persist forever.

**CRITICAL RULE — Platform-Aware Context Collection:**
Before running ANY user-facing Q&A, check if the platform already provides this data:
- **HackerOne** → `h1-brain_hack(handle)` gives you: scope, tech stack, auth info, attack
  briefing, bounty details, test account policies. **Use it. Do NOT ask the user.**
- **Intigriti** → `intigriti_get_program_details(id)` + `get_program_domains(id, version)`
  gives you full domain scope and program info. **Use it. Do NOT ask the user.**
- **Bugcrowd / Unknown** → You may need to ask, but keep it to **3 questions max**.

**Only questions that survive platform autofill are:**
1. "What credentials do I use?" (if not in platform data)
2. "Any specific focus areas?" (optional — can skip)
3. "Is there a source code repo?" (if not obvious)

Everything else must be autofilled from platform APIs.

**When to run:** New target assigned, OR `bb_get_context()` returns empty.
**When NOT to run:** Context already exists, OR resuming existing target.

**Workflow:**
```
1. bb_list_programs()
2. If not found: bb_create_program({name})
3. bb_get_program_brief({program_id})
4. If bb_get_context() returns non-empty → skip to testing
5. If empty → RUN AUTOFILL PROTOCOL (see Step 4 in INIT SEQUENCE)
   - HackerOne: h1-brain_hack(handle) → auto-save context
   - Intigriti: get_program_domains() → auto-save context
   - Unknown: ask exactly 3 questions → save
6. bb_save_context({program_id, data})
```

**Autofill mapper — h1-brain `hack()` output → context fields:**

| h1-brain field | Maps to context key |
|----------------|-------------------|
| `program.summary` / `program.description` | `business_context` |
| `scopes.in_scope[*].asset` | `target_domains` |
| `scopes.out_of_scope[*].asset` | (stored in notes) |
| `briefing.tech_stack` | `tech_stack` |
| `briefing.auth_mechanisms` | `auth_mechanism` |
| `briefing.test_accounts` | `credentials` |
| `briefing.program_type` | `program_type` |
| `disclosed_reports[*].weakness` | `focus_areas` (heuristic — most common vuln types) |

**Save format:**
```json
bb_save_context({
  "program_id": <id>,
  "data": {
    "target_domains": ["app.example.com"],
    "business_context": "...",
    "program_type": "private HackerOne",
    "credentials": {"test@example.com": "pass"},
    "auth_mechanism": "JWT",
    "tech_stack": ["React", "Node.js", "PostgreSQL"],
    "focus_areas": ["IDOR", "SSRF", "business logic"],
    "source": "autofilled from h1-brain",
    "notes": "..."
  }
})
```

**Anti-pattern (DO NOT DO):**
- "What tech stack does this program use?" when h1-brain already said "React, Node.js"
- "What domains are in scope?" when h1-brain returned `scopes.in_scope[*].asset`
- "Is this a private program?" when h1-brain already confirmed it
- Asking any question where the answer is already in the data you collected

**Correct behavior:**
1. Fire `h1-brain_hack()` or Intigriti API call in parallel with Step 1-2
2. Autofill everything possible
3. Save context immediately
4. Only interrupt user for credentials if empty → single question, no fanfare

Never ask these questions again — always `bb_get_context` first.

---

## SOP-6 · Report Preparation

1. Dispatch `report-writer`; it reads the finding, program brief, drafts, notes,
   artifacts, linked work, and active platform/program rules.
2. Triage and safely reproduce before filling unresolved gaps (CWE, CVSS, PoC, evidence).
3. **Determine Platform** from `program.platform`:
   - **Intigriti**: Load `references/intigriti-report-writing.md` + `references/bb-report-templates.md`.
   - **HackerOne**: Load `references/hackerone-report-writing.md` + `references/bb-report-templates.md`.
   - **Bugcrowd / YesWeHack / Other**: Load `references/generic-report-writing.md` + `references/bb-report-templates.md`.
4. **Route by Field** for template:
   - **Web**: standard report template.
   - **Mobile**: include device model, OS version, app version, reproduction steps with APK/IPA.
   - **Binary**: include binary name, version, platform, disassembly/decompilation evidence.
   - **Source Code**: include file:line references, SAST tool output, dependency versions.
5. Fill the canonical fields: class, asset/location, context, trigger, attacker,
   prerequisites, steps, expected/actual behavior, separate technical/business impact,
   evidence-backed severity, evidence/TestRun refs, and remediation.
6. Create the immutable draft with `bb_create_draft` and call
   `bb_evaluate_vulnerability` after one bounded adversarial pass.
7. Only a current `TRIAGED` result proceeds to operator review.
