---
name: gumgom-workflow
description: Create, review, and execute Gumgom workflows with validated DAGs, durable handoffs, resumable runs, initialized program workspaces, Burp synchronization, and target-safe artifacts.
---

# Gumgom workflow authoring and execution

Use this skill when creating or editing `memory/workflows/*.json`, loading a
preset into the canvas, or diagnosing a workflow that used the wrong target,
repeated discovery, lost handoffs, or failed to appear in the UI.

## Authoring contract

1. Start every workflow with exactly one `entrypoint` node unless the workflow
   is explicitly a standalone specialist. The entrypoint consumes the supplied
   target and initialized `memory/targets/<host>/` workspace; it owns Burp
   reconciliation and discovery.
2. Use `{target}` in descriptions, instructions, and handoffs. Never bake a
   hostname, URL, port, cookie, credential, or environment-specific path into
   a reusable workflow. Gumgom substitutes `{target}`, `$TARGET`, and
   `${TARGET}` at load time.
3. Give every node a unique `id`, a valid installed `agent`, non-empty
   `instructions`, and a bounded `handoff`. `depends_on` must name existing
   nodes and form an acyclic graph.
4. Pass data through stable IDs and workspace paths, not full HTTP bodies.
   Downstream nodes should say what to read and what not to repeat.
5. Keep independent specialists parallel after the entrypoint. Put synthesis
   after all required specialists; put validation after synthesis.

## Minimal shape

```json
{
  "name": "example-focused",
  "description": "Evidence-first workflow for {target}.",
  "type": "specialist",
  "nodes": [
    {"id":"entrypoint","agent":"entrypoint","instructions":"Load the initialized workspace for {target}; reconcile Burp once and hand off stable IDs.","handoff":"Return target, workspace paths, endpoint/exchange IDs, coverage gaps, and next actions. Never include secrets or full bodies.","depends_on":[]},
    {"id":"specialist","agent":"sqli-hunter","instructions":"Use entrypoint IDs from the workspace; test only the mapped high-signal parameters for {target}.","handoff":"Return tested IDs, observations, evidence paths, and uncertainty.","depends_on":["entrypoint"]}
  ]
}
```

## Review checklist

- Load with `workflows.load_workflow(name, target)` and run validation before
  execution.
- Confirm the first node is `entrypoint`, all placeholders resolve, and no
  instruction still names a fixture or previous target.
- Confirm the target program exists before agents run and that the Burp map is
  available in `system.json`.
- Confirm handoffs are bounded, evidence-backed, and secret-free.
- Reject duplicate discovery instructions in downstream nodes.
- Verify the preset appears through `/api/workflows` and can be rendered by the
  canvas.

The entry-point node has no upstream handoff. It establishes the target, run context, map, and shared artifact. Downstream nodes receive bounded parent summaries and stable artifact/evidence IDs; they keep their own agent identity and instructions.

For `classic`, entrypoint maps once, specialists narrow and test their own surface, report-writer synthesizes evidence, and report-validator reproduces decisive claims. Do not repeat discovery or paste whole traffic between nodes.

Every handoff should include target, endpoint IDs, exchange IDs, identity aliases, tested cases, observations, evidence/artifact paths, next actions, and uncertainty. Keep secrets out of all durable JSON, console output, and reports.

Runs are durable: stop pauses active sessions, resume continues them, and Run History restores the workflow snapshot, node state, console events, artifacts, and last handoff.
