# Console spec — full oh-my-ctf parity + bug-bounty extras

The live console is the operator's cockpit: watch the autonomous hunter work in real time, steer it,
answer its questions, see cost/context/limits, and read/save the report. **Requirement: 100% of the
oh-my-ctf console's features, then beyond.** This spec is the checklist — every parity row must ship;
every extra is a listed improvement.

Reference implementation studied: `oh-my-ctf` `web/templates/challenge.html`, `web/static/chat.js`
(513 lines), `web/domains/{control,activity}.py`, and the `omc` CLI (`docs/guides/omc-cli.md`).
Terminology map: oh-my-ctf *event/case/challenge/flag/writeup* → bb-huge *program/finding(or work
item)/asset/PoC-or-verified-result/report*.

## Dual-audience rule (non-negotiable)
The console renders from the **same data the agents read** (portal API + activity stream). No
UI-only data path. Everything visible has a stable machine-readable equivalent (JSON activity
events, exit codes for the CLI). Secrets (unsolved flag/exploit material, tokens, webhook URLs) are
redacted in view and logs. See `documentations/system/14-ux-and-interfaces.md`.

---

## PARITY TABLE — must reach 100%
Every row exists in the oh-my-ctf console and must have a bb-huge equivalent. `Status` starts `[ ]`.

### Transport & live stream (C)
| ID | oh-my-ctf feature | bb-huge equivalent | Status |
|---|---|---|---|
| C1 | WebSocket live activity `/ws/<eid>/<cid>?after=<seq>` | WS/SSE per program(+work item) with `?after=<seq>` cursor | [ ] |
| C2 | History replay on load (`OH_MY_CTF_HISTORY`) | Replay persisted activity on console open | [ ] |
| C3 | Auto-reconnect w/ exponential backoff + "reconnecting…/reconnected" notices | Same, capped backoff | [ ] |
| C4 | Missed-activity replay via `after=lastSeq` with **no duplication** | Same, sequence-cursor dedup | [ ] |
| C5 | Slow client never blocks the worker | Bounded/ordered delivery, drop-safe | [ ] |

### Transcript rendering (T)
| ID | oh-my-ctf feature | bb-huge equivalent | Status |
|---|---|---|---|
| T1 | Entries color-coded by role + **per-agent color** | Same (lead + specialist palette) | [ ] |
| T2 | Badges/labels per entry | Same | [ ] |
| T3 | Collapsible tool-call entries: summarized input (command/file_path/pattern/url/prompt/query) + full text | Same, incl. MCP tool args | [ ] |
| T4 | ANSI/terminal text cleaning | Same | [ ] |
| T5 | `agent_status` (thinking / compacting) | Same | [ ] |
| T6 | `result` (subtype, cost, turns, duration) | Same, from SDK ResultMessage | [ ] |
| T7 | `task` + `task_activity` (multi-agent, started/completed/failed/stopped/killed) | Same (subagent tasks) | [ ] |
| T8 | Team vs workflow execution-mode indication | Same (lead+specialists vs Workflow batch) | [ ] |
| T9 | `artifact` → evidence locker | Same (bb-huge attachments/evidence) | [ ] |
| T10 | `question` / `question_answered` | Same, tied to the Inbox (`bb_ask_operator`) | [ ] |
| T11 | `validation` checks (passed list / "completion ready") | Same (7-Question + 4 gates surfaced) | [ ] |
| T12 | `you` (operator message echo) | Same | [ ] |
| T13 | `backend_fallback` (provider fallback from→to + reason) | Same (Claude↔Codex↔OpenCode fallback) | [ ] |
| T14 | `error` entry + error session state | Same | [ ] |
| T15 | `session_end` (input disabled/resume placeholder) | Same | [ ] |

### Intelligence rail — meters (M)
| ID | oh-my-ctf feature | bb-huge equivalent | Status |
|---|---|---|---|
| M1 | Session indicator: phase dot + label + detail (thinking/background/idle/stopped/error/closed) | Same | [ ] |
| M2 | Context-window meter: %/bar, near @64K, danger @80K, compacting, "checkpoint at 80K" | Same (from SDK context signals) | [ ] |
| M3 | Rate-limit meter: 5-hour vs 7-day plan window, utilization %, danger ≥80%/rejected | Same (plan-aware) | [ ] |
| M4 | Cost meter: accumulated $, unknown-cost handling (`≥$`/"Not billed") | Same (Codex reports null cost) | [ ] |
| M5 | Model name display | Same (active model/provider) | [ ] |
| M6 | Duration meter | Same | [ ] |
| M7 | Evidence locker: artifact list, count, icon, size/duration, empty state | Same | [ ] |

### Controls & operator input (A / Q)
| ID | oh-my-ctf feature | bb-huge equivalent | Status |
|---|---|---|---|
| A1 | Start agent | Start hunt (per program) | [ ] |
| A2 | Stop session | Stop | [ ] |
| A3 | Resume (implicit / via message) | Resume | [ ] |
| A4 | Reset (with confirm) | Reset (with confirm) | [ ] |
| A5 | Interrupt / send message to running session | Interrupt + steer | [ ] |
| A6 | "Hunt knowledge" (extract reusable memory) | "Extract memory" (run the checkpoint on demand) | [ ] |
| A7 | Verified flag reveal + copy + "verified on platform" tag | Verified result / confirmed-finding reveal + copy | [ ] |
| Q1 | Operator chat input (contextual placeholder, disabled states) | Same | [ ] |
| Q2 | Quick-prompt buttons (Summarize / Find blocker / Review evidence / Human handoff / AI handoff) | Same set + bug-bounty prompts (see extras) | [ ] |
| Q3 | Console toolbar: Focus chat, Copy log, Clear view, Jump to latest | Same | [ ] |

### Report / writeup panel (R)
| ID | oh-my-ctf feature | bb-huge equivalent | Status |
|---|---|---|---|
| R1 | Preview / Edit-source tabs | Same | [ ] |
| R2 | Markdown preview | Same | [ ] |
| R3 | Editor textarea + Save | Same | [ ] |
| R4 | Open reader view | Same | [ ] |
| R5 | External-evidence panel (read links) | Same (imported reports / references) | [ ] |

### CLI console parity (CLI) — from `omc`
| ID | oh-my-ctf `omc` feature | bb-huge `bb` equivalent | Status |
|---|---|---|---|
| CLI1 | `omc status` (whole operation) | `bb status` | [ ] |
| CLI2 | `omc events list` | `bb programs list` | [ ] |
| CLI3 | `omc cases list --event --status` | `bb work list --program --status` | [ ] |
| CLI4 | `omc cases start --dry-run` then start | `bb hunt start --program (--dry-run)` | [ ] |
| CLI5 | `omc activity --follow` (Ctrl-C stops watching, not the solver) | `bb activity --program --follow` | [ ] |
| CLI6 | Answer questions from CLI | `bb inbox` answer | [ ] |
| CLI7 | Human + JSON output, `OMC_WEB_URL` env | Human + `--json`, `BB_HUGE_URL` env | [ ] |
| CLI8 | Line-oriented interactive case console | `bb` interactive console (compose detail + follow + steer) | [ ] |

---

## BEYOND oh-my-ctf — bug-bounty-native extras (each must ship)
| ID | Extra | Why it beats the CTF console |
|---|---|---|
| X1 | **Pipeline board** in the rail: live Observation→Hypothesis→Finding counts + the promotion a turn just made | CTF has flags; bb-huge has a signal pipeline — show it |
| X2 | **Priority queue view**: the `hot/warm/cold` Observations with rationale, click to focus | Surfaces the new priority signal (the design's core gap) |
| X3 | **Scope-guard indicator**: shows the active `scope.yaml`; flags/should-never-happen if a tool targets out-of-scope | Safety made visible; a CTF has no scope |
| X4 | **Platform submit panel**: dedup check → operator-approve → publish (HackerOne / bugbounty.sa via `bbsa`) **or** Save local draft; `bbsa push` disabled unless `BBSA_ALLOW_PUSH=1`+`--agree` | The whole point of bug bounty; gated by design |
| X5 | **Identity/session panel**: which accounts (attacker/victim/admin) + session status, gated by `self_registration_allowed` | Auth hunting is native here, absent in CTF |
| X6 | **Multi-program switcher + fleet view**: several programs' workers at a glance (running/blocked/cost) | Operators run many programs; one CTF case at a time in oh-my-ctf |
| X7 | **Goal-stack panel**: the program's long-term goal + the live short-term checklist item being worked | Makes the autonomy brain visible/steerable |
| X8 | **Severity/CVSS + reward context** on findings; expected-payout hint | Bounty economics, irrelevant to CTF |
| X9 | **Bug-bounty quick prompts**: "Chain this for impact", "Draft the report", "Check for duplicates", "Minimize the PoC" (add to Q2) | Domain-specific steering |
| X10 | **Diff/HTTP-pair viewer** for evidence (request/response, before/after) | Bug-bounty evidence is HTTP pairs, not files |
| X11 | **Operator approval queue**: pending external actions requiring a click, front and center | Enforces the operator gate as a first-class surface |
| X12 | **Accessibility + light/dark + keyboard nav** to the design-system standard | dual-audience/a11y bar from doc 14 |

## Anti-forget checklist (run before calling the console done)
Open `oh-my-ctf/web/static/chat.js` + `challenge.html` side by side with the running bb-huge console
and confirm **every** message type, meter, control, toolbar action, and CLI command above has a
working equivalent. Any row still `[ ]` = not done. Then confirm X1–X12 each demo. This comparison is
mandatory (the operator asked for 100% coverage + better) — record the side-by-side result in
`short-term-goals.md`.

## Implementation notes (ponytail)
- Reuse bb-huge's existing templates/static and the `activity`/`inbox` surfaces before adding new
  ones. Prefer the transport already viable (SSE if it covers replay+reconnect; WebSocket if bidi
  steering needs it) — don't add a framework.
- The console is Phase 3; it depends on Phase 2 (ordered replayable activity). Don't build the UI
  before the event stream exists, or you'll fake data and rebuild.
- Owners: `ux-web-architect` (web), `ux-cli-architect` (CLI), `ux-lead` (design system + the parity
  review), `dev-lifecycle-architect` (the activity/control backend).
