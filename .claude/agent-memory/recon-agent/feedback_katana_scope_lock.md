---
name: feedback-katana-scope-lock
description: katana's default crawl-scope is root-domain, not exact host — dangerous on single-host no-wildcard programs
metadata:
  type: feedback
---

On a program where only one exact host is in scope and no subdomain wildcard is
granted, do not run `katana -u <host> -jc ...` without an explicit scope flag.
katana's default field-scope is `rdn` (root domain), so it will actively crawl
and fetch pages on sibling subdomains that share the same root domain (e.g.
crawling `coderhub.tuwaiq.edu.sa` also issued live GETs to `tuwaiq.edu.sa` and
`assessment.tuwaiq.edu.sa` marketing pages) — a real scope-boundary violation
even though the requests were passive/unauthenticated GETs with no impact.

**Why:** Caught mid-task on [[project_coderhub_recon]]: katana followed
extracted absolute URLs from crawled HTML/JS into other `*.tuwaiq.edu.sa`
hosts because they matched the root-domain scope heuristic, not because I told
it to. Self-caught by filtering katana's output by exact host afterward and
comparing counts (185 of 205 discovered URLs were offsite).

**How to apply:** On any single-exact-host, no-wildcard program, pass
`-fs fqdn` (or equivalent exact-host scope flag for the tool in use) to lock
crawling to the literal authorized host, never rely on the default root-domain
scope. If a crawl already ran too broadly, stop it, filter results to the
authorized host only, and disclose the over-broad requests in the handoff
rather than silently dropping them. Prefer passive-only sources (gau,
waybackurls — archive APIs, no live request to the target at all) over active
crawling when a program's scope is a single host with related sibling
subdomains that are explicitly out of scope.
