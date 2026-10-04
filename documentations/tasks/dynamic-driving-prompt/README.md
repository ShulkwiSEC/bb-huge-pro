# Interactive session driving

The useful part of the former dynamic-driving design is provider-neutral:
every fresh Claude, Codex, or OpenCode session should reconstruct the next best
action from durable portal and workspace state instead of relying on transcript
resume or an SDK loop.

The maintained checklist now lives at
[`interactive-session-resume.md`](../../../.claude/skills/bb-huge/references/interactive-session-resume.md)
so all three synchronized provider harnesses can load it directly.

The retained method is:

1. Load the program brief, scope, `PROGRESS.md`, unanswered Inbox items, and
   incomplete coverage.
2. Rank open observations by explicit priority and rationale.
3. Choose one concrete next action and record its owning portal ID.
4. Test, persist evidence and status, update `PROGRESS.md`, then repeat.
5. End when coverage is exhausted, the operator must decide, or policy/scope
   blocks further work.
