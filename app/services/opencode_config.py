"""Skill and MCP management for the settings UI, backed by .opencode/.

Skills live in .opencode/skills/<dir>/SKILL.md; their availability is the
`permission.skill` map in .opencode/opencode.json (opencode: last matching
pattern wins, so "*" stays first). MCP servers are the `mcp` map in the same
file. Writes are atomic and preserve every unrelated key.
"""
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent / ".opencode"
SKILL_STATES = {"allow": "Active", "ask": "Ask first", "deny": "Disabled"}
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def is_builtin(name: str) -> bool:
    """Official bb-huge components (bb-* skills, the bb-huge MCP) the workflow depends on."""
    return name.startswith("bb-")


def _config() -> dict:
    try:
        return json.loads((ROOT / "opencode.json").read_text())
    except FileNotFoundError:
        return {}


def _save(config: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=ROOT, suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, ROOT / "opencode.json")


def _frontmatter(path: Path) -> dict:
    # ponytail: flat `key: value` lines only (all opencode SKILL.md here); no YAML dep.
    text = path.read_text(errors="replace")
    if not text.startswith("---"):
        return {}
    block = text[3:].split("\n---", 1)[0]
    meta = {}
    for line in block.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() and not line[0].isspace():
            meta[key.strip()] = value.strip().strip("\"'")
    return meta


def _skill_rules(config: dict) -> dict:
    perm = config.get("permission")
    rules = perm.get("skill") if isinstance(perm, dict) else None
    return rules if isinstance(rules, dict) else {}


def list_skills() -> list[dict]:
    rules = _skill_rules(_config())
    default = rules.get("*", "allow")
    skills = []
    for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
        meta = _frontmatter(path)
        name = meta.get("name") or path.parent.name
        skills.append({
            "name": name,
            "description": meta.get("description", "No description provided."),
            "state": rules.get(name, default),
            "linked": path.parent.is_symlink(),
            "builtin": is_builtin(path.parent.name),
        })
    return skills


def set_skill_state(name: str, state: str) -> None:
    if state not in SKILL_STATES or name not in {s["name"] for s in list_skills()}:
        raise ValueError("Unknown skill or state")
    config = _config()
    perm = config.get("permission")
    if not isinstance(perm, dict):  # opencode also allows a bare "allow" string
        perm = config["permission"] = {"*": perm} if perm else {}
    rules = perm.get("skill")
    if not isinstance(rules, dict):
        rules = perm["skill"] = {"*": rules} if rules else {}
    rules.pop(name, None)
    if state != rules.get("*", "allow"):
        rules[name] = state
    if not rules:
        perm.pop("skill")
    _save(config)


def list_mcp() -> list[dict]:
    servers = []
    for name, cfg in (_config().get("mcp") or {}).items():
        remote = cfg.get("type") == "remote"
        command = cfg.get("command") or []
        servers.append({
            "name": name,
            "type": "remote" if remote else "local",
            "target": cfg.get("url", "") if remote else " ".join(command),
            "env_keys": sorted(cfg.get("environment") or {}),  # values are secrets; never expose
            "comment": cfg.get("comment", ""),
            "enabled": cfg.get("enabled", True),
            "builtin": is_builtin(name),
        })
    return servers


def toggle_mcp(name: str) -> None:
    config = _config()
    entry = (config.get("mcp") or {}).get(name)
    if entry is None:
        raise ValueError("Unknown MCP server")
    entry["enabled"] = not entry.get("enabled", True)
    _save(config)


def add_mcp(name: str, kind: str, target: str) -> None:
    name, target = name.strip(), target.strip()
    if not _NAME.fullmatch(name):
        raise ValueError("Name must be letters, digits, '.', '_' or '-'")
    if not target:
        raise ValueError("Command or URL is required")
    config = _config()
    mcp = config.setdefault("mcp", {})
    if name in mcp:
        raise ValueError(f"MCP server '{name}' already exists")
    if kind == "remote":
        if not target.startswith(("http://", "https://")):
            raise ValueError("Remote URL must start with http:// or https://")
        mcp[name] = {"type": "remote", "url": target, "enabled": True}
    else:
        import shlex
        mcp[name] = {"type": "local", "command": shlex.split(target), "enabled": True}
    _save(config)


def delete_mcp(name: str) -> None:
    config = _config()
    if name not in (config.get("mcp") or {}):
        raise ValueError("Unknown MCP server")
    del config["mcp"][name]
    _save(config)


def list_agents() -> list[dict]:
    """Read-only. Built-in = official roster in coordinators.json; the rest are helpers."""
    try:
        official = set(json.loads((ROOT / "coordinators.json").read_text()).get("coordinators", []))
        agents = json.loads((ROOT / "oh-my-opencode-slim.json").read_text()).get("agents", {})
    except FileNotFoundError:
        return []
    return [{
        "name": name,
        "description": a.get("description", "No description provided."),
        "model": (a.get("model") or ["inherit"])[0] if isinstance(a.get("model"), list) else a.get("model", "inherit"),
        "builtin": name in official,
    } for name, a in sorted(agents.items())]
