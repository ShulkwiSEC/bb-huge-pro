# Webhook OOB evidence

When using `bb_create_webhook`, `bb_generate_oob_payloads`, or related callback
tools, load the `webhook-oob` skill; providers without synced skills read
`.opencode/skills/webhook-oob/SKILL.md`. Keep endpoints program-scoped, use a unique
correlation identifier per tested input, and preserve useful full callback
details as an artifact before cleanup. A callback proves endpoint reachability;
promote it to a finding only when the reproducible attack path demonstrates
impact.
