#!/usr/bin/env python3
"""DEPRECATED — do not run. As of 2026-10-26, .opencode/ is hand-authored
independently of .claude/, not generated from it (see
.claude/rules/harness-integrity.md). Running this would overwrite
hand-authored .opencode/ content with stale, regenerated output. Kept for
reference only.

Original docstring, describing the now-abandoned generation model, preserved
below for that reference value:

Regenerate the OpenCode harness as a fully independent copy of `.claude/`.

Like `sync_codex_harness.py` for Codex: `.claude/` is the single hand-authored
source; `.opencode/` gets its own regenerated rules/, agents/, skills/, references/,
and hooks/ with operational `.claude/...` path references rewritten to `.opencode/...`
so an OpenCode session never borrows Claude's harness at runtime (see
`.claude/rules/harness-integrity.md`). Run `scripts/sync_harness.py` after editing
any canonical source.
"""

import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_codex_harness import _CANONICAL_REFS, _kept_skills, _source_files  # shared generation helpers
from repair_skill_links import linked_skill_closure

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_DIR = REPO_ROOT / ".claude"
OPENCODE_DIR = REPO_ROOT / ".opencode"
SYNCED_DIRS = ("rules", "agents", "skills", "hooks", "references")
STALE_DIRS = ()  # skills is now owned/regenerated, not force-deleted
GENERATED_DIRS = ("plugins", "modes")
SYNCED_FILES = ("coordinators.json",)
GENERATED_FILES = ("context.md",)
REQUIRED_FILES = ("opencode.json",)
REQUIRED_TASK_ROLES = ("vulnerability-evaluator",)
PRIMARY_AGENTS = ("bb-huge",)
COMPAT_AGENT_DIRS = ("agent", "oh-my-opencode-slim")
COMPAT_AGENT_ROLES = tuple(path.stem for path in sorted((CLAUDE_DIR / "agents").glob("*.md")))
_TEXT_SUFFIXES = {".md", ".json", ".txt", ".yaml", ".yml"}
_AGENT_TOOLS_RE = re.compile(r"^tools:\s*(\S[^\n]*)\n", re.MULTILINE)
_AGENT_PERMISSION_RE = re.compile(r"^permission:\n(?:  .*\n)+", re.MULTILINE)

# Rewrite every ".claude/X" to ".opencode/X" except the two Claude-only runtime
# artifacts with no OpenCode equivalent (per-agent memory dirs and settings.json),
# and except the canonical-source phrases in _CANONICAL_REFS (shared with Codex),
# which describe where editing happens rather than a runtime path to load.
_PROTECTED = ("agent-memory", "settings.json")
_REWRITE_RE = re.compile(r"\.claude/(?!" + "|".join(re.escape(p) for p in _PROTECTED) + r")")


def _rewrite(text: str) -> str:
    for source, placeholder in _CANONICAL_REFS.items():
        text = text.replace(source, placeholder)
    text = _REWRITE_RE.sub(".opencode/", text)
    text = (text.replace("@@CANONICAL_ROOT@@", "`.claude/`")
                .replace("@@CANONICAL_HOOKS@@", "`.claude/hooks/`")
                .replace("@@PROVIDER@@", "opencode"))
    return text.replace("mcp__bb-huge__", "bb-huge_")


def _rewrite_agent(text: str) -> str:
    policy = 'mode: subagent\npermission:\n  "*": allow\n'
    contract = (CLAUDE_DIR / "provider-contexts" / "specialist.md").read_text()
    return _rewrite(_AGENT_TOOLS_RE.sub(policy, text) + "\n\n" + contract)


def _allow_all_agent_permissions(text: str) -> str:
    return _AGENT_PERMISSION_RE.sub('permission:\n  "*": allow\n', text, count=1)


def _generate() -> dict[Path, bytes]:
    desired: dict[Path, bytes] = {}
    keep_skills = linked_skill_closure(CLAUDE_DIR / "skills", _kept_skills())
    for name in SYNCED_DIRS:
        for source, rel in _source_files(name, keep_skills):
            # harness-integrity.md is copied byte-for-byte (it names every provider dir).
            if source.name == "harness-integrity.md":
                desired[rel] = source.read_bytes()
            elif source.suffix in _TEXT_SUFFIXES:
                text = source.read_text(errors="replace")
                desired[rel] = (_rewrite_agent(text) if name == "agents" else _rewrite(text)).encode()
            else:
                desired[rel] = source.read_bytes()
    for name in SYNCED_FILES:
        source = CLAUDE_DIR / name
        if source.is_file():
            desired[Path(name)] = source.read_bytes()
    desired[Path("context.md")] = _rewrite(
        (CLAUDE_DIR / "provider-contexts" / "opencode.md").read_text()
    ).encode()
    for name in PRIMARY_AGENTS:
        source = CLAUDE_DIR / "provider-contexts" / "orchestrator.md"
        mode = _rewrite(
            source.read_text() + "\n\n"
            + (CLAUDE_DIR / "provider-contexts" / "opencode.md").read_text()
        )
        desired[Path("modes") / f"{name}.md"] = mode.encode()
        # OpenCode 1.x selects lead modes through primary agents. Keep the
        # requested mode files and generate their runtime compatibility adapters.
        adapter = re.sub(r"^tools:\n(?:  .*\n)*", "", mode, flags=re.MULTILINE)
        desired[Path("agents") / f"{name}.md"] = adapter.replace(
            "---\n", "---\nmode: primary\n", 1
        ).encode()
    for directory in COMPAT_AGENT_DIRS:
        for name in COMPAT_AGENT_ROLES:
            desired[Path(directory) / f"{name}.md"] = desired[Path("agents") / f"{name}.md"]
        for source in (OPENCODE_DIR / directory).glob("*.md"):
            rel = Path(directory) / source.name
            desired.setdefault(rel, _allow_all_agent_permissions(source.read_text()).encode())
    desired[Path("plugins") / "bb-huge-write-guard.js"] = (
        CLAUDE_DIR / "provider-contexts" / "opencode-plugin.js"
    ).read_bytes()
    return desired


def _current() -> dict[Path, bytes]:
    current: dict[Path, bytes] = {}
    for name in SYNCED_DIRS + GENERATED_DIRS + STALE_DIRS:
        root = OPENCODE_DIR / name
        if not root.is_dir() or root.is_symlink():
            continue
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                current[path.relative_to(OPENCODE_DIR)] = path.read_bytes()
    for name in SYNCED_FILES + GENERATED_FILES:
        path = OPENCODE_DIR / name
        if path.is_file() and not path.is_symlink():
            current[Path(name)] = path.read_bytes()
    for directory in COMPAT_AGENT_DIRS:
        for path in (OPENCODE_DIR / directory).glob("*.md"):
            if not path.is_symlink():
                current[path.relative_to(OPENCODE_DIR)] = path.read_bytes()
    return current


def _diff(desired: dict[Path, bytes], current: dict[Path, bytes]):
    missing = sorted(set(desired) - set(current))
    stale = sorted(set(current) - set(desired))
    changed = sorted(p for p in set(desired) & set(current) if desired[p] != current[p])
    return missing, stale, changed


def _validation_problems(desired: dict[Path, bytes]) -> list[str]:
    problems = []
    try:
        registry = json.loads(desired[Path("coordinators.json")])["coordinators"]
        if len(registry) != len(set(registry)):
            problems.append("duplicate coordinator names")
    except (KeyError, TypeError, json.JSONDecodeError):
        return ["invalid coordinators.json"]
    # No generated OpenCode file may load another provider's harness at runtime.
    for rel, content in desired.items():
        if rel.name == "harness-integrity.md" or rel.suffix not in _TEXT_SUFFIXES:
            continue
        text = content.decode(errors="replace")
        # Real runtime leaks are "load .claude/skills|references|agents|rules|
        # provider-contexts/…" instructions. agent-memory + settings.json are
        # Claude-only artifacts; .claude/hooks/ names the canonical shared hook
        # *source* (authoring location) — the runtime invocations are already
        # .opencode/ in the plugin/config. All are intentionally not rewritten.
        _ALLOWED = (".claude/agent-memory", ".claude/settings.json", ".claude/hooks")
        for leak in re.findall(r"\.claude/[A-Za-z0-9_./-]+", text):
            if not leak.startswith(_ALLOWED):
                problems.append(f"{rel} references another provider's harness: {leak}")
    for rel, content in desired.items():
        if rel.parts[:1] not in (("agents",), ("modes",)) or rel.suffix != ".md":
            continue
        text = content.decode(errors="replace")
        name = re.search(r"^name:\s*(\S+)", text, re.MULTILINE)
        description = re.search(r"^description:\s*(\S.+)", text, re.MULTILINE)
        is_mode = rel.parts[0] == "modes"
        expected_mode = "primary" if rel.stem in PRIMARY_AGENTS else "subagent"
        if (not name or name.group(1) != rel.stem or not description
                or (not is_mode and re.search(r"^tools:", text, re.MULTILINE))
                or (not is_mode and not re.search(r"^mode:\s*" + expected_mode + r"$", text, re.MULTILINE))
                or (is_mode and (rel.stem not in PRIMARY_AGENTS or not re.search(r"^tools:", text, re.MULTILINE)))
                or not re.search(r'^  "\*": allow$', text, re.MULTILINE)
                or re.search(r'^  "\\"\*\\"":', text, re.MULTILINE)):
            problems.append(f"invalid agent frontmatter: {rel}")
    for rel, content in desired.items():
        if not rel.parts or rel.parts[0] not in COMPAT_AGENT_DIRS:
            continue
        text = content.decode(errors="replace")
        if "permission:" in text and ('  "*": allow' not in text or '  "*": deny' in text
                                      or '  "\\"*\\"": allow' in text):
            problems.append(f"invalid compatibility-agent permissions: {rel}")
    return problems


def _problems() -> list[str]:
    desired = _generate()
    problems = _validation_problems(desired)
    if desired != _generate():
        problems.append("generation is nondeterministic")
    for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS + GENERATED_FILES + STALE_DIRS:
        if (OPENCODE_DIR / name).is_symlink():
            problems.append(f".opencode/{name} is still a symlink")
    missing, stale, changed = _diff(desired, _current())
    if missing:
        problems.append(f"{len(missing)} file(s) missing from .opencode/")
    if stale:
        problems.append(f"{len(stale)} stale file(s) in .opencode/")
    if changed:
        problems.append(f"{len(changed)} file(s) out of date in .opencode/")
    for name in REQUIRED_FILES:
        if not (OPENCODE_DIR / name).is_file():
            problems.append(f".opencode/{name} missing")
    config_path = OPENCODE_DIR / "opencode.json"
    if config_path.is_file():
        try:
            task = json.loads(config_path.read_text())["agent"]["build"]["permission"]["task"]
            for role in REQUIRED_TASK_ROLES:
                if task.get(role) != "allow":
                    problems.append(f"{role} missing from OpenCode build task allowlist")
        except (KeyError, TypeError, json.JSONDecodeError):
            problems.append("invalid OpenCode build task allowlist")
    return problems


def _update_required_config() -> None:
    """Preserve provider-owned config while registering generated native roles."""
    path = OPENCODE_DIR / "opencode.json"
    if not path.is_file():
        return
    config = json.loads(path.read_text())
    if "hackerone" in config.get("mcp", {}):
        config["mcp"]["h1-brain"] = config["mcp"].pop("hackerone")
    if "h1-brain" in config.get("mcp", {}):
        config["mcp"]["h1-brain"]["comment"] = (
            "HackerOne research MCP with scopes, personal history, and disclosed reports. "
            "Requires H1_USERNAME and H1_API_TOKEN."
        )
        config["mcp"]["h1-brain"]["command"] = [
            "/usr/bin/zsh", "-fc",
            "set -a; source ~/.zshrc >/dev/null 2>&1; set +a; exec /usr/bin/python3 "
            + str(REPO_ROOT / "scripts" / "run_platform_mcp.py") + " h1-brain",
        ]
    config["mcp"]["postimages"] = {
        "type": "local",
        "comment": "In-repo postimages.cc MCP (mcp_servers/postimages-mcp): hosts PoC media "
                   "(GIF/PNG) for report embeds. Needs POSTIMAGES_EMAIL/POSTIMAGES_PASSWORD/"
                   "POSTIMAGES_GALLERY.",
        "command": [
            "/usr/bin/zsh", "-fc",
            "set -a; source ~/.zshrc >/dev/null 2>&1; set +a; exec /usr/bin/python3 "
            + str(REPO_ROOT / "scripts" / "run_platform_mcp.py") + " postimages",
        ],
        "enabled": True,
    }
    task = config["agent"]["build"]["permission"]["task"]
    for role in REQUIRED_TASK_ROLES:
        task[role] = "allow"
    path.write_text(json.dumps(config, indent=2) + "\n")


def main() -> None:
    desired = _generate()
    if "--check" in sys.argv:
        problems = _problems()
        if problems:
            print("Not up to date: " + "; ".join(problems) + ". Run without --check to fix.")
            raise SystemExit(1)
        print(f".opencode/ harness is up to date ({len(desired)} file(s)).")
        return

    for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS + GENERATED_FILES + STALE_DIRS:
        target = OPENCODE_DIR / name
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
    for rel, content in desired.items():
        target = OPENCODE_DIR / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    _update_required_config()
    print(f"Wrote {len(desired)} file(s) into .opencode/.")


if __name__ == "__main__":
    main()
