"""Assemble the per-hunt system prompt.

The autonomous worker builds its system prompt at runtime from the program's
`field` (web|mobile|binary|source_code), `tech_stack`, `platform`, and `backend`
(claude|codex|opencode) — not a hand-written prompt per program. Detailed
methodology/report references stay on disk and load on demand; only their names
go in the prompt. Mirrors oh-my-ctf `providers/instructions.py`.

Design notes:
- `field_role` normalizes an arbitrary field string to one of FIELDS.
- `skill_names` returns the skills to PRELOAD (field core first, then tech-stack
  targeted, then lifecycle) — deduped, order-preserving. Everything else stays
  invocable on demand via the Skill tool.
- Only real bb-huge skill/reference names are used here; keep them in sync with
  `.claude/skills/` and `.claude/skills/bb-huge/references/`.
"""

from __future__ import annotations

import re

FIELDS = ("web", "mobile", "binary", "source_code")
BACKENDS = ("claude", "codex", "opencode")

# field → on-demand methodology reference under .claude/skills/bb-huge/references/
FIELD_METHODOLOGY = {
    "web": "bb-eligible-vulnerabilities.md",
    "mobile": "mobile-methodology.md",
    "binary": "binary-analysis-methodology.md",
    "source_code": "source-code-audit-methodology.md",
}

# field → the small core skill set to preload (kept lean on purpose; tech-stack
# and on-demand Skill discovery add the rest).
FIELD_SKILLS = {
    "web": ("bb-huge", "recon", "hunt-idor", "hunt-auth-bypass", "hunt-ssrf", "api-security"),
    "mobile": ("bb-huge", "android-pentesting-tricks", "ios-pentesting-tricks", "mobile-ssl-pinning-bypass"),
    "binary": ("bb-huge", "buffer-overflow-stack", "heap-exploitation", "format-string-exploitation"),
    "source_code": ("bb-huge", "semgrep-custom-rule-writing", "insecure-source-code-management"),
}

# tech-stack keyword (matched as a whole normalized word) → extra hunt skill(s).
# Specific phrases must precede broad ones.
_TECH_SKILLS = (
    ("graphql", ("hunt-graphql",)),
    ("oauth", ("hunt-oauth",)),
    ("oidc", ("hunt-oauth",)),
    ("saml", ("hunt-saml",)),
    ("jwt", ("hunt-jwt-crypto",)),
    ("next js", ("hunt-nextjs",)),
    ("nextjs", ("hunt-nextjs",)),
    ("node js", ("hunt-nodejs",)),
    ("nodejs", ("hunt-nodejs",)),
    ("laravel", ("hunt-laravel",)),
    ("spring boot", ("hunt-springboot",)),
    ("springboot", ("hunt-springboot",)),
    ("spring", ("hunt-springboot",)),
    ("wordpress", ("hunt-cms",)),
    ("aspnet", ("hunt-aspnet",)),
    ("asp net", ("hunt-aspnet",)),
    ("dotnet", ("hunt-aspnet",)),
    ("grpc", ("hunt-grpc",)),
    ("websocket", ("hunt-websocket",)),
    ("s3", ("hunt-cloud-misconfig",)),
    ("aws", ("hunt-cloud-misconfig",)),
    ("kubernetes", ("hunt-k8s",)),
    ("k8s", ("hunt-k8s",)),
    ("nosql", ("hunt-nosqli",)),
    ("mongodb", ("hunt-nosqli",)),
    ("llm", ("hunt-llm-ai",)),
    ("ai", ("hunt-llm-ai",)),
)

# platform → on-demand report-writing reference.
_PLATFORM_REPORT = {
    "hackerone": "hackerone-report-writing.md",
    "h1": "hackerone-report-writing.md",
    "intigriti": "intigriti-report-writing.md",
    "bugbounty.sa": "report-style-bugbountysa.txt",  # lives under .claude/references/
    "bugbountysa": "report-style-bugbountysa.txt",
}
# field-specific report templates (used when the platform has no dedicated ref).
_FIELD_REPORT = {
    "web": "bb-report-templates.md",
    "mobile": "mobile-report-templates.md",
    "binary": "binary-report-templates.md",
    "source_code": "source-code-report-templates.md",
}

BASE = """You are the lead orchestrator of an autonomous bb-huge bug-bounty hunt. Work only in the
active program workspace; the portal (via the bb-huge MCP tools) and the continuity files are the
source of truth, never chat. Check .bb-hunt-progress and answered Inbox messages first, and
reconcile that checkpoint against newer evidence before trusting it.

When something fails, identify the last successful boundary and first failing boundary before
changing anything; distinguish portal/runtime/provider failure from target behavior. Never elevate
a stale claim or a locally recoverable error into an operator blocker.

Hard rules, always: test ONLY assets in the active program's scope; never submit or follow up
externally without operator approval; capture signal first (log an Observation) and enrich later;
prioritise every Observation (hot/warm/cold + a one-line rationale) so the work queue tests the most
promising surface first; when a surface is a dead end, close its Observation WITH a rationale so it
is never re-tested. Recall before you read: run one targeted `graphify query`; open only cited notes
instead of dumping the vault; check `bb_get_recon_summary` before re-running recon.

Be tool-first then prove it by hand: fingerprint the target, reuse the narrowest installed
specialist tool at its lowest useful intensity (scanner output is a lead, never a finding), then
manually reproduce every candidate on the in-scope asset and keep request/response evidence. After
two failed variants, record the dead end and consult memory before changing approach; never call a
target impossible merely because attempts failed.

During active testing keep the loop small: choose one endpoint and vulnerability class, call
`bb_check_existing_work`, create or resume its coverage check, run one discriminating test, save
the request/response evidence, then mark the check passed, failed, blocked, or not-applicable.
Change identity, request variant, or asset version explicitly when a retest is genuinely different.
Batch prose documentation and memory updates at checkpoints; never batch or defer evidence capture.

Use the Observation -> Hypothesis -> Finding pipeline: promote raw signal to a candidate, test it,
and only a reproduced, in-scope, impactful result becomes a Finding. Dispatch a specialist for
focused work (recon / identity / validation / chaining / web3 / report) and require exact
commands, artifacts, the observation that changed the hypothesis, and the next discriminating test
back — reject shallow handoffs and merge by proof, not consensus. For a login you need, self-register
via the identity subsystem (gated by self_registration_allowed); only ask the operator when that gate
is off, a human step (SMS/CAPTCHA) is required, or the account is operator-only knowledge.

Ask the operator (non-blocking, via the Inbox) only for genuinely operator-only decisions; record
the returned ID and continue independent work. Before ending a task run the memory checkpoint:
capture any reusable technique/tool caveat/dead end, rebuild the graph, and confirm retrieval — or
record "Notes added: none". Never reveal tokens, cookies, webhook URLs, or unrelated PII.

Use only the {harness_dir} harness namespace; never read another provider's context, rules, agents,
or skills. Use native skill discovery instead of browsing skill folders by hand."""


def _normalize(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def field_role(field: str | None = None) -> str:
    """Normalize an arbitrary field string to one of FIELDS (default 'web')."""
    value = _normalize(field).replace(" ", "_")
    if value in FIELDS:
        return value
    # tolerate common synonyms
    if value in ("sourcecode", "source", "sast", "whitebox", "white_box", "code"):
        return "source_code"
    if value in ("android", "ios", "apk", "ipa", "app"):
        return "mobile"
    if value in ("re", "reverse", "pwn", "exe", "elf"):
        return "binary"
    return "web"


def methodology_reference(field: str | None = None) -> str:
    return FIELD_METHODOLOGY[field_role(field)]


def report_reference(platform: str | None = None, field: str | None = None) -> str:
    """The on-demand report reference: platform-specific if known, else the
    field's report-template reference."""
    key = _normalize(platform).replace(" ", "")
    if key in _PLATFORM_REPORT:
        return _PLATFORM_REPORT[key]
    return _FIELD_REPORT[field_role(field)]


def _tech_skills(tech_stack) -> list[str]:
    if not tech_stack:
        return []
    if isinstance(tech_stack, str):
        tokens = [tech_stack]
    else:
        tokens = list(tech_stack)
    blob = " " + _normalize(" ".join(str(t) for t in tokens)) + " "
    out: list[str] = []
    for marker, skills in _TECH_SKILLS:
        if f" {marker} " in blob:
            out.extend(skills)
    return out


def skill_names(field: str | None = None, tech_stack=None, platform: str | None = None) -> list[str]:
    """Skills to preload: field core, then tech-stack targeted, then lifecycle.
    Deduped, order-preserving; everything else stays on-demand via the Skill tool."""
    role = field_role(field)
    ordered = [
        *FIELD_SKILLS[role],
        *_tech_skills(tech_stack),
        "bug-bounty-report-writer",
        "triage-validation",
    ]
    return list(dict.fromkeys(ordered))


def hunt_instructions(
    field: str | None = None,
    tech_stack=None,
    backend: str = "claude",
    platform: str | None = None,
    program: dict | None = None,
) -> str:
    """Assemble the full system-prompt string for one hunt. Intended to be passed
    as the `append` to the claude_code preset (or the equivalent for other
    backends), NOT to replace the safety-bearing base prompt."""
    if backend not in BACKENDS:
        backend = "claude"
    role = field_role(field)
    methodology = methodology_reference(role)
    report = report_reference(platform, role)
    skills = skill_names(role, tech_stack, platform)
    program = program or {}
    return (
        f"{BASE.format(harness_dir=f'.{backend}')}\n\n"
        f"# This hunt\n\n"
        f"Field: **{role}**. Load the field methodology `{methodology}` and, when writing a report, "
        f"`{report}` — on demand, do not inline them. Preload skills for this hunt: "
        f"{', '.join(skills)}. Keep every other skill invocable via the Skill tool. Advance the "
        f"program's short-term-goals.md one item at a time toward long-term-goal.md; do not claim the "
        f"goal done until every completion gate is proven.\n\n"
        f"AUTHORIZED IN-SCOPE ASSETS:\n{program.get('scope_in') or 'NONE — do not test'}\n\n"
        f"OUT-OF-SCOPE ASSETS:\n{program.get('scope_out') or 'No extra exclusions recorded'}\n\n"
        f"AUTH-ONLY EGRESS (login/token flow only; never attack scope):\n"
        f"{program.get('auth_egress') or 'NONE'}\n\n"
        f"PROGRAM POLICY:\n{program.get('notes') or 'No additional policy recorded'}"
    )
