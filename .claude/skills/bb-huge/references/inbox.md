# bb-huge Inbox manual

## Purpose

Inbox preserves operator questions and replies across agent sessions. Messages
are classified by program, originating agent, status, type, and priority, and
may link to a finding. Optional Discord delivery mirrors new messages outbound;
answers are entered only in the bb-huge portal.

## Agent workflow

### Ask

```json
bb_ask_operator({
  "program_id": 7,
  "finding_id": 42,
  "agent": "report-writer",
  "kind": "review",
  "priority": "high",
  "subject": "Approve external submission for finding #42",
  "message": "The report passed reproduction and platform checks. Submission is the only blocked action.",
  "options": [
    {"label": "Approve", "description": "Allow submission of the current saved draft."},
    {"label": "Hold", "description": "Keep the finding confirmed but unsubmitted."}
  ],
  "recommended": "Approve"
})
```

Save the returned `id` in `PROGRESS.md`. The tool does not wait for a
reply; pause only the dependent branch.

If every independent branch is exhausted and the current provider turn should
remain attached, make one bounded wait:

```json
bb_wait_for_operator({"id": "<saved-id>", "timeout_seconds": 45})
```

An answered or dismissed record returns immediately and becomes the next tool
result in the active turn. A timeout preserves the pending record; update `PROGRESS.md` with the pending question, blocker, and next action. This is an MCP wait tool,
not a lifecycle hook, and it cannot inject into a session that already ended.

### Resume

```json
bb_list_inbox({"program_id": 7, "agent": "report-writer", "status": "answered"})
bb_get_inbox_message({"id": "<saved-id>"})
```

Apply the answer once, update `PROGRESS.md`, and continue. A dismissed request
does not grant authority.

## Operator workflow

Open `/inbox`, filter by program/agent/status/type/priority, expand a message,
then use a quick reply or write a custom answer. `/inbox/settings` enables or
disables Inbox delivery independently for each Discord webhook already managed
under `/settings`.

## Message types

- `question`: missing operator-only knowledge or a material choice.
- `blocker`: credentials, access, scope, or infrastructure prevents progress.
- `review`: operator judgment or approval is required.
- `notice`: important context needing acknowledgement; dismiss when consumed.

Use `normal` by default, `high` when work is blocked, and `urgent` only for a
time-sensitive safety or scope issue.
