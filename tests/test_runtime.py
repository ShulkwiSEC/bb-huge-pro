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
        self.assertEqual(opts["maxBudgetUsd"], 25.0)  # default
        # system prompt is the claude_code preset + the assembled append
        self.assertEqual(opts["systemPrompt"]["preset"], "claude_code")
        self.assertIn("Field: **web**", opts["systemPrompt"]["append"])
        self.assertIn("hunt-graphql", opts["systemPrompt"]["append"])  # tech skill routed in
        self.assertNotIn("resume", opts)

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
             patch("app.providers.runtime.api_key_present", return_value=False):
            ok, reason = preflight(PROGRAM, live=True)
        self.assertFalse(ok)
        self.assertIn("API key", reason)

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


if __name__ == "__main__":
    unittest.main()
