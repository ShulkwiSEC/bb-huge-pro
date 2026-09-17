---
schema: 1
kind: repository
title: Domain-Driven Human-Agent Hybrid Script Repository
---

# Domain-Driven Human-Agent Hybrid Script Repository

## Purpose

Store each offensive-security method once, with executable scripts, a hunt guide,
and escalation playbooks that humans and agents can retrieve through the same
metadata and links. This extends the existing [[MEMORY|memory vault]]; it is not a
second knowledge base.

## Use cases

- Find reusable methods by technology (`java`, `node`, `aws`) or vulnerability
  (`idor`, `ssrf`, `deserialization`).
- Open the context and safety notes before running an exploit helper.
- Traverse related techniques, tools, evidence requirements, and escalation paths
  through Obsidian or Graphify.

## Required context

Use only on explicitly authorized, in-scope assets. Read the selected method's
`README.md`, especially `required_context`, `side_effects`, and `safe_by_default`,
before opening or executing its scripts.

## Phase 1 — architecture

The physical tree is capability-first: one directory per method. Technology and
vulnerability are multi-value facets in the method README, so an AWS SSRF method
does not need duplicate copies under both `aws/` and `ssrf/`.

```text
memory/snippets/
├── README.md
├── init-repo.sh
└── catalog/
    ├── README.md
    └── _template/
        ├── README.md
        ├── guides/
        │   └── README.md
        ├── playbooks/
        │   └── README.md
        └── scripts/
            └── README.md
```

Create a method by copying `catalog/_template/` to
`catalog/<method-slug>/`. Every directory requires a `README.md` with `Purpose`,
`Use cases`, and `Required context`; `init-repo.sh --check` enforces that invariant.

## Phase 2 — knowledge graph and documentation

The method README is the canonical record. Its YAML properties provide stable
filters; `[[wikilinks]]` connect existing notes in `memory/techniques/`,
`memory/playbooks/`, `memory/tools/`, and other methods. After a change, run
`memory/rebuild.sh`; Graphify extracts the Markdown and code into
`graphify-out/graph.json`.

Humans browse `memory/snippets/` as an Obsidian vault, filter properties, follow
links, and read guide/playbook Markdown before scripts. Agents start with a narrow
metadata-shaped query, open only cited method READMEs, validate required context,
then retrieve the smallest relevant artifact. Agents treat graph output as leads
to confirm against source files, never as authorization to execute.

Traversal order:

1. Technology known: `bb script retrieve <tech>`.
2. Vulnerability known: `bb script query <vulnerability>`.
3. Cross-domain method search: `bb graph retrieve-method "<question>"`.
4. Open cited `catalog/<method>/README.md`; check context and side effects.
5. Follow its guide/playbook links; execute a script only when scope permits.

## Phase 3 — automation and CLI integration

`app/workspaces.py::ensure_program_workspace()` already creates a relative
`memory` symlink in every `programs/<slug>/` workspace. Therefore this repository
is automatically mounted at `memory/snippets` without another link or copy; the
same relative paths work at repository root and inside every program workspace.

The `bb` CLI commands are read-only wrappers over the existing Graphify index:

```bash
bb script query idor
bb script retrieve aws --json
bb graph retrieve-method "server-side URL fetch with cloud metadata impact"
bb script rate aws-imds --like --reason "confirmed metadata reach safely"
bb script score aws-imds --json
```

Retrieval and score commands support `--json` and `--fields`; retrieval also
supports `--budget`. Ratings are stored through Graphify's local outcome memory:
`--like` maps to `useful`, `--dislike` maps to `dead_end`, and no model or portal
call is required. The SessionStart knowledge hook surfaces the current totals but
never rates automatically. Rebuild the graph after adding or changing a method so
retrieval includes it.

## Phase 4 — execution

Initialize or repair the baseline, validate directory documentation, then rebuild:

```bash
memory/snippets/init-repo.sh
memory/snippets/init-repo.sh --check
memory/rebuild.sh
```

The tree above is the complete baseline. Method directories are data, added only
when a real reusable method exists.
