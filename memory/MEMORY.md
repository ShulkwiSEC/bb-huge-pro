# bbhunt memory

This repository is the Obsidian vault and Graphify corpus. Start here, then
follow links instead of loading whole directories.

```bash
memory/rebuild.sh
graphify query "<question>" --graph graphify-out/graph.json
```

## Maps of content

- [[repo-architecture]] — portal, MCP, harness, workspaces, and source-of-truth boundaries
- [[operator-inbox]] — durable agent-to-operator questions, replies, and Discord boundary
- [[hunt-lifecycle]] — reusable end-to-end bug bounty workflow
- [[knowledge-capture]] — what belongs in the portal, workspace, or memory vault
- [[tool-playbooks]] — installed-tool selection and reusable usage knowledge
- [[platforms]] — platform-specific constraints and report formats
- [[techniques]] — reusable testing methods
- [[patterns]] — signals suggesting vulnerability classes or attack chains
- [[research]] — external research and durable conclusions
- [[decisions]] — architectural and operational decisions
- [[lessons]] — validated wins, failures, and corrections
- [[programs]] — private program-specific indexes

## Rules

- One note preserves one reusable idea, decision, or lesson.
- Link concepts with double-bracket wikilinks; use properties for stable metadata.
- Portal rows remain authoritative for assets, recon, evidence, and findings.
- Program workspaces remain authoritative for live hunt continuity.
- Never track credentials, sessions, private raw responses, or graph output.
