# FAQ

**Is this legal?** The tool is for authorized testing. It reads the rules and skips what they forbid. You are responsible
for what you test.

**Will it submit reports for me?** No. It produces leads and drafts. A human promotes and submits.

**Isn't this more AI slop?** The design pushes the other way: evidence is required, detections need content proof, and
pipeline output never becomes a finding by itself.

**Does my data leave my machine?** bb-huge is self-hosted. Your agent provider sees what you send it; bb-huge adds no cloud.

**Which agents work?** Any that speak MCP. OpenCode has the deepest integration today.

**Which platforms?** HackerOne, Bugcrowd, Intigriti, YesWeHack, Inspectiv and Bugbounty.sa. Adding one is a
[documented runbook](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/system/17-adding-a-platform.md).

**Why are there so many skills and agents?** They are loaded on demand by a router, not all at once.

**Setup failed.** Run `bb doctor`, then see [Troubleshooting](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/system/12-troubleshooting.md). Still stuck?
Open a Discussion.

**How do I add a recon tool?** [CONTRIBUTING](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/CONTRIBUTING.md) has the exact steps.
