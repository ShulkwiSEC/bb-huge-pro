# Memory / methodology module

Load after a technology/class becomes relevant or when the session produced reusable knowledge.
Memory is for avoiding repeated work, not for proving a vulnerability.

## Recall

Query narrowly by program + workflow + active hypothesis + dead ends. Preferred sources:
1. portal/program brief and targeted record search;
2. target-local memory notes if present;
3. Graphify only when installed and already indexed.

If Graphify is available, a targeted query is appropriate; if not, use `rg`, `jq`, or portal search
against the smallest relevant files. Never bulk-read entire histories “just in case.”

## Technology trigger

Only after a concrete stack/framework/CMS/server/client technology is observed, inspect the matching
technology notes for fingerprints, dead ends, effective techniques, defensive behavior, and false
positives. Leads still require verification on the current in-scope target.

## Vulnerability-class trigger

Once a falsifiable class-specific hypothesis exists:
1. load the closest installed class-specific skill/reference if available;
2. query ingested KB/memory for the exact mechanism/technology;
3. choose a technique that tests the hypothesis;
4. return to the normal control/variant evidence loop.

Strategy follows the hypothesis; payloads/tools follow the strategy.

## Reusable methods

If a script-library or method registry exists, search it before creating a new reusable helper.
Otherwise use the package references and installed tools. Verify prerequisites/side effects before
execution and keep secrets/PII/raw target data out of shared feedback.

## Capture

Persist only reusable novelty:
- target-specific dead end/falsification;
- stable fingerprint;
- effective technique under defined conditions;
- defensive behavior or false-positive pattern;
- one concise reason a method/tool did or did not work.

Store evidence references rather than copies of large outputs.

When the operator provides a scoped knowledge session, use `bb_knowledge_search` to retrieve
approved shared documents and authorized program evidence. Check the source revision and
freshness before citing a result.
