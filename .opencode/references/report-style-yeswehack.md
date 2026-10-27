# YesWeHack — requirements, not a template

Choose the report structure freely. Use the official `ywh:write`, `ywh:triage`, and `ywh:gotchas` skills as requirements and validation aids, not as a mandatory heading skeleton.

- The editor is Markdown-capable but does not publish a complete syntax table. Verify rendering and prefer the portable subset from the creative-Markdown guide.
- Keep the title under 100 characters and make the weakness, location, input vector, or demonstrated impact distinguishable.
- Select the exact in-scope asset and bug type/CWE in the form; do not repeat metadata in prose unless it helps comprehension.
- Score CVSS 3.1 Base metrics only and include the vector with evidence-backed reasons. Use the form's chaining feature for related reports.
- A manually verified PoC is mandatory; scanner-only reports and CVE claims without working proof do not qualify. Retest from a clean session and redact all PII.
- The body must stand alone with feature/security context, reproducible evidence, actual impact, and remediation, arranged however best serves the finding.
- External submission and follow-up require operator approval.
