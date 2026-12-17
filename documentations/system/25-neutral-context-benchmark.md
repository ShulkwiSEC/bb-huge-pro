---
title: "Neutral OpenCode context acceptance"
tags:
  - Practice Lab
  - Evaluation
  - Harness
---

# Neutral OpenCode context acceptance

Run this check from the BB-HUGE repository with its Python environment active and OpenCode v2 installed. The benchmark resolves the reviewed Obsidian Markdown document from the approved snapshot. It checks the card revision and original source digest, then selects source lines from the published outline.

## Run the acceptance check

When a capable model and its configured credentials are available, set `MODEL` to its OpenCode `provider/model` ID. Then run the following command.

```sh
python3 scripts/knowledge-skills benchmark-neutral --accept --model "$MODEL" --configured-auth --runtime-label "$MODEL"
```

For an existing local OpenAI-compatible server, use `--model local/MODEL --local-url http://127.0.0.1:PORT/v1` in place of the model and authentication options. Include the model revision, server build, sampling settings, and cache setting in `--runtime-label`. The runner measures the reported token counts and uses the server's sampling and cache settings.

Each task gets separate archived OpenCode sessions for the full document and the bounded excerpt. The fixture disables the built-in skill tool and uses a two-step ceiling. The prompt contains only neutral documentation and benchmark questions. Acceptance requires all three answers and their supporting source lines to pass in both conditions. Both conditions must report input, output, and cache counts, and the progressive condition must use fewer total input tokens including cache reads and writes.

The command returns a single JSON document and writes the same document atomically under `${XDG_STATE_HOME:-$HOME/.local/state}/bb-huge/neutral-benchmarks`. It records start and finish times, the repository revision, runner digest, OpenCode version, model and fixture configuration, approved document revision, per-step counters, elapsed time, and independent answer and citation checks. Reports omit prompts, raw model responses, provider error bodies, and credentials. Missing usage appears as null in the aggregate. A provider error stops the remaining attempts.

## Diagnose an empty response

OpenCode v2.4.0 uses the last permitted step for a completion-only summary. With a one-step ceiling, OpenCode appended its step-limit notice as an assistant message on the first request. The local Qwen ChatML template treated it as an assistant continuation. The request sent no explicit stop sequence or sampling override, and the server stopped after one output token with no text event. OpenCode reported the same input and output counts as the model server.

The normal-turn control initially advertised the built-in skill tool despite the fixture permission rule. Qwen called that tool and reached the step-limit turn. Disabling the skill plugin in the fixture removed its schema from the outgoing request. A local control then returned the requested word on the first normal turn. This correction changes only the benchmark fixture. The two-step document benchmark still grades the model's generated answer and citation separately from its reported token usage.

The offline regression suite drives the installed OpenCode CLI against a loopback response fixture. Its counters are synthetic and test serialization, grading, and usage handling. Use a real model report to evaluate task quality and savings.

## Preview a visibility change

```sh
python3 scripts/knowledge-skills plan-neutral
```

The planner checks the candidate against the current approved revision, executable files, core skill list, and instruction references. It reports declared instruction files separately from request-level injection evidence. The preview contains a forward patch and a guarded inverse for the named neutral skill. It cannot apply either patch. Before a later rollout, verify the quality gate with a real model, compare the current configuration digest with the preview, and verify the effective policy in an isolated OpenCode fixture. If the configuration changes, regenerate the plan. Preserve the original approved source and its references.

## Check runtime access and task ownership

Use the authenticated Builder operator interfaces to locate an approved neutral source passage. CLI, MCP, and Portal return the same canonical document ID, snapshot revision, Builder source revision, and original line range. The Portal endpoint is `/settings/knowledge/graphrag-neutral-reference?query=...`. A rejected or expired Builder source returns unavailable even if the previous snapshot is on disk.

```sh
python3 .opencode/skills/bb-huge/scripts/bb.py knowledge locate-neutral 'How do I format an Obsidian callout?' --json
```

In an operator MCP session, call `bb_knowledge` with action `locate-neutral` and the same question. In a scoped session, `bb_knowledge_search` remains the only advertised BB-HUGE tool. A failed locator or scoped request uses the MCP error flag. Retrieval still requires the appropriate Portal credential.

Check task ownership from the local OpenCode database with the active session ID and the reported task ID. This command reads at most 50 recent records and prints counts and ownership categories. A task ID from a different parent in the same project is historical for this session. A missing or different-project ID is unavailable. Use the task in its original session, or create a new task from the current session. The diagnostic never edits or resumes tasks.

```sh
python3 scripts/opencode-session-diagnostics --session "$SESSION_ID" --task "$TASK_ID"
```

An OpenCode configuration entry and a successful plugin setup do not show which schemas the selected agent receives. The neutral runtime fixture checks the actual outgoing model request and the actual scoped MCP call through a loopback provider. Run it with the plugin, ownership, and citation checks inside an isolated network namespace. The test provider needs no model account.

```sh
uv run --offline --no-project --python .venv/bin/python3 --with pytest --with-requirements requirements.txt \
  unshare -Urn sh -c 'ip link set lo up && python3 -m pytest -q tests/test_opencode_neutral_runtime.py tests/test_opencode_knowledge_plugin.py tests/test_opencode_session_diagnostics.py tests/test_graphrag_builder.py -k "neutral or opencode or administrative"'
```
