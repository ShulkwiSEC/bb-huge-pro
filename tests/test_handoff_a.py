"""Handoff between the early recon stages (discovery -> liveness -> port_scan -> tech_fingerprint -> cve_match / takeover / intel / cloud).

Pure python: temp run dirs, fake rows, no network, no real tools."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.pipelines.checkpoint import ScopeGuard
from app.pipelines.checkpoint.state import UnitFailure
from app.pipelines.recon import asset_intel, cloud_assets, cve_match, discovery, liveness, ports, takeover_scan, tech_fingerprint
from app.pipelines.recon.liveness.handoff import own_rows, web_targets
from app.services import cve_match as svc

CHUNKS = {"liveness": 500, "port_scan": 100, "tech_fingerprint": 50, "cve_match": 20, "takeover_scan": 25, "asset_intel": 25}
STATE = {"target": "example.test", "chunk_sizes": CHUNKS}
GUARD = ScopeGuard(["*.example.test", "example.test"])


def write(run_dir: Path, name: str, rows: list) -> None:
    (run_dir / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def live(host, **extra):
    return {"identifier": host, "live": True, "resolved": True, "url": f"https://{host}", "tech": [], "ips": ["192.0.2.1"], "cname": [], **extra}


class RunDirCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_dir = self.root / "example-20260101-abc"
        self.run_dir.mkdir()


class WebTargetsTest(RunDirCase):
    def test_one_view_merges_final_same_host_url_and_port_scan_web_services(self):
        write(self.run_dir, "liveness.jsonl", [
            live("a.example.test", url="http://a.example.test", final_url="https://a.example.test/login", tech=["Nginx:1.18.0"], status_code=301),
            live("b.example.test", final_url="https://evil.other.test/"),                  # cross-host/out-of-scope redirect: keep the probed url
            live("dead.example.test", live=False, url=None),
            live("out.other.test"),
        ])
        write(self.run_dir, "ports.jsonl", [
            {"identifier": "a.example.test", "ip": "192.0.2.1", "port": 8443, "web": {"url": "https://a.example.test:8443", "tech": ["Tomcat:9.0.1"], "server": "Apache-Coyote"}},
            {"identifier": "a.example.test", "ip": "192.0.2.1", "port": 22, "web": None},
            {"identifier": "out.other.test", "ip": "192.0.2.9", "port": 8080, "web": {"url": "http://out.other.test:8080"}},
        ])
        targets = web_targets(self.run_dir, GUARD)
        self.assertEqual([(t["identifier"], t["url"], t["source"]) for t in targets], [
            ("a.example.test", "https://a.example.test/login", "liveness"),
            ("a.example.test", "https://a.example.test:8443", "port_scan"),
            ("b.example.test", "https://b.example.test", "liveness")])
        self.assertEqual(targets[1]["tech"], ["Tomcat:9.0.1"])

    def test_upstream_is_read_from_this_run_only(self):
        other = self.root / "zzz-20260202-def"  # a newer sibling run (maybe another target) must never leak in
        other.mkdir()
        write(other, "liveness.jsonl", [live("stale.example.test")])
        self.assertEqual(own_rows(self.run_dir, "liveness"), [])
        self.assertEqual(web_targets(self.run_dir, GUARD), [])


class LivenessTest(RunDirCase):
    def test_build_input_does_not_borrow_another_runs_discovery(self):
        other = self.root / "zzz-20260202-def"
        other.mkdir()
        write(other, "discovery.jsonl", [{"category": "subdomain", "value": "stale.example.test"}])
        _, rows, _ = liveness.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual(rows, ["example.test"])

    def test_final_url_and_resolved_come_from_what_httpx_saw(self):
        row = liveness._http_row({"host": "a.example.test", "input": "a.example.test", "url": "http://a.example.test", "status_code": 301,
                                  "location": "https://a.example.test/app", "host_ip": "192.0.2.1"}, self.run_dir, {})
        self.assertEqual((row["final_url"], row["resolved"], row["live"]), ("https://a.example.test/app", True, True))
        failed = liveness._http_row({"host": "x.example.test", "url": "http://x.example.test", "failed": True}, self.run_dir, {"ips": [], "cname": []})
        self.assertEqual((failed["final_url"], failed["resolved"], failed["live"]), (None, False, False))

    def test_cname_only_host_is_probed_and_dnsx_uses_the_resolver_list(self):
        dnsx = [json.dumps({"host": "ok.example.test", "a": ["192.0.2.1"]}), json.dumps({"host": "dangling.example.test", "cname": ["gone.herokuapp.com"]})]
        httpx_hit = json.dumps({"host": "ok.example.test", "url": "https://ok.example.test", "status_code": 200, "host_ip": "192.0.2.1"})
        calls = []

        def fake(state_path, stage, unit, args, **kwargs):
            calls.append((Path(args[0]).name, args, kwargs.get("input_text")))
            return dnsx if args[0].endswith("dnsx") else [httpx_hit]

        hosts = ["dangling.example.test", "nxdomain.example.test", "ok.example.test"]
        with patch.object(liveness, "_run_command", fake), patch.object(liveness, "_binary", side_effect=lambda n: f"/bin/{n}"), \
             patch.object(liveness, "load_state", return_value={"policy": {}}), patch.object(liveness, "_run_dir", return_value=self.run_dir):
            rows = {r["identifier"]: r for r in liveness.execute(Path("s"), {"seq": 1}, hosts).rows}
        self.assertIn("-r", calls[0][1])
        self.assertEqual(calls[1][2].split(), ["dangling.example.test", "ok.example.test"])  # probed: resolved + CNAME-only; NXDOMAIN with no CNAME is not
        self.assertTrue(rows["ok.example.test"]["live"])
        self.assertEqual((rows["dangling.example.test"]["live"], rows["dangling.example.test"]["resolved"]), (False, False))
        self.assertIn("takeover-candidate:heroku", rows["dangling.example.test"]["flags"])
        self.assertEqual(rows["nxdomain.example.test"]["cname"], [])


class TechFingerprintTest(RunDirCase):
    def _items(self):
        write(self.run_dir, "liveness.jsonl", [live("a.example.test", tech=["Nginx:1.18.0", "Vue.js"], server="nginx/1.18.0", final_url="https://a.example.test/home")])
        write(self.run_dir, "ports.jsonl", [{"identifier": "a.example.test", "ip": "192.0.2.1", "port": 8080, "web": {"url": "http://a.example.test:8080", "tech": ["Jetty:9.4.1"]}}])
        return tech_fingerprint.build_input(STATE, self.run_dir, GUARD)[1]

    def test_input_is_the_final_url_plus_alt_port_services_with_httpx_tech_attached(self):
        items = self._items()
        self.assertEqual([(i["url"], i["source"]) for i in items], [("http://a.example.test:8080", "port_scan"), ("https://a.example.test/home", "liveness")])
        self.assertEqual(items[1]["httpx_tech"], ["Nginx:1.18.0", "Vue.js"])

    def _run(self, items, whatweb_json):
        def fake(state_path, stage, unit, args, **kwargs):
            if whatweb_json is not None:
                next(Path(a.split("=", 1)[1]) for a in args if a.startswith("--log-json=")).write_text(whatweb_json)
            return []
        with patch.object(tech_fingerprint, "_run_command", fake), patch.object(tech_fingerprint, "_binary", return_value="/bin/whatweb"), \
             patch.object(tech_fingerprint, "load_state", return_value={"policy": {}}):
            return tech_fingerprint.execute(Path("s"), {"seq": 1}, items)

    def test_output_rows_merge_whatweb_and_httpx_tech(self):
        items = self._items()
        record = [{"target": "https://a.example.test/home/", "http_status": 200, "plugins": {"Apache": {"version": ["2.4.49"]}, "HTTPServer": {"string": ["Apache/2.4.49"]}}}]
        result = self._run(items, json.dumps(record))
        rows = {r["url"]: r for r in result.rows}
        home = rows["https://a.example.test/home"]
        self.assertEqual(home["tech"], ["Apache:2.4.49", "Nginx:1.18.0", "Vue.js"])
        self.assertTrue(home["whatweb"])
        self.assertEqual(rows["http://a.example.test:8080"]["tech"], ["Jetty:9.4.1"])  # whatweb saw nothing there: httpx tech still lands in tech.jsonl
        self.assertFalse(rows["http://a.example.test:8080"]["whatweb"])
        self.assertEqual(result.warnings, [])

    def test_exit_zero_without_json_is_a_warning_not_silent_success(self):
        result = self._run(self._items(), None)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("no usable JSON", result.warnings[0])
        self.assertEqual(len(result.rows), 2)  # httpx tech survives


class CveMatchTest(RunDirCase):
    def test_products_are_unioned_across_tech_rows_urls_and_port_scan(self):
        write(self.run_dir, "liveness.jsonl", [live("a.example.test", tech=["Vue.js"], server="nginx/1.18.0")])
        write(self.run_dir, "ports.jsonl", [{"identifier": "a.example.test", "ip": "x", "port": 8080, "web": {"url": "http://a.example.test:8080", "tech": ["Jetty"], "server": "Apache/2.4.49"}}])
        write(self.run_dir, "tech.jsonl", [
            {"identifier": "a.example.test", "url": "https://a.example.test", "tech": ["PHP:8.1.2"]},
            {"identifier": "a.example.test", "url": "http://a.example.test:8080", "tech": ["Apache Tomcat:9.0.50"]},   # same identifier, other url: must not overwrite
            {"identifier": "out.other.test", "url": "https://out.other.test", "tech": ["PHP:7.0.0"]}])
        _, rows, units = cve_match.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test"])
        self.assertEqual({(p["product"], p["version"]) for p in rows[0]["products"]},
                         {("php", "8.1.2"), ("tomcat", "9.0.50"), ("nginx", "1.18.0"), ("http_server", "2.4.49")})
        self.assertEqual(len(units), 1)

    def test_nvd_calls_poll_the_stop_check_before_every_request(self):
        class Stop(BaseException):
            pass

        def check():
            raise Stop

        with tempfile.TemporaryDirectory() as cache, patch("app.services.cve_match.requests.get") as get, patch("app.services.cve_match.time.sleep"):
            with self.assertRaises(Stop):
                svc.fetch_product("f5", "nginx", cache_dir=Path(cache), check=check)
        get.assert_not_called()

    def test_nvd_pacing_is_shared_through_a_file_and_waits_in_checked_slices(self):
        beats = []
        with tempfile.TemporaryDirectory() as cache, patch("app.services.cve_match.time.sleep") as sleep:
            (Path(cache) / ".nvd_pace").write_text(str(__import__("time").time()))  # another pipeline just called NVD
            svc._pace(Path(cache), lambda: beats.append(1))
        self.assertGreaterEqual(len(beats), 5)  # 6.5 s budget, polled about once a second
        self.assertTrue(sleep.called)


class TakeoverTest(RunDirCase):
    def test_dangling_cname_hosts_are_scanned_and_plain_cdn_hosts_are_not(self):
        write(self.run_dir, "liveness.jsonl", [
            live("dangling.example.test", live=False, resolved=False, ips=[], cname=["gone.s3.amazonaws.com"]),
            live("flagged.example.test", cname=["x.unknown-saas.io"], flags=["takeover-candidate:foo"]),
            live("heroku.example.test", cname=["app.herokuapp.com"], status_code=200),
            live("notfound.example.test", cname=["x.unknown-saas.io"], status_code=404),
            live("cdn.example.test", cname=["d1.cdn-front.net"], status_code=200),
            live("internal.example.test", cname=["www.example.test"], status_code=404),
            live("nocname.example.test"),
            live("out.other.test", live=False, resolved=False, ips=[], cname=["a.herokuapp.com"]),
        ])
        _, rows, _ = takeover_scan.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual([r["identifier"] for r in rows], ["dangling.example.test", "flagged.example.test", "heroku.example.test", "notfound.example.test"])
        self.assertTrue(rows[0]["dangling"])

    def test_it_never_scans_another_runs_liveness(self):
        other = self.root / "zzz-20260202-def"
        other.mkdir()
        write(other, "liveness.jsonl", [live("stale.example.test", live=False, resolved=False, ips=[], cname=["a.herokuapp.com"])])
        self.assertEqual(takeover_scan.build_input(STATE, self.run_dir, GUARD)[1], [])

    def test_a_clean_chunk_is_not_a_failure(self):
        with patch.object(takeover_scan, "_run_command", return_value=[]), patch.object(takeover_scan, "_binary", return_value="/bin/subzy"), \
             patch.object(takeover_scan, "rate_of", return_value=5):
            result = takeover_scan.execute(Path("s"), {"seq": 1}, [{"identifier": "a.example.test", "cname": ["x"]}])
        self.assertEqual(result.rows, [])


class AssetIntelTest(RunDirCase):
    def test_favicon_unit_clusters_its_own_items_and_never_rereads_liveness(self):
        write(self.run_dir, "liveness.jsonl", [live("a.example.test", favicon="1"), live("b.example.test", favicon="1"), live("c.example.test", favicon="2"), live("out.other.test", favicon="1")])
        _, rows, units = asset_intel.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test", "b.example.test", "c.example.test"])
        favicon = next(u for u in units if u["source"] == "favicon")
        self.assertEqual((favicon["input_start"], favicon["input_end"]), (0, 3))
        write(self.run_dir, "liveness.jsonl", [live("zzz.example.test", favicon="1")])  # changing liveness after the snapshot must not matter
        clusters = asset_intel.execute(Path("unused"), favicon, rows).rows
        self.assertEqual([c["hosts"] for c in clusters], [["a.example.test", "b.example.test"]])

    def test_no_live_hosts_means_no_invented_host(self):
        self.assertEqual(asset_intel.build_input(STATE, self.run_dir, GUARD)[1], [])

    def test_one_bad_waf_host_does_not_fail_the_chunk_but_a_kill_still_propagates(self):
        items = [{"identifier": "a.example.test", "url": "https://a.example.test"}, {"identifier": "b.example.test", "url": "https://b.example.test"}]
        waf = json.dumps([{"detected": True, "firewall": "Cloudflare", "manufacturer": "CF"}])

        def fake(state_path, stage, unit, args, **kwargs):
            if args[-1].endswith("a.example.test"):
                raise UnitFailure("timed out", retryable=True)
            Path(args[args.index("-o") + 1]).write_text(waf)
            return []

        with patch.object(asset_intel, "_run_command", fake), patch.object(asset_intel, "_binary", return_value="/bin/wafw00f"):
            result = asset_intel.execute(Path("s"), {"source": "wafw00f", "seq": 1}, items)
        self.assertEqual([r["identifier"] for r in result.rows], ["b.example.test"])
        self.assertEqual(len(result.warnings), 1)

        class Stop(BaseException):
            pass

        with patch.object(asset_intel, "_run_command", fake), patch.object(asset_intel, "_binary", return_value="/bin/wafw00f"), \
             patch.object(asset_intel, "stop_check", side_effect=Stop):
            with self.assertRaises(Stop):
                asset_intel.execute(Path("s"), {"source": "wafw00f", "seq": 1}, items)


class CloudAssetsTest(RunDirCase):
    def test_keyword_skips_country_registry_suffixes(self):
        self.assertEqual(cloud_assets.keyword("www.acme.co.uk"), "acme")
        self.assertEqual(cloud_assets.keyword("acme.com.br"), "acme")
        self.assertEqual(cloud_assets.keyword("acme.co"), "acme")
        self.assertEqual(cloud_assets.keyword("sub.acme.io"), "acme")

    def test_s3_cnames_from_liveness_become_exact_bucket_candidates(self):
        write(self.run_dir, "liveness.jsonl", [live("assets.example.test", cname=["media-bkt.s3.us-west-2.amazonaws.com"]),
                                               live("old.example.test", cname=["legacy.s3.amazonaws.com."]),
                                               live("x.example.test", cname=["foo.cloudfront.net"]),
                                               live("out.other.test", cname=["theirs.s3.amazonaws.com"])])
        _, rows, units = cloud_assets.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual(rows[0]["buckets"], ["legacy", "media-bkt"])
        self.assertEqual(len(units), 2)


class DiscoveryTest(unittest.TestCase):
    def test_permute_with_nothing_committed_warns(self):
        with patch.object(discovery, "_committed_subdomains", return_value=[]):
            result = discovery.execute(Path("s"), {"source": "permute", "seq": 1}, ["example.test"])
        self.assertEqual(result.rows, [])
        self.assertTrue(result.warnings)

    def test_only_names_under_the_target_are_kept(self):
        out = ["a.example.test", "A.Example.Test.", "example.test", "evil.other.test", "notexample.test"]
        with patch.object(discovery, "_run_command", return_value=out), patch.object(discovery, "_binary", return_value="/bin/x"):
            rows = discovery.execute(Path("s"), {"source": "assetfinder", "seq": 1}, ["example.test"]).rows
        self.assertEqual([r["value"] for r in rows], ["a.example.test", "example.test"])


class PortsTest(RunDirCase):
    def test_port_scan_reads_this_runs_liveness_only(self):
        write(self.run_dir, "liveness.jsonl", [live("a.example.test"), live("noip.example.test", resolved=False, ips=[])])
        _, rows, _ = ports.build_input(STATE, self.run_dir, GUARD)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test"])


if __name__ == "__main__":
    unittest.main()
