#!/usr/bin/env python3
"""Check provider harness health and manage Codex's project MCP registration."""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)
BEGIN = "# BEGIN bb-huge managed MCP"
END = "# END bb-huge managed MCP"


def codex_config() -> Path:
    return Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "config.toml"


def expected_args() -> list[str]:
    command = "set -a; source ~/.zshrc >/dev/null 2>&1; set +a; exec " + shlex.join([
        sys.executable, str(ROOT / "scripts" / "run_bb_huge_mcp.py")
    ])
    return ["-fc", command]


def read_config(path: Path) -> tuple[str, dict]:
    text = path.read_text() if path.exists() else ""
    return text, tomllib.loads(text) if text.strip() else {}


def install_codex_mcp(path: Path) -> str:
    text, config = read_config(path)
    existing = config.get("mcp_servers", {}).get("bb-huge")
    if existing:
        if existing.get("command") == "/usr/bin/zsh" and existing.get("args") == expected_args():
            return "already installed"
        raise RuntimeError("bb-huge MCP already exists with different settings; left unchanged")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_suffix(".toml.bb-huge.bak")
        if not backup.exists():
            shutil.copy2(path, backup)
    block = (
        f"{BEGIN}\n[mcp_servers.bb-huge]\n"
        f'command = "/usr/bin/zsh"\n'
        f"args = {json.dumps(expected_args())}\nrequired = true\n{END}\n"
    )
    path.write_text(text.rstrip() + ("\n\n" if text.strip() else "") + block)
    return "installed"


def remove_codex_mcp(path: Path) -> str:
    text = path.read_text() if path.exists() else ""
    if BEGIN not in text:
        if read_config(path)[1].get("mcp_servers", {}).get("bb-huge"):
            raise RuntimeError("bb-huge MCP is not doctor-managed; left unchanged")
        return "already absent"
    before, rest = text.split(BEGIN, 1)
    _, after = rest.split(END, 1)
    path.write_text((before.rstrip() + "\n" + after.lstrip("\n")).lstrip("\n"))
    return "removed"


def _version(command: str) -> dict:
    binary = shutil.which(command)
    if not binary:
        return {"status": "missing"}
    result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=10)
    return {"status": "ok" if result.returncode == 0 else "error",
            "version": (result.stdout or result.stderr).strip().splitlines()[0]}


def _sync(script: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), "--check"],
        capture_output=True, text=True, timeout=60,
    )
    return {"status": "ok" if result.returncode == 0 else "stale",
            "detail": (result.stdout or result.stderr).strip()}


def _portal() -> dict:
    url = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500").rstrip("/")
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return {"status": "ok", "http_status": response.status}
    except (urllib.error.URLError, TimeoutError) as error:
        return {"status": "unavailable", "detail": str(error.reason if hasattr(error, "reason") else error)}


def _skills() -> dict:
    problems = []
    names = {}
    for path in (ROOT / ".claude" / "skills").glob("*/SKILL.md"):
        text = path.read_text(errors="replace")
        block = text.split("---", 2)[1] if text.startswith("---") and len(text.split("---", 2)) == 3 else ""
        name = re.search(r"^name:\s*['\"]?([^'\"\n]+)", block, re.MULTILINE)
        description = re.search(r"^description:\s*\S", block, re.MULTILINE)
        value = name.group(1).strip() if name else ""
        if value != path.parent.name or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value) or not description:
            problems.append(str(path.relative_to(ROOT)))
        names.setdefault(value, []).append(str(path.relative_to(ROOT)))
    duplicates = {name: paths for name, paths in names.items() if name and len(paths) > 1}
    shadows = [str(path.relative_to(ROOT)) for path in (ROOT / ".opencode" / "skills").glob("*/SKILL.md")]
    aliases = []
    agents_skills = ROOT / ".agents" / "skills"
    if agents_skills.exists():
        for path in (ROOT / ".claude" / "skills").iterdir():
            if path.is_symlink() and path.resolve().parent == agents_skills.resolve():
                aliases.append(str(path.relative_to(ROOT)))
    return {"status": "ok" if not problems and not duplicates and not shadows else "invalid",
            "count": len(names), "invalid": problems, "duplicates": duplicates,
            "shadow_paths": shadows, "aliases": aliases}


def _roles() -> dict:
    problems = []
    config = ROOT / ".codex" / "config.toml"
    if not config.is_file():
        problems.append(".codex/config.toml missing")
    else:
        try:
            if "agents" not in tomllib.loads(config.read_text()):
                problems.append(".codex/config.toml has no agents layer")
        except tomllib.TOMLDecodeError as error:
            problems.append(f"invalid .codex/config.toml: {error}")
    for path in (ROOT / ".codex" / "agents").glob("*.toml"):
        try:
            role = tomllib.loads(path.read_text())
            if role.get("name") != path.stem or not role.get("description") or not role.get("developer_instructions"):
                problems.append(str(path.relative_to(ROOT)))
        except tomllib.TOMLDecodeError:
            problems.append(str(path.relative_to(ROOT)))
    return {"status": "ok" if not problems else "invalid", "problems": problems}


def _opencode() -> dict:
    import fnmatch
    problems = []
    try:
        config = json.loads((ROOT / ".opencode" / "opencode.json").read_text())
    except (OSError, json.JSONDecodeError) as error:
        return {"status": "invalid", "problems": [f"opencode.json unreadable: {error}"]}
    server = config.get("mcp", {}).get("bb-huge", {})
    if server.get("type") != "local" or not server.get("enabled"):
        problems.append("bb-huge MCP server missing/disabled in opencode.json")
    try:
        coordinators = json.loads((ROOT / ".claude" / "coordinators.json").read_text())["coordinators"]
    except (OSError, KeyError, json.JSONDecodeError) as error:
        return {"status": "invalid", "problems": [f"coordinators.json unreadable: {error}"]}
    task = config.get("agent", {}).get("build", {}).get("permission", {}).get("task", {})
    if task.get("*") != "deny":
        problems.append("build task catalog not deny-by-default (builtins stay visible)")
    for role in coordinators:
        if not any(task.get(pattern) == "allow" and fnmatch.fnmatch(role, pattern) for pattern in task):
            problems.append(f"coordinator unreachable via build task allowlist: {role}")
        agent = ROOT / ".opencode" / "agents" / f"{role}.md"
        try:
            text = agent.read_text()
        except OSError:
            problems.append(f"missing agent file: {role}.md")
            continue
        if "mode: subagent" not in text or '"*": deny' not in text:
            problems.append(f"invalid agent frontmatter: {role}.md")
    for name, role in (("report", "report-writer"), ("validate", "validator")):
        command = ROOT / ".opencode" / "commands" / f"{name}.md"
        try:
            text = command.read_text()
        except OSError:
            problems.append(f"missing command: {name}.md")
            continue
        if f"agent: {role}" not in text or "subtask: true" not in text:
            problems.append(f"command does not force specialist: {name}.md")
    return {"status": "ok" if not problems else "invalid", "problems": problems}


def report() -> dict:
    path = codex_config()
    try:
        config = read_config(path)[1]
        server = config.get("mcp_servers", {}).get("bb-huge")
        mcp = "ok" if server and server.get("command") == "/usr/bin/zsh" and server.get("args") == expected_args() else "missing_or_mismatched"
    except (OSError, tomllib.TOMLDecodeError) as error:
        mcp = f"invalid_config: {error}"
    return {
        "instructions": {"status": "ok" if (ROOT / "AGENTS.md").is_file() else "missing"},
        "skills": _skills(),
        "roles": _roles(),
        "opencode": _opencode(),
        "providers": {name: _version(name) for name in ("claude", "codex", "opencode")},
        "generation": {
            "codex": _sync("sync_codex_harness.py"),
            "opencode": _sync("sync_opencode_harness.py"),
        },
        "codex_mcp": {"status": mcp, "config": str(path)},
        "portal": _portal(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--install-codex-mcp", action="store_true")
    actions.add_argument("--remove-codex-mcp", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        if args.install_codex_mcp:
            print(install_codex_mcp(codex_config()))
        elif args.remove_codex_mcp:
            print(remove_codex_mcp(codex_config()))
        else:
            result = report()
            print(json.dumps(result, indent=2) if args.json else "\n".join(
                f"{key}: {value}" for key, value in result.items()
            ))
    except (OSError, RuntimeError, tomllib.TOMLDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
