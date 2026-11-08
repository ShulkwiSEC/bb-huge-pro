---
name: creative-markdown
description: Comprehensive reference guide for crafting creative, highly visual, and platform-adaptive Markdown reports rendered by bb-huge's document viewer, Writeup tab, and HTML exports.
---

# Creative Markdown — Authoring Guide for bb-huge

A high-impact bug bounty report is simultaneously a **technical argument**, an **executive briefing**, and an **actionable engineering fix plan**.

In **bb-huge**, reports are rendered inside a specialized documentation engine powered by Python-Markdown and `pymdown-extensions` (`app/reports.py`). It features a sticky auto-indexing Table of Contents (`.report-toc`), code block language labels with copy and wrap controls, client-side Mermaid rendering, custom tabs, high-contrast callouts, and lightbox image zoom.

This guide provides the complete palette of creative Markdown syntax, visual design patterns, and practical tips to turn findings into clear, compelling, and aesthetic security reports.

---

## 1. Dual-Renderer Philosophy & Portability

bb-huge's `report_path` file serves two audiences:
1. **Internal bb-huge Surfaces:** The operator dashboard, Writeup viewer, and standalone customer HTML export (`GET /findings/<id>/report.html`).
2. **External Bounty Platforms:** HackerOne, Bugcrowd, Bugbounty.sa, Intigriti, YesWeHack, and private client portals.

### The Portability Rule
Always craft your report so that:
- It **looks creative and visually structured in bb-huge**, leveraging diagrams, tabs, highlights, and callouts.
- It **degrades gracefully to clean, readable GitHub-Flavored Markdown (GFM)** when copied or submitted to external platforms that only support standard Markdown.

| Feature | bb-huge Rendering | External GFM Degradation |
| :--- | :--- | :--- |
| **GitHub Alerts** (`> [!WARNING]`) | Styled colored callout box with icon | Blockquote with bold header |
| **Comparison Tabs** (`/// tab \| Name`) | Interactive tabbed switcher | Clean sequential sections |
| **Mermaid Diagrams** (`mermaid`) | Interactive vector graphic diagram | Monospace code fence block |
| **Highlighted Code** (`{hl_lines="3"}`) | Line numbers + glowing highlight | Plain highlighted syntax block |
| **Collapsible Details** (`/// details`) | Interactive dropdown disclosure | Monospace or details section |
| **Figure Captions** (`/// caption`) | Centered italicized caption text | Italicized caption text |

---

## 2. Creative Visual Patterns & Syntax Showcase

### Pattern A: Visual Attack Flow & Architecture Diagrams (`mermaid`)
Never make a triager guess how data flows through a complex vulnerability chain. Provide a clear Mermaid sequence diagram or flowchart right after the summary.

#### Sequence Diagram (Multi-Party Exploitation Chain)
````markdown
```mermaid
sequenceDiagram
    autonumber
    actor Attacker
    participant Gateway as API Gateway / WAF
    participant Auth as Auth Service (:8081)
    participant Core as Core Tenant Service (:8082)
    participant DB as Production Database

    Attacker->>Gateway: POST /api/v2/tokens/impersonate (IDOR: victim_uid=1092)
    Note over Gateway: Missing scope check on internal endpoint
    Gateway->>Auth: Forward unauthenticated request
    Auth-->>Gateway: 200 OK + JWT (Role: super_admin)
    Gateway-->>Attacker: Leaks privileged Session JWT
    Attacker->>Core: GET /api/v2/tenants/export (Authorization: Bearer <minted>)
    Core->>DB: SELECT * FROM customers WHERE org_id = *
    DB-->>Core: 15,400 Customer PII records
    Core-->>Attacker: 200 OK (Full database dump)
```
````

#### Flowchart (Vulnerability Decision Tree / State Machine)
````markdown
```mermaid
flowchart LR
    A["Target Input<br/><code>redirect_uri</code>"] --> B{"Domain Regex<br/>Validation"}
    B -->|"Match Failure"| C["Reject 400 Bad Request"]
    B -->|"Partial Match (@evil.com)"| D["OAuth Token Minted"]
    D --> E["Token Leaked via Referer Header"]
    E --> F["Full Account Takeover (ATO)"]

    style A fill:#1c1c2b,stroke:#7c6af5,stroke-width:2px,color:#fff
    style D fill:#28182b,stroke:#ff8c38,stroke-width:2px,color:#fff
    style F fill:#3a1420,stroke:#ff4060,stroke-width:2px,color:#fff
```
````

> [!TIP]
> **Mermaid Best Practices for bb-huge:**
> - Keep node labels short and concise. Wrap strings containing special characters or punctuation in double quotes (`["Label (Code)"]`).
> - Use `autonumber` on sequence diagrams so triage conversations can reference specific steps (e.g., *"Notice in step 3 that the gateway skips validation"*).

---

### Pattern B: Interactive Comparison Tabs (`/// tab | Title`)
Avoid stacking massive blocks of HTTP requests and responses vertically. Use tab groups to display side-by-side states:
- **Request vs. Response**
- **Exploitation Payload vs. Negative Control (Baseline)**
- **cURL vs. Python PoC vs. Burp Suite**
- **Pre-Patch Vulnerable State vs. Post-Patch Mitigation**

````markdown
/// tab | Exploit Request (PoC)
```http {linenums="1" hl_lines="1 5"}
POST /api/v1/billing/invoices/export HTTP/1.1
Host: api.target.com
Authorization: Bearer eyJhbGciOi... (Standard User)
Content-Type: application/json

{"invoice_id": 99482, "format": "pdf"}
```
///

/// tab | Server Response (Data Leak)
```http {linenums="1" hl_lines="1 9"}
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Disposition: attachment; filename="invoice_victim_99482.pdf"
X-Tenant-ID: org_enterprise_9901

%PDF-1.4
%... [CONFIDENTIAL VICTIM INVOICE DATA EXFILTRATED]
```
///

/// tab | Negative Control (Tampered Token)
```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json

{"error": "invalid_signature", "message": "JWT signature verification failed"}
```
///
````

---

### Pattern C: High-Impact Visual Callouts (Admonitions)
Use callouts to highlight decisive security conclusions, root cause mechanics, and risk ratings. 

bb-huge supports both GitHub alert syntax (`> [!TYPE]`) and pymdown blocks (`/// type | Title`). **GitHub alerts are strongly recommended** because they render as rich colored cards in bb-huge AND render natively on GitHub, HackerOne, and modern Markdown viewports.

#### Supported Callout Types

```markdown
> [!NOTE]
> **Feature Purpose & Architecture:** The endpoint is intended for cross-tenant billing synchronization but lacks perimeter authentication.

> [!TIP]
> **Actionable Remediation:** Enforce row-level tenant authorization in `@PreAuthorize("hasPermission(#tenantId, 'WRITE')")` before executing the query.

> [!IMPORTANT]
> **Prerequisites & Testing Conditions:** This vulnerability requires an active low-privilege account and does not require administrative consent.

> [!WARNING]
> **Root Cause Analysis:** The JSON deserializer accepts arbitrary class types via polymorphic type handling (`@JsonTypeInfo(use = Id.CLASS)`), enabling unauthenticated Remote Code Execution.

> [!CAUTION]
> **Confirmed Impact Boundary:** Exploitation was strictly terminated after retrieving `uid=1001(app)` to prevent production disruption or data leakage.
```

---

### Pattern D: Code Fences with Line Numbers & Focal Highlighting
Don't dump 80 lines of code and expect the reader to find the single vulnerable parameter. Use `{linenums="1" hl_lines="..."}` to highlight the exact issue:

````markdown
```python {linenums="1" hl_lines="4 7"}
import requests

# 1. Fetch vulnerable session token
session = requests.post("https://api.target.com/v1/auth/guest").json()["session_token"]

# 2. Exploit BOLA by replacing tenant UUID without authorization
vuln_url = "https://api.target.com/v1/tenants/00000000-0000-0000-0000-000000000001/credentials"
response = requests.get(vuln_url, headers={"X-Session-Token": session})

print(f"Status: {response.status_code}")
print(response.json())
```
````

#### Always Tag the Language
bb-huge automatically renders a language badge, copy button, and wrap switch at the top of every tagged code block:
- `http` — Raw HTTP requests and responses
- `json` — API payloads and JSON responses
- `python` — Exploit PoC scripts
- `bash` / `shell` — cURL commands and terminal sessions
- `sql` — SQL injection payloads and queries
- `graphql` — GraphQL queries and mutations
- `javascript` / `typescript` — Node.js / Browser payloads
- `xml` / `yaml` — Configuration and markup exploits

---

### Pattern E: Collapsible Evidence Transcripts (`/// details`)
Keep the main report concise while preserving complete forensic proof. Collapsible sections are ideal for lengthy HTTP header lists, JWT token breakdowns, or terminal command transcripts:

````markdown
/// details | View Full Raw HTTP Response Headers & Body
    type: terminal

```http
HTTP/1.1 200 OK
Date: Wed, 08 Nov 2026 16:30:00 GMT
Server: nginx/1.24.0
Content-Type: application/json; charset=utf-8
Content-Length: 1420
Connection: keep-alive
X-Frame-Options: SAMEORIGIN
Strict-Transport-Security: max-age=31536000; includeSubDomains

{
  "status": "success",
  "data": {
    "organization": "Target Enterprise Corp",
    "stripe_customer_id": "cus_994827101",
    "api_keys": [
      {
        "id": "key_live_001928491823",
        "secret_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "created_at": 1700000000
      }
    ]
  }
}
```
///
````

---

### Pattern F: Figures, Media Proof & Captions (`/// caption`)
Real visual proof is mandatory for high-tier triage acceptance. Always caption the evidence:

```markdown
![Privileged data exfiltration via authenticated session hijack](https://yourimageshare.com/ib/example-poc.gif)

/// caption
Figure 1: Live execution of the exploit script demonstrating automated exfiltration of victim account tokens in under 1.2 seconds.
///
```

---

### Pattern G: Impact Matrices & Verification Checklists
Tables and task lists provide quick executive summaries that triagers and engineering managers can parse immediately.

#### Attack Impact Matrix
```markdown
| Dimension | Evaluated State | Concrete Demonstrable Result |
| :--- | :--- | :--- |
| **Confidentiality** | **High** | Full exfiltration of 15,000+ customer records and private API tokens |
| **Integrity** | **High** | Ability to modify account passwords and billing configurations |
| **Availability** | **None** | Attack vector does not crash or exhaust system resources |
| **Authentication** | **None** | Accessible from unauthenticated public internet |
| **User Interaction**| **None** | Completely zero-click; no victim cooperation required |
```

#### Deterministic Verification Checklist
```markdown
### Verification Checklist
- [x] Verified reproducibility from a clean browser session (Incognito/cURL)
- [x] Validated negative control (tampered signature returns expected `401 Unauthorized`)
- [x] Confirmed asset `api.target.com` is in-scope per program policy
- [x] Confirmed no sensitive PII was retained or modified during proof capture
```

---

### Pattern H: Mathematical & Derivation Proofs
Use `$inline$` or `$$display$$` math syntax when calculating entropy, race condition timing windows, or CVSS metric derivations:

```markdown
The likelihood of successful race condition exploitation within a $20\text{ms}$ database write window with $N=50$ concurrent worker threads is given by:

$$P(\text{collision}) = 1 - \left(1 - \frac{\Delta t}{T}\right)^N \approx 98.4\%$$
```

---

## 3. Creative Report Architecture: The 11-Section Master Blueprint

When drafting the final report file, synthesize the creative elements into a structured 11-section document. Each section should have visual variety:

```text
Section 1: Summary                       --> High-level takeaway + High-impact Callout
Section 2: Vulnerability Name            --> Descriptive Title & Classification
Section 3: Affected Asset/Host           --> Scope Badge Table + Endpoint URI
Section 4: Vulnerable Component          --> Architectural context & affected parameter
Section 5: Vulnerability Description     --> Mermaid Attack Flow Diagram + Technical Deep Dive
Section 6: Severity & Risk Rating        --> Impact Matrix Table + CVSS Vector breakdown
Section 7: CVE, CWE & Vulnerability Class--> Formal classification chips
Section 8: Impact of Vulnerability       --> Concrete business & technical consequences
Section 9: Steps to Reproduce            --> Numbered steps with highlighted code fences
Section 10: Proof of Concept (PoC)       --> Comparison Tabs (Req/Res) + Captioned GIF/Video
Section 11: Remediation & Mitigation     --> Code diff / Tip Callout + Actionable Patch
```

---

## 4. Tips & Tricks for the Report Writer

1. **Start with the Mermaid Diagram:** Triagers review dozens of reports daily. A clear sequence diagram or flowchart immediately communicates the attack path in 10 seconds.
2. **Never Show Un-highlighted Walls of Text:** Always tag code fences with the language (`http`, `json`, `bash`, `python`) and highlight decisive lines with `hl_lines`.
3. **Turn Request/Response Pairs into Tabs:** Do not force the reader to scroll past 60 lines of HTTP requests to reach the response. Group them into tabs.
4. **Use Details for Heavy Payloads:** Wrap 50-line JSON dumps, JWT structures, or terminal logs in `/// details` blocks. Keep the visible text punchy.
5. **Always Caption PoC Media:** An embedded GIF without context is confusing. Use `/// caption` to explain the exact timestamp and impact shown in the recording.
6. **Harmonize Callouts:** Use `> [!WARNING]` for critical root cause flaws, `> [!NOTE]` for prerequisites, and `> [!TIP]` for developer remediation.
7. **Ensure Complete Sanitization:** Never leave internal ticket IDs, debugging logs, agent scratchpads, or temporary file paths in the final report.
