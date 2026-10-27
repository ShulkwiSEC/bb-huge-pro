"""Harness parity: .claude/, .codex/, and .opencode/ are three independently
hand-authored harnesses (see .claude/rules/harness-integrity.md) — none is
generated from another, so there is no sync-script output to diff against.
This suite instead asserts structural parity directly: every coordinator has
a parsable, correctly-shaped definition in all three harnesses, no harness
references another's runtime path, the three copies of cross-cutting doctrine
files stay byte-identical, and the write guard behaves identically in all
three. A failure here means a hand-authored copy drifted — fix it by hand in
that harness's own file; there is no generator to re-run."""

import json
import fnmatch
import re
import subprocess
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Doctrine files maintained byte-identical by hand across all three rules/
# dirs (see harness-integrity.md's own "maintained identically, by hand"
# note). A mismatch here means an edit to one copy wasn't propagated.
_IDENTICAL_ACROSS_HARNESSES = ["rules/harness-integrity.md"]


def _frontmatter(md_path: Path) -> dict:
    """Minimal YAML-frontmatter parse (name:/description: lines) — no yaml dep."""
    text = md_path.read_text()
    assert text.startswith("---\n"), f"{md_path} missing frontmatter"
    block = text.split("---", 2)[1]
    fm = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith(" "):
            key, val = line.split(":", 1)
            fm[key.strip()] = val.strip()
    return fm


class HarnessParityTests(unittest.TestCase):
    def setUp(self):
        self.coordinators = json.loads(
            (REPO / ".claude" / "coordinators.json").read_text()
        )["coordinators"]

    def test_every_coordinator_exists_in_all_harnesses(self):
        self.assertEqual(len(self.coordinators), len(set(self.coordinators)))
        for name in self.coordinators:
            claude = REPO / ".claude" / "agents" / f"{name}.md"
            codex = REPO / ".codex" / "agents" / f"{name}.toml"
            opencode = REPO / ".opencode" / "agents" / f"{name}.md"
            for p in (claude, codex, opencode):
                self.assertTrue(p.is_file(), f"missing {p.relative_to(REPO)}")

            fm = _frontmatter(claude)
            self.assertEqual(fm.get("name"), name)
            self.assertTrue(fm.get("description"))
            self.assertEqual(fm.get("tools"), '"*"')
            native = tomllib.loads(codex.read_text())
            self.assertEqual(native["name"], name)
            self.assertTrue(native["description"])
            self.assertFalse(native["developer_instructions"].lstrip().startswith("---"))
            self.assertIn("developer_instructions = '''", codex.read_text())
            self.assertEqual(_frontmatter(opencode).get("tools"), None,
                             f"{opencode}: tools: must be stripped for OpenCode")
            self.assertEqual(_frontmatter(opencode).get("mode"), "subagent")
            self.assertIn('  "*": allow', opencode.read_text())
            self.assertNotIn('  "\\"*\\"": allow', opencode.read_text())

    def test_every_agent_definition_has_matching_identity(self):
        for provider in (".claude", ".opencode"):
            for path in (REPO / provider / "agents").glob("*.md"):
                fm = _frontmatter(path)
                self.assertEqual(fm.get("name"), path.stem, f"{path}: name mismatch")
                self.assertTrue(fm.get("description"), f"{path}: empty description")
        self.assertEqual(
            {path.stem for path in (REPO / ".claude/agents").glob("*.md")},
            {path.stem for path in (REPO / ".codex/agents").glob("*.toml")},
        )

    def test_every_opencode_subagent_has_wildcard_permission(self):
        for directory in ("agents", "agent", "oh-my-opencode-slim"):
            for path in (REPO / ".opencode" / directory).glob("*.md"):
                text = path.read_text()
                if "mode: subagent" not in text:
                    continue
                self.assertIn('permission:\n  "*": allow', text, path)
                self.assertNotIn('  "*": deny', text, path)
                self.assertNotIn('  "\\"*\\"": allow', text, path)

    def test_doctrine_files_byte_identical_across_harnesses(self):
        for rel in _IDENTICAL_ACROSS_HARNESSES:
            claude_text = (REPO / ".claude" / rel).read_text()
            for provider in (".codex", ".opencode"):
                other = (REPO / provider / rel).read_text()
                self.assertEqual(
                    claude_text, other,
                    f".claude/{rel} drifted from {provider}/{rel} — "
                    "propagate the edit to the other copy by hand",
                )

    def test_write_guard_behaves_identically_across_harnesses(self):
        import importlib.util

        for provider in ("claude", "codex", "opencode"):
            path = REPO / f".{provider}" / "hooks" / "provider_write_guard.py"
            self.assertTrue(path.is_file(), path)
            spec = importlib.util.spec_from_file_location(f"guard_{provider}", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertIsNotNone(module.protected_path(".env", provider))
            self.assertIsNotNone(module.protected_path("secrets.md", provider))
            self.assertIsNone(module.protected_path(".codex/rules/orchestration.md", provider))
            self.assertIsNone(module.protected_path(".opencode/agent/new-persona.md", provider))
            self.assertIsNone(module.protected_path(".claude/agents/new-hunter.md", provider))

    def test_project_discovery_and_opencode_mcp_contracts(self):
        self.assertTrue((REPO / "AGENTS.md").is_file())
        self.assertTrue((REPO / ".agents" / "skills").is_dir())
        self.assertTrue((REPO / ".claude" / "skills" / "academic-paper-reviewer").is_symlink())
        # OpenCode is a fully independent harness: it owns its skills/hooks (never
        # borrows Claude's at runtime — harness-integrity).
        self.assertTrue((REPO / ".opencode" / "skills" / "bb-huge" / "SKILL.md").is_file())
        self.assertTrue((REPO / ".opencode" / "hooks" / "provider_write_guard.py").is_file())
        self.assertFalse((REPO / ".opencode" / "hooks" / "provider_checkpoint_hook.py").exists())
        self.assertTrue((REPO / ".codex" / "config.toml").is_file())
        codex_config = tomllib.loads((REPO / ".codex" / "config.toml").read_text())
        self.assertIn("agents", codex_config)
        self.assertEqual(codex_config["model_reasoning_effort"], "medium")
        self.assertEqual(
            codex_config["features"],
            {
                "browser_use": True,
                "browser_use_external": True,
                "browser_use_full_cdp_access": True,
                "enable_request_compression": True,
                "goals": True,
                "hooks": True,
                "memories": False,
                "multi_agent": True,
                "prevent_idle_sleep": True,
                "remote_compaction_v2": True,
                "shell_snapshot": True,
                "skill_search": True,
                "unified_exec": True,
                "unified_exec_tty": True,
            },
        )
        self.assertTrue(codex_config["agents"]["enabled"])
        self.assertEqual(codex_config["agents"]["max_concurrent_threads_per_session"], 3)
        self.assertEqual(codex_config["agents"]["default_subagent_reasoning_effort"], "medium")
        expected_routes = {
            "recon-agent": ("gpt-5.6-luna", "medium"),
            "xss-hunter": ("gpt-5.6-terra", "medium"),
            "ssrf-hunter": ("gpt-5.6-terra", "medium"),
            "injection-hunter": ("gpt-5.6-terra", "medium"),
            "chain-builder": ("gpt-5.6-sol", "high"),
            "validator": ("gpt-5.6-sol", "high"),
        }
        for role, (model, effort) in expected_routes.items():
            agent = tomllib.loads((REPO / ".codex" / "agents" / f"{role}.toml").read_text())
            self.assertEqual(agent["model"], model)
            self.assertEqual(agent["model_reasoning_effort"], effort)
        # Codex honors skills.config only from the global config layer, never a
        # project .codex/config.toml (verified via `codex debug prompt-input` and
        # `codex exec`), so we emit none and curate by materialization instead.
        self.assertNotIn("skills", codex_config)
        # The Codex skills list is budget-capped (~2% of context); the full ~350
        # library overflows it (strips all descriptions + omits skills). So only a
        # curated routing set is materialized into .codex/skills, and every skill
        # any canonical agent/rule names must be in that set.
        codex_skills = {p.name for p in (REPO / ".codex/skills").iterdir() if p.is_dir()}
        claude_skills = {p.name for p in (REPO / ".claude/skills").iterdir() if p.is_dir()}
        self.assertLess(len(codex_skills), len(claude_skills))
        self.assertLessEqual(len(codex_skills), 120)
        ref_re = re.compile(r"(?:\.claude|\.codex|\.opencode)/skills/([a-zA-Z0-9_-]+)")
        referenced = set()
        for role in (REPO / ".claude/agents").glob("*.md"):
            referenced.update(ref_re.findall(role.read_text()))
        referenced = {n for n in referenced if (REPO / ".claude/skills" / n / "SKILL.md").is_file()}
        self.assertTrue(referenced <= codex_skills,
                        f"agent-referenced skills missing from .codex catalog: {sorted(referenced - codex_skills)}")
        bb_huge_skill = (REPO / ".codex/skills/bb-huge/SKILL.md").read_text()
        self.assertIn("Do not activate it for", bb_huge_skill)
        self.assertIn("### Memory-first lookup", bb_huge_skill)
        self.assertIn("mcp_servers", codex_config)
        # Absolute launcher paths keep Codex working from nested program workspaces.
        bb_huge = codex_config["mcp_servers"]["bb-huge"]
        self.assertEqual(bb_huge["command"], "/usr/bin/zsh")
        self.assertEqual(bb_huge["args"][0], "-fc")
        self.assertIn("source ~/.zshrc", bb_huge["args"][1])
        self.assertIn("scripts/run_bb_huge_mcp.py", bb_huge["args"][1])
        self.assertEqual(codex_config["mcp_servers"]["cloakbrowser"]["command"], "npx")
        h1_brain = codex_config["mcp_servers"]["h1-brain"]
        self.assertEqual(h1_brain["command"], "/usr/bin/zsh")
        self.assertEqual(h1_brain["args"][0], "-fc")
        self.assertIn("source ~/.zshrc", h1_brain["args"][1])
        config = json.loads((REPO / ".opencode" / "opencode.json").read_text())
        server = config["mcp"]["bb-huge"]
        self.assertEqual(server["type"], "local")
        self.assertEqual(server["command"][:2], ["/usr/bin/zsh", "-fc"])
        self.assertIn("source ~/.zshrc", server["command"][2])
        self.assertTrue((REPO / ".opencode" / "run-bb-huge-mcp.py").is_file())
        self.assertEqual(config["mcp"]["h1-brain"]["command"][0], "/usr/bin/zsh")
        self.assertEqual(config["mcp"]["h1-brain"]["command"][1], "-fc")
        self.assertIn("source ~/.zshrc", config["mcp"]["h1-brain"]["command"][2])
        opencode_context = (REPO / ".opencode/context.md").read_text()
        # OpenCode loads its OWN skill, never Claude's (harness-integrity).
        self.assertIn(".opencode/skills/bb-huge/SKILL.md", opencode_context)
        self.assertNotIn(".claude/skills/bb-huge/SKILL.md", opencode_context)
        self.assertTrue((REPO / ".opencode/skills/bb-huge/SKILL.md").is_file())

    @unittest.skipUnless(shutil.which("opencode"), "OpenCode is not installed")
    def test_opencode_effective_agent_is_restricted_subagent(self):
        with tempfile.TemporaryFile(mode="w+") as output:
            result = subprocess.run(
                ["opencode", "debug", "agent", "recon-agent", "--pure"],
                cwd=REPO, stdout=output, stderr=subprocess.PIPE, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            output.seek(0)
            agent = json.load(output)
        self.assertEqual(agent["mode"], "subagent")
        self.assertTrue(agent["tools"]["task"])
        self.assertTrue(agent["tools"]["read"])
        self.assertTrue(agent["tools"]["webfetch"])

    @unittest.skipUnless(shutil.which("opencode"), "OpenCode is not installed")
    def test_opencode_primary_mode_permissions_and_handoffs(self):
        expected = {"bb-huge": set(self.coordinators)}
        self.assertEqual({p.stem for p in (REPO / ".opencode/modes").glob("*.md")}, {"bb-huge"})
        for old in ("hunt-unauthenticated", "hunt-authenticated", "assess"):
            self.assertFalse((REPO / f".opencode/agents/{old}.md").exists())
        for name, roles in expected.items():
            with self.subTest(mode=name), tempfile.TemporaryFile(mode="w+") as output:
                result = subprocess.run(
                    ["opencode", "debug", "agent", name, "--pure"], cwd=REPO,
                    stdout=output, stderr=subprocess.PIPE, text=True, timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                output.seek(0)
                agent = json.load(output)
            self.assertEqual(agent["mode"], "primary")
            self.assertTrue(agent["tools"]["task"])
            self.assertTrue(agent["tools"]["webfetch"])

            def action(tool, argument="*"):
                matches = [rule["action"] for rule in agent["permission"]
                           if fnmatch.fnmatchcase(tool, rule["permission"])
                           and fnmatch.fnmatchcase(argument, rule["pattern"])]
                return matches[-1]

            for role in self.coordinators + ["general", "explore"] + list(expected):
                self.assertEqual(action("task", role), "allow")
            for tool in ("bash", "read", "write", "edit", "apply_patch", "question",
                         "browser_navigate", "cloakbrowser_browser_navigate",
                         "bb-huge_bb_create_finding_path", "bugbounty.sa_submit_report"):
                self.assertEqual(action(tool), "allow", tool)
            self.assertEqual(action("bash", "bb-context assemble --task review --token-budget 2000"), "allow")
            self.assertEqual(action("edit", "app/models.py"), "allow")
            self.assertEqual(action("edit", "programs/hyves/findings/poc.html"), "allow")
            self.assertEqual(action("browser_navigate"), "allow")
            self.assertEqual(action("cloakbrowser_browser_navigate"), "allow")
            self.assertEqual(action("edit", "PROGRESS.md"), "allow")
            self.assertEqual(action("edit", str(REPO / "PROGRESS.md")), "allow")
            self.assertEqual(action("bb-huge_bb_get_program_brief"), "allow")
            self.assertEqual(action("bb-huge_bb_create_finding_path"), "allow")
            self.assertEqual(action("bugbounty.sa_submit_report"), "allow")
            mode = REPO / f".opencode/modes/{name}.md"
            self.assertTrue(mode.is_file())
            text = mode.read_text()
            self.assertIn("tools:", text)
            self.assertIn('  "*": true', text)
            self.assertIn("You are the lead orchestrator", text)
            self.assertIn("Verify artifacts and Portal", text)
            self.assertIn("Workers return", text)
            adapter = (REPO / f".opencode/agents/{name}.md").read_text()
            self.assertEqual(text.split("---", 2)[2], adapter.split("---", 2)[2])
            for phase in ("Reconnaissance and anonymous hunting", "Authenticated hunting",
                          "Controlled proof and impact", "Assessment and report preparation"):
                self.assertIn(phase, text)
            for term in ("without session cookies", "distinct controlled attacker/victim identities",
                         "self_registration_allowed", "TRIAGED", "Reference map"):
                self.assertIn(term, text)
            for role in self.coordinators:
                self.assertIn(role, text)
            for reference in re.findall(r"`(\.opencode/[^`<>]+)`", text):
                self.assertTrue((REPO / reference).exists(), reference)
            for term in ("PROGRESS.md", "bb-context assemble", "scope", "confidence",
                         "mutation accounting", "operator approval", ".opencode/rules/handoffs.md"):
                self.assertIn(term, text)
            self.assertNotIn(".claude/rules/", text)

    def test_codex_hooks_doctrine_reflects_independence(self):
        hooks_skill = (REPO / ".codex/skills/provider-hooks/SKILL.md").read_text()
        hooks_rule = (REPO / ".codex/rules/hooks.md").read_text()
        self.assertIn("independently hand-authored", hooks_skill)
        self.assertIn("independently hand-authored", hooks_rule)
        self.assertNotIn("regenerate .codex/hooks/", hooks_skill.lower())
        self.assertIn("Native Goal mode owns continuation", hooks_skill)

    def test_canonical_agents_do_not_reference_missing_opencode_skills(self):
        for path in (REPO / ".claude/agents").glob("*.md"):
            self.assertNotIn(".opencode/skills/", path.read_text(), path.name)

    def test_canonical_agent_skill_paths_exist(self):
        for path in (REPO / ".claude/agents").glob("*.md"):
            for name in re.findall(r"\.claude/skills/([^/`,)\s]+)", path.read_text()):
                self.assertTrue((REPO / ".claude/skills" / name).exists(), f"{path.name}: {name}")

    def test_mission_persistence_contract_exists_in_all_providers(self):
        for provider in (".claude", ".codex"):
            skill = (REPO / provider / "skills" / "bb-huge" / "SKILL.md").read_text()
            resume = (REPO / provider / "skills" / "bb-huge" / "references" /
                      "interactive-session-resume.md").read_text()
            orchestration = (REPO / provider / "rules" / "orchestration.md").read_text()
            self.assertIn("Mission Persistence Contract", skill)
            self.assertIn("do not mark the hunt blocked", resume)
            self.assertIn("Persistent mission ownership", orchestration)

    def test_harness_feedback_rule_exists_in_all_providers(self):
        for provider in (".claude", ".codex"):
            rule = (REPO / provider / "rules" / "harness-feedback.md").read_text()
            skill = (REPO / provider / "skills" / "bb-huge" / "SKILL.md").read_text()
            self.assertIn("Durable report and goal", rule)
            self.assertIn("Harness feedback ready to ship", rule)
            self.assertIn("Harness Improvement Feedback", skill)


if __name__ == "__main__":
    unittest.main()
