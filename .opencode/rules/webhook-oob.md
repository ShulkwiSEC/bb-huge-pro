# Webhook OOB evidence

Load `.opencode/skills/webhook-oob/SKILL.md` before any `bb_create_webhook`,
`bb_generate_oob_payloads`, or `bb_refresh_webhook` call.

**Always set a descriptive label** — `label` must name the parameter and vuln
class being tested (e.g. `"avatar-url ssrf"`). Unlabeled webhooks are useless
in the UI.

**One webhook per bounded hypothesis.** Purpose must be one of: `ssrf`, `xss`,
`xxe`, `canary`, `email`, `general`.

A callback proves reachability to your endpoint — not impact. Promote to a
finding only after the full attack chain and impact are demonstrated with
evidence.
