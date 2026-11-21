"""Program-policy gate: ban/allow verdicts must come only from real rule files (Policy.txt,
Out-of-Scope.txt, Rewards.txt, scope.yaml), never from PROGRESS.md — an execution log of the
hunter's own notes, not an authorization the program granted. Regression coverage for the bug
confirmed on hajjhealth-fmoh-gov-sd/kiwicom/mtn-group, where every false DENY quoted PROGRESS.md.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
import tool_policy  # noqa: E402


class ToolPolicyRuleSourceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ws = self.root / "programs" / "acme"
        self.ws.mkdir(parents=True)
        self.patcher = patch.object(tool_policy, "ROOT", self.root)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def _write(self, name, text):
        (self.ws / name).write_text(text)

    def test_progress_md_ban_language_never_denies(self):
        """A hunter's own PROGRESS.md status note ('no brute force; no DoS') is not a program rule."""
        self._write("PROGRESS.md", "conservative rate <=1 rps; no brute force; no DoS / data-modification.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")
        self.assertEqual(verdict["reason"], "class template_scan is active and the program rules contain no explicit scanning permission — fail closed; missing policy files: Policy.txt, Out-of-Scope.txt, Rewards.txt, scope.yaml")
        self.assertIsNone(verdict["deciding_quote"])  # the PROGRESS.md line must never surface as the reason

    def test_policy_txt_ban_still_denies_for_real(self):
        """The fail-closed safety net is untouched: a genuine rule-file prohibition still DENYs."""
        self._write("Policy.txt", "No automated scanners are permitted against this target.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")
        self.assertIn("automated scanner", verdict["deciding_quote"].lower())

    def test_policy_txt_explicit_allow_still_works(self):
        self._write("Policy.txt", "Automated scanning and fuzzing are allowed at a conservative rate.")
        verdict = tool_policy.evaluate("acme", tool="nuclei", rate=5)[0]
        self.assertEqual(verdict["verdict"], "ALLOW_WITH_LIMITS")

    def test_no_rule_files_at_all_fails_closed(self):
        self._write("PROGRESS.md", "Still mapping the surface, nothing scanned yet.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")
        self.assertIn("fail closed", verdict["reason"])


if __name__ == "__main__":
    unittest.main()


class GeneralAuthorizationLanguageTest(ToolPolicyRuleSourceTest):
    """"Safe Harbor"/"authorized" phrasing is the single most common real-world grant of permission
    (confirmed on kiwicom's actual HackerOne policy) and must not need a scan-technique keyword on
    the same line — but a denial must still win even when "no"/"not" sits nowhere near "authoriz"."""

    def test_safe_harbor_clause_grants_permission_without_a_scan_keyword(self):
        self._write("Policy.txt", "## Safe harbor\nActivities consistent with this policy are authorized.")
        verdict = tool_policy.evaluate("acme", tool="nuclei", rate=2)[0]
        self.assertEqual(verdict["verdict"], "ALLOW_WITH_LIMITS")
        self.assertIn("safe harbor", verdict["deciding_quote"].lower())

    def test_distant_negation_in_a_list_still_denies(self):
        """"No X, Y, or authorization ... was supplied" denies it even though "No" and "authorization"
        are not adjacent — a narrow proximity check on the negation word is not enough."""
        self._write("Policy.txt", "No public program policy, reward table, or authorization to contact the target was supplied.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")

    def test_not_authorized_denies(self):
        self._write("Policy.txt", "Active target testing is not authorized at this time.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")

    def test_authorize_in_a_url_path_is_not_a_permission_grant(self):
        """A finding description mentioning /oauth/authorize must never read as scanning permission."""
        self._write("Policy.txt", "Open redirect at /oauth/authorize for all subdomains")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")

    def test_pending_authorization_in_a_scope_exclusion_is_not_a_grant(self):
        """"excluded pending explicit operator authorization" is the opposite of granted — no negation
        word sits next to it, so only the testing-context requirement catches this one."""
        self._write("Out-of-Scope.txt", "Hosts discovered via CT, deliberately excluded pending explicit operator authorization, and any wildcard.")
        verdict = tool_policy.evaluate("acme", tool="nuclei")[0]
        self.assertEqual(verdict["verdict"], "DENY")


class PerClassBanScopeTest(ToolPolicyRuleSourceTest):
    """A ban on one technique must not silently deny every other active class too (confirmed real:
    programs/audible/Policy.txt's "no brute force, DoS" line was denying naabu/nuclei as well)."""

    def test_brute_force_ban_denies_content_discovery_not_port_scan_or_template_scan(self):
        self._write("Policy.txt", "Do not attempt to perform brute-force attacks, denial-of-service attacks that hinder service.")
        self.assertEqual(tool_policy.evaluate("acme", tool="dirb")[0]["verdict"], "DENY")
        self.assertEqual(tool_policy.evaluate("acme", tool="naabu")[0]["verdict"], "DENY")
        self.assertEqual(tool_policy.evaluate("acme", tool="nuclei")[0]["verdict"], "DENY")

    def test_rate_cap_hedge_does_not_trigger_the_blanket_automated_scanner_tier(self):
        """"automated scanners/tools is allowed... must not send more than 5 rps" is permission with
        a cap, not a ban — "not send more than N rps" must not read as "no automated scanner"."""
        self._write("Policy.txt", "Limited usage of automated scanners/tools is allowed with the required "
                                   "header applied and must be configured to not send more than 5 requests per second.")
        verdict = tool_policy.evaluate("acme", tool="nuclei", rate=5)[0]
        self.assertEqual(verdict["verdict"], "ALLOW_WITH_LIMITS")


class ScanPolicyOverrideTest(ToolPolicyRuleSourceTest):
    def test_allow_override_bypasses_every_heuristic(self):
        self._write("Policy.txt", "No automated scanners are permitted. Do not brute force anything.")
        self._write("scope.yaml", "scan_policy_override:\n  verdict: allow\n  rate: 3\n  note: confirmed with owner\n")
        verdict = tool_policy.evaluate("acme", tool="naabu")[0]
        self.assertEqual(verdict["verdict"], "ALLOW_WITH_LIMITS")
        self.assertEqual(verdict["rate_ceiling"], 3)
        self.assertIn("confirmed with owner", verdict["reason"])

    def test_deny_override_bypasses_an_explicit_allow(self):
        self._write("Policy.txt", "Safe harbor: all testing activities are authorized.")
        self._write("scope.yaml", "scan_policy_override:\n  verdict: deny\n  note: owner revoked verbally\n")
        verdict = tool_policy.evaluate("acme", tool="naabu")[0]
        self.assertEqual(verdict["verdict"], "DENY")
        self.assertIn("owner revoked verbally", verdict["reason"])

    def test_malformed_override_is_ignored_falls_back_to_heuristics(self):
        self._write("scope.yaml", "scan_policy_override:\n  verdict: maybe\n")
        verdict = tool_policy.evaluate("acme", tool="naabu")[0]
        self.assertEqual(verdict["verdict"], "DENY")
        self.assertIn("fail closed", verdict["reason"])
