---
schema_version: 1
pattern_id: pat_f00c37f520894f1b8e9005d36513b1d2
version: 1
name: Persistent user content reaches a privileged renderer
aliases: [stored content in admin console]
facets: [structural, behavioral, analytical]
status: active
maturity: experimental
tags: [content-flow, trust-boundary, privileged-ui]
signals:
  required: [content.user_controlled, sink.persistent, consumer.privileged]
  optional:
    - {id: render.html, weight: 2}
    - {id: role.internal_operator, weight: 1}
  negative: [render.text_only]
predicate:
  all:
    - {signal: content.user_controlled}
    - {signal: sink.persistent}
    - any:
        - {signal: render.html}
        - {edge: [object, rendered_by, interface]}
graph:
  nodes:
    - {key: actor, kind: actor, required: true}
    - {key: object, kind: object, required: true}
    - {key: privileged_interface, kind: interface, required: true}
    - {key: privileged_role, kind: role, required: false}
  edges:
    - {from: actor, relation: creates, to: object, required: true}
    - {from: object, relation: rendered_by, to: privileged_interface, required: true}
    - {from: privileged_interface, relation: used_by, to: privileged_role, required: false}
automation: agent_reasoning
required_capabilities: [passive_inspection]
provenance:
  - {kind: lesson, ref: patterns/patterns}
---

# Persistent user content reaches a privileged renderer

## Meaning

User-controlled content crosses a persistence boundary and is later rendered in a
more privileged context (a support, moderation, or admin console).

## Recognition

Confirm who controls the content, where it persists, how it renders, and which
role consumes it. A customer ticket → database → support dashboard → agent, and a
seller dispute → document store → moderation console → moderator, are two
instances of this one definition.

## Implications

Treat downstream security ideas as hypotheses. The structure alone is not proof of
stored XSS or of impact — it marks where privileged rendering of untrusted content
is worth investigating.

## Human links

[[techniques/evidence-collection]] · [[hunt-lifecycle]]
