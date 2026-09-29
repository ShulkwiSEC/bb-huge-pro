import os
import unittest
from unittest.mock import patch

from app.services.submit_guard import decide_submission


class SubmitGuardTests(unittest.TestCase):
    def test_no_approval_saves_local(self):
        action, reason = decide_submission("HackerOne", operator_approved=False)
        self.assertEqual(action, "save_local")

    def test_approved_ordinary_platform_submits(self):
        action, _ = decide_submission("HackerOne", operator_approved=True)
        self.assertEqual(action, "submit")

    def test_bugbountysa_blocked_without_env_and_agree(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BBSA_ALLOW_PUSH", None)
            action, reason = decide_submission("bugbounty.sa", operator_approved=True, agree=True)
            self.assertEqual(action, "blocked")
            self.assertIn("BBSA_ALLOW_PUSH", reason)

    def test_bugbountysa_blocked_without_agree(self):
        with patch.dict(os.environ, {"BBSA_ALLOW_PUSH": "1"}, clear=False):
            action, reason = decide_submission("bugbounty.sa", operator_approved=True, agree=False)
            self.assertEqual(action, "blocked")
            self.assertIn("--agree", reason)

    def test_bugbountysa_submits_only_with_env_plus_agree(self):
        with patch.dict(os.environ, {"BBSA_ALLOW_PUSH": "1"}, clear=False):
            action, _ = decide_submission("Bugbounty.sa", operator_approved=True, agree=True)
            self.assertEqual(action, "submit")


if __name__ == "__main__":
    unittest.main()
