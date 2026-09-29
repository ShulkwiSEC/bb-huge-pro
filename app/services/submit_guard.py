"""Submit guard — the fail-safe decision for taking a finding EXTERNAL.

bb-huge prepares submission-ready reports; it never submits on its own. Any path
that would publish to a platform must pass this guard, which fails closed: the
default outcome is "save locally", and external submission requires an explicit
operator approval. bugbounty.sa is additionally gated (irreversible: a filed
report can't be edited/withdrawn) — it needs BBSA_ALLOW_PUSH=1 in the environment
AND an explicit --agree, matching the bbsa CLI contract. See
documentations/rules/reporting.md and documentations/system/03-workflows.md (L4).

Pure functions, no Flask/DB — unit-testable. `decide_submission(...)` returns
(action, reason) where action is one of: save_local | submit | blocked.
"""

from __future__ import annotations

import os

_IRREVERSIBLE_PLATFORMS = {"bugbounty.sa", "bugbountysa"}


def _norm(v: str | None) -> str:
    return (v or "").strip().lower().replace(" ", "")


def bbsa_push_enabled() -> bool:
    """True only when the environment explicitly allows a bugbounty.sa push. Never
    persisted; must be set per-invocation by the operator."""
    return os.environ.get("BBSA_ALLOW_PUSH") == "1"


def decide_submission(
    platform: str | None,
    *,
    operator_approved: bool = False,
    agree: bool = False,
) -> tuple[str, str]:
    """Decide what may happen with a confirmed report. Fails closed to save_local.

    - No operator approval  -> save_local (never auto-submit).
    - Approved, ordinary platform -> submit.
    - Approved, irreversible platform (bugbounty.sa) -> submit only if push is
      enabled in the env AND --agree is passed; otherwise blocked with the reason.
    """
    if not operator_approved:
        return "save_local", "no operator approval — saved locally (external submission never automatic)"

    if _norm(platform) in _IRREVERSIBLE_PLATFORMS:
        if not bbsa_push_enabled():
            return "blocked", "bugbounty.sa is irreversible: set BBSA_ALLOW_PUSH=1 (never persisted) to enable push"
        if not agree:
            return "blocked", "bugbounty.sa is irreversible: pass --agree to confirm the one-way submission"
        return "submit", "operator-approved bugbounty.sa push (BBSA_ALLOW_PUSH=1 + agree)"

    return "submit", f"operator-approved submission to {platform or 'the platform'}"
