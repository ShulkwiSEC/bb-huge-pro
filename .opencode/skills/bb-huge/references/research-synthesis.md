# Research synthesis used for the v3 redesign

This note records the design sources actually available during the redesign. It is intentionally
honest about provenance; it does not claim live web research that was unavailable in the session.

## Sources reviewed

- The complete uploaded `bb-huge` package, including its scripts, core docs, playbooks, context
  modules, report guidance, field methodologies, and bundled community-agent references.
- Bundled `pentest-ai-agents` references: bug-bounty, recon-advisor, web-hunter, bizlogic-hunter,
  API-security, exploit-chainer, and related agents.
- Bundled VoltAgent `penetration-tester` and `security-auditor` references.
- Installed Superpowers `using-superpowers`, `brainstorming`, `writing-plans`, and especially
  `writing-skills` guidance for trigger design, progressive disclosure, skill TDD, output contracts,
  context economy, and avoiding workflow summaries in frontmatter descriptions.

## Patterns retained

- explicit scope/permission checks before execution;
- progressive disclosure instead of preloading every methodology;
- structured evidence capture and reproducibility;
- tool output as a lead, not proof;
- business-logic state-machine thinking;
- authorization testing with controlled identities;
- specialist handoffs with narrow ownership;
- report quality gates after technical validation.

## Patterns changed

- “complete recon before testing” became thin-slice recon followed by early hypothesis testing;
- vulnerability-class checklist spraying became invariant/surface-driven routing;
- “take the higher severity until confirmed” became evidence-based provisional triage;
- missing external `.opencode/rules/*` files are no longer critical dependencies;
- “never stop until critical” style persistence was replaced with branch-level persistence that
  never expands scope or overrides program/platform rules;
- generic prompt packs became `hypothesis-recipes.md`, invoked inside the shared bb-huge lifecycle;
- sensitive-data discovery now follows data minimization: preserve enough evidence to prove impact,
  not bulk collection.

## Not included as researched source

The user supplied `https://github.com/mdpsec/bug-bounty-hunting-prompts`, but live web access was
not available in this session, so its current repository contents and any Twitter/Google material
were not fetched or represented as reviewed. The package is structured so those sources can later
be mapped into the existing recipe categories without creating parallel workflows.
