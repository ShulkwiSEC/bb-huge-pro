# Tooling — policy-gated offensive tooling (mechanical, fail-closed)

Real bug-bounty tooling is how coverage becomes fast: `httpx` fingerprints
hundreds of hosts, `nuclei` replays known-vulnerability shapes, `ffuf` maps
content, `nmap`/`naabu` enumerate services, `sqlmap` proves injection.
The bb-huge harness already ships all of these installed on the host, and the
deterministic recon pipeline (`app/pipelines/recon/`) already drives
`subfinder` + `gau`.

What this rule adds is the missing half: **the tooling must be gated by the
program's own rules, mechanically, before any run.** During the Ezviz hunt
every lane stayed on manual bounded curl, because the program forbids
automated scanners and high-volume tools — and no mechanism existed to say
which tools were still legal and at what rate. The answer is not "always use
the scanner"; it is "decide the tool from the policy, not from the agent's
mood".

## The three-layer contract

1. **Policy (`scripts/tool_policy.py`)** reads the program's own files
   (`Policy.txt`, `Out-of-Scope.txt`, `Rewards.txt`, `scope.yaml`) and returns
   a per-tool verdict: `ALLOW`, `ALLOW_WITH_LIMITS`, `DENY` — always with the
   sentence from the ruleset that decided it. Unknown tool class, unreadable
   policy, or an ambiguous rule ⇒ `DENY`. Fail closed, always.
2. **Profiles (`.opencode/skills/bb-huge/references/tools/profiles/*.json`)** hold the *safe* argv for each
   tool: the flags, the rate default, the thread default, the output parser,
   and the flags that are forbidden for that tool (recursive ffuf, `-A` nmap,
   `--os-shell` sqlmap). A lane never types an arbitrary command line.
3. **Runner (`scripts/toolrun.py`)** is the only path to a run: it verifies
   the policy verdict, checks every target against scope (wildcards +
   the program's out-of-scope text), verifies the binary exists, applies the
   rate/thread/time/output limits, runs the profile argv with no shell, and
   writes a `manifest.json` with the exact command, the policy quote, the
   scope result, the limits, and the normalized output. Reproducibility is a
   property of the run, not of the agent's memory.

## Rules a lane must not bend

- A `DENY` verdict is final for that program. If you believe the policy text
  was misread, say so to the lead with the exact sentence — do not re-run.
- Never escalate: no higher rate, no more threads, no longer budget, no
  extra flags. If the tool is too slow at the permitted rate, that is a
  finding about the method, not a reason to push harder.
- Never run a tool outside `.opencode/skills/bb-huge/references/tools/profiles/`. A tool with no profile
  has no safe argv; request one instead of improvising.
- The scope guard is not advisory. A target that fails the guard is not
  "probably fine" — it is refused, and the refusal is recorded.
- Tool output is **evidence**, not a finding. A `nuclei` hit is a lead until
  a human-readable reproduction and impact are established. Classify it with
  the usual verdict vocabulary (CONFIRMED / CONTROLLED NEGATIVE / BLOCKED).
- Disclose the tool, the version, and the exact command in the report body
  (or in the internal evidence record when the platform copy cannot carry
  it). A triager must be able to re-run what you ran.

## How a run is authorized

The dispatch brief (produced by `scripts/make_brief.py`) carries a
`## TOOL POLICY` section generated from `tool_policy.py`, so the authorization
and the rate ceiling travel with the lane. The runner re-checks both at run
time — a lane cannot drift from its brief, and a brief cannot be written
without the policy verdict in it.

## Related

- `recon/engine` and `app/pipelines/recon/` — the deterministic discovery
  pipeline (already tool-driven, checkpointed, resumable).
- `.opencode/oh-my-opencode-slim/tool-runner.md` — the role that owns
  tool-driven lanes end to end.
- `.opencode/rules/reporting.md` — what a tool run must look like when it
  reaches a report.
