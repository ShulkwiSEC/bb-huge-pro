# Memory / methodology module
Load only after a new technology is identified, a vulnerability class is selected, or the session is ending with reusable knowledge.

## Recall
At session start or resume, query narrowly:

```bash
graphify query "<program> <target/workflow> <current hypothesis> dead ends" --graph graphify-out/graph.json
```

Open only cited notes. Read `memory/programs/<slug>/` only for this target/workflow and skip recorded dead ends.

## Fingerprint trigger
Once a concrete stack/CMS/framework/server/WAF is identified, check only the relevant files under:

`memory/technologies/<tech>/{fingerprints,dead-ends,effective-techniques,defensive-behaviors,false-positives}.md`

Do not browse technology memory before the technology is observed.

## Methodology trigger
Once a vulnerability-class hypothesis exists, then and only then:
1. load the closest `hunt-<class>` or tech-specific skill;
2. load `.opencode/skills/bb-methodology/core/mindset.md` when that harness path is available;
3. query ingested KB corpora (`memory/kb/manifest.json` describes available sources) for concrete technique/payload notes;
4. use `graphify explain "<class> <tech>"` for linked prior knowledge.

Do not start with payload lists. Strategy follows the hypothesis; payloads follow the strategy.

## Shared script library
When a reusable method is needed, load the active provider's `script-library` skill and search before writing a new one:

```bash
bb script retrieve <technology>
bb script query <vulnerability>
bb graph retrieve-method "<need>"
```

Open the cited README and verify prerequisites/side effects. After actually trying a method, rate it once with a concise reason. Never put secrets, PII, tokens, or raw target data in feedback.

## Capture
Before yield/compaction, write only reusable novelty:
- target-specific dead end;
- false positive pattern;
- effective technique;
- defensive behavior;
- stable fingerprint.

Store cross-program technology knowledge under `memory/technologies/<tech>/`; program-private state under `memory/programs/<slug>/`. Then rebuild/query only if the memory system requires it. Do not write a note merely to prove that the memory step ran.
