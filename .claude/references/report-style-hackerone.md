# HackerOne — requirements, not a template

Choose the report structure freely. This file preserves only HackerOne-specific submission requirements and renderer constraints.

- Markdown is supported. Fenced code, tables, strike/highlight, blockquotes, and reference links are available; raw HTML is sanitized and `<details>` is unreliable.
- Select the exact in-scope asset and required CWE. Use the program-selected CVSS version and justify every claimed metric from evidence.
- Keep one root-cause weakness per report. A chain may contain multiple demonstrated steps when they belong to that root cause.
- The body must make the feature boundary, affected surface, prerequisites, clean-state reproduction, decisive evidence, demonstrated impact, and remediation understandable. Their order and headings are the writer's choice.
- Attach screenshots/video through HackerOne and reference the attachment IDs; avoid pre-disclosure external links. Keep video concise.
- Design against `N/A`, Informative, Duplicate, and Needs More Information with concrete impact and reproducible evidence.
- External submission and follow-up require operator approval.
