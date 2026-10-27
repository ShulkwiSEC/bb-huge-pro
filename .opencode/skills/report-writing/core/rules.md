# Core rules — report writing

Choose the structure that makes this finding easiest for a stranger to understand and reproduce. Headings, order, narrative shape, and Markdown devices are authoring decisions, not lifecycle gates.

## Required information

- Explain the affected feature, its users, handled data, and authentication or role boundary.
- Identify the exact affected asset, component, endpoint, parameter, function, or contract supported by the evidence.
- State the demonstrated attacker capability and consequence without inflating untested scope.
- Give prerequisites and a clean-state reproduction using exact requests, actions, payloads, controls, and observed output as applicable.
- Include the profile-native decisive artifact and visual evidence required by the program.
- Justify severity with the platform's taxonomy and evidence-backed metrics when severity is requested.
- Give a root-cause remediation and a practical way to verify it when the root cause is known.

These facts may appear in prose, lists, tables, tabs, diagrams, code blocks, or another clear form. No fact has a mandatory heading or position unless the target platform's real parser or form requires one.

## Clear titles

A useful title lets a triager distinguish the report during routing and duplicate review. Name the weakness, affected surface, and demonstrated impact in natural language. Prefer specificity over a fixed formula.

## Rejection resistance

Before finalizing, make sure a new triager can answer: what the feature does, what boundary failed, how to reproduce it, what the evidence proves, why the impact matters, and what remains uncertain. Add only the missing information; do not add ceremonial sections.
