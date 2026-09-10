import os
import unittest
from unittest.mock import patch

from app.providers import build_run_options, preflight, describe_plan


PROGRAM = {
    "id": 7,
    "field": "web",
    "tech_stack": ["GraphQL", "JWT"],
    "platform": "hackerone",
    "scope_in": "example.com\n*.example.com",
    "scope_out": "",
    "workspace_slug": "acme",
}


class RuntimeOptionAssemblyTests(unittest.TestCase):
    def test_build_run_options_shape(self):
        opts = build_run_options(PROGRAM, "/ws/acme")
        self.assertEqual(opts["cwd"], "/ws/acme")
        self.assertEqual(opts["settingSources"], ["project", "user"])
        self.assertIn("bb-huge", opts["mcpServers"])
        self.assertIn("mcp__bb-huge__*", opts["allowedTools"])
        self.assertNotIn("maxBudgetUsd", opts)  # no cost cap by default (LLMOps + caching + compaction)
        self.assertTrue(opts["systemPrompt"]["exclude_dynamic_sections"])  # prompt caching
        # system prompt is the claude_code preset + the assembled append
        self.assertEqual(opts["systemPrompt"]["preset"], "claude_code")
        self.assertIn("Field: **web**", opts["systemPrompt"]["append"])
        self.assertIn("hunt-graphql", opts["systemPrompt"]["append"])  # tech skill routed in
        self.assertNotIn("resume", opts)

    def test_model_option_is_optional(self):
        # no model -> use CLI/device default (key absent)
        self.assertNotIn("model", build_run_options(PROGRAM, "/ws/acme"))
        # model set -> passed through for cost tuning
        opts = build_run_options(PROGRAM, "/ws/acme", model="claude-sonnet-5")
        self.assertEqual(opts["model"], "claude-sonnet-5")

    def test_resume_and_budget_override(self):
        opts = build_run_options(PROGRAM, "/ws/acme", budget_usd=5.0, resume_session_id="sess-9")
        self.assertEqual(opts["maxBudgetUsd"], 5.0)
        self.assertEqual(opts["resume"], "sess-9")

    def test_mcp_env_forwards_portal_config(self):
        with patch.dict(os.environ, {"BB_HUGE_URL": "http://127.0.0.1:5500", "DEV_KEY": "k"}, clear=False):
            opts = build_run_options(PROGRAM, "/ws/acme")
        env = opts["mcpServers"]["bb-huge"]["env"]
        self.assertEqual(env["BB_HUGE_URL"], "http://127.0.0.1:5500")
        self.assertEqual(env["DEV_KEY"], "k")

    def test_preflight_requires_scope(self):
        no_scope = {**PROGRAM, "scope_in": ""}
        ok, reason = preflight(no_scope, live=False)
        self.assertFalse(ok)
        self.assertIn("scope", reason)

    def test_preflight_dry_run_ok_without_keys(self):
        ok, reason = preflight(PROGRAM, live=False)
        self.assertTrue(ok)

    def test_preflight_live_needs_sdk_and_key(self):
        with patch("app.providers.runtime.sdk_available", return_value=False):
            ok, reason = preflight(PROGRAM, live=True)
        self.assertFalse(ok)
        self.assertIn("SDK", reason)

        with patch("app.providers.runtime.sdk_available", return_value=True), \
             patch("app.providers.runtime.auth_available", return_value=False):
            ok, reason = preflight(PROGRAM, live=True)
        self.assertFalse(ok)
        self.assertIn("auth", reason)

    def test_device_auth_counts_as_auth(self):
        from app.providers import auth_available
        with patch("app.providers.runtime.device_auth_present", return_value=True), \
             patch("app.providers.runtime.api_key_present", return_value=False):
            self.assertTrue(auth_available())

    def test_global_spend_ceiling_blocks(self):
        with patch.dict(os.environ, {"BB_HUGE_GLOBAL_SPEND_CEILING_USD": "10"}, clear=False):
            ok, reason = preflight(PROGRAM, running_total_usd=12.0, live=False)
        self.assertFalse(ok)
        self.assertIn("ceiling", reason)

    def test_describe_plan_is_safe_dry_run(self):
        with patch("app.providers.runtime.sdk_available", return_value=False):
            plan = describe_plan(PROGRAM, "/ws/acme")
        self.assertFalse(plan["runnable_live"])   # no SDK → not runnable, but no crash
        self.assertIn("options", plan)
        self.assertEqual(plan["options"]["cwd"], "/ws/acme")


class ScopeHookTests(unittest.TestCase):
    IN = "example.com\n*.example.com"
    OUT = "admin.example.com"

    def test_candidate_targets_extraction(self):
        from app.providers.runtime import candidate_targets
        self.assertEqual(candidate_targets("WebFetch", {"url": "https://api.example.com/x"}),
                         ["https://api.example.com/x"])
        # Bash: pull URLs out of the command
        self.assertEqual(
            candidate_targets("Bash", {"command": "curl -s https://evil.com/a && echo hi"}),
            ["https://evil.com/a"],
        )
        # local read tools carry no target
        self.assertEqual(candidate_targets("Read", {"file_path": "/etc/hosts"}), [])

    def test_scope_hook_denies_out_of_scope_and_allows_in_scope(self):
        import asyncio
        from app.providers.runtime import make_scope_hook
        denials = []
        hook = make_scope_hook(self.IN, self.OUT, on_deny=lambda *a: denials.append(a))

        async def run(tool, ti):
            return await hook({"tool_name": tool, "tool_input": ti}, "tid", {})

        # out of scope → deny
        out = asyncio.run(run("WebFetch", {"url": "https://evil.com/"}))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertTrue(denials)
        # excluded host → deny (out-of-scope wins)
        out = asyncio.run(run("WebFetch", {"url": "https://admin.example.com/"}))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        # in scope → allow (empty dict = no objection)
        self.assertEqual(asyncio.run(run("WebFetch", {"url": "https://api.example.com/"})), {})
        # portal tools always allowed
        self.assertEqual(asyncio.run(run("mcp__bb-huge__bb_log_observation", {"url": "https://evil.com"})), {})
        # local tool, no target → allow
        self.assertEqual(asyncio.run(run("Read", {"file_path": "x"})), {})
if __name__ == "__main__":
    unittest.main()


class PortalSinkTests(unittest.TestCase):
    def test_sink_posts_events_and_upserts_session_on_result(self):
        from app.providers.runtime import make_portal_sink
        calls = []
        sink = make_portal_sink(5, post=lambda path, body: calls.append((path, body)))

        sink({"type": "tool_call", "subtype": "WebFetch", "payload": {"input": {"url": "x"}}})
        sink({"type": "result", "subtype": "success", "payload": {"cost": 0.42, "turns": 3}})

        # event posts go to the program's events endpoint
        self.assertEqual(calls[0][0], "/programs/5/events")
        self.assertEqual(calls[0][1]["type"], "tool_call")
        # result also upserts the agent session with the cost, back to idle
        self.assertIn(("/programs/5/agent-session", {"status": "idle", "total_cost_usd": 0.42}), calls)

    def test_sink_never_raises_on_post_failure(self):
        from app.providers.runtime import make_portal_sink
        def boom(path, body):
            raise RuntimeError("portal down")
        sink = make_portal_sink(1, post=boom)
        sink({"type": "assistant", "payload": {"text": "hi"}})  # must not raise
