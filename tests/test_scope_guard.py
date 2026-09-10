import unittest

from app.scope_guard import check_target


class ScopeGuardTests(unittest.TestCase):
    IN = "example.com\n*.example.com\nhttps://api.other.test/v1\n# a comment\n"
    OUT = "admin.example.com\n*.internal.example.com\n"

    def _allow(self, url):
        allowed, _ = check_target(url, self.IN, self.OUT)
        return allowed

    def test_apex_and_subdomains_in_scope(self):
        self.assertTrue(self._allow("https://example.com/login"))
        self.assertTrue(self._allow("https://www.example.com/"))
        self.assertTrue(self._allow("http://deep.sub.example.com/x"))

    def test_url_scope_entry_matches_by_host(self):
        # scope entry was a URL; matching is by host, any path
        self.assertTrue(self._allow("https://api.other.test/v1/users"))
        self.assertTrue(self._allow("https://api.other.test/anything"))

    def test_out_of_scope_wins_over_in_scope(self):
        # admin.example.com matches the *.example.com in-rule but is excluded
        self.assertFalse(self._allow("https://admin.example.com/"))
        self.assertFalse(self._allow("https://vpn.internal.example.com/"))

    def test_unrelated_host_denied(self):
        self.assertFalse(self._allow("https://evil.com/"))
        self.assertFalse(self._allow("https://example.com.evil.com/"))  # no suffix bypass
        self.assertFalse(self._allow("https://notexample.com/"))

    def test_fail_closed(self):
        # empty in-scope → deny everything
        allowed, reason = check_target("https://example.com/", "", "")
        self.assertFalse(allowed)
        self.assertIn("fail closed", reason)
        # unparseable target → deny
        self.assertFalse(check_target("not a url", self.IN, self.OUT)[0])

    def test_reason_is_returned(self):
        allowed, reason = check_target("https://evil.com/", self.IN, self.OUT)
        self.assertFalse(allowed)
        self.assertIn("not in the program's scope", reason)


if __name__ == "__main__":
    unittest.main()


class RealWorldScopeFormatTests(unittest.TestCase):
    # the exact format from the live portal that fail-closed-denied everything
    IN = "- https://*.flagyard.com  (Flagyard platform and prod subdomains)\n"
    OUT = "- https://sso.tuwaiq.edu.sa  (shared SSO, out of scope)\n"

    def _c(self, url):
        return check_target(url, self.IN, self.OUT)

    def test_bulleted_wildcard_url_with_label_parses(self):
        # subdomains in scope
        self.assertTrue(self._c("https://api.flagyard.com/v1/challenges")[0])
        self.assertTrue(self._c("https://app.flagyard.com/")[0])
        # apex is included by a granted wildcard
        self.assertTrue(self._c("https://flagyard.com/")[0])

    def test_out_of_scope_sso_denied(self):
        allowed, reason = self._c("https://sso.tuwaiq.edu.sa/realms/main/.well-known/openid-configuration")
        self.assertFalse(allowed)

    def test_unrelated_still_denied(self):
        self.assertFalse(self._c("https://evil.com/")[0])
        self.assertFalse(self._c("https://flagyard.com.evil.com/")[0])
