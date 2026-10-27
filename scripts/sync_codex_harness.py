#!/usr/bin/env python3
"""DEPRECATED — do not run. As of 2026-10-26, .codex/ is hand-authored
independently of .claude/, not generated from it (see
.claude/rules/harness-integrity.md). Running this would overwrite
hand-authored .codex/ content with stale, regenerated output. Kept for
reference only (e.g. the TOML-generation recipe when hand-authoring a new
Codex agent).

Original docstring, describing the now-abandoned generation model, preserved
below for that reference value:

Regenerate Codex rules, skills, and native agent-role config.

Why a copy instead of a symlink: a symlink makes .codex/rules/orchestration.md
and .claude/rules/orchestration.md the same bytes — including any literal
".claude/rules/..." text inside the prose. That's harmless when both paths
happen to resolve to the same file, but it means a Codex-facing rule or agent
definition can never say ".codex/..." about itself; it reads as depending on
Claude's directory to function even when nothing is actually broken.

.claude/ stays the single hand-authored source. This script copies rules/,
agents/, skills/ (dereferencing any inner symlinks — e.g. a marketplace skill
mirrored from .agents/skills/ — so .codex/'s copy is always plain files) and
rewrites operational ".claude/..." path references inside text files to
".codex/...".

Within files that ARE rewritten, ".claude/agent-memory/..." and
".claude/settings.json" are left alone even there — those name Claude-specific
artifacts (per-agent memory dirs and settings.json) that
have no direct Codex equivalent, so ".codex/agent-memory/..." would be a
path that doesn't exist rather than a corrected one.

Usage: python3 scripts/sync_codex_harness.py
       python3 scripts/sync_codex_harness.py --check   # exit 1 if .codex/ is stale
"""

import json
import re
import shlex
import shutil
import sys
import tomllib
from pathlib import Path

try:
    from repair_skill_links import rewrite_catalog_links
except ModuleNotFoundError:  # imported as scripts.sync_codex_harness in tests
    from scripts.repair_skill_links import rewrite_catalog_links

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_DIR = REPO_ROOT / ".claude"
CODEX_DIR = REPO_ROOT / ".codex"

SYNCED_DIRS = ["rules", "skills", "hooks", "references"]
SYNCED_FILES = ["coordinators.json", "mcp-catalog.json"]
GENERATED_DIRS = ["agents"]
GENERATED_FILES = ["config.toml", "prompts/bb-huge.md"]
STALE_DIRS = ["native-agents"]

# Rewrite every ".claude/X" to ".codex/X" except these two prefixes, which
# name Claude-only runtime artifacts with no Codex equivalent.
_PROTECTED = ("agent-memory", "settings.json")
_REWRITE_RE = re.compile(
    r"\.claude/(?!" + "|".join(re.escape(p) for p in _PROTECTED) + r")"
)

_TEXT_SUFFIXES = {".md", ".json", ".txt", ".yaml", ".yml"}

# Codex caps the model-visible skills list at ~2% of the context window (8 KB when
# unknown); over budget it strips ALL descriptions and silently omits skills. The
# full ~350-skill library overflows that, so Codex would browse skills half-blind.
# We therefore materialize into .codex/skills only a curated routing set — the
# always-useful methodology/routing skills below, UNIONED with every skill any
# canonical agent/rule/persona explicitly names (_referenced_skills). Skills left
# out stay in .claude/skills (Claude) and .agents/skills (marketplace) but are not
# discovered by Codex. Because our specialists load skills by explicit name and
# Codex loads a selected skill's full SKILL.md regardless of budget, this loses no
# skill we actually invoke while keeping the browse list fully described.
_KEEP_BASE = {
    "access-control", "agent-acceptance-test", "aikido-triage", "api-security",
    "authentication", "bb-huge", "bb-methodology", "business-logic",
    "cloakbrowser-automation", "essential-skills", "file-upload", "graphql", "hack",
    "hackerone-brain-mcp", "idor", "info-disclosure", "oauth", "path-traversal",
    "provider-hooks", "race-condition", "recon-and-methodology", "recon-scope-triage",
    "report-writing", "request-smuggling", "secure-code-review", "sqli", "ssrf",
    "subdomain-takeover", "web2-recon", "web3-audit", "xss", "webhook-oob",
}

# Native Codex role routing. Routine collection stays on Luna; exploit work uses
# Terra; subtle chaining/state/validation uses Sol. Unlisted development roles
# inherit the operator's selected model and the medium project default.
_CODEX_ROLE_ROUTE = {
    "recon-agent": ("gpt-5.6-luna", "medium"),
    "identity-manager": ("gpt-5.6-luna", "medium"),
    "js-recon-hunter": ("gpt-5.6-luna", "medium"),
    "access-control-hunter": ("gpt-5.6-terra", "medium"),
    "api-security-hunter": ("gpt-5.6-terra", "medium"),
    "auth-hunter": ("gpt-5.6-terra", "medium"),
    "csrf-cors-clickjacking-hunter": ("gpt-5.6-terra", "medium"),
    "exposure-hunter": ("gpt-5.6-terra", "medium"),
    "file-upload-traversal-hunter": ("gpt-5.6-terra", "medium"),
    "graphql-hunter": ("gpt-5.6-terra", "medium"),
    "injection-hunter": ("gpt-5.6-terra", "medium"),
    "report-writer": ("gpt-5.6-terra", "medium"),
    "ssrf-hunter": ("gpt-5.6-terra", "medium"),
    "xss-hunter": ("gpt-5.6-terra", "medium"),
    "business-logic-hunter": ("gpt-5.6-sol", "high"),
    "chain-builder": ("gpt-5.6-sol", "high"),
    "oauth-sso-hunter": ("gpt-5.6-sol", "high"),
    "race-condition-hunter": ("gpt-5.6-sol", "high"),
    "smuggling-cache-hunter": ("gpt-5.6-sol", "high"),
    "validator": ("gpt-5.6-sol", "high"),
    "web3-auditor": ("gpt-5.6-sol", "high"),
}

# Canonical files whose text explicitly names skills the roles must be able to load.
_SKILL_REF_RE = re.compile(r"(?:\.claude|\.codex|\.opencode)/skills/([a-zA-Z0-9_-]+)")


def _referenced_skills() -> set[str]:
    """Every skill named by a canonical agent/rule/persona/coordinator file that
    exists as a real skill. These are always kept so trimming can never strip a
    skill a specialist explicitly loads."""
    names: set[str] = set()
    roots = [
        CLAUDE_DIR / "agents",
        CLAUDE_DIR / "rules",
        CLAUDE_DIR / "provider-contexts",
        CLAUDE_DIR / "skills" / "bb-huge",
    ]
    files = [CLAUDE_DIR / "coordinators.json", CLAUDE_DIR / "CLAUDE.md", REPO_ROOT / "CLAUDE.md"]
    for root in roots:
        if root.is_dir():
            files.extend(p for p in root.rglob("*") if p.suffix in _TEXT_SUFFIXES)
    for f in files:
        if f.is_file():
            names.update(_SKILL_REF_RE.findall(f.read_text(errors="replace")))
    return {n for n in names if (CLAUDE_DIR / "skills" / n / "SKILL.md").is_file()}


def _kept_skills() -> set[str]:
    keep = set(_KEEP_BASE) | _referenced_skills()
    missing = {n for n in _KEEP_BASE if not (CLAUDE_DIR / "skills" / n / "SKILL.md").is_file()}
    if missing:
        raise SystemExit(f"_KEEP_BASE names missing from .claude/skills: {sorted(missing)}")
    return keep


def _source_files(name: str, keep_skills: set[str]):
    """Yield source/relative pairs, traversing curated skill symlinks too."""
    if name == "skills":
        roots = [
            (CLAUDE_DIR / "skills" / skill, Path("skills") / skill)
            for skill in sorted(keep_skills)
        ]
    else:
        roots = [(CLAUDE_DIR / name, Path(name))]
    for root, prefix in roots:
        if not root.is_dir():
            continue
        for source in root.rglob("*"):
            if not source.is_dir() and "__pycache__" not in source.parts and source.suffix != ".pyc":
                yield source, prefix / source.relative_to(root)

_CANONICAL_REFS = {
    "`.claude/` is the hand-authored source": "@@CANONICAL_ROOT@@ is the hand-authored source",
    "canonical `.claude/` source": "canonical @@CANONICAL_ROOT@@ source",
    "canonical `.claude/` sources": "canonical @@CANONICAL_ROOT@@ sources",
    "canonical `.claude/hooks/`": "canonical @@CANONICAL_HOOKS@@",
    "executable scripts under `.claude/hooks/`": "executable scripts under @@CANONICAL_HOOKS@@",
    "Canonical scripts live in `.claude/hooks/`": "Canonical scripts live in @@CANONICAL_HOOKS@@",
    "shared deterministic Python behavior in `.claude/hooks/`": (
        "shared deterministic Python behavior in @@CANONICAL_HOOKS@@"
    ),
}


def _rewrite(text: str) -> str:
    for source, placeholder in _CANONICAL_REFS.items():
        text = text.replace(source, placeholder)
    text = _REWRITE_RE.sub(".codex/", text)
    text = text.replace(
        "Specialist work MUST be delegated via the `Task` tool (`subagent_type=<role>`,\n"
        "e.g. `subagent_type=report-writer`) — never performed inline by the lead.",
        "Specialist work MUST be delegated through Codex's native agent mechanism, using\n"
        "the matching role from `.codex/agents/<role>.toml` — never performed inline by the lead.",
    )
    text = text.replace(
        "If the Task dispatch fails, record the exact error as the blocker;",
        "If native Codex agent dispatch is unavailable or fails, record the exact error as the blocker;",
    )
    text = text.replace("every Task tool call", "every specialist dispatch")
    # The shared orchestrator persona is authored in Claude's Task/`.md` terms;
    # Codex dispatches specialists natively and its agent files are `.toml`.
    text = text.replace(
        "Delegate specialist work through Task with `subagent_type=<role>`.",
        "Delegate specialist work through Codex's native agent mechanism (role `<role>`).",
    )
    text = text.replace("`.codex/agents/<role>.md`", "`.codex/agents/<role>.toml`")
    return (
        text.replace("@@CANONICAL_ROOT@@", "`.claude/`")
        .replace("@@CANONICAL_HOOKS@@", "`.claude/hooks/`")
        .replace("@@PROVIDER@@", "codex")
    )


def _normalize_skill(text: str) -> str:
    """Repair the common generated-source typo `---## Heading` at EOF of YAML.

    Keep the hand-authored source untouched while ensuring Codex receives valid
    frontmatter. Other malformed frontmatter is reported by validation.
    """
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end >= 0:
            close_end = end + 4
            if text[close_end:close_end + 2] == "##":
                text = text[:close_end] + "\n\n" + text[close_end:]
        # YAML interprets multiple bracketed placeholders as one malformed
        # flow sequence; quote the common CLI hint form before Codex parses it.
        text = re.sub(
            r'(?m)^(argument-hint:\s+)(\[[^\n]+\])\s+(\[[^\n]+\])\s*$',
            r'\1"\2 \3"',
            text,
        )
    return text


def _toml_literal(text: str) -> str:
    """Render Markdown safely without interpreting shell backslashes as TOML escapes."""
    if "'''" in text:
        raise ValueError("agent instructions contain TOML literal-string delimiter: '''")
    return "'''\n" + text.rstrip() + "\n'''"


def _generate() -> dict[Path, bytes]:
    """Compute the full desired .codex/ tree as {relative_path: content}."""
    desired: dict[Path, bytes] = {}
    keep_skills = _kept_skills()

    for name in SYNCED_DIRS:
        for source, rel in _source_files(name, keep_skills):
            # harness-integrity.md names every provider dir by design — copy it
            # byte-for-byte; a .claude/->.codex/ rewrite would corrupt its comparison.
            if source.name == "harness-integrity.md":
                desired[rel] = source.read_bytes()
                continue
            if source.suffix in _TEXT_SUFFIXES:
                text = source.read_text(errors="replace")
                if source.name == "SKILL.md":
                    text = _normalize_skill(text)
                    text = rewrite_catalog_links(text, CLAUDE_DIR / "skills", keep_skills)
                text = _rewrite(text)
                desired[rel] = text.encode()
            else:
                desired[rel] = source.read_bytes()

    for name in SYNCED_FILES:
        source = CLAUDE_DIR / name
        if source.is_file():
            desired[Path(name)] = source.read_bytes()

    # Codex has no "mode"; its lead-orchestrator equivalent is a custom prompt
    # (/prompts:bb-huge) generated from the shared canonical persona so all three
    # providers stay in parity. Strip the OpenCode mode frontmatter, keep the body.
    persona = (CLAUDE_DIR / "provider-contexts" / "orchestrator.md").read_text()
    if persona.startswith("---"):
        persona = persona.split("---", 2)[2].lstrip("\n")
    desired[Path("prompts/bb-huge.md")] = _rewrite(persona).encode()

    # A project config layer is required for the installed role loader to scan
    # .codex/agents/. This empty table changes no operator policy.
    profile = "set -a; source ~/.zshrc >/dev/null 2>&1; set +a; exec "
    bb_huge_command = profile + shlex.join([
        "/usr/bin/python3", str(REPO_ROOT / "scripts" / "run_bb_huge_mcp.py")
    ])
    platform_commands = {
        name: profile + shlex.join([
            "/usr/bin/python3", str(REPO_ROOT / "scripts" / "run_platform_mcp.py"), name
        ])
        for name in ("bugcrowd", "yeswehack", "intigriti", "inspectiv", "postimages")
    }
    desired[Path("config.toml")] = (
        b'model_reasoning_effort = "medium"\n\n'
        b"[features]\n"
        b"browser_use = true\n"
        b"browser_use_external = true\n"
        b"browser_use_full_cdp_access = true\n"
        b"enable_request_compression = true\n"
        b"goals = true\n"
        b"hooks = true\n"
        b"memories = false\n"
        b"multi_agent = true\n"
        b"prevent_idle_sleep = true\n"
        b"remote_compaction_v2 = true\n"
        b"shell_snapshot = true\n"
        b"skill_search = true\n"
        b"unified_exec = true\n"
        b"unified_exec_tty = true\n\n"
        b"[hooks]\n"
        b"[[hooks.PreToolUse]]\n"
        b'matcher = "^(Write|Edit|MultiEdit|ApplyPatch|apply_patch)$"\n'
        b"[[hooks.PreToolUse.hooks]]\n"
        b'type = "command"\n'
        b"command = '/usr/bin/python3 \"$(git rev-parse --show-toplevel)/.codex/hooks/provider_write_guard.py\" --provider codex'\n"
        b"timeout = 10\n\n"
        b"[agents]\n"
        b"enabled = true\n"
        b"max_concurrent_threads_per_session = 3\n"
        b'default_subagent_reasoning_effort = "medium"\n\n'
        b"[mcp_servers.bb-huge]\n"
        + b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(bb_huge_command)}]\n\n'.encode()
        + b"[mcp_servers.cloakbrowser]\n"
        b'command = "npx"\n'
        b'args = ["-y", "cloakbrowser-mcp@latest"]\n\n'
        # Platform report MCPs — third-party, READ-ONLY intel; enabled by default.
        # Run scripts/setup_platform_mcps.sh once, then set the token(s) in .env or your
        # shell rc. Comment out any server you do not use to avoid startup errors.
        b"[mcp_servers.h1-brain]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps("set -a; source ~/.zshrc >/dev/null 2>&1; set +a; exec /usr/bin/python3 " + str(REPO_ROOT / "scripts" / "run_platform_mcp.py") + " h1-brain")}]\n\n'.encode()
        + b"[mcp_servers.bugcrowd]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(platform_commands["bugcrowd"])}]\n\n'.encode()
        + b"[mcp_servers.yeswehack]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(platform_commands["yeswehack"])}]\n\n'.encode()
        + b"[mcp_servers.intigriti]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(platform_commands["intigriti"])}]\n\n'.encode()
        # Inspectiv — in-repo server (mcp_servers/inspectiv-mcp); read-only intel,
        # submit_report is operator-gated. Needs INSPECTIV_API_TOKEN.
        + b"[mcp_servers.inspectiv]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(platform_commands["inspectiv"])}]\n\n'.encode()
        # Postimages — in-repo server (mcp_servers/postimages-mcp); hosts PoC media
        # (GIF/PNG) for report embeds. Needs POSTIMAGES_EMAIL/POSTIMAGES_PASSWORD/POSTIMAGES_GALLERY.
        + b"[mcp_servers.postimages]\n"
        b'command = "/usr/bin/zsh"\n'
        + f'args = ["-fc", {json.dumps(platform_commands["postimages"])}]\n'.encode()
    )

    agents = CLAUDE_DIR / "agents"
    specialist_contract = (CLAUDE_DIR / "provider-contexts" / "specialist.md").read_text()
    if agents.is_dir():
        for source in sorted(agents.glob("*.md")):
            canonical = source.stem
            text = source.read_text()
            description = ""
            if text.startswith("---"):
                _, frontmatter, text = text.split("---", 2)
                text = text.lstrip("\n")
                for line in frontmatter.splitlines():
                    if line.startswith("description:"):
                        description = line.split(":", 1)[1].strip()
            instructions = _rewrite(text + "\n\n" + specialist_contract)
            route = _CODEX_ROLE_ROUTE.get(canonical)
            config = (
                f"name = {json.dumps(canonical)}\n"
                f"description = {json.dumps(description)}\n"
                + (f"model = {json.dumps(route[0])}\n"
                   f"model_reasoning_effort = {json.dumps(route[1])}\n" if route else "")
                + f"developer_instructions = {_toml_literal(instructions)}\n"
            )
            desired[Path("agents") / f"{canonical}.toml"] = config.encode()

    return desired


def _current() -> dict[Path, bytes]:
    """What's actually on disk under .codex/ today, for the same relative
    paths this script owns — real files only, a stale symlink reads as
    absent so a full regenerate always replaces it."""
    current: dict[Path, bytes] = {}
    for name in SYNCED_DIRS:
        root = CODEX_DIR / name
        if not root.is_dir() or root.is_symlink():
            continue
        for path in root.rglob("*"):
            if path.is_file() and not path.is_symlink():
                current[path.relative_to(CODEX_DIR)] = path.read_bytes()
    for name in SYNCED_FILES:
        path = CODEX_DIR / name
        if path.is_file() and not path.is_symlink():
            current[Path(name)] = path.read_bytes()
    for name in GENERATED_FILES:
        path = CODEX_DIR / name
        if path.is_file() and not path.is_symlink():
            current[Path(name)] = path.read_bytes()
    for name in GENERATED_DIRS + STALE_DIRS:
        root = CODEX_DIR / name
        if root.is_dir() and not root.is_symlink():
            for path in root.rglob("*"):
                if path.is_file() and not path.is_symlink():
                    current[path.relative_to(CODEX_DIR)] = path.read_bytes()
    return current


def _diff(desired: dict[Path, bytes], current: dict[Path, bytes]):
    added = sorted(set(desired) - set(current))
    removed = sorted(set(current) - set(desired))
    changed = sorted(p for p in set(desired) & set(current) if desired[p] != current[p])
    return added, removed, changed


def _validation_problems(desired: dict[Path, bytes]) -> list[str]:
    problems = []
    try:
        registry = json.loads(desired[Path("coordinators.json")])["coordinators"]
        if len(registry) != len(set(registry)):
            problems.append("duplicate coordinator names")
    except (KeyError, TypeError, json.JSONDecodeError):
        return ["invalid coordinators.json"]
    for rel, content in desired.items():
        if rel.parts[:1] == ("agents",) and rel.suffix == ".toml":
            try:
                role = tomllib.loads(content.decode())
                if role.get("name") != rel.stem or not role.get("description") or not role.get("developer_instructions"):
                    problems.append(f"invalid native agent role: {rel}")
            except tomllib.TOMLDecodeError:
                problems.append(f"invalid native agent TOML: {rel}")
    return problems


def main() -> None:
    desired = _generate()

    if "--check" in sys.argv:
        problems = _validation_problems(desired)
        if desired != _generate():
            problems.append("generation is nondeterministic")
        for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS + GENERATED_FILES + STALE_DIRS:
            target = CODEX_DIR / name
            if target.is_symlink():
                problems.append(f".codex/{name} is still a symlink")
        added, removed, changed = _diff(desired, _current())
        if added:
            problems.append(f"{len(added)} file(s) missing from .codex/")
        if removed:
            problems.append(f"{len(removed)} stale file(s) in .codex/")
        if changed:
            problems.append(f"{len(changed)} file(s) out of date in .codex/")
        if problems:
            print("Not up to date: " + "; ".join(problems) + ". Run without --check to fix.")
            sys.exit(1)
        print(f".codex/ harness is up to date ({len(desired)} file(s)).")
        return

    for name in SYNCED_DIRS + SYNCED_FILES + GENERATED_DIRS + GENERATED_FILES + STALE_DIRS:
        target = CODEX_DIR / name
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)

    for rel, content in desired.items():
        target = CODEX_DIR / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    print(f"Wrote {len(desired)} file(s) into .codex/ (config.toml, rules/, agents/, skills/, registries).")


if __name__ == "__main__":
    main()
