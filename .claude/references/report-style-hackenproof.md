# HackenProof — requirements, not a template

Choose the report structure freely and map the result into the web dashboard's actual fields.

- Markdown supports emphasis, headings, quotes, lists, fenced code, links, and preview. Images can be pasted into the body; hosted Markdown images remain supported by bb-huge's image workflow.
- Select the exact in-scope target, vulnerability category, severity/CVSS, and a concrete title. HackenProof has no Informational preset.
- Put the explanatory narrative in Vulnerability Details and the exact URL/IP/port, prerequisites, requests, payloads, parameters, headers, and confirming behavior in Validation Steps. The internal order and headings inside either field remain the writer's choice.
- Justify severity from HackenProof's applicable web/mobile or Web3 taxonomy; do not reuse a web tier for a smart-contract finding.
- Attach at least one proof artifact. Maximum 5 files, 50 MB each; supported formats include common images/video, PDF, text/Markdown, archives, Solidity, Rust, and TypeScript.
- Reports are editable for 5 minutes after submission, then locked. Some programs impose reputation or fee gates that must be surfaced to the operator.
- Submission is web-dashboard-only and requires operator approval.
