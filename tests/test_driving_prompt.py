"""Dynamic driving prompt + self-continuation loop.

`driving_prompt`/`hunt_state_is_idle` are pure (no portal). The `_run_steerable`
test fakes the SDK client to prove the idle branch re-queries from
`next_driving_prompt` until it returns None. See
documentations/tasks/dynamic-driving-prompt/.
"""

import asyncio
import unittest

from app.providers.instructions import (
    RECON_FIRST_PROMPT, driving_prompt, hunt_state_is_idle,
)
from app.providers import runtime as rt


class DrivingPromptTests(unittest.TestCase):
    def _state(self):
        return {
            "iteration": 3,
            "cost": 0.42, "budget": 3.0, "max_turns": 100, "elapsed_min": 35,
            "counts": {"observations": 7, "hypotheses": 2, "findings": 0},
            "hot_untested": 2,
            "observations": [
                {"id": 12, "priority": "hot", "title": "admin export", "rationale": "no rate limit"},
                {"id": 14, "priority": "hot", "title": "jwt alg none", "rationale": "accepted on /refresh"},
                {"id": 20, "priority": "warm", "title": "open redirect", "rationale": "param reflects"},
            ],
            "coverage_gaps": [{"endpoint": 5, "vuln_class": "idor", "id": 9}],
            "inbox": [{"id": "abc", "subject": "self-reg approved"}],
            "blocker": "scope_guard denied evil.com",
            "goal_item": "Test IDOR on /api/v2/orders",
        }

    def test_renders_live_state(self):
        out = driving_prompt({"name": "p"}, self._state())
        self.assertIn("iteration 3", out)
        self.assertIn("$0.42 / $3.00", out)
        self.assertIn("2 hot untested", out)
        self.assertIn("#12", out)
        self.assertIn("Test IDOR on /api/v2/orders", out)
        self.assertIn("resume check #9", out)
        self.assertIn("self-reg approved", out)
        self.assertIn("scope_guard denied evil.com", out)
        self.assertIn("Advance ONE item", out)

    def test_hot_before_warm(self):
        out = driving_prompt({}, self._state())
        self.assertLess(out.index("#12"), out.index("#20"))

    def test_empty_state_is_recon_seed(self):
        self.assertEqual(driving_prompt({}, {}), RECON_FIRST_PROMPT)
        self.assertEqual(driving_prompt({}, None), RECON_FIRST_PROMPT)

    def test_idle_detection(self):
        self.assertTrue(hunt_state_is_idle({}))
        self.assertTrue(hunt_state_is_idle({"counts": {"observations": 5}}))  # counts alone != actionable
        self.assertFalse(hunt_state_is_idle({"observations": [{"id": 1}]}))
        self.assertFalse(hunt_state_is_idle({"coverage_gaps": [{"id": 1}]}))
        self.assertFalse(hunt_state_is_idle({"pending_work": True}))


class _FakeClient:
    def __init__(self):
        self.queries = []

    async def query(self, prompt):
        self.queries.append(prompt)

    async def receive_response(self):
        for _ in ():  # a turn that produces no messages and ends immediately
            yield _

    async def interrupt(self):
        pass


class SelfContinuationTests(unittest.TestCase):
    def test_reprompts_until_none(self):
        async def never_operator():
            await asyncio.Event().wait()  # no operator message ever arrives

        calls = {"n": 0}

        async def next_driving_prompt():
            calls["n"] += 1
            return "continue-1" if calls["n"] == 1 else None

        client = _FakeClient()
        asyncio.run(rt._run_steerable(
            client, "seed", never_operator, lambda m: None, lambda e: None,
            next_driving_prompt=next_driving_prompt,
        ))
        # seed turn, then one self-continuation, then None ends the run
        self.assertEqual(client.queries, ["seed", "continue-1"])
        self.assertEqual(calls["n"], 2)

    def test_no_callback_ends_after_one_turn(self):
        async def never_operator():
            await asyncio.Event().wait()

        client = _FakeClient()
        asyncio.run(rt._run_steerable(
            client, "seed", never_operator, lambda m: None, lambda e: None,
        ))
        self.assertEqual(client.queries, ["seed"])


if __name__ == "__main__":
    unittest.main()
