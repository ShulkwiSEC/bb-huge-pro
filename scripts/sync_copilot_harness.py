#!/usr/bin/env python3
"""Generate Copilot CLI's native repository harness from canonical .claude sources."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / ".claude"
OUT = ROOT / ".github"
BUILTIN_TOOLS = {
    "bash": "execute",
    "edit": "edit",
    "glob": "search",
    "grep": "search",
    "multiedit": "edit",
    "notebookedit": "edit",
    "notebookread": "read",
    "read": "read",
    "task": "agent",
    "webfetch": "web",
    "websearch": "web",
    "write": "edit",
}
MCP_TOOL = re.compile(r"^mcp__([A-Za-z0-9._-]+)__([A-Za-z0-9_-]+)$")
FRONTMATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


def _profile(name: str, source: Path) -> str:
    text = source.read_text(encoding="utf-8")
    match = FRONTMATTER.match(text)
    if not match:
        raise ValueError(f"{source.relative_to(ROOT)} is missing YAML frontmatter")
    metadata = match.group("meta")
    body = match.group("body").rstrip() + "\n"
    declared_name = re.search(r"(?m)^name:\s*([^\s#]+)\s*$", metadata)
    description = re.search(r"(?m)^description:\s*(.+?)\s*$", metadata)
    if not declared_name or declared_name.group(1) != name:
        raise ValueError(f"{source.relative_to(ROOT)} must declare name {name!r}")
    if not description:
        raise ValueError(f"{source.relative_to(ROOT)} has no description")
    if len(body) > 30_000:
        raise ValueError(f"{source.relative_to(ROOT)} exceeds Copilot's 30,000-character prompt limit")

    declared_tools = re.search(r"(?m)^tools:\s*(.+?)\s*$", metadata)
    if not declared_tools:
        raise ValueError(f"{source.relative_to(ROOT)} has no explicit tool allowlist")
    tool_names: list[str] = []
    for raw in declared_tools.group(1).strip().strip("[]").split(","):
        item = raw.strip().strip("'\"")
        if not item:
            continue
        if item in {"agent", "edit", "execute", "read", "search", "todo", "web"}:
            tool_names.append(item)
            continue
        if item.endswith("/*"):
            server = item[:-2].replace("_", "-")
            tool_names.append(f"{server}/*")
            continue
        if item in {"Read", "Bash", "Write", "Edit", "Grep", "Glob",
                    "MultiEdit", "NotebookEdit", "NotebookRead", "Task",
                    "WebFetch", "WebSearch"}:
            tool_names.append(BUILTIN_TOOLS[item.lower()])
            continue
        server_tool = MCP_TOOL.fullmatch(item)
        if server_tool:
            server = server_tool.group(1).replace("_", "-")
            tool_names.append(f"{server}/{server_tool.group(2)}")
    tools = list(dict.fromkeys(tool_names))
    frontmatter = (
        "---\n"
        f"name: {name}\n"
        f"description: {json.dumps(description.group(1).strip(), ensure_ascii=True)}\n"
        f"tools: {json.dumps(tools, ensure_ascii=True)}\n"
        "---\n\n"
    )
    return frontmatter + body


def generated_files() -> dict[Path, bytes]:
    coordinators = json.loads((CLAUDE / "coordinators.json").read_text(encoding="utf-8"))["coordinators"]
    output: dict[Path, bytes] = {}
    for role in coordinators:
        source = CLAUDE / "agents" / f"{role}.md"
        if not source.is_file():
            raise FileNotFoundError(f"missing canonical specialist profile: {source}")
        profile = _profile(role, source)
        output[Path("agents") / f"{role}.agent.md"] = profile.encode("utf-8")

    lead_source = CLAUDE / "provider-contexts" / "copilot-lead.agent.md"
    output[Path("agents") / "bb-huge-lead.agent.md"] = _profile("bb-huge-lead", lead_source).encode("utf-8")

    for source, destination in (
        (CLAUDE / "provider-contexts" / "copilot-instructions.md", Path("copilot-instructions.md")),
        (CLAUDE / "provider-contexts" / "copilot-mcp.json", Path("mcp.json")),
        (CLAUDE / "provider-contexts" / "copilot-hooks.json", Path("hooks") / "bb-huge-write-guard.json"),
        (CLAUDE / "provider-contexts" / "copilot-mcp-launcher.py", Path("bb-huge-mcp.py")),
    ):
        output[destination] = source.read_bytes()
    return output


def sync(check: bool = False) -> int:
    files = generated_files()
    stale: list[str] = []
    for relative, content in files.items():
        path = OUT / relative
        if not path.is_file() or path.read_bytes() != content:
            stale.append(relative.as_posix())

    expected_agents = {p.name for p in files if p.parent == Path("agents")}
    actual_agents = {p.name for p in (OUT / "agents").glob("*.agent.md")} if (OUT / "agents").is_dir() else set()
    unexpected_agents = sorted(actual_agents - expected_agents)
    if check:
        if stale or unexpected_agents:
            for path in stale:
                print(f"stale or missing: .github/{path}")
            for path in unexpected_agents:
                print(f"unexpected generated profile: .github/agents/{path}")
            return 1
        print(f".github/ Copilot adapter is up to date ({len(files)} generated file(s)).")
        return 0

    for relative, content in files.items():
        path = OUT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != content:
            path.write_bytes(content)
    if unexpected_agents:
        print(
            "warning: unexpected profile(s) retained (not deleted): "
            + ", ".join(f".github/agents/{name}" for name in unexpected_agents),
            file=sys.stderr,
        )
    print(f"Generated Copilot adapter ({len(files)} file(s)).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if generated Copilot files are stale")
    args = parser.parse_args()
    try:
        return sync(check=args.check)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"Copilot harness generation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
