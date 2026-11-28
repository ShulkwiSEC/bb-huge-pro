"""Handoff of the crawl / probe / JS stages (historical_urls .. js_endpoints): what each build_input reads from upstream, with fake rows only."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.checkpoint.state import DEFAULT_CHUNKS, UnitFailure, UnitResult
from app.pipelines.recon import api_discovery, content_fuzz, dir_bruteforce, historical, js_discovery, js_endpoints, js_miner, source_leaks
from app.pipelines.recon.historical import handoff

T = "example.test"


class Guard:
    def allows(self, host):
        return host == T or host.endswith("." + T)


class Stop(BaseException):
    pass


def write(run, stage, rows):
    from app.pipelines.checkpoint.state import OUTPUT_FILES
    (run / OUTPUT_FILES[stage]).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def state(**policy):
    return {"target": T, "chunk_sizes": dict(DEFAULT_CHUNKS), "policy": policy}


def live(host, status=200, **extra):
    return {"identifier": host, "live": True, "url": f"https://{host}", "status_code": status, "ips": ["192.0.2.1"], "tech": [], **extra}


class HandoffBase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root / "pipelines" / "run-b"
        self.run.mkdir(parents=True)
        self.guard = Guard()

    def build(self, module, **policy):
        _, rows, units = module.build_input(state(**policy), self.run, self.guard)
        return rows, units


class WebTargetsTest(HandoffBase):
    def test_merges_port_scan_web_urls_pins_host_and_drops_dead_or_out_of_scope(self):
        write(self.run, "liveness", [live("a.example.test"), {**live("dead.example.test"), "live": False}, live("evil.test"),
                                     {**live("r.example.test"), "url": "https://other.example.test/login"}])
        write(self.run, "port_scan", [{"identifier": "a.example.test", "ip": "192.0.2.9", "port": 8443, "web": {"url": "https://a.example.test:8443", "status_code": 200, "tech": ["Tomcat"]}},
                                      {"identifier": "a.example.test", "ip": "192.0.2.1", "port": 443, "web": {"url": "https://a.example.test:443", "status_code": 200}},
                                      {"identifier": "a.example.test", "port": 22, "web": None}])
        write(self.run, "tech_fingerprint", [{"identifier": "a.example.test", "tech": ["Nginx:1.18"]}])
        targets = {t["origin"]: t for t in handoff.web_targets(self.run, self.guard)}
        self.assertEqual(set(targets), {"https://a.example.test", "https://a.example.test:8443", "https://r.example.test"})  # :443 is the same origin
        self.assertEqual(targets["https://r.example.test"]["url"], "https://r.example.test/")  # a redirect target never replaces the in-scope host
        self.assertEqual(targets["https://a.example.test:8443"]["tech"], ["Nginx:1.18", "Tomcat"])
        self.assertEqual(targets["https://a.example.test"]["ips"], ["192.0.2.1"])

    def test_reads_only_this_run_never_a_sibling_run(self):
        other = self.root / "pipelines" / "run-a"
        other.mkdir()
        write(other, "liveness", [live("old.example.test")])
        self.assertEqual(handoff.web_targets(self.run, self.guard), [])

    def test_best_hosts_first_so_a_cap_does_not_keep_the_alphabetical_head(self):
        write(self.run, "liveness", [live("a.example.test", 404), live("b.example.test", 403), live("z.example.test", 200)])
        self.assertEqual([t["identifier"] for t in handoff.web_targets(self.run, self.guard, cap=2)], ["z.example.test", "b.example.test"])


class CrawlStagesTest(HandoffBase):
    def setUp(self):
        super().setUp()
        write(self.run, "liveness", [live("a.example.test"), live("z.example.test", 200)])
        write(self.run, "port_scan", [{"identifier": "a.example.test", "ip": "192.0.2.1", "port": 8080, "web": {"url": "http://a.example.test:8080", "status_code": 200}}])

    def test_historical_crawls_alt_ports_and_runs_archives_per_discovered_apex(self):
        write(self.run, "discovery", [{"identifier": "x.example.test"}, {"identifier": "shop.other.test"}])
        rows, units = self.build(historical)
        self.assertIn("http://a.example.test:8080", {r["url"] for r in rows})
        self.assertEqual({u["source"] for u in units if "literal_items" not in u}, {"katana", "gospider", "hakrawler"})
        archive = {(u["source"], u["literal_items"][0]) for u in units if "literal_items" in u}
        self.assertEqual({root for _, root in archive}, {T})  # other.test is not in scope for this guard
        self.assertEqual(len({u["seq"] for u in units}), len(units))

    def test_historical_has_no_hakrawler_unit_when_the_program_states_a_rate(self):
        _, units = self.build(historical, historical_urls={"rate": 2.0})
        self.assertNotIn("hakrawler", {u.get("source") for u in units})

    def test_historical_rows_carry_the_exact_url_and_the_legacy_path(self):
        with patch.object(historical, "_run_command", return_value=["https://a.example.test:8080/x?y=1"]), patch.object(historical, "_binary", return_value="/bin/katana"), \
             patch.object(historical, "load_state", return_value={}), patch.object(historical, "check_stop", lambda p: None):
            result = historical.execute(Path("s"), {"source": "katana"}, [{"identifier": "a.example.test", "url": "http://a.example.test:8080"}])
        self.assertEqual((result.rows[0]["url"], result.rows[0]["path"]), ("https://a.example.test:8080/x?y=1", "/x?y=1"))

    def test_historical_one_failing_host_is_a_warning_not_a_lost_chunk(self):
        def run(state_path, stage, unit, command, **kw):
            if "dead" in command[2]:
                raise UnitFailure("boom")
            return ["https://ok.example.test/p"]
        items = [{"identifier": "dead", "url": "https://dead.example.test"}, {"identifier": "ok", "url": "https://ok.example.test"}]
        with patch.object(historical, "_run_command", run), patch.object(historical, "_binary", return_value="/bin/katana"), \
             patch.object(historical, "load_state", return_value={}), patch.object(historical, "check_stop", lambda p: None):
            result = historical.execute(Path("s"), {"source": "katana"}, items)
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(len(result.warnings), 1)

    def test_historical_stops_between_hosts(self):
        calls = []
        def stop(path):
            calls.append(1)
            if len(calls) > 2:
                raise Stop
        with patch.object(historical, "_run_command", return_value=[]), patch.object(historical, "_binary", return_value="/bin/katana"), \
             patch.object(historical, "load_state", return_value={}), patch.object(historical, "check_stop", stop), self.assertRaises(Stop):
            historical.execute(Path("s"), {"source": "katana"}, [{"identifier": str(i), "url": f"https://{i}.example.test"} for i in range(5)])

    def test_dir_bruteforce_takes_the_best_hosts_not_the_first_alphabetically(self):
        write(self.run, "liveness", [live("a.example.test", 404), live("b.example.test", 404), live("z.example.test", 200)])
        with patch.dict("os.environ", {"BB_DIRB_MAX_HOSTS": "1"}):
            rows, units = self.build(dir_bruteforce)
        self.assertEqual([r["url"] for r in rows], ["https://z.example.test/"])
        self.assertEqual(len(units), 1)

    def test_content_fuzz_vhost_only_on_origin_ips_and_seeds_skip_what_dirb_found(self):
        write(self.run, "liveness", [live("a.example.test", tech=["PHP"]), live("b.example.test"), live("c.example.test", ips=["192.0.2.7"], cdn="cloudflare")])
        write(self.run, "historical_urls", [{"identifier": "a.example.test", "path": "/portal/x?y=1", "protocol": "https"}, {"identifier": "a.example.test", "path": "/admin/", "protocol": "https"}])
        write(self.run, "dir_bruteforce", [{"identifier": "a.example.test", "path": "/admin/", "status": 200}])
        rows, units = self.build(content_fuzz)
        by = {}
        for r in rows:
            by.setdefault(r["identifier"], r)  # a also has an alt-port row from setUp, listed after its main origin
        self.assertTrue(by["a.example.test"]["vhost"])
        self.assertFalse(by["b.example.test"]["vhost"])  # same IP as a
        self.assertFalse(by["c.example.test"]["vhost"])  # CDN front door
        seed = by["a.example.test"]["seed"]
        self.assertIn("portal", seed)
        self.assertIn("phpinfo.php", seed)
        self.assertNotIn("admin", seed)
        self.assertEqual({u["source"] for u in units}, {"dirs", "vhost"})


class ProbeStagesTest(HandoffBase):
    def test_source_leaks_probes_app_directories_seen_upstream_on_every_live_origin(self):
        write(self.run, "liveness", [live("a.example.test")])
        write(self.run, "port_scan", [{"identifier": "a.example.test", "ip": "192.0.2.1", "port": 8443, "web": {"url": "https://a.example.test:8443", "status_code": 200}}])
        write(self.run, "historical_urls", [{"identifier": "a.example.test", "path": f"/app/{i}", "protocol": "https"} for i in range(3)])
        rows, _ = self.build(source_leaks)
        self.assertEqual({r["url"] for r in rows}, {"https://a.example.test", "https://a.example.test:8443"})
        self.assertEqual(next(r for r in rows if r["url"] == "https://a.example.test")["roots"], ["/app"])

    def test_source_leaks_skips_a_host_that_is_down_or_rate_limiting_and_checks_for_stop_between_requests(self):
        items = [{"identifier": "down.example.test", "url": "https://down.example.test", "roots": []}, {"identifier": "slow.example.test", "url": "https://slow.example.test", "roots": []},
                 {"identifier": "ok.example.test", "url": "https://ok.example.test", "roots": ["/app"]}]
        seen = []

        def fetch(url, **kw):
            seen.append(url)
            if "down" in url:
                return None
            if "slow" in url:
                return 429, {}, ""
            return (200, {}, "ref: refs/heads/main") if url.endswith("/app/.git/HEAD") else (404, {}, "")
        with patch.object(source_leaks, "fetch", fetch), patch.object(source_leaks, "pause", lambda p, s: None), patch.object(source_leaks, "rate_of", return_value=5), \
             patch.object(source_leaks, "_run_dir", return_value=self.run), patch.object(source_leaks, "_binary", return_value=None):
            result = source_leaks.execute(Path("s"), {}, items)
        self.assertEqual(sum("down" in u for u in seen), 1)
        self.assertEqual(sum("slow" in u for u in seen), 1)
        self.assertEqual([(r["kind"], r["url"]) for r in result.rows], [("exposed_git", "https://ok.example.test/app/.git/HEAD")])
        self.assertEqual(len(result.warnings), 2)
        calls = []
        def stop(p, s):
            calls.append(1)
            if len(calls) == 2:
                raise Stop
        seen.clear()
        with patch.object(source_leaks, "fetch", fetch), patch.object(source_leaks, "pause", stop), patch.object(source_leaks, "rate_of", return_value=5), \
             patch.object(source_leaks, "_run_dir", return_value=self.run), self.assertRaises(Stop):
            source_leaks.execute(Path("s"), {}, items[2:])
        self.assertEqual(len(seen), 1)

    def test_api_discovery_dead_host_costs_one_request_and_soft_404_pages_are_not_hits(self):
        items = [{"identifier": "dead.example.test", "url": "https://dead.example.test", "tech": [], "hints": []},
                 {"identifier": "soft.example.test", "url": "https://soft.example.test", "tech": ["Spring"], "hints": ["/v9/api-docs"]},
                 {"identifier": "ui.example.test", "url": "https://ui.example.test", "tech": [], "hints": []}]
        seen = []
        page = "<html>swagger-ui everywhere</html>"

        def fetch(url, **kw):
            seen.append(url)
            if "dead" in url:
                return None
            if "soft" in url:
                return 200, {}, page  # every path answers 200 with the same page
            return (200, {}, "<html>swagger-ui</html>") if url.endswith("/swagger-ui/") else (404, {}, "")
        with patch.object(api_discovery, "fetch", fetch), patch.object(api_discovery, "pause", lambda p, s: None), patch.object(api_discovery, "rate_of", return_value=5), \
             patch.object(api_discovery, "_binary", return_value=None):
            result = api_discovery.execute(Path("s"), {}, items)
        self.assertEqual(sum("dead" in u for u in seen), 1)
        self.assertEqual([(r["identifier"], r["kind"]) for r in result.rows], [("ui.example.test", "api_docs_ui")])
        self.assertTrue(any("dead.example.test" in w for w in result.warnings))

    def test_api_discovery_uses_tech_and_observed_paths(self):
        paths = api_discovery._paths({"tech": ["Spring Boot"], "hints": ["/svc/graphql", "/x/api-docs"]})
        self.assertIn("/actuator/env", paths[2])
        self.assertIn("/svc/graphql", paths[3])
        self.assertIn("/x/api-docs", paths[0])


class JsStagesTest(HandoffBase):
    def setUp(self):
        super().setUp()
        write(self.run, "liveness", [live("a.example.test"), live("b.example.test")])
        write(self.run, "historical_urls", [
            {"identifier": "a.example.test", "path": "/app/index.html", "protocol": "https", "discovered_by": "katana"},
            {"identifier": "a.example.test", "path": "/old.php?x=1", "protocol": "https", "discovered_by": "gau"},
            {"identifier": "a.example.test", "path": "/static/app.js", "protocol": "https", "discovered_by": "katana"},
            {"identifier": "gone.example.test", "path": "/stale.js", "protocol": "https", "discovered_by": "gau"},
            {"identifier": "a.example.test", "path": "/data.json", "protocol": "https", "discovered_by": "katana"},
        ])

    def test_js_discovery_pages_come_from_the_crawl_and_known_scripts_are_passed_through(self):
        rows, units = self.build(js_discovery)
        pages = [r["url"] for r in rows if r["kind"] == "page"]
        self.assertEqual(pages[:2], ["https://a.example.test", "https://b.example.test"])
        self.assertIn("https://a.example.test/app/index.html", pages)
        self.assertIn("https://a.example.test/old.php", pages)  # query stripped, archive pages after crawled ones
        self.assertNotIn("https://a.example.test/data.json", pages)
        self.assertEqual([r["url"] for r in rows if r["kind"] == "js"], ["https://a.example.test/static/app.js"])  # stale host dropped
        self.assertEqual({u["source"] for u in units}, {"subjs", "historical"})
        last = units[-1]
        self.assertEqual([r["kind"] for r in rows[last["input_start"]:last["input_end"]]], ["js"])
        with patch.object(js_discovery, "load_state", return_value={}):
            out = js_discovery.execute(Path("s"), last, rows[last["input_start"]:last["input_end"]])
        self.assertEqual((out.rows[0]["url"], out.rows[0]["found_on"], out.rows[0]["identifier"]), ("https://a.example.test/static/app.js", "historical_urls", "a.example.test"))

    def test_js_discovery_one_failing_page_keeps_the_scripts_of_the_others(self):
        def run(state_path, stage, unit, command, **kw):
            if "bad" in kw["input_text"]:
                raise UnitFailure("subjs exit 1")
            return ["https://cdn.example.test/a.js", "not a url"]
        items = [{"url": "https://bad.example.test/"}, {"url": "https://ok.example.test/"}]
        with patch.object(js_discovery, "_run_command", run), patch.object(js_discovery, "_binary", return_value="subjs"), patch.object(js_discovery, "load_state", return_value={}):
            result = js_discovery.execute(Path("s"), {"source": "subjs"}, items)
        self.assertEqual([r["url"] for r in result.rows], ["https://cdn.example.test/a.js"])
        self.assertEqual(len(result.warnings), 1)

    def test_js_mining_and_js_endpoints_read_the_same_script_list_live_pages_first(self):
        write(self.run, "js_discovery", [{"identifier": "b.example.test", "url": "https://b.example.test/live.js", "found_on": "https://b.example.test/"},
                                         {"identifier": "a.example.test", "url": "https://a.example.test/static/app.js", "found_on": "historical_urls"}])
        mined, _ = self.build(js_miner)
        endpoints, _ = self.build(js_endpoints)
        urls = [r["url"] for r in mined]
        self.assertEqual(urls, [r["url"] for r in endpoints])
        self.assertEqual(sorted(urls), ["https://a.example.test/static/app.js", "https://b.example.test/live.js"])  # one per host first, no stale host, deduped
        self.assertTrue(all(r["path"] and r["protocol"] and r["identifier"] for r in mined))

    def test_js_endpoints_cap_keeps_every_host(self):
        write(self.run, "js_discovery", [{"identifier": "a.example.test", "url": f"https://a.example.test/{i}.js"} for i in range(5)] +
              [{"identifier": "b.example.test", "url": "https://b.example.test/only.js"}])
        with patch.dict("os.environ", {"BB_JS_ENDPOINTS_MAX": "3"}):
            rows, _ = self.build(js_endpoints)
        self.assertIn("https://b.example.test/only.js", {r["url"] for r in rows})

    def test_js_mining_portal_fallback_is_tagged_only_when_the_run_has_no_scripts(self):
        write(self.run, "liveness", [live("a.example.test")])
        (self.run / "historical_urls.jsonl").unlink(missing_ok=True)
        (self.run / "urls.jsonl").unlink(missing_ok=True)
        recon = self.root / "recon"
        recon.mkdir()
        (recon / "portal-endpoints.generated.jsonl").write_text(json.dumps({"identifier": "a.example.test", "path": "/p.js", "protocol": "https"}) + "\n")
        rows, _ = self.build(js_miner)
        self.assertEqual([(r["url"], r["source"]) for r in rows], [("https://a.example.test/p.js", "portal-endpoints")])
        write(self.run, "js_discovery", [{"identifier": "a.example.test", "url": "https://a.example.test/real.js"}])
        rows, _ = self.build(js_miner)
        self.assertNotIn("portal-endpoints", {r.get("source") for r in rows})

    def test_js_endpoints_a_failing_jsluice_keeps_other_bundles(self):
        paths = [self.root / "1.js", self.root / "2.js"]
        for p in paths:
            p.write_text("x")
        order = iter(paths)

        def run(state_path, stage, unit, command, **kw):
            if command[-1].endswith("1.js"):
                raise UnitFailure("bad bundle")
            return [json.dumps({"url": "/api/x", "method": "GET"})]
        items = [{"identifier": "a.example.test", "url": "https://a.example.test/1.js"}, {"identifier": "a.example.test", "url": "https://a.example.test/2.js"}]
        with patch.object(js_endpoints, "fetch_js", lambda run_dir, url, *a, **k: next(order)), patch.object(js_endpoints, "_run_command", run), patch.object(js_endpoints, "_binary", return_value="jsluice"), \
             patch.object(js_endpoints, "rate_of", return_value=5), patch.object(js_endpoints, "_run_dir", return_value=self.run), patch.object(js_endpoints, "pause", lambda p, s: None):
            result = js_endpoints.execute(Path("s"), {}, items)
        self.assertEqual([r["value"] for r in result.rows], ["/api/x"])
        self.assertEqual(len(result.warnings), 1)


if __name__ == "__main__":
    unittest.main()
