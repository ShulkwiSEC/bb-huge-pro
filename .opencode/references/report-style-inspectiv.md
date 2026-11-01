# Inspectiv — requirements, not a template

Choose the prose structure freely, then map the finished content into Inspectiv's real submission fields.

- Markdown is supported in report text. Required API fields are `title` and `program_uuid`; a complete submission also maps content into `description`, `details`, `steps_to_reproduce`, `remediation`, `references`, `vulnerable_location`, `domain`, and `vulnerability_types`.
- There is no severity field. Inspectiv and then the customer assign severity from demonstrated impact; an evidence-backed CVSS rationale may appear in `details` without pretending to set the badge.
- A working PoC with video, screenshots, and exploit code is required. The evidence must show the resulting attacker capability, not only the trigger.
- Keep one root cause per report. Recheck program scope and exclusions before handoff.
- Send `X-Inspectiv-Tester: <the oprator username eg. shulkwisec>` on every testing request and stay at or below 10 requests/second with no sustained burst over 10 seconds.
- Do not submit scanner output, denial of service, social engineering, or UI/UX issues as vulnerabilities. Stop when unrelated user data appears.
- External submission and follow-up require operator approval.
