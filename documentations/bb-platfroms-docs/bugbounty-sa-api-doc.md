# BugBounty SA API Reference

Reverse-engineered from the `bugbountysa` CLI (this repo) and the live
production SPA bundle at `https://bugbounty.sa/assets/index-*.js` + its lazy
chunks. Applies to `https://api.bugbounty.sa/api/`.

## Convention

- **Base URL:** `https://api.bugbounty.sa/api`
- **Auth:** `Authorization: Bearer <token>` header. Token is issued by `POST /api/login`. The CLI uses env var `ACCOUNT_TOKEN`.
- **Envelope:** reads return `{"data": ...}` (collections: `{"data": [...]}` or `{"items": [...]}`). Errors: `{"message": "..."}`.
- **401 response:** `{"message":"Client Errors: Unauthenticated"}`; unknown path: `404 {"message":"Client Errors: Not Found"}` (use 404 vs 401 to distinguish "route exists, needs auth" from "no route").
- **Guard:** mutations (`POST/PUT/PATCH/DELETE`) are rate-armed with a reCAPTCHA token sent as `recaptchaToken` in the JSON body.
- **Extra headers** the official web client always sends: `Accept`, `Content-Type`, `Accept-Language: <i18nextLng>`, `tz: <IANA timezone>`, `Authorization`.
- **Realtime:** socket at `SOCKET_URL` = `https://api.bugbounty.sa` for notification events.

> Not all methods below were observed in a single code path. `GET` is the
> client's default; the verbs listed for `<key>` are the observed overrides.

## Auth / Account

| Method | Path | Notes |
|---|---|---|
| POST  | `/login` | `{email, password, recaptchaToken}` → `{accessToken, twoFactorEnabled, ...}` |
| POST  | `/register` | |
| POST  | `/initiate-user` | |
| POST  | `/check-mobile` | |
| POST  | `/auth/logout` | |
| POST  | `/forgot-password` | |
| POST  | `/reset-password` | |
| GET   | `/reset-password?token=…&email=…` | |
| POST  | `/tokens/2fa/enable` / `/tokens/2fa/disable` / `/tokens/2fa/confirm` | 2FA setup |
| POST  | `/tokens/2fa/login` | 2FA code login (`confirmTwoFactorAuthCodeLogin`) |
| POST  | `/change-email` / `/verify-change-email` | email change + verify |
| POST  | `/change-mobile` / `/verify-change-mobile` | mobile change + verify |
| GET   | `/sessions`, `/loginActivity` | session history |

## Me (researcher)

| Method | Path | Notes |
|---|---|---|
| GET  | `/me` | current user |
| PUT/PATCH | `/me/profile`, `/me/iban`, `/me/avatar`, `/me/username`, `/me/contacts`, `/me/interests`, `/me/social-accounts` | update bits of self |
| PUT/PATCH | `/users/update-password`, `/users/toggle-email-notification` | |
| GET  | `/profile/{username}` | public profile |

## Programs (used by this repo)

| Method | Path | Notes |
|---|---|---|
| GET  | `/programs` | list → `{"data":[{program…}]}` |
| GET  | `/programs/{id}` | detail + scope → `{"data":{…}}` |
| POST | `/programs` | create |
| PUT  | `/programs/{id}` | update |
| DELETE | `/programs/{id}` | delete |
| GET  | `/programs/count` | |
| GET  | `/program-services/{id}` | |
| GET  | `/programs/{id}/operators` | |
| GET/POST/DELETE | `/programs/{id}/researchers` | add/remove researcher |
| POST | `/programs/{id}/change-requests` | request scope/policy change |
| PATCH| `/programs/{id}/change-request/{reqId}/status` | approve/reject change |
| PATCH| `/programs/{id}/activate` | activate program |
| PATCH| `/programs/{id}/deactivate` | deactivate |
| PUT  | `/programs/{id}/submit` | submit for publish |
| POST | `/programs/{id}/status` | `updateProgramStatus` (approve/reject) |

### `GET /programs` / `GET /programs/{id}` response schema

The CLI reads these fields from each program object (detail/`scope` has the
full object; list items carry at least `id`, `name`, `is_active`):

```jsonc
{
  "data": {
    "id": 1,
    "name": "Example Program",
    "is_active": true,                 // bool
    "type": "public",                  // "public" | other ("invite_only"?)
    "platform": { "id": 1, "name": "Web" },
    "start_date": "2025-02-25T00:00:00Z",   // ISO-8601 (Z suffix)
    "end_date": "2025-05-12T23:59:59Z",
    "policy": "long text…",
    "out_of_scope": "long text…",
    "domains": [ { "id": 5, "domain": "https://example.com/…" } ],
    "critical_range_from": 5238, "critical_range_to": 7000,
    "high_range_from":    2729, "high_range_to":     5082,
    "medium_range_from":   916, "medium_range_to":   2635,
    "low_range_from":      500, "low_range_to":      885
  }
}
```

## Reports

| Method | Path | Notes |
|---|---|---|
| POST | `/programs/{pid}/reports` | submit report |
| GET  | `/reports` | list (paginated/filtered) |
| GET  | `/reports?export=excel` | xlsx download |
| POST | `/reports/generatePdf` | pdf download |
| GET  | `/reports/stats/grouped` | dashboard stats |
| GET  | `/reports/duplicates` | possible-duplicate check |
| GET  | `/reports/recent-comments` | |
| GET  | `/reports/assignment` | assign triage list |
| GET  | `/reports/{idOrSlug}` | detail (client uses a slug via `reportSlug`) |
| PUT  | `/reports/{id}` | edit |
| PATCH| `/reports/{id}/status` | `updateReportStatus` |
| PATCH| `/reports/{id}/title` | `updateReportTitle` |
| POST | `/reports/{id}/evaluate` | CVSS score / evaluate |
| GET  | `/reports/{id}/comments`, `/reports/{id}/comments/thread` | comments |
| DELETE| `/comments/{id}` | delete comment |

### Report submission body (`POST /programs/{pid}/reports`)

JSON body observed in the SPA's report form:

```
title, domain, endpoint, type, parameter,
summary, poc, impact, remediation,
attachments: [<upload id>...], agreement1, agreement2, agreement3,
recaptchaToken
```

- `summary`/`poc`/`impact`/`remediation` are **rich text (Quill HTML)**, not
  Markdown or plain text, capped at **5000 chars of HTML each**. The editor's
  toolbar exposes h3/h4, bold/underline/strike (no italic), inline+block code,
  one-level ordered/bullet lists, blockquote, link, color, image. Anything
  outside that subset (tables, nested lists, h1/h2) will not round-trip.
- `domain` = scheme+host or bare IPv4; `endpoint` = a path; `parameter` =
  `[A-Za-z0-9_-]`; `type` = an exact name from a **fixed 228-entry taxonomy**
  hardcoded in the frontend (no endpoint serves it).
- `agreement1..3` are three required boolean acknowledgements.
- `recaptchaToken` is sent on every mutation; the `bbsa` CLI sends `null`
  (UNVERIFIED against a real submission — first suspect if a push 422s).
- Attachments/images upload separately via `POST /uploads`
  (multipart `file` + `type`), returning an id placed in `attachments`. Report
  attachments use `type=reports` (the SubmitReport dropzone's `uploadType`);
  `bug_reports` is a different bucket the report submit rejects. The dropzone's
  accept map is `{image/png:[.png], image/jpeg:[.jpeg,.jpg], application/pdf:[.pdf]}`
  with `maxFiles=5`; any other type 422s after upload
  ("must be a file of type: image/jpeg,image/png,application/pdf"). PoC scripts
  and text/JSON evidence therefore go inline in the body, not as attachments.

**Edit permission is role-gated.** `PUT /reports/{id}` and the `PATCH` status/
title routes are for admins/triagers; a **researcher cannot edit, withdraw, or
delete a report once submitted**. Submission is effectively irreversible.

The companion `bbsa` CLI (`/data/Work/bbsa`) wraps read access plus a
draft→push submission flow (Markdown→Quill-HTML conversion, local validation,
`BBSA_ALLOW_PUSH`-gated push). Prefer it over hand-crafting this request.

## Companies

| Method | Path | Notes |
|---|---|---|
| GET | `/companies` | list |
| GET | `/companies/{id}` | detail |
| PATCH | `/companies/{id}` | update |
| GET | `/leaderboard/company/{id}` | company leaderboard |
| GET | `/programs/count` | (admin) |

## Users (admin / program manager)

| Method | Path | Notes |
|---|---|---|
| GET  | `/users` | list |
| GET  | `/users/{id}` | detail |
| PATCH| `/users/{id}` | update profile (email/mobile/password/avatar) |
| PATCH| `/users/{id}/status` | suspend/activate |
| POST | `/users/{id}/promote`, `/users/{id}/demote` | manager role |
| PUT  | `/users/{id}/assignPrograms` | grant program access |
| PUT  | `/users/toggle-email-notification` | |

## Finance / Payments

| Method | Path | Notes |
|---|---|---|
| GET | `/wallet/balance`, `/wallet/totalSpent` | wallet |
| GET | `/bank-accounts` | IBAN list (also CRUD `/bank-accounts/{id}`) |
| GET | `/invoices`, `/invoices/stats`, `/invoices/researcher` | invoices |
| GET | `/invoices/{id}/details` | |
| POST| `/invoices/generatePdf` | pdf download |
| PATCH | `/invoices/{id}/markAsPaid` | |
| GET | `/invoices/bounty-stats` | |
| GET | `/invoices?export=excel` | xlsx download |
| GET | `/transactions`, `/transactions/stats` | |
| GET | `/transactions/orders/{id}` | detail |
| PUT | `/transactions/orders/{id}` | update (approve/reject/wait) |
| POST| `/transactions/orders/deposits` | create payment order / deposit |
| POST| `/transactions/generatePdf/{id}` | receipt pdf |

## Subscriptions / Packages

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/packages` | list / create |
| POST | `/packages/calculate` | price calc |
| GET  | `/packages/services` | |
| GET  | `/packages/{id}` | detail |
| PUT/DELETE | `/packages/{id}` | update / delete |
| PATCH | `/packages/{id}/archive`, `/packages/{id}/publish` | |
| PUT  | `/packages/assign/{id}` | assign package → company |
| PUT  | `/packages/sort-level` | reorder |
| GET  | `/subscriptions`, `/subscriptions/active`, `/subscriptions/subscribers` | |

## Notifications

| Method | Path | Notes |
|---|---|---|
| GET    | `/notifications` | list |
| PUT    | `/notifications/markAsRead/{id}` | mark one read |
| PUT    | `/notifications/markAllRead` | mark all read |
| DELETE | `/notifications/{id}` | delete |

## Invites

| Method | Path | Notes |
|---|---|---|
| POST   | `/invites` | invite member |
| GET    | `/invites/{id}` | details |
| DELETE | `/invites/{id}` | delete |
| GET    | `/invites/register` | accept invitation |

## Misc / reference (all GET)

`/platforms`, `/countries`, `/cities`, `/sectors`, `/interests`,
`/settings` (app settings), `/settings/blackhat/{id}`, `/activities`.
`POST /uploads` (multipart, S3-backed; body fields `file`, `type` where
`type ∈ {bug_reports, reports, tickets, comments, avatars, invoices, programs, reports_inline}`).

## Public (no auth) — verified live

- `GET /api/leaderboard` → `200`
  ```jsonc
  {
    "items": [ { "rank": 1, "company_researcher_points": 46460,
                 "username": "abdulrahman_albatel", "is_verified": true,
                 "avatar": "<signed OSS url>" } ],
    "current_researcher": null   // current user entry when authed
  }
  ```
  Fixed-size list (10 items); `page`/`limit` params ignored. No auth needed.

Everything else returns `401` without a token, except `/login` and
`/register` which are `POST`-only (a `GET` yields `405`).