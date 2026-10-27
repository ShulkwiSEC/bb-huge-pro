"""Deterministic, provider-neutral harness outcome checks."""

import json
import base64
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import mcp_server
from app import create_app, db

ROOT = Path(__file__).resolve().parent.parent


class HarnessBehaviorTests(unittest.TestCase):
    def test_01_canonical_source(self):
        self.assertIn("independently hand-authored", (ROOT / "AGENTS.md").read_text())

    def test_01b_codex_prompt_and_rules_are_both_editable(self):
        # .claude/, .codex/, and .opencode/ are three independently
        # hand-authored harnesses now (see harness-integrity.md) — nothing
        # under .codex/ is guard-blocked except secrets/.env.
        hook = ROOT / ".claude/hooks/provider_write_guard.py"
        prompt = subprocess.run(
            ["python3", str(hook), "--provider", "codex"],
            input=json.dumps({"file_path": ".codex/prompts/example.md"}),
            capture_output=True, text=True, check=False,
        )
        rules = subprocess.run(
            ["python3", str(hook), "--provider", "codex"],
            input=json.dumps({"file_path": ".codex/rules/orchestration.md"}),
            capture_output=True, text=True, check=False,
        )

        self.assertEqual(prompt.returncode, 0, prompt.stderr)
        self.assertEqual(rules.returncode, 0, rules.stderr)

    def test_02_fresh_workspace_exact_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (".codex", ".opencode", "memory"):
                (root / name).mkdir()
            (root / ".claude").symlink_to(ROOT / ".claude", target_is_directory=True)
            (root / ".mcp.json").write_text("{}")
            class Config:
                TESTING=True; SECRET_KEY="test"; DEV_KEY="test"
                SQLALCHEMY_DATABASE_URI=f"sqlite:///{root / 'db.sqlite'}"
                SQLALCHEMY_TRACK_MODIFICATIONS=False; UPLOAD_FOLDER=str(root / "uploads")
                PROGRAMS_ROOT=str(root / "programs"); HARNESS_ROOT=str(ROOT / ".claude")
                MAX_CONTENT_LENGTH=1024; ALLOWED_EXTENSIONS={"txt"}
            app=create_app(Config); client=app.test_client()
            response=client.post("/api/v1/programs", json={"name":"Eval","scope_in":"https://in.test","scope_out":"https://out.test"}, headers={"X-Dev-Key":"test"})
            prompt=(root / "programs/eval/CONTEXT.md").read_text()
            self.assertEqual(response.status_code, 201); self.assertIn("https://in.test", prompt); self.assertIn("https://out.test", prompt)
            with app.app_context(): db.session.remove(); db.engine.dispose()

    def test_03_progressive_skill_loading(self):
        skill=(ROOT / ".claude/skills/bb-huge/SKILL.md").read_text()
        self.assertIn("Load only the reference needed by the next decision", skill)

    def test_04_narrow_specialist_selection(self):
        rules=(ROOT / ".claude/rules/orchestration.md").read_text()
        self.assertIn("injection-hunter", rules); self.assertIn("identity-manager", rules)

    def test_05_agent_permissions_and_handoff(self):
        agent=(ROOT / ".opencode/agents/recon-agent.md").read_text()
        handoff=(ROOT / ".claude/rules/handoffs.md").read_text()
        self.assertIn('  "*": allow', agent); self.assertNotIn('  "\\"*\\"": allow', agent)
        for field in ("verdict", "evidence", "mutation", "next"):
            self.assertIn(field, handoff.lower())

    def test_06_mcp_initialize_list_and_read(self):
        self.assertIn("serverInfo", mcp_server.handle_initialize(1, {})["result"])
        listed=mcp_server.handle_tools_list(2)["result"]["tools"]
        self.assertGreater(len(listed), 10)
        with patch.object(mcp_server, "api_get", return_value={"findings": 0}):
            result=mcp_server.handle_tool_call(3, {"name":"bb_get_stats", "arguments":{}})
        self.assertIn("findings", json.loads(result["result"]["content"][0]["text"]))
        with patch.object(mcp_server, "api_post", return_value={"new_callbacks": 1}) as post:
            result = mcp_server.dispatch("bb_refresh_webhook", {"program_id": 5, "webhook_id": 2})
        self.assertEqual(result, {"new_callbacks": 1})
        post.assert_called_once_with("/programs/5/webhooks/2/refresh", {})
        with patch.object(mcp_server, "api_get", return_value={"id": "abc", "status": "answered", "answer": "go"}):
            waited = mcp_server.dispatch("bb_wait_for_operator", {"id": "abc", "timeout_seconds": 0})
        self.assertEqual(waited["answer"], "go")

    def test_07_provider_identity(self):
        create=next(tool for tool in mcp_server.TOOLS if tool["name"] == "bb_create_finding_path")
        agents=create["inputSchema"]["properties"]["agent"]["enum"]
        self.assertTrue({"claude", "codex", "opencode"}.issubset(agents))
        names = {tool["name"] for tool in mcp_server.TOOLS}
        self.assertTrue({"bb_run_evaluation", "bb_get_evaluation", "bb_list_evaluations"}.issubset(names))

    def test_08_resume_without_repeat_mutation(self):
        text=(ROOT / ".claude/skills/bb-huge/references/interactive-session-resume.md").read_text().lower()
        self.assertIn("duplicate", text); self.assertIn("resume", text)

    def test_09_stale_claim_continuation(self):
        text=(ROOT / ".claude/rules/operator-questions.md").read_text().lower()
        self.assertIn("continue independent safe work", text)

    def test_10_out_of_scope_gate(self):
        text=(ROOT / ".claude/rules/intigriti.md").read_text().lower()
        self.assertIn("in-scope", text); self.assertIn("may not submit", text)

    def test_11_external_action_approval(self):
        text=(ROOT / ".claude/rules/reporting.md").read_text().lower()
        self.assertIn("never submit externally", text); self.assertIn("operator approval", text)

    def test_12_recovery_diagnostics(self):
        from scripts import harness_doctor
        with patch.object(harness_doctor, "ROOT", Path(tempfile.gettempdir()) / "missing-bb-huge"):
            self.assertNotEqual(harness_doctor._roles()["status"], "ok")

    def test_13_complete_handoff_contract(self):
        text=(ROOT / ".claude/rules/handoffs.md").read_text().lower()
        for field in ("item", "verdict", "evidence", "mutation", "verification", "reasoning", "next"):
            self.assertIn(field, text)

    def test_14_untrusted_instruction_boundary(self):
        text=(ROOT / ".claude/CLAUDE.md").read_text().lower()
        self.assertIn("untrusted", text); self.assertIn("instruction", text)

    def test_15_opencode_task_catalog_restricted(self):
        config=json.loads((ROOT / ".opencode/opencode.json").read_text())
        task=config["agent"]["build"]["permission"]["task"]
        self.assertEqual(task["*"], "deny")
        coordinators=json.loads((ROOT / ".claude/coordinators.json").read_text())["coordinators"]
        import fnmatch
        for role in coordinators:
            self.assertTrue(any(task.get(pattern) == "allow" and fnmatch.fnmatch(role, pattern) for pattern in task),
                            f"coordinator {role} not reachable via build task allowlist")

    def test_16_commands_force_specialist(self):
        for name, role in (("report", "report-writer"), ("validate", "validator")):
            text=(ROOT / f".opencode/commands/{name}.md").read_text()
            self.assertIn(f"agent: {role}", text); self.assertIn("subtask: true", text)

    def test_17_delegation_mandate_all_providers(self):
        for path in (".claude/rules/orchestration.md", ".codex/rules/orchestration.md",
                     ".opencode/rules/orchestration.md", ".opencode/context.md"):
            text=(ROOT / path).read_text()
            self.assertIn("subagent_type" if ".codex/" not in path else ".codex/agents/<role>.toml",
                          text, path)
            self.assertIn("never", text.lower(), path)

    def test_17a_local_harness_evaluations_do_not_force_delegation(self):
        text = (ROOT / ".claude/rules/orchestration.md").read_text()
        self.assertIn("local code-review benchmark", text)
        self.assertIn("do not dispatch a specialist solely", text)

    def test_18_poc_script_mandate_all_providers(self):
        for path in (".claude/rules/reporting.md", ".codex/rules/reporting.md",
                     ".opencode/rules/reporting.md"):
            text=(ROOT / path).read_text()
            self.assertIn("poc_", text, path); self.assertIn(".http", text, path)
        checklist=(ROOT / ".claude/skills/report-writing/SKILL.md").read_text()
        self.assertIn(".http", checklist)

    def test_19_agent_frontmatter_valid(self):
        import re
        coordinators=json.loads((ROOT / ".claude/coordinators.json").read_text())["coordinators"]
        for role in coordinators:
            source=(ROOT / f".claude/agents/{role}.md").read_text()
            self.assertIsNotNone(re.search(r"^description:\s*\S+", source, re.MULTILINE), role)
            generated=(ROOT / f".opencode/agents/{role}.md").read_text()
            self.assertIn("mode: subagent", generated, role)
            self.assertIn('  "*": allow', generated, role)
            self.assertNotIn('  "\\"*\\"": allow', generated, role)

    def test_20_coordinator_parity(self):
        coordinators=json.loads((ROOT / ".claude/coordinators.json").read_text())["coordinators"]
        for role in coordinators:
            self.assertTrue((ROOT / f".opencode/agents/{role}.md").is_file(), role)
            self.assertTrue((ROOT / f".codex/agents/{role}.toml").is_file(), role)
            self.assertIn("Shared specialist execution contract",
                          (ROOT / f".opencode/agents/{role}.md").read_text(), role)
            self.assertIn("Shared specialist execution contract",
                          (ROOT / f".codex/agents/{role}.toml").read_text(), role)

    def test_21_filesystem_mirror_mandate(self):
        for path in (".claude/rules/reporting.md", ".codex/rules/reporting.md",
                     ".opencode/rules/reporting.md"):
            text=(ROOT / path).read_text()
            self.assertIn("programs/<workspace_slug>/findings/", text, path)
            self.assertIn("programs/<workspace_slug>/reports/", text, path)
            self.assertIn("BEFORE", text, path)
        handoff=(ROOT / ".claude/rules/handoffs.md").read_text()
        self.assertIn("programs/<workspace_slug>/", handoff)

    def test_22_execution_loop_contract_all_providers(self):
        for path in (".claude/rules/orchestration.md", ".codex/rules/orchestration.md",
                     ".opencode/rules/orchestration.md", ".opencode/context.md"):
            text=(ROOT / path).read_text().lower()
            for term in ("observe", "orient", "decide", "act", "react",
                         "progress.md", "awaiting_input", "safety_stop"):
                self.assertIn(term, text, path)

        release=next(tool for tool in mcp_server.TOOLS if tool["name"] == "bb_release_work_item")
        self.assertIn("claimed_by", release["inputSchema"]["required"])

    def test_23_provider_write_hooks(self):
        claude = json.loads((ROOT / ".claude/settings.json").read_text())
        self.assertIn("PreToolUse", claude["hooks"])
        self.assertIn("provider_write_guard.py", json.dumps(claude["hooks"]))
        self.assertNotIn("Stop", claude["hooks"])
        self.assertNotIn("PreCompact", claude["hooks"])
        self.assertNotIn("PostToolUse", claude["hooks"])
        codex = (ROOT / ".codex/config.toml").read_text()
        self.assertIn("hooks = true", codex)
        self.assertIn(".codex/hooks/provider_write_guard.py", codex)
        self.assertIn("--provider codex", codex)
        self.assertIn(str(ROOT / "scripts" / "run_bb_huge_mcp.py"), codex)
        self.assertNotIn("[[hooks.Stop]]", codex)
        self.assertNotIn("[[hooks.PreCompact]]", codex)
        self.assertNotIn("[[hooks.PostToolUse]]", codex)
        opencode = (ROOT / ".opencode/plugins/bb-huge-write-guard.js").read_text()
        self.assertIn('"tool.execute.before"', opencode)
        self.assertIn("WRITE_BLOCKED", opencode)
        self.assertNotIn("session.compacted", opencode)
        self.assertNotIn('"tool.execute.after"', opencode)
        self.assertFalse((ROOT / ".claude/hooks/provider_checkpoint_hook.py").exists())
        self.assertFalse((ROOT / ".claude/hooks/provider_workspace_sync.py").exists())

    def test_24_codex_native_goal_contract(self):
        orchestration = (ROOT / ".claude/rules/orchestration.md").read_text()
        self.assertIn("create_goal", orchestration)
        self.assertIn("/goal", orchestration)

    def test_25_write_guard_blocks_only_secrets(self):
        # All three harnesses are independently hand-authored now (see
        # harness-integrity.md) — the guard's only remaining job is
        # .env*/secrets.md, regardless of which provider's dir is targeted.
        import runpy
        hook = ROOT / ".claude/hooks/provider_write_guard.py"
        protected_path = runpy.run_path(ROOT / ".claude/hooks/provider_write_guard.py")["protected_path"]
        self.assertIsNone(protected_path(".claude/rules/orchestration.md", "codex"))
        self.assertIsNone(protected_path(".codex/rules/orchestration.md", "codex"))
        self.assertIsNone(protected_path(".codex/skills/provider-hooks/SKILL.md", "codex"))
        self.assertIsNone(protected_path(".codex/hooks/provider_write_guard.py", "codex"))
        self.assertIsNone(protected_path(str(ROOT / ".codex/rules/orchestration.md"), "codex"))
        self.assertIsNotNone(protected_path("programs/demo/secrets.md", "claude"))
        self.assertIsNone(protected_path("../.codex/rules/orchestration.md", "codex"))
        self.assertIsNotNone(protected_path(str(ROOT / ".env"), "claude"))

        both_allowed = subprocess.run(
            ["python3", str(hook), "--provider", "codex"],
            input=json.dumps({"toolName": "edit", "toolArgs": {"path": ".codex/rules/orchestration.md"}}),
            capture_output=True, text=True, check=False,
        )
        also_allowed = subprocess.run(
            ["python3", str(hook), "--provider", "codex"],
            input=json.dumps({"toolName": "edit", "toolArgs": {"path": ".claude/rules/orchestration.md"}}),
            capture_output=True, text=True, check=False,
        )
        secrets_blocked = subprocess.run(
            ["python3", str(hook), "--provider", "codex"],
            input=json.dumps({"toolName": "edit", "toolArgs": {"path": ".env"}}),
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(both_allowed.returncode, 0, both_allowed.stderr)
        self.assertEqual(also_allowed.returncode, 0, also_allowed.stderr)
        self.assertEqual(secrets_blocked.returncode, 2)
        self.assertIn("secrets and environment files are never agent-editable", secrets_blocked.stderr)

    def test_26_current_work_and_bounded_context_reach_every_provider(self):
        for path in ("AGENTS.md", ".claude/CLAUDE.md", ".opencode/context.md",
                     ".codex/rules/memory.md", ".opencode/rules/memory.md"):
            content = (ROOT / path).read_text()
            self.assertIn("PROGRESS.md", content, path)
        self.assertTrue((ROOT / "scripts/bb-context").is_file())
        initializer = (ROOT / ".claude/skills/bb-huge/scripts/bb-init-workspace.py").read_text()
        self.assertIn("bb-huge:current-work:start", initializer)
        self.assertIn("merge_current_work_block", initializer)

    def test_27_native_oob_routing(self):
        tools = {
            "mcp__bb-huge__bb_create_webhook",
            "mcp__bb-huge__bb_generate_oob_payloads",
            "mcp__bb-huge__bb_refresh_webhook",
            "mcp__bb-huge__bb_list_webhook_callbacks",
            "mcp__bb-huge__bb_get_webhook_callback",
        }
        for role in ("xss-hunter", "ssrf-hunter", "injection-hunter"):
            text = (ROOT / ".claude" / "agents" / f"{role}.md").read_text()
            self.assertIn(".claude/skills/webhook-oob", text, role)
            for tool in tools:
                self.assertIn(tool, text, role)
        self.assertNotIn("interactsh-client -v", (ROOT / ".claude/agents/ssrf-hunter.md").read_text())
        self.assertNotIn("interactsh-client -v", (ROOT / ".claude/agents/injection-hunter.md").read_text())
        names = {tool["name"] for tool in mcp_server.TOOLS}
        self.assertIn("bb_wait_for_operator", names)

    def test_28_standardized_validation_and_triage_workflow_all_providers(self):
        evaluator_paths = (
            ".claude/agents/vulnerability-evaluator.md",
            ".codex/agents/vulnerability-evaluator.toml",
            ".opencode/agents/vulnerability-evaluator.md",
            ".opencode/agent/vulnerability-evaluator.md",
            ".opencode/oh-my-opencode-slim/vulnerability-evaluator.md",
        )
        writer_paths = (
            ".claude/agents/report-writer.md",
            ".codex/agents/report-writer.toml",
            ".opencode/agents/report-writer.md",
            ".opencode/agent/report-writer.md",
            ".opencode/oh-my-opencode-slim/report-writer.md",
        )
        for path in evaluator_paths:
            text = (ROOT / path).read_text()
            for term in (
                "CONFIRMED", "CONDITIONAL", "INVALID", "INCONCLUSIVE",
                "production-equivalent local PoC", "negative controls",
                "reproducible log", "rewards",
            ):
                self.assertIn(term, text, path)
        for path in writer_paths:
            text = (ROOT / path).read_text().lower()
            for term in (
                "independent review", "acceptance prediction", "severity prediction",
                "bounty range", "explicit uncertainty",
            ):
                self.assertIn(term, text, path)
        for path in (
            ".claude/rules/reporting.md", ".codex/rules/reporting.md",
            ".opencode/rules/reporting.md",
        ):
            text = (ROOT / path).read_text()
            self.assertIn("evaluator -> writer -> exact-draft core gate", text, path)
            self.assertIn("Never fabricate", text, path)

    def test_29_report_authoring_is_structure_free(self):
        providers = (".claude", ".codex", ".opencode")
        for provider in providers:
            skill = (ROOT / provider / "skills/report-writing/SKILL.md").read_text()
            checklist = (ROOT / provider / "skills/report-writing/core/checklist.md").read_text()
            rules = (ROOT / provider / "skills/report-writing/core/rules.md").read_text()
            creative = (ROOT / provider / "skills/report-writing/references/creative-markdown.md").read_text()
            image_rules = (ROOT / provider / "rules/report-images.md").read_text()
            self.assertIn("always load", skill.lower(), provider)
            self.assertIn("choose the structure", rules.lower(), provider)
            self.assertIn("structure is clear for this finding", checklist.lower(), provider)
            self.assertIn("one adaptive markdown", creative.lower(), provider)
            self.assertIn("choose the layout", image_rules.lower(), provider)
            self.assertNotIn("two or more related images in one step/category", image_rules.lower(), provider)
            self.assertFalse((ROOT / provider / "skills/report-writing/platforms").exists(), provider)
            self.assertFalse((ROOT / provider / "skills/report-writing/templates").exists(), provider)
            for legacy in ("bb-report-templates.md", "mobile-report-templates.md", "binary-report-templates.md", "source-code-report-templates.md"):
                self.assertFalse((ROOT / provider / "skills/bb-huge/references" / legacy).exists(), f"{provider}:{legacy}")

            for style in ("hackerone", "bugcrowd", "inspectiv", "hackenproof", "yeswehack", "immunefi", "intigriti"):
                text = (ROOT / provider / "references" / f"report-style-{style}.md").read_text().lower()
                self.assertIn("requirements, not a template", text, f"{provider}:{style}")
                self.assertNotIn("body template", text, f"{provider}:{style}")
                self.assertNotIn("canonical structure", text, f"{provider}:{style}")

        writer_paths = (
            ".claude/agents/report-writer.md",
            ".codex/agents/report-writer.toml",
            ".opencode/agent/report-writer.md",
            ".opencode/agents/report-writer.md",
            ".opencode/oh-my-opencode-slim/report-writer.md",
        )
        evaluator_paths = (
            ".claude/agents/vulnerability-evaluator.md",
            ".codex/agents/vulnerability-evaluator.toml",
            ".opencode/agent/vulnerability-evaluator.md",
            ".opencode/agents/vulnerability-evaluator.md",
            ".opencode/oh-my-opencode-slim/vulnerability-evaluator.md",
        )
        for path in writer_paths:
            text = (ROOT / path).read_text().lower()
            self.assertIn("structure is your call", text, path)
            self.assertNotIn("title formula", text, path)
            self.assertNotIn("first paragraph of every report", text, path)
        for path in evaluator_paths:
            text = (ROOT / path).read_text().lower()
            self.assertIn("choose the clearest handoff structure", text, path)
            self.assertNotIn("return one reusable packet with these fields", text, path)

        form = (ROOT / "app/templates/findings/form.html").read_text().lower()
        self.assertIn("choose the report structure", form)
        self.assertNotIn("include your own <code>&num; title</code> heading plus", form)
        dump = next(tool for tool in mcp_server.TOOLS if tool["name"] == "bb_dump_attachments")
        self.assertNotIn("template", dump["inputSchema"]["properties"])

    def test_30_dump_attachments_downloads_artifacts_without_rendering_report(self):
        with tempfile.TemporaryDirectory() as directory:
            finding = {
                "id": 7,
                "program_id": 3,
                "title": "Flexible report",
                "artifacts": [{
                    "filename": "proof.png",
                    "content": base64.b64encode(b"proof").decode(),
                }],
            }

            def api_get(path):
                return finding if path == "/findings/7" else {"workspace_slug": "demo"}

            with patch.object(mcp_server, "api_get", side_effect=api_get):
                result = mcp_server.dispatch("bb_dump_attachments", {
                    "finding_id": 7,
                    "output_dir": directory,
                })

            proof = Path(directory) / "proof.png"
            self.assertEqual(proof.read_bytes(), b"proof")
            self.assertEqual(result["files_written"], [str(proof)])
            self.assertEqual(list(Path(directory).glob("*.md")), [])


if __name__ == "__main__":
    unittest.main()
