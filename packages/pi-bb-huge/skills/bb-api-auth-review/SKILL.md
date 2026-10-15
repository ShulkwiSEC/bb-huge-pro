---
name: bb-api-auth-review
description: Review existing REST, GraphQL, session and authorization evidence from accounts owned by the researcher. Use to compare intended access boundaries, evaluate an IDOR/BOLA or authentication hypothesis, distinguish false positives and prepare a bounded verification brief.
---

# BB API and Auth Review
Build an explicit subject-object-action matrix from supplied observations: actor role, account ownership, resource ownership, intended permission, request context, expected outcome and observed outcome. Do not assume a status code alone proves access or impact.

Read the complete redacted request/response artifacts with `bb_evidence`, using pagination where needed. Distinguish session state, cache effects, public resources, shared tenants and client-only behavior. Record missing controls rather than filling them with assumptions. Do not use real third-party accounts or retrieve unrelated private data.

For OAuth/session observations, separate an exposed identifier, a token, a replayable credential and an actual boundary violation. Evaluate what is evidenced, not the severity associated with a technology name. Avoid interpreting frontend filters as server-side authorization.

Create a candidate only when the observed behavior plausibly crosses a documented boundary and relevant source artifacts exist. Attach the exact asset, root-cause hypothesis and boundary. Produce a reviewer brief describing controls and uncertainty; the worker does not execute requests. Any subsequent external verification remains a separate, operator-controlled activity.
