#!/usr/bin/env python3
"""Check provider harness health and manage Codex's project MCP registration."""

import argparse
import json
import os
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
    return [str(ROOT / "scripts" / "run_bb_huge_mcp.py")]


def read_config(path: Path) -> tuple[str, dict]:
    text = path.read_text() if path.exists() else ""
    return text, tomllib.loads(text) if text.strip() else {}


def install_codex_mcp(path: Path) -> str:
    text, config = read_config(path)
    existing = config.get("mcp_servers", {}).get("bb-huge")
    if existing:
        if existing.get("command") == sys.executable and existing.get("args") == expected_args():
            return "already installed"
        raise RuntimeError("bb-huge MCP already exists with different settings; left unchanged")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_suffix(".toml.bb-huge.bak")
        if not backup.exists():
            shutil.copy2(path, backup)
    block = (
        f"{BEGIN}\n[mcp_servers.bb-huge]\n"
        f"command = {json.dumps(sys.executable)}\n"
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


def report() -> dict:
    path = codex_config()
    try:
        config = read_config(path)[1]
        server = config.get("mcp_servers", {}).get("bb-huge")
        mcp = "ok" if server and server.get("args") == expected_args() else "missing_or_mismatched"
    except (OSError, tomllib.TOMLDecodeError) as error:
        mcp = f"invalid_config: {error}"
    return {
        "instructions": {"status": "ok" if (ROOT / "AGENTS.md").is_file() else "missing"},
        "skills": {"status": "ok" if (ROOT / ".agents/skills").resolve() == (ROOT / ".claude/skills").resolve() else "mismatched"},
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
