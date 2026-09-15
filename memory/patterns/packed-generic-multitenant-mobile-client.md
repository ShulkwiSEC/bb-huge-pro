---
schema_version: 1
pattern_id: pat_5b78ef9cc6f144799e3a4a24fac2f612
version: 1
name: Packed generic multi-tenant mobile client with a per-tenant backend
aliases: [DexProtector generic WFO client, tenant-URL mobile app]
facets: [structural, behavioral]
status: active
maturity: experimental
tags: [mobile, packing, multi-tenant, static-analysis-dead-end]
signals:
  required: [platform.android, app.packed, backend.per_tenant]
  optional:
    - {id: packer.dexprotector, weight: 2}
    - {id: config.tenant_url_at_login, weight: 2}
    - {id: auth.oauth_custom_scheme, weight: 1}
  negative: [backend.compiled_constant]
predicate:
  all:
    - {signal: platform.android}
    - {signal: app.packed}
    - {signal: backend.per_tenant}
graph:
  nodes:
    - {key: operator, kind: actor, required: true}
    - {key: mobile_app, kind: component, required: true}
    - {key: tenant_backend, kind: service, required: true}
  edges:
    - {from: operator, relation: owns, to: tenant_backend, required: true}
    - {from: mobile_app, relation: calls, to: tenant_backend, required: true}
automation: agent_reasoning
required_capabilities: [static_analysis]
provenance:
  - {kind: lesson, ref: patterns/verint-cloud-wfo-mobile-client}
---

# Packed generic multi-tenant mobile client with a per-tenant backend

## Meaning

A vendor ships one generic mobile client that many tenants configure at login by
entering their own server URL. The in-scope backend is therefore a per-tenant
endpoint, never a compiled constant in the APK, and the app is often
runtime-packed so networking, auth, and endpoints are not statically recoverable.

## Recognition

Look for a login screen that asks for a "server URL" supplied by "your admin", an
Application class from a packer (e.g. `ProtectedMyApplication`), high-entropy
`assets.dat`/`ict.dat`, and no `lib/*.so`. Shared vendor infrastructure (a common
Firebase project across customers) is vendor infra, out of scope for a
single-tenant program, and unsafe to probe.

## Implications

If the in-scope tenant backend is unreachable, static analysis dead-ends and there
is no in-scope surface — do not manufacture findings. Real work needs a reachable
tenant/staging host plus a test account, then emulator + runtime unpack. The one
remaining static lead is an OAuth custom-scheme deep link where SSO lacks PKCE.

## Human links

[[mobile-methodology]] · [[patterns/verint-cloud-wfo-mobile-client]]
