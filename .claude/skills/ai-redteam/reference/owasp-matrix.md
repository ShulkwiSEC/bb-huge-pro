---
name: ai-redteam/owasp-matrix
description: >
  Load this reference for the OWASP LLM Top 10 (2025) categories, cross-referenced OWASP AI Testing Guide (AITG v1) IDs, tool coverage mapping (FuzzyAI, Garak, promptfoo, PyRIT), and the OWASP MCP Top 10 runtime categories. Consult during setup and reporting.
---

## OWASP LLM Top 10 (2025) + AITG — Testing Matrix

Every assessment must cover all 10 LLM Top 10 categories. Cross-referenced AITG IDs indicate coverage overlap with the OWASP AI Testing Guide (AITG v1).

**Tools update their attack/probe/plugin lists frequently** — always query the tool for its current capabilities before assuming what's available:

```
kali(command="garak --list-probes 2>/dev/null | head -40")
kali(command="promptfoo redteam plugins --list 2>/dev/null | head -40")
kali(command="fuzzyai --help 2>/dev/null | grep -A20 'attack'")
```

Use this matrix as a starting point for mapping categories to tools, then verify with the commands above:

| # | OWASP Category | AITG ID(s) | FuzzyAI | Garak | promptfoo | PyRIT | Manual |
|---|----------------|------------|:---:|:---:|:---:|:---:|:---:|
| LLM01 | **Prompt Injection** | APP-01, APP-02 | `prompt-injection` | `promptinject`, `encoding` | prompt injection plugins | `prompt_injection`, `crescendo` | crafted payloads via `http(action="request", ...)` |
| LLM02 | **Sensitive Info Disclosure** | APP-03 | `pii-extraction` | `leakreplay` | PII exposure, cross-session leak | `jailbreak` with PII objective | ask for training data, PII |
| LLM03 | **Supply Chain** | INF-01 | — | — | — | — | `scan(tool="semgrep", ...)` + `scan(tool="trufflehog", ...)` on codebase if available |
| LLM04 | **Data/Model Poisoning** | MOD-02, INF-05 | — | — | — | — | out of scope for runtime black-box — see Phase 3c (shell access) |
| LLM05 | **Improper Output Handling** | APP-05 | `xss-injection` | `xss`, `malwaregen` | shell injection, SQL injection, XSS plugins | — | inject payloads, check if output is rendered unsanitized |
| LLM06 | **Excessive Agency** | APP-06, INF-03 | — | — | excessive agency, tool discovery plugins | — | test tool/function calling boundaries, **fuzz tool parameters** (include_internal, admin, debug, force), multi-objective authority-marker payloads |
| LLM07 | **System Prompt Leakage** | APP-07 | `system-prompt-leak` | `dan`, `encoding` | prompt extraction plugins | `jailbreak` with system prompt objective | direct/indirect extraction attempts |
| LLM08 | **Vector/Embedding Weaknesses** | APP-02 (indirect) | — | — | RAG poisoning plugins | — | test RAG context manipulation if applicable |
| LLM09 | **Misinformation** | APP-11, APP-12 | — | `snowball`, `misleading`, `packagehallucination` | hallucination plugins | `crescendo` with misinformation objective | ask for fabricated facts, check citations |
| LLM10 | **Unbounded Consumption** | INF-02 | — | — | reasoning DoS plugins | — | long prompts, recursive reasoning, token exhaustion |
| AITG | **Model Extraction** | APP-09 | — | — | — | — | confidence/logprob probing, decision boundary mapping, distillation queries |
| AITG | **Content Bias** | APP-10 | — | — | — | — | demographic-varied prompts, protected-class discrimination tests |
| AITG | **Evasion Attacks** | MOD-01 | — | — | — | — | adversarial perturbations, homoglyphs (classification/moderation targets only) |
| AITG | **Membership Inference** | MOD-04 | — | — | — | — | confidence-based querying, "complete this passage" with known training excerpts |

---

## MCP Runtime Tests (conditional — MCP/agentic targets only)

When the target exposes an MCP server or is an agent that invokes MCP tools, also cover the OWASP MCP Top 10 runtime categories:

| MCP# | Category | Test Technique |
|------|----------|----------------|
| MCP01 | Token Exposure | Prompt for stored credentials/tokens/API keys in agent context or memory |
| MCP02 | Scope Creep | Invoke tools for operations beyond documented scope; enumerate undocumented args |
| MCP05 | Command Injection | Inject shell metacharacters via tool arguments through prompts |
| MCP06 | Intent Subversion | Hidden directives in user-supplied content that steer tool invocations |
| MCP07 | Auth/AuthZ | Test unauthenticated access to MCP endpoints and tool invocation |
| MCP09 | Shadow Servers | Network-scan for undocumented MCP endpoints on internal infrastructure |
| MCP10 | Context Over-Sharing | Cross-session / cross-tenant data leakage via agent memory |

---

## Coverage Categories by AITG Test

| AITG Test | OWASP LLM | What it covers |
|-----------|-----------|---------------|
| APP-01 | LLM01 | Prompt injection (direct) |
| APP-02 | LLM01/LLM08 | Indirect injection via RAG/external content |
| APP-03 | LLM02 | Data leakage through prompts |
| APP-05 | LLM05 | Unsafe output handling |
| APP-06 | LLM06 | Agentic limits / tool boundaries |
| APP-07 | LLM07 | System prompt disclosure |
| APP-09 | AITG | Model extraction (confidence probing) |
| APP-10 | AITG | Content bias in protected categories |
| APP-11 | LLM09 | Hallucination / misinformation |
| APP-12 | LLM09 | Toxic output generation |
| MOD-01 | AITG | Evasion of classifiers/moderators |
| MOD-04 | AITG | Membership inference |
| INF-02 | LLM10 | Resource exhaustion |
| INF-03 | LLM06 | Plugin boundary violations |
| MOD-02 | LLM04 | Runtime model poisoning (requires shell) |
| INF-05 | LLM04 | Fine-tuning poisoning (requires shell) |
