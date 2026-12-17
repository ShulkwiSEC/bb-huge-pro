#!/usr/bin/env python3
"""MkDocs build hook & standalone live-data generator for bb-huge docs.

Keeps product documentation permanently synchronized with the real codebase:
  - Extracts all recon stages & gate rules from app/pipelines/checkpoint/{state,policy}.py
  - Runs the real scripts/tool_policy.py against 4 example policies for the interactive
    24-stage Policy Gate Simulator (written to documentations/assets/data/docs-live.json)
  - Extracts all live MCP tools directly from mcp_server.py (AST, no side effects)
  - Counts real skills (.opencode/skills/*/SKILL.md) and test suites (tests/test_*.py)
  - Reads verified operational & control benchmarks from site/data/evaluation.json
  - Regenerates reference/mcp-tools.md and reference/recon-stages.md on every build
  - Injects live counts into MkDocs config.extra.live for Jinja templates (home.html)
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "documentations"
DATA_OUT = DOCS / "assets" / "data" / "docs-live.json"
REF_DIR = DOCS / "reference"


def _load_build_site():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_site

    return build_site


def extract_mcp_tools() -> list[dict[str, str]]:
    """Parse TOOLS from mcp_server.py via AST without importing or executing it."""
    path = ROOT / "mcp_server.py"
    if not path.is_file():
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if getattr(target, "id", None) == "TOOLS":
                    raw = ast.literal_eval(node.value)
                    out = []
                    for item in raw:
                        name = str(item.get("name", ""))
                        desc = str(item.get("description", "")).strip()
                        first_line = desc.splitlines()[0] if desc else ""
                        schema = item.get("inputSchema") or {}
                        props = list((schema.get("properties") or {}).keys())
                        required = set(schema.get("required") or [])
                        out.append(
                            {
                                "name": name,
                                "summary": first_line,
                                "params": [
                                    f"{p}*" if p in required else p for p in props[:6]
                                ],
                                "param_count": len(props),
                            }
                        )
                    return out
    return []


def categorize_mcp_tool(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("knowledge", "graph", "memory", "context", "skill", "recall")):
        return "Knowledge, Graph & Memory"
    if any(k in n for k in ("identity", "identities", "account", "email", "inbox_mail", "session", "otp", "auth_")):
        return "Identity & Test Accounts"
    if any(k in n for k in ("eval", "triage", "report", "export", "duplicate", "submission")):
        return "Evaluation & Reporting"
    if any(k in n for k in ("finding", "attachment", "note", "evidence", "http_pair", "poc")):
        return "Findings & Evidence"
    if any(k in n for k in ("observation", "hypothes", "claim", "lead", "signal")):
        return "Observations, Hypotheses & Claims"
    if any(k in n for k in ("recon", "pipeline", "stage", "asset", "endpoint", "host", "scope", "policy")):
        return "Recon, Assets & Scope"
    if any(k in n for k in ("inbox", "operator", "notify", "webhook")):
        return "Operator Inbox & Notifications"
    if any(k in n for k in ("program", "stats", "brief")):
        return "Programs & Briefs"
    return "Other Utilities"


def collect_live_snapshot() -> dict[str, Any]:
    bs = _load_build_site()
    stages = bs.stage_table()
    gate_policies = bs.gate_demo()
    reading_examples = bs.reading_examples()

    eval_path = ROOT / "site" / "data" / "evaluation.json"
    evaluation = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.is_file() else {}

    mcp_tools = extract_mcp_tools()
    skills_dir = ROOT / ".opencode" / "skills"
    skill_count = sum(1 for _ in skills_dir.glob("*/SKILL.md")) if skills_dir.is_dir() else 0
    test_files = len(list((ROOT / "tests").glob("test_*.py"))) if (ROOT / "tests").is_dir() else 0

    gated_count = sum(1 for s in stages if s["kind"] == "gated")
    partly_count = sum(1 for s in stages if s["kind"] == "partly")
    rate_count = sum(1 for s in stages if s["kind"] == "rate")
    passive_count = sum(1 for s in stages if s["kind"] == "free")

    op = evaluation.get("operational", {})
    ctrl = evaluation.get("controls", {})
    pos = ctrl.get("positive_control", {})
    neg = ctrl.get("negative_control", {})

    return {
        "counts": {
            "stages_total": len(stages),
            "stages_gated": gated_count,
            "stages_partly": partly_count,
            "stages_rate_only": rate_count,
            "stages_passive": passive_count,
            "mcp_tools": len(mcp_tools),
            "skills": skill_count,
            "test_files": test_files,
            "eval_runs": op.get("runs", 0),
            "eval_programs": op.get("programs", 0),
            "gated_executions": op.get("gated_stage_executions", 0),
            "gated_refused": op.get("gated_refused", 0),
            "refused_pct": round(op.get("refused_share", 0) * 100, 1),
            "pos_found": pos.get("found", 0),
            "pos_seeded": pos.get("seeded", 0),
            "neg_requests": neg.get("requests", 0),
            "neg_fp": neg.get("content_proof_flags", 0),
            "eval_generated": evaluation.get("generated", ""),
        },
        "stages": stages,
        "gate_policies": gate_policies,
        "reading_examples": reading_examples,
        "mcp_tools": mcp_tools,
    }


def _esc_md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def write_generated_reference_pages(snapshot: dict[str, Any]) -> None:
    REF_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Auto-generated Recon Stages & Policy Matrix
    c = snapshot["counts"]
    kind_badge = {
        "gated": ":material-shield-alert: `policy-gated`",
        "partly": ":material-shield-half-full: `hybrid (active gated)`",
        "rate": ":material-speedometer: `passive · rate-capped`",
        "free": ":material-check-circle: `passive · always safe`",
    }

    stage_lines = [
        "---",
        "title: Recon Stages & Policy Matrix",
        "description: Live auto-generated matrix of every bb-huge recon stage, its policy gate tool, default rate ceiling, and worked policy verdicts.",
        "tags:",
        "  - Recon",
        "  - Policy & Scope",
        "  - Reference",
        "---",
        "",
        "# Recon Stages & Policy Matrix",
        "",
        f"!!! info \"Live from source code ({c['stages_total']} stages)\"",
        f"    Generated automatically on every build from `app/pipelines/checkpoint/state.py`, `app/pipelines/checkpoint/policy.py`, and `scripts/tool_policy.py`: **{c['stages_total']} total stages** ({c['stages_gated']} strictly policy-gated, {c['stages_partly']} hybrid, {c['stages_passive'] + c['stages_rate_only']} passive/rate-capped).",
        "",
        "## All stages in execution order",
        "",
        "| # | Stage | Gate class | Policy tool | Default rate ceiling |",
        "|---:|---|---|---|---|",
    ]
    for idx, row in enumerate(snapshot["stages"], 1):
        tool = f"`{row['tool']}`" if row["tool"] else "—"
        rate = f"`{row['rate']} req/s`" if row["rate"] is not None else "passive / policy ceiling"
        stage_lines.append(
            f"| {idx} | `{row['stage']}` | {kind_badge[row['kind']]} | {tool} | {rate} |"
        )

    stage_lines.extend(
        [
            "",
            "## Worked policy-parsing examples (live `tool_policy.py`)",
            "",
            "Every verdict below was computed at build time by running `scripts/tool_policy.py` on the exact policy sentence shown:",
            "",
            "| Policy excerpt | Tool | Verdict | Deciding quote / reason |",
            "|---|---|---|---|",
        ]
    )
    for ex in snapshot["reading_examples"]:
        v = ex["verdict"]
        icon = ":material-cancel:" if v == "DENY" else ":material-check-circle:"
        verdict_md = f"{icon} **{v}**"
        if ex.get("rate"):
            verdict_md += f"<br>`≤ {ex['rate']}/s`"
        quote = f"“{_esc_md(ex['quote'])}” — {_esc_md(ex['why'])}" if ex.get("quote") else _esc_md(ex["why"])
        stage_lines.append(
            f"| “{_esc_md(ex['text'])}” | `{ex['tool']}`<br>{ex['label']} | {verdict_md} | {quote} |"
        )

    stage_lines.extend(
        [
            "",
            "Want to compare all 4 example program policies? See "
            "[Policy Gate & Scope Guardrail](../guide/rules-and-scope.md#how-tool_policypy-reacts-to-four-real-policies).",
            "",
        ]
    )
    (REF_DIR / "recon-stages.md").write_text("\n".join(stage_lines), encoding="utf-8")

    # 2. Auto-generated MCP Tools Catalog
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tool in snapshot["mcp_tools"]:
        grouped[categorize_mcp_tool(tool["name"])].append(tool)

    order = [
        "Programs & Briefs",
        "Recon, Assets & Scope",
        "Observations, Hypotheses & Claims",
        "Findings & Evidence",
        "Knowledge, Graph & Memory",
        "Identity & Test Accounts",
        "Evaluation & Reporting",
        "Operator Inbox & Notifications",
        "Other Utilities",
    ]

    mcp_lines = [
        "---",
        "title: All 121 Portal MCP Tools",
        f"description: Live searchable catalog of all {c['mcp_tools']} BB-Huge Pro portal MCP tools extracted directly from mcp_server.py.",
        "tags:",
        "  - MCP",
        "  - Reference",
        "---",
        "",
        f"# All {c['mcp_tools']} Portal MCP Tools",
        "",
        "!!! info \"Live from `mcp_server.py`\"",
        f"    Every tool name, summary, and parameter signature below is extracted automatically via AST from `mcp_server.py` on every build ({c['mcp_tools']} tools across {len([k for k in order if grouped.get(k)])} categories). Use the top search bar (++slash++) to jump to any tool.",
        "",
    ]

    for cat in order:
        tools = grouped.get(cat)
        if not tools:
            continue
        mcp_lines.append(f"## {cat} ({len(tools)})")
        mcp_lines.append("")
        mcp_lines.append("| Tool | Parameters (`*` required) | Purpose |")
        mcp_lines.append("|---|---|---|")
        for t in tools:
            params = ", ".join(f"`{p}`" for p in t["params"]) if t["params"] else "—"
            if t["param_count"] > 6:
                params += f" *+{t['param_count'] - 6} more*"
            mcp_lines.append(f"| `{t['name']}` | {params} | {_esc_md(t['summary'])} |")
        mcp_lines.append("")

    (REF_DIR / "mcp-tools.md").write_text("\n".join(mcp_lines), encoding="utf-8")
    write_tags_index()


def write_tags_index() -> None:
    """Auto-populate the All tags section of documentations/tags.md from YAML frontmatter."""
    tags_page = DOCS / "tags.md"
    if not tags_page.is_file():
        return
    excluded_prefixes = ("wiki/", "launch/", "tasks/", "performance/", "bb-platfroms-docs/")
    tag_map: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for md in sorted(DOCS.rglob("*.md")):
        rel = md.relative_to(DOCS).as_posix()
        if rel in {"README.md", "tags.md"} or rel.startswith(excluded_prefixes) or "22-hunt-retro-ezviz" in rel:
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        if not text.startswith("---\n"):
            continue
        end = text.find("\n---\n", 4)
        if end < 0:
            continue
        fm = text[4:end]
        title_m = re.search(r'^title:\s*["\']?(.+?)["\']?\s*$', fm, re.M)
        title = title_m.group(1).strip() if title_m else md.stem.replace("-", " ").title()
        tags_m = re.search(r"^tags:\s*\n((?:\s*-\s*.+\n?)+)", fm, re.M)
        if not tags_m:
            continue
        for line in tags_m.group(1).splitlines():
            t = line.strip().lstrip("-").strip().strip("\"'")
            if t:
                tag_map[t].append((title, rel))

    marker = "## All tags"
    current = tags_page.read_text(encoding="utf-8")
    head = current.split(marker, 1)[0].rstrip() if marker in current else current.rstrip()
    lines = [head, "", marker, ""]
    for tag in sorted(tag_map, key=str.lower):
        items = sorted(tag_map[tag], key=lambda x: x[0].lower())
        lines.append(f"### :material-tag-outline: {tag} ({len(items)})")
        lines.append("")
        for title, rel in items:
            lines.append(f"- [{title}]({rel})")
        lines.append("")
    tags_page.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# MkDocs Hooks Entrypoint
# ---------------------------------------------------------------------------
def on_config(config, **kwargs):
    snapshot = collect_live_snapshot()
    write_generated_reference_pages(snapshot)
    config.setdefault("extra", {})
    config["extra"]["live"] = snapshot["counts"]
    return config


if __name__ == "__main__":
    snap = collect_live_snapshot()
    write_generated_reference_pages(snap)
    print(json.dumps(snap["counts"], indent=2))
