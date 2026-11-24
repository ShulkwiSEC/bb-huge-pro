"""Parsers and pure logic of the 2026-11 recon stages. No network, no scanner binaries."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.checkpoint import DEFAULT_CHUNKS, OUTPUT_FILES, STAGE_EXECUTE, STAGE_TOOLS, STAGES
from app.pipelines.checkpoint.policy import GATED, GATE_RATE
from app.pipelines.recon import api_discovery, historical, js_deep, static_files, asset_intel, change_monitor, cloud_assets, content_fuzz, js_endpoints, source_leaks, takeover_scan, vuln_probes
from app.pipelines.recon._common import dedup_urls

NEW = ("takeover_scan", "asset_intel", "cloud_assets", "content_fuzz", "source_leaks", "api_discovery", "js_endpoints", "js_deep", "static_files", "vuln_probes", "change_monitor")


class RegistryTest(unittest.TestCase):
    def test_every_new_stage_is_fully_registered(self):
        for stage in NEW:
            self.assertIn(stage, STAGES)
            self.assertIn(stage, OUTPUT_FILES)
            self.assertIn(stage, DEFAULT_CHUNKS)
            self.assertIn(stage, STAGE_EXECUTE)
            self.assertIn(stage, STAGE_TOOLS)
        self.assertEqual(len(set(OUTPUT_FILES.values())), len(OUTPUT_FILES))  # no two stages share an output file

    def test_active_stages_are_policy_gated_with_a_known_tool_class(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import tool_policy
        for stage in ("takeover_scan", "content_fuzz", "source_leaks", "api_discovery", "vuln_probes", "static_files"):
            self.assertIn(stage, GATE_RATE)
            self.assertNotIn(tool_policy.TOOL_CLASSES[GATED[stage]], tool_policy.PASSIVE_CLASSES)
        for tool in ("puredns", "alterx", "asnmap", "tlsx", "jsluice", "gitleaks", "s3scanner", "cloud_enum", "shodan", "graphw00f", "retire", "sourcemapper", "gospider", "hakrawler"):
            self.assertIn(tool, tool_policy.TOOL_CLASSES)


class ParserTest(unittest.TestCase):
    def test_subzy_keeps_only_vulnerable(self):
        text = json.dumps([{"subdomain": "a.x.test", "status": "vulnerable", "engine": "heroku"}, {"subdomain": "b.x.test", "status": "not vulnerable", "engine": ""}])
        rows = takeover_scan.parse_subzy(text, {"a.x.test": ["a.herokuapp.com"]})
        self.assertEqual([(r["identifier"], r["service"], r["cname"]) for r in rows], [("a.x.test", "heroku", ["a.herokuapp.com"])])
        self.assertEqual(takeover_scan.parse_subzy("null", {}), [])

    def test_jsluice_rows_merge_per_url(self):
        lines = [json.dumps(d) for d in (
            {"url": "/api/login", "queryParams": [], "bodyParams": ["user"], "method": "POST", "type": "$.post"},
            {"url": "/api/login", "queryParams": [], "bodyParams": [], "method": "", "type": "stringLiteral"},
            {"url": "/a?id=1", "queryParams": ["id"], "bodyParams": [], "method": "", "type": "fetch"})]
        rows = {r["value"]: r for r in js_endpoints.parse_jsluice(lines, {"identifier": "x.test", "url": "https://x.test/a.js"})}
        self.assertEqual(rows["/api/login"]["method"], "POST")
        self.assertEqual(rows["/api/login"]["params"], ["user"])
        self.assertEqual(rows["/a?id=1"]["method"], "GET")
        self.assertEqual(len(rows), 2)

    def test_ffuf_dirs_and_vhosts(self):
        data = {"results": [{"url": "https://x.test/admin", "status": 200, "length": 10, "words": 2, "input": {"FUZZ": "admin"}}]}
        self.assertEqual(content_fuzz.parse_ffuf(data, "x.test", "dirs", "x.test")[0]["path"], "/admin")
        vhost = content_fuzz.parse_ffuf({"results": [{"url": "https://1.2.3.4/", "status": 200, "input": {"FUZZ": "internal"}}]}, "x.test", "vhost", "x.test")
        self.assertEqual(vhost[0]["vhost"], "internal.x.test")

    def test_s3scanner_keeps_only_anonymously_readable_buckets(self):
        lines = [json.dumps({"bucket": {"name": "acme-dev", "exists": 1, "perm_all_users_read": "ALLOWED", "provider": "aws"}}),
                 json.dumps({"bucket": {"name": "acme-prod", "exists": 1, "perm_all_users_read": "DENIED"}}),
                 json.dumps({"bucket": {"name": "acme-x", "exists": 0}})]
        rows = cloud_assets.parse_s3scanner(lines, "acme.test")
        self.assertEqual([r["bucket"] for r in rows], ["acme-dev"])
        self.assertEqual(rows[0]["ownership"], "unverified")
        self.assertEqual(cloud_assets.keyword("www.acme.co.uk"), "co")  # ponytail: last-two-labels heuristic, same ceiling as liveness.flags_for
        self.assertEqual(cloud_assets.keyword("acme.com"), "acme")

    def test_cloud_enum_open_lines(self):
        rows = cloud_assets.parse_cloud_enum("Protected Google Bucket: https://gcs/x\nOPEN GOOGLE BUCKET: https://storage.googleapis.com/acme-dev\n", "acme.test")
        self.assertEqual([r["bucket"] for r in rows], ["https://storage.googleapis.com/acme-dev"])

    def test_dalfox_only_verified_findings(self):
        lines = [json.dumps({"type": "G", "param": "q"}), json.dumps({"type": "V", "param": "id", "payload": "<x>"})]
        self.assertEqual([r["param"] for r in vuln_probes.parse_dalfox(lines, {"identifier": "x.test", "url": "https://x.test/?id=1"})], ["id"])

    def test_gitleaks_rows_never_carry_the_secret(self):
        rows = source_leaks.parse_gitleaks([{"RuleID": "aws-key", "File": ".env", "Commit": "abcdef1234567890", "Secret": "REAL"}], "x.test", "https://x.test/.git/")
        self.assertNotIn("REAL", json.dumps(rows))

    def test_waf_and_favicon(self):
        self.assertEqual(asset_intel.parse_waf([{"detected": True, "firewall": "Cloudflare", "manufacturer": "Cloudflare Inc."}, {"detected": False, "firewall": "None"}], "x.test")[0]["value"], "Cloudflare")
        live = [{"identifier": "a.x.test", "favicon": "123"}, {"identifier": "b.x.test", "favicon": "123"}, {"identifier": "c.x.test", "favicon": "9"}, {"identifier": "d.x.test"}]
        clusters = asset_intel.favicon_clusters(live)
        self.assertEqual([c["hosts"] for c in clusters], [["a.x.test", "b.x.test"]])


class ContentProofTest(unittest.TestCase):
    def test_openapi_and_graphql_need_real_content(self):
        self.assertEqual(api_discovery.is_openapi('{"openapi":"3.0.0","info":{"title":"T"},"paths":{"/a":{}}}'), {"title": "T", "paths": 1})
        self.assertIsNone(api_discovery.is_openapi("<html>soft 404</html>"))
        self.assertIsNone(api_discovery.is_openapi('{"error":"not found"}'))
        self.assertTrue(api_discovery.is_graphql('{"data":{"__typename":"Query"}}'))
        self.assertFalse(api_discovery.is_graphql('{"errors":[{"message":"nope"}]}'))

    def test_git_and_env_proofs_reject_soft_404s(self):
        git = source_leaks.PROBES["/.git/HEAD"][1]
        env = source_leaks.PROBES["/.env"][1]
        self.assertTrue(git("ref: refs/heads/main\n"))
        self.assertFalse(git("<html>Not found</html>"))
        self.assertTrue(env("APP_KEY=abc\nDB_PASS=x\n"))
        self.assertFalse(env("<html><body>APP_KEY=abc</body></html>"))


class ProbeLogicTest(unittest.TestCase):
    def test_dedup_collapses_id_variants_but_keeps_distinct_parameter_sets(self):
        urls = ["https://x.test/p/1?id=1", "https://x.test/p/2?id=2", "https://x.test/p/2?id=2&sort=a", "https://x.test/q?id=1"]
        self.assertEqual(len(dedup_urls(urls, 50)), 3)
        self.assertEqual(len(dedup_urls(urls, 2)), 2)

    def test_redirect_candidates_only_mutate_redirect_looking_parameters(self):
        out = vuln_probes.redirect_candidates("https://x.test/login?next=/home&id=7")
        self.assertEqual([name for name, _ in out], ["next"])
        self.assertIn("bb-redirect-check.example.org", out[0][1])
        self.assertIn("id=7", out[0][1])
        self.assertEqual(vuln_probes.redirect_candidates("https://x.test/?id=7"), [])

    def test_redirect_and_cors_confirmation(self):
        item = {"identifier": "x.test", "url": "https://x.test/login?next=/home"}
        hit = (302, {"location": f"https://{vuln_probes.MARKER_HOST}/x"}, "")
        with patch.object(vuln_probes, "fetch", return_value=hit), patch.object(vuln_probes.time, "sleep"), \
             patch.object(vuln_probes, "rate_of", return_value=100):
            rows = vuln_probes.execute(Path("/unused"), {"source": "redirect"}, [item]).rows
        self.assertEqual([r["kind"] for r in rows], ["open_redirect"])
        miss = (302, {"location": "/home"}, "")
        with patch.object(vuln_probes, "fetch", return_value=miss), patch.object(vuln_probes.time, "sleep"), \
             patch.object(vuln_probes, "rate_of", return_value=100):
            self.assertEqual(vuln_probes.execute(Path("/unused"), {"source": "redirect"}, [item]).rows, [])
        cors = (200, {"access-control-allow-origin": vuln_probes.MARKER_ORIGIN, "access-control-allow-credentials": "true"}, "")
        with patch.object(vuln_probes, "fetch", return_value=cors), patch.object(vuln_probes.time, "sleep"), \
             patch.object(vuln_probes, "rate_of", return_value=100):
            rows = vuln_probes.execute(Path("/unused"), {"source": "cors"}, [item]).rows
        self.assertEqual(rows[0]["flags"], ["cors-reflect-credentials"])


class CrawlerTest(unittest.TestCase):
    def test_gospider_json_lines_become_urls(self):
        lines = [json.dumps({"source": "body", "type": "form", "output": "https://x.test/a"}), "garbage", json.dumps({"output": "mailto:a@x.test"}), json.dumps({"output": "https://x.test/b.js"})]
        self.assertEqual(historical.parse_gospider(lines), ["https://x.test/a", "https://x.test/b.js"])

    def test_every_live_host_gets_one_unit_per_crawler(self):
        state = {"target": "x.test", "chunk_sizes": {"historical_urls": 1}}

        class Guard:
            def allows(self, _):
                return True

        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            (run / OUTPUT_FILES["liveness"]).write_text("".join(json.dumps({"identifier": h, "url": f"https://{h}", "live": True}) + "\n" for h in ("a.x.test", "b.x.test")))
            _, _, units = historical.build_input(state, run, Guard())
        crawl = [u["source"] for u in units if u["source"] in historical.CRAWLERS]
        self.assertEqual(sorted(crawl), ["gospider"] * 2 + ["hakrawler"] * 2 + ["katana"] * 2)
        self.assertEqual(len({u["seq"] for u in units}), len(units))

    def test_gospider_skips_bare_ips_and_hakrawler_obeys_a_stated_rate_ceiling(self):
        with patch.object(historical, "_run_command", return_value=[json.dumps({"output": "https://x.test/n"})]) as run:
            urls, warnings = historical._crawl(Path("/unused"), {}, "gospider", [{"identifier": "1.2.3.4", "url": "https://1.2.3.4/"}, {"identifier": "x.test", "url": "https://x.test/"}], 2)
        self.assertEqual(urls, ["https://x.test/n"])
        self.assertEqual(run.call_count, 1)
        self.assertIn("-k", run.call_args.args[3])  # delay derived from the 2 rps ceiling
        self.assertEqual(len(warnings), 1)
        with patch.object(historical, "_run_command") as run:
            urls, warnings = historical._crawl(Path("/unused"), {}, "hakrawler", [{"identifier": "x.test", "url": "https://x.test/"}], 2)
        run.assert_not_called()
        self.assertEqual(urls, [])
        self.assertTrue(warnings)


class JsDeepTest(unittest.TestCase):
    ITEM = {"identifier": "x.test", "url": "https://x.test/a.js"}

    def test_secrets_are_masked_and_firebase_config_becomes_a_lead(self):
        lines = [json.dumps({"kind": "gcpKey", "data": {"key": "AIzaSyA1234567890abcdefghijklmnopqrstuv"}, "severity": "low",
                             "context": {"apiKey": "AIzaSy...", "projectId": "demo", "databaseURL": "https://demo.firebaseio.com"}})]
        rows = js_deep.parse_secrets(lines, self.ITEM)
        self.assertEqual([r["kind"] for r in rows], ["secret_candidate", "cloud_config"])
        self.assertNotIn("1234567890abcdef", json.dumps(rows))
        self.assertEqual(rows[1]["project"], "demo")

    def test_retire_keeps_only_components_with_known_vulnerabilities(self):
        data = {"data": [{"file": "a.js", "results": [
            {"component": "jquery", "version": "1.8.1", "vulnerabilities": [{"severity": "medium", "identifiers": {"CVE": ["CVE-2012-6708"], "summary": "XSS"}},
                                                                            {"severity": "high", "identifiers": {"CVE": ["CVE-2020-1"], "summary": "Other"}}]},
            {"component": "lodash", "version": "4.17.21", "vulnerabilities": []}]}]}
        rows = js_deep.parse_retire(data, self.ITEM)
        self.assertEqual([(r["component"], r["severity"], r["cves"]) for r in rows], [("jquery", "high", ["CVE-2012-6708", "CVE-2020-1"])])

    def test_only_hosts_with_no_dns_answer_are_dangling(self):
        items = [{"identifier": "x.test", "host": "gone.example", "found_on": "https://x.test/"}, {"identifier": "x.test", "host": "cdn.example", "found_on": "https://x.test/"}]
        rows = js_deep.dangling_hosts([json.dumps({"host": "cdn.example", "a": ["1.2.3.4"]})], items)
        self.assertEqual([r["value"] for r in rows], ["gone.example"])

    def test_units_cover_each_source_over_its_own_slice_of_the_input(self):
        class Guard:
            def allows(self, host):
                return host.endswith("x.test")

        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            write = lambda stage, rows: (run / OUTPUT_FILES[stage]).write_text("".join(json.dumps(r) + "\n" for r in rows))  # noqa: E731
            write("js_discovery", [{"identifier": "x.test", "url": "https://x.test/a.js", "found_on": "https://x.test/"},
                                   {"identifier": "evil", "url": "https://abandoned.example/lib.js", "found_on": "https://x.test/"}])
            write("historical_urls", [])
            write("js_endpoints", [{"kind": "sourcemap", "identifier": "x.test", "value": "https://x.test/a.js.map", "bundle_url": "https://x.test/a.js"}])
            _, rows, units = js_deep.build_input({"chunk_sizes": {"js_deep": 5}}, run, Guard())
        self.assertEqual([r["kind"] for r in rows], ["js", "map", "ext"])
        by_source = {u["source"]: rows[u["input_start"]:u["input_end"]] for u in units}
        self.assertEqual({k: [r["kind"] for r in v] for k, v in by_source.items()}, {"secrets": ["js"], "libs": ["js"], "sourcemap": ["map"], "external": ["ext"]})
        self.assertEqual(len({u["seq"] for u in units}), len(units))


class StaticFilesTest(unittest.TestCase):
    def test_candidates_are_risky_extensions_plus_backup_variants_of_code(self):
        out = static_files.candidates(["https://x.test/db.sql?x=1", "https://x.test/login.php", "https://x.test/a.png", "https://x.test/login.php.bak", "ftp://x/y.sql"], 50)
        self.assertEqual(sorted(out), sorted(["https://x.test/db.sql", "https://x.test/login.php.bak", "https://x.test/login.php.old", "https://x.test/login.php~",
                                              "https://x.test/login.php.orig", "https://x.test/login.php.save"]))

    def test_content_proof_rejects_html_and_plain_200s(self):
        proof = static_files.proof
        self.assertEqual(proof("https://x.test/b.zip", "application/zip", "PK\x03\x04rest"), "archive/db magic")
        self.assertIsNone(proof("https://x.test/b.zip", "text/html", "<html>Not Found</html>"))
        self.assertIsNone(proof("https://x.test/b.zip", "application/octet-stream", "just some text"))
        self.assertEqual(proof("https://x.test/d.sql", "text/plain", "-- MySQL dump 10.13\nCREATE TABLE users (id int);"), "sql dump")
        self.assertEqual(proof("https://x.test/.env", "text/plain", "A=1\nB=2\nC=3\n"), "config key=value")
        self.assertIsNone(proof("https://x.test/.env", "text/plain", "A=1\n"))
        self.assertEqual(proof("https://x.test/index.php.bak", "text/plain", "<?php\n$db='x';"), "raw php source")
        self.assertIsNone(proof("https://x.test/index.php.bak", "text/html", "<html>login</html>"))
        self.assertEqual(proof("https://x.test/app.log", "text/plain", "2026-01-01 10:00:00 ERROR boom\nTraceback (most recent call last):"), "log with traces")
        self.assertEqual(proof("https://x.test/a.js.map", "application/json", '{"version":3,"sources":["a.ts"]}'), "source map")


class ChangeMonitorTest(unittest.TestCase):
    def _run(self, root: Path, name: str, **files):
        run = root / name
        run.mkdir(parents=True)
        for stage, rows in files.items():
            (run / OUTPUT_FILES[stage]).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return run

    def test_diff_reports_only_new_items_with_the_host_they_belong_to(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = self._run(root, "old", discovery=[{"category": "subdomain", "value": "a.x.test"}], port_scan=[{"identifier": "a.x.test", "port": 80}],
                            js_discovery=[{"identifier": "a.x.test", "url": "https://a.x.test/app.js"}])
            new = self._run(root, "new", discovery=[{"category": "subdomain", "value": "a.x.test"}, {"category": "subdomain", "value": "new.x.test"}],
                            port_scan=[{"identifier": "a.x.test", "port": 80}, {"identifier": "a.x.test", "port": 8443}],
                            js_discovery=[{"identifier": "a.x.test", "url": "https://a.x.test/app.js"}, {"identifier": "a.x.test", "url": "https://a.x.test/new.js"}])
            rows = {(r["kind"], r["value"]): r["identifier"] for r in change_monitor.diff_runs(old, new)}
        self.assertEqual(rows, {("new_subdomain", "new.x.test"): "new.x.test", ("new_port", "a.x.test:8443"): "a.x.test", ("new_js", "https://a.x.test/new.js"): "a.x.test"})


if __name__ == "__main__":
    unittest.main()
