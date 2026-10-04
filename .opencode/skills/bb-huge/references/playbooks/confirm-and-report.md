# Playbook: confirm-and-report

**Goal:** turn a positive hypothesis into a technically validated, minimally demonstrated,
submission-ready draft without letting report prose substitute for proof.

## Preconditions

A hypothesis has:
- in-scope target/action;
- reproducible positive signal;
- control + variant evidence;
- a stated violated security invariant;
- plausible attacker impact.

## Stages

1. **Validate** — apply `references/vulnerability-evaluation.md` and the current evaluation manifest.
   Resolve scope/policy, reproducibility, causal impact, and duplicate status.
2. **Minimize** — reproduce from a clean state with the smallest controlled action/data necessary.
   Remove noisy steps and unrelated output.
3. **Impact review** — distinguish demonstrated impact from theoretical escalation. Additional
   chaining is optional and only justified when it can be proven safely and is needed by the
   program to establish reportability/impact.
4. **Draft** — snapshot evidence with `bb_create_draft`, then write the platform-specific report
   using the matching report reference.
5. **Operator gate** — external submission/follow-up remains operator-controlled.

## Verdicts

- **promote/reportable** — evidence satisfies current evaluation + platform expectations;
- **stay hypothesis** — technically plausible but one named proof is missing;
- **close/downgrade** — claim was falsified, out of scope, duplicate, non-impactful under program
  rules, or unsupported by causal evidence.

Record the reason either way so later agents do not repeat the same ambiguity.

## Reporting rules

- one root cause/invariant violation per report unless the platform explicitly rewards a single
  proven chain as one issue;
- scanner output may be supporting evidence, never the report body;
- distinguish attacker prerequisites, demonstrated behavior, and inferred downstream risk;
- redact/minimize secrets and PII in prose while retaining the evidence references needed for the
  authorized program to verify;
- do not submit externally without operator approval.
