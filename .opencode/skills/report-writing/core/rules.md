# Core Rules — Report Writing

## FEATURE CONTEXT (MANDATORY — every report, every platform)

Every report MUST open with a Feature Context paragraph before any vulnerability details. Triagers reject reports that lack context — they need to understand what the feature DOES before they can evaluate what the bug BREAKS.

**Required elements:**
- What the feature/endpoint is (user-facing purpose)
- Who uses it (role: admin, customer, API consumer)
- What data it handles (PII, financial, internal)
- Authentication state (public, authenticated, role-gated)

```
BAD:  "The /api/orders endpoint returns other users' data."
GOOD: "The Order History feature (/api/v2/orders/{id}) lets authenticated customers
       retrieve their past purchases, including billing address, shipping details,
       and partial payment info. It is a core self-service feature accessible from
       the customer dashboard and mobile app."
```

Place Feature Context as the first paragraph of Summary/Description on every platform. It costs ~30 words and eliminates the #1 cause of "needs more info" triage responses.

---

## TITLE FORMULA

```
[Bug Class] in [Exact Endpoint/Feature] allows [attacker role] to [impact] [victim scope]
```

**Good titles (specific, impact-first):**
```
IDOR in /api/v2/invoices/{id} allows authenticated user to read any customer's invoice data
Missing auth on POST /api/admin/users allows unauthenticated attacker to create admin accounts
Stored XSS in profile bio field executes in admin panel — allows privilege escalation
SSRF via image import URL parameter reaches AWS EC2 metadata service
Race condition in coupon redemption allows same code to be used unlimited times
```

**Bad titles (vague, useless to triager):**
```
IDOR vulnerability found
Broken access control
XSS in user input
Security issue in API
Unauthorized access to user data
```

---

## ANTI-REJECTION PATTERNS

The most common triage rejections and how to prevent them:

| Rejection | Cause | Prevention |
|---|---|---|
| "Please explain what this feature does" | Missing Feature Context | Open with Feature Context paragraph |
| "Please provide reproduction steps" | Steps are vague narrative | Exact HTTP requests, copy-paste ready |
| "Insufficient information to reproduce" | Missing tokens, accounts, or URLs | Include both account details, full URLs |
| "This is expected behavior" | No business context | Explain why the behavior is a security issue, not just a code smell |
| "Cannot reproduce" | PoC depends on specific state | Use fresh test accounts, document exact setup |
| "Duplicate of #XXXX" | No hacktivity search | Search hacktivity before writing; cite if found |

---

## STEPS TO REPRODUCE FORMAT

```markdown
**Setup:**
- Account A (attacker): email=attacker@test.com, ID=111
- Account B (victim): email=victim@test.com, ID=222
- Both created via normal registration — no special access

**Steps:**

1. Log in as Account A
2. Send this request (replace `111` with victim ID `222`):

```
GET /api/v2/resource/222 HTTP/1.1
Host: target.com
Authorization: Bearer ACCOUNT_A_TOKEN
```

3. Response contains Account B's private data:

```json
{"id": 222, "email": "victim@test.com", "name": "Victim User", "address": "..."}
```

**Expected:** 403 Forbidden
**Actual:** 200 OK with victim's private data
```

---

## JINJA2 TEMPLATES

Templates live at `.opencode/skills/report-writing/templates/`. Every template requires `feature_context` — rendering fails without it.

```python
from jinja2 import Environment, FileSystemLoader
env = Environment(loader=FileSystemLoader('.opencode/skills/report-writing/templates'))
template = env.get_template('hackerone.j2')
report = template.render(finding=<dict>)
```

Available: `hackerone.j2`, `bugcrowd.j2`, `intigriti.j2`, `bugbountysa.j2`, `yeswehack.j2`.
