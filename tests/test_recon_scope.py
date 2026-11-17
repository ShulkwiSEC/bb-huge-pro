"""Scope hygiene for pipeline targets: store links / app ids are not targets, out-of-scope always wins."""

import tempfile
import unittest
from pathlib import Path

from app.pipelines.checkpoint import ScopeBlocked, ScopeGuard, create_run, create_scope_runs, parse_scope_entries, scope_excludes, scope_targets

SCOPE_IN = """
1. **https://www.kiwi.com** main site
2. **\\*.kiwi.com** (wildcard)
3. **\\*.skypicker.com** (wildcard)
4. **com.skypicker.main** (Google Play app) https://play.google.com/store/apps/details?id=com.skypicker.main)"
5. https://itunes.apple.com/bs/app/kiwi-com/id657843853
6. https://auth.skypicker.com** and https://tequila.kiwi.com**
7. api.tequila.kiwi.com
"""
SCOPE_OUT = """**Bounty-ineligible assets (3)**

- https://rooms.kiwi.com — booking.com
- \\*email\\*skypicker.com (wildcard) — 3rd party
- \\*.coupons.kiwi.com — managed by third party

**Out-of-scope vulnerability classes**

- Kiwi.com email addresses leaked via JS files.
- User/email enumeration.
"""


class ScopeHygieneTest(unittest.TestCase):
    def test_store_listings_and_app_ids_are_never_targets_and_markdown_stars_are_stripped(self):
        entries = parse_scope_entries(SCOPE_IN)
        for bad in ("play.google.com", "itunes.apple.com", "com.skypicker.main"):
            self.assertFalse(any(bad in entry for entry in entries), bad)
        self.assertIn("https://auth.skypicker.com", entries)  # `**` from markdown bold removed
        self.assertTrue(all(not entry.endswith("*") for entry in entries))

    def test_targets_covered_by_a_wildcard_root_are_dropped(self):
        self.assertEqual(scope_targets(parse_scope_entries(SCOPE_IN)), ["kiwi.com", "skypicker.com"])
        self.assertEqual(scope_targets(["www.example.test", "api.example.test"]), ["api.example.test", "www.example.test"])  # no wildcard: keep both

    def test_excludes_come_from_url_and_star_bullets_only_never_from_prose(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(scope_excludes(SCOPE_OUT, temp), ["*.coupons.kiwi.com", "*email*skypicker.com", "rooms.kiwi.com"])
            Path(temp, "scope.yaml").write_text('out_of_scope:\n  - "status.kiwi.com"   # statuspage\n  - "*cars.kiwi.com"\n', encoding="utf-8")
            self.assertEqual(scope_excludes("", temp), ["*cars.kiwi.com", "status.kiwi.com"])

    def test_exclusion_always_wins_over_a_wildcard_in_scope(self):
        guard = ScopeGuard(["*.kiwi.com", "kiwi.com"], ["rooms.kiwi.com", "*email*kiwi.com", "*.coupons.kiwi.com"])
        self.assertTrue(guard.allows("www.kiwi.com"))
        self.assertTrue(guard.allows("api.kiwi.com"))
        for blocked in ("rooms.kiwi.com", "a.email.kiwi.com", "x.coupons.kiwi.com", "coupons.kiwi.com"):
            self.assertFalse(guard.allows(blocked), blocked)
        self.assertFalse(guard.allows("booking.com"))  # never in scope to begin with
        self.assertEqual(ScopeGuard(["a.example.test"]).snapshot(), {"entries": ["a.example.test"]})  # old snapshot shape unchanged

    def test_runs_skip_excluded_targets_and_freeze_the_exclusions(self):
        with tempfile.TemporaryDirectory() as temp:
            runs = create_scope_runs(temp, 1, "*.kiwi.com\nrooms.kiwi.com", exclude=["rooms.kiwi.com"])
            self.assertEqual([state["target"] for _, state, _ in runs], ["kiwi.com"])
            snapshot = (Path(runs[0][0]).parent.parent / runs[0][1]["run_id"] / "inputs" / "scope.snapshot.json").read_text()
            self.assertIn("rooms.kiwi.com", snapshot)
            with self.assertRaises(ScopeBlocked):
                create_run(temp, 1, "rooms.kiwi.com", ["*.kiwi.com"], exclude=["rooms.kiwi.com"])


class ExcludedHostsNeverReachLaterStagesTest(unittest.TestCase):
    def test_a_discovered_out_of_scope_host_is_not_probed_even_after_a_resume_with_new_exclusions(self):
        import json
        from app.pipelines.checkpoint import _run_dir, execute_run
        from tests.test_recon_pipeline import FakeExecutor

        scope = ["example.test", "*.example.test"]
        with tempfile.TemporaryDirectory() as temp:
            path, _, _ = create_run(temp, 1, "example.test", scope, exclude=["static.example.test"],
                                    chunks={"liveness": 1, "cve_match": 1, "cve_verify": 1, "port_scan": 1, "historical_urls": 1, "js_secret_mining": 1})
            state = execute_run(path, scope, executor=FakeExecutor(), current_excludes=["static.example.test"])
            run_dir = _run_dir(path, state)
            discovered = {json.loads(line)["value"] for line in (run_dir / "discovery.jsonl").read_text().splitlines()}
            probed = {json.loads(line)["identifier"] for line in (run_dir / "liveness.jsonl").read_text().splitlines()}
            self.assertIn("static.example.test", discovered)      # the tool did find it...
            self.assertNotIn("static.example.test", probed)       # ...but nothing ever touched it
            self.assertIn("api.example.test", probed)


if __name__ == "__main__":
    unittest.main()
