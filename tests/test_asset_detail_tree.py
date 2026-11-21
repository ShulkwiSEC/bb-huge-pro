"""Site-tree building for the per-asset screen: path extraction, folder/leaf grouping, endpoint unification."""

import unittest
from types import SimpleNamespace

from app.services.asset_detail import _endpoint_record, _row_path, _row_record, _site_tree


class RowPathTest(unittest.TestCase):
    def test_path_field_wins_outright(self):
        self.assertEqual(_row_path({"path": "/admin", "url": "https://x/other"}), "/admin")

    def test_falls_back_to_url_shaped_fields_in_order(self):
        self.assertEqual(_row_path({"matched_at": "https://x/a"}), "/a")
        self.assertEqual(_row_path({"bundle_url": "https://x/b.js"}), "/b.js")
        self.assertEqual(_row_path({"url": "https://x/c?q=1"}), "/c")

    def test_value_only_rows_have_no_path(self):
        self.assertIsNone(_row_path({"cve": "CVE-2021-23017"}))
        self.assertIsNone(_row_path({"value": "sub.example.test"}))


class SiteTreeTest(unittest.TestCase):
    def test_nested_folders_and_method_tagged_leaves(self):
        records = [
            _row_record("run-1", "urls.jsonl", 0, {"path": "/admin/users", "method": "GET"}),
            _row_record("run-1", "bypass.jsonl", 0, {"url": "https://x/admin/secret", "method": "POST"}),
            _row_record("run-1", "cves.jsonl", 0, {"cve": "CVE-2021-23017"}),  # no path: excluded from the tree
        ]
        tree = _site_tree(records)
        self.assertIn("admin", tree["folders"])
        admin = tree["folders"]["admin"]
        self.assertEqual(set(admin["items"]), {"GET:users", "POST:secret"})
        self.assertEqual(admin["items"]["GET:users"], [records[0]["id"]])

    def test_root_level_path_becomes_root_leaf(self):
        tree = _site_tree([_row_record("run-1", "urls.jsonl", 0, {"path": "/", "method": "GET"})])
        self.assertIn("GET:/", tree["items"])

    def test_endpoint_record_is_unified_into_the_same_shape(self):
        endpoint = SimpleNamespace(id=7, method="GET", path="/login", protocol="https", status_code=401,
                                    live=True, auth_required=True, discovered_by="manual", notes="", checked_at=None)
        record = _endpoint_record(endpoint)
        self.assertEqual(record["id"], "ep-7")
        self.assertEqual(record["path"], "/login")
        self.assertEqual(record["flags"], ["authenticated"])
        tree = _site_tree([record])
        self.assertIn("GET:login", tree["items"])


if __name__ == "__main__":
    unittest.main()
