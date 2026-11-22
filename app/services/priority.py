"""Promise-first ordering for the work-queue lists (observations, hypotheses,
findings) — the same "live/promising first, dead/closed last" scale that
asset_detail.promise_key already applies to hosts.

Each sort is a stable re-sort on top of the caller's own order_by (usually
*.updated_at.desc()), so within a tier the original recency order survives —
same trick asset_detail.sort_by_promise uses for the identifier tiebreaker.
"""

# Observation.status: "promoted" means it already became a hypothesis, "closed"
# means dismissed — neither needs more triage attention than "open"/"testing".
_OBS_ACTIVE_STATUSES = {"open", "testing"}
_OBS_PRIORITY_RANK = {"hot": 0, "warm": 1, "cold": 2}

# Hypothesis.status: "confirmed" is still a live lead (needs a report);
# "promoted" already became a finding; "rejected"/"duplicate" are dead ends.
_HYP_STATUS_RANK = {
    "open": 0, "testing": 0, "confirmed": 0,
    "promoted": 1,
    "rejected": 2, "duplicate": 2,
}

# Finding.status: everything still in the reporting pipeline outranks the
# terminal "this went nowhere" states.
_FINDING_DEAD_STATUSES = {"denied", "duplicate", "n/a"}

_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
_CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}


def observation_priority_key(obs) -> tuple:
    return (
        0 if obs.status in _OBS_ACTIVE_STATUSES else 1,
        _OBS_PRIORITY_RANK.get(obs.priority, 1),
    )


def hypothesis_priority_key(hyp) -> tuple:
    return (
        _HYP_STATUS_RANK.get(hyp.status, 1),
        _CONFIDENCE_RANK.get(hyp.confidence, 1),
    )


def finding_priority_key(finding) -> tuple:
    return (
        1 if finding.status in _FINDING_DEAD_STATUSES else 0,
        _SEVERITY_RANK.get(finding.severity, 2),
        _CONFIDENCE_RANK.get(finding.confidence, 1),
    )


def sort_observations(observations):
    return sorted(observations, key=observation_priority_key)


def sort_hypotheses(hypotheses):
    return sorted(hypotheses, key=hypothesis_priority_key)


def sort_findings(findings):
    return sorted(findings, key=finding_priority_key)


def demo() -> None:
    """ponytail: smallest runnable check — not a test suite."""
    from types import SimpleNamespace as NS

    obs = [
        NS(status="closed", priority="hot"),
        NS(status="open", priority="cold"),
        NS(status="open", priority="hot"),
    ]
    ranked = sort_observations(obs)
    assert [o.priority for o in ranked] == ["hot", "cold", "hot"]
    assert ranked[-1].status == "closed"

    hyps = [
        NS(status="rejected", confidence="high"),
        NS(status="open", confidence="low"),
        NS(status="confirmed", confidence="high"),
    ]
    ranked = sort_hypotheses(hyps)
    assert ranked[0].status == "confirmed"
    assert ranked[-1].status == "rejected"

    finds = [
        NS(status="denied", severity="critical", confidence="high"),
        NS(status="discovered", severity="low", confidence="medium"),
        NS(status="confirmed", severity="critical", confidence="high"),
    ]
    ranked = sort_findings(finds)
    assert ranked[0].status == "confirmed"
    assert ranked[-1].status == "denied"
    print("priority: ok")


if __name__ == "__main__":
    demo()
