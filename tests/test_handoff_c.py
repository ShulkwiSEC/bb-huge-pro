"""Handoff of the late recon stages (js_deep ... change_monitor): what each build_input reads from upstream. Pure python, temp run dirs, no network, no tools."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.checkpoint import OUTPUT_FILES, ScopeGuard, UnitFailure
from app.pipelines.recon import change_monitor, cve_verify, fuzz_bypass, js_deep, misconfig, param_mining, static_files, vuln_probes
from app.pipelines.recon.param_mining import handoff

GUARD = ScopeGuard(["*.example.test", "example.test"])
CHUNKS = {"chunk_sizes": {"js_deep": 5, "static_files": 20, "vuln_probes": 10, "cve_verify": 5, "misconfig_scan": 20, "fuzz_bypass": 1, "param_mining": 1}, "target": "example.test"}


class Stopped(BaseException):
    """Stand-in for the engine's OperatorStop."""


class RunDirCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root / "run-b"
        self.run.mkdir()

    def write(self, stage, rows, run=None):
        (run or self.run).mkdir(exist_ok=True)
        ((run or self.run) / OUTPUT_FILES[stage]).write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))

    def live(self, *hosts, **extra):
        self.write("liveness", [{"identifier": h, "url": u, "live": True, "status_code": 200, **extra} for h, u in hosts])


class HandoffHelpersTest(RunDirCase):
    def test_status_key_is_normalised(self):
        self.assertEqual([handoff.status_of(r) for r in ({"status": 403}, {"status_code": 401}, {"status": None, "status_code": 200}, {})], [403, 401, 200, None])

    def test_balanced_gives_every_host_a_turn_before_any_host_a_second(self):
        out = handoff.balanced(["a1", "a2", "a3", "b1", "c1"], lambda s: s[0], 4)
        self.assertEqual(out, ["a1", "b1", "c1", "a2"])

    def test_archive_url_uses_the_live_scheme_and_port_and_drops_dead_hosts(self):
        self.live(("a.example.test", "http://a.example.test:8080/"))
        live = handoff.live_bases(self.run)
        self.assertEqual(handoff.archive_url({"identifier": "a.example.test", "protocol": "https", "path": "/x?y=1"}, live), "http://a.example.test:8080/x?y=1")
        self.assertIsNone(handoff.archive_url({"identifier": "dead.example.test", "path": "/x"}, live))
        self.assertEqual(handoff.archive_url({"identifier": "z.example.test", "protocol": "https", "path": "/x"}, None), "https://z.example.test/x")  # no liveness: unknown, keep

    def test_upstream_is_read_from_this_run_only(self):
        self.write("liveness", [{"identifier": "old.example.test", "url": "https://old.example.test", "live": True}], run=self.root / "run-z-other")
        self.assertIsNone(handoff.live_bases(self.run))


class FuzzBypassHandoffTest(RunDirCase):
    def test_forbidden_urls_come_from_every_stage_whatever_its_status_key(self):
        self.live(("a.example.test", "https://a.example.test/"), status_code=200)
        self.write("liveness", [{"identifier": "a.example.test", "url": "https://a.example.test/", "live": True, "status_code": 403},
                                {"identifier": "dead.example.test", "url": "https://dead.example.test/", "live": False, "status_code": 403}])
        self.write("dir_bruteforce", [{"identifier": "a.example.test", "url": "https://a.example.test/admin", "status": 403},
                                      {"identifier": "a.example.test", "url": "https://a.example.test/ok", "status": 200}])
        self.write("content_fuzz", [{"identifier": "a.example.test", "kind": "dirs", "url": "https://a.example.test/backup", "status": 401},
                                    {"identifier": "a.example.test", "kind": "vhost", "url": "https://a.example.test/", "status": 403}])
        self.write("api_discovery", [{"identifier": "a.example.test", "kind": "actuator", "url": "https://a.example.test/actuator", "status_code": 403}])
        _, rows, units = fuzz_bypass.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual(sorted(r["url"] for r in rows), ["https://a.example.test/", "https://a.example.test/actuator", "https://a.example.test/admin", "https://a.example.test/backup"])
        self.assertEqual(len(units), 4)

    def test_a_kill_during_the_screenshot_is_not_swallowed(self):
        with patch.object(fuzz_bypass, "_binary", return_value="httpx"), patch.object(fuzz_bypass, "_run_command", side_effect=UnitFailure("Terminated by operator kill request")), \
             patch.object(fuzz_bypass, "stop", side_effect=Stopped):
            with self.assertRaises(Stopped):
                fuzz_bypass._screenshot(Path("unused"), {"seq": 1}, self.run, "https://a.example.test/admin", {})


class MisconfigHandoffTest(RunDirCase):
    def test_nuclei_lines_become_scoped_dict_rows_with_the_raw_line(self):
        line = json.dumps({"template-id": "exposed-panel", "host": "a.example.test", "matched-at": "https://a.example.test/panel", "info": {"severity": "high", "name": "Panel"}})
        other = json.dumps({"template-id": "x", "host": "a.example.test", "matched-at": "https://thirdparty.test/x", "info": {"severity": "high"}})
        rows = misconfig.parse_nuclei([line, other, "not json"], [{"identifier": "a.example.test"}])
        self.assertEqual((rows[0]["identifier"], rows[0]["template-id"], rows[0]["matched-at"], rows[0]["raw"]), ("a.example.test", "exposed-panel", "https://a.example.test/panel", line))
        self.assertEqual(rows[1]["identifier"], "thirdparty.test")  # out of scope: the executor's scope filter can now drop it
        self.assertEqual(rows[2], "not json")

    def test_only_live_hosts_are_scanned_and_tech_rows_are_merged(self):
        self.write("liveness", [{"identifier": "a.example.test", "url": "https://a.example.test", "live": True, "tech": ["nginx"]},
                                {"identifier": "b.example.test", "url": "https://b.example.test", "live": False}])
        self.write("tech_fingerprint", [{"identifier": "a.example.test", "url": "https://a.example.test", "tech": ["WordPress:6.1"]},
                                        {"identifier": "a.example.test", "url": "http://a.example.test", "tech": ["PHP:8"]}])
        _, rows, _ = misconfig.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test"])
        self.assertEqual(rows[0]["tech"], ["nginx", "WordPress:6.1", "PHP:8"])

    def test_no_liveness_means_no_scan_not_a_guess_at_the_apex(self):
        _, rows, units = misconfig.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual((rows, units), ([], []))
        self.assertNotIn("takeover", misconfig.BASE_TAGS)


class VulnProbesHandoffTest(RunDirCase):
    def test_candidates_from_params_archive_and_api_on_live_hosts_only(self):
        self.live(("a.example.test", "http://a.example.test:8080/"), ("api.example.test", "https://api.example.test/"))
        self.write("param_mining", [{"identifier": "a.example.test", "url": "https://a.example.test/search", "params": ["q", "page"], "method": "GET", "source": "arjun"},
                                    {"identifier": "a.example.test", "url": "https://a.example.test/post", "params": ["x"], "method": "POST", "source": "arjun"},
                                    {"identifier": "api.example.test", "url": "https://api.example.test/?id=FUZZ", "params": ["id"], "source": "paramspider"}])
        self.write("historical_urls", [{"identifier": "a.example.test", "path": "/old?next=/x", "protocol": "https"},
                                       {"identifier": "dead.example.test", "path": "/y?a=1", "protocol": "https"}])
        self.write("api_discovery", [{"identifier": "api.example.test", "kind": "graphql", "url": "https://api.example.test/graphql?debug=1"}])
        _, rows, units = vuln_probes.build_input(CHUNKS, self.run, GUARD)
        urls = {r["url"] for r in rows}
        self.assertIn("https://a.example.test/search?q=1&page=1", urls)
        self.assertIn("http://a.example.test:8080/old?next=/x", urls)  # archive scheme/port replaced by the live one
        self.assertIn("https://api.example.test/?id=1", urls)
        self.assertIn("https://api.example.test/graphql?debug=1", urls)
        self.assertFalse(any("dead.example.test" in u or "/post" in u for u in urls))
        self.assertEqual([u["source"] for u in units][:1], ["redirect"])  # cheap probes before the slow dalfox phase

    def test_nothing_is_borrowed_from_another_run(self):
        self.write("historical_urls", [{"identifier": "a.example.test", "path": "/old?next=/x"}], run=self.root / "run-z-other")
        _, rows, units = vuln_probes.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual((rows, units), ([], []))

    def test_a_kill_is_not_a_skippable_dalfox_failure(self):
        with patch.object(vuln_probes, "_run_command", side_effect=UnitFailure("Terminated by operator kill request")), patch.object(vuln_probes, "_binary", return_value="dalfox"), \
             patch.object(vuln_probes, "rate_of", return_value=3), patch.object(vuln_probes, "stop", side_effect=Stopped):
            with self.assertRaises(Stopped):
                vuln_probes.execute(Path("unused"), {"source": "dalfox"}, [{"identifier": "a.example.test", "url": "https://a.example.test/?q=1"}])


class CveVerifyHandoffTest(RunDirCase):
    def test_hosts_without_a_template_are_reported_not_dropped_and_dead_hosts_are_skipped(self):
        self.live(("a.example.test", "https://a.example.test/"))
        self.write("cve_match", [{"identifier": "a.example.test", "url": "https://a.example.test", "cve": "CVE-1", "template": "/t/CVE-1.yaml"},
                                 {"identifier": "a.example.test", "url": "https://a.example.test", "cve": "CVE-2", "template": None},
                                 {"identifier": "gone.example.test", "url": "https://gone.example.test", "cve": "CVE-3", "template": "/t/CVE-3.yaml"}])
        _, rows, _ = cve_verify.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual([(r["identifier"], [c["cve"] for c in r["cves"]], r["untestable"]) for r in rows], [("a.example.test", ["CVE-1"], ["CVE-2"])])
        with patch.object(cve_verify, "_run_command", return_value=[]), patch.object(cve_verify, "_binary", return_value="nuclei"), patch.object(cve_verify, "load_state", return_value={}):
            out = cve_verify.execute(Path("unused"), {"seq": 1}, rows).rows
        self.assertEqual({(r["cve"], r["verified"], r["tested"]) for r in out}, {("CVE-1", False, True), ("CVE-2", False, False)})

    def test_vendor_slug_template_id_confirms_through_the_classification(self):
        item = {"identifier": "a.example.test", "url": "https://a.example.test", "cves": [{"cve": "CVE-2021-1", "template": "/t/CVE-2021-1.yaml"}], "untestable": []}
        hit = json.dumps({"template-id": "vendor-rce", "matched-at": "https://a.example.test/x", "info": {"severity": "critical", "classification": {"cve-id": ["cve-2021-1"]}}})
        with patch.object(cve_verify, "_run_command", return_value=[hit]), patch.object(cve_verify, "_binary", return_value="nuclei"), patch.object(cve_verify, "load_state", return_value={}):
            out = cve_verify.execute(Path("unused"), {"seq": 1}, [item]).rows
        self.assertEqual([(r["cve"], r["verified"]) for r in out], [("CVE-2021-1", True)])


class ParamMiningHandoffTest(RunDirCase):
    def test_archive_params_are_mined_offline_and_arjun_prefers_real_pages_over_roots(self):
        self.live(("a.example.test", "https://a.example.test/"), ("b.example.test", "https://b.example.test/"))
        self.write("historical_urls", [{"identifier": "a.example.test", "path": "/s?q=1&lang=en", "protocol": "https"}, {"identifier": "a.example.test", "path": "/plain", "protocol": "https"}])
        self.write("dir_bruteforce", [{"identifier": "a.example.test", "url": "https://a.example.test/admin", "status": 200, "directory": False},
                                      {"identifier": "a.example.test", "url": "https://a.example.test/private", "status": 403}])
        state = {**CHUNKS, "policy": {"param_mining": {"active": True}}}
        _, rows, units = param_mining.build_input(state, self.run, GUARD)
        self.assertEqual([u["source"] for u in units], ["paramspider", "archive", "arjun", "arjun", "arjun"])
        self.assertEqual([u["seq"] for u in units], [1, 2, 3, 4, 5])
        arjun = [rows[u["input_start"]:u["input_end"]][0]["url"] for u in units if u["source"] == "arjun"]
        self.assertEqual(arjun[0], "https://a.example.test/admin")
        self.assertEqual(sorted(arjun[1:]), ["https://a.example.test/", "https://b.example.test/"])
        mined = param_mining.execute(Path("unused"), units[1], rows[units[1]["input_start"]:units[1]["input_end"]]).rows
        self.assertEqual([(r["url"], r["params"], r["source"]) for r in mined], [("https://a.example.test/s?q=1&lang=en", ["lang", "q"], "historical")])

    def test_passive_run_has_no_arjun_units(self):
        _, _, units = param_mining.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual([u["source"] for u in units], ["paramspider"])


class StaticFilesHandoffTest(RunDirCase):
    def test_sensitive_urls_beat_backup_guesses_and_no_host_starves_the_rest(self):
        urls = [f"https://a.example.test/p{i}.js" for i in range(10)] + ["https://a.example.test/db.sql", "https://b.example.test/login.php", "https://c.example.test/.env"]
        out = static_files.candidates(urls, 5)
        self.assertEqual(len(out), 5)
        self.assertEqual({u.split("/")[2] for u in out}, {"a.example.test", "b.example.test", "c.example.test"})
        self.assertIn("https://a.example.test/db.sql", out)
        self.assertNotIn("https://a.example.test/p0.js.bak", out)  # JS backup guesses go last

    def test_build_input_reads_every_upstream_url_source_on_live_hosts_with_the_live_scheme(self):
        self.live(("a.example.test", "http://a.example.test:8080/"))
        self.write("historical_urls", [{"identifier": "a.example.test", "path": "/dump.sql", "protocol": "https"}, {"identifier": "dead.example.test", "path": "/x.sql", "protocol": "https"}])
        self.write("api_discovery", [{"identifier": "a.example.test", "kind": "openapi", "url": "http://a.example.test:8080/conf.yml"}])
        self.write("js_endpoints", [{"identifier": "a.example.test", "kind": "sourcemap", "value": "http://a.example.test:8080/app.js.map"}])
        _, rows, _ = static_files.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual(sorted(r["url"] for r in rows), ["http://a.example.test:8080/app.js.map", "http://a.example.test:8080/conf.yml", "http://a.example.test:8080/dump.sql"])

    def test_the_request_loop_checks_for_a_stop_between_requests(self):
        calls = []
        with patch.object(static_files, "fetch", side_effect=lambda *a, **k: calls.append(a) or None), patch.object(static_files.time, "sleep"), \
             patch.object(static_files, "rate_of", return_value=100), patch.object(static_files, "stop", side_effect=[None, Stopped]):
            with self.assertRaises(Stopped):
                static_files.execute(Path("unused"), {}, [{"identifier": "a.example.test", "url": f"https://a.example.test/{i}.sql"} for i in range(5)])
        self.assertEqual(len(calls), 1)


class JsDeepHandoffTest(RunDirCase):
    def test_bundles_come_from_every_crawler_on_live_hosts_and_maps_are_unique_per_url(self):
        self.live(("a.example.test", "https://a.example.test/"))
        self.write("js_discovery", [{"identifier": "a.example.test", "url": "https://a.example.test/a.js", "found_on": "https://a.example.test/"}])
        self.write("js_endpoints", [{"kind": "endpoint", "identifier": "a.example.test", "bundle_url": "https://a.example.test/b.js", "value": "/api"},
                                    {"kind": "sourcemap", "identifier": "a.example.test", "value": "https://a.example.test/b.js.map", "bundle_url": "https://a.example.test/b.js"}])
        self.write("js_secret_mining", [{"kind": "secret_candidate", "bundle_url": "https://a.example.test/c.js"}])
        self.write("historical_urls", [{"identifier": "a.example.test", "path": "/d.js?v=2", "protocol": "http"}, {"identifier": "dead.example.test", "path": "/e.js", "protocol": "https"}])
        _, rows, units = js_deep.build_input(CHUNKS, self.run, GUARD)
        self.assertEqual([r["url"] for r in rows if r["kind"] == "js"], ["https://a.example.test/a.js", "https://a.example.test/b.js", "https://a.example.test/c.js", "https://a.example.test/d.js?v=2"])
        self.assertEqual([r["url"] for r in rows if r["kind"] == "map"], ["https://a.example.test/b.js.map"])
        self.assertEqual({u["source"] for u in units}, {"secrets", "libs", "sourcemap"})

    def test_the_download_loop_checks_for_a_stop_before_each_bundle(self):
        with patch.object(js_deep, "fetch_js", return_value=None) as fetch, patch.object(js_deep, "stop", side_effect=[None, Stopped]):
            with self.assertRaises(Stopped):
                js_deep._local({}, [{"url": "https://a.example.test/1.js"}, {"url": "https://a.example.test/2.js"}], self.root / "s.json", 5)
        self.assertEqual(fetch.call_count, 1)


class ChangeMonitorHandoffTest(RunDirCase):
    def _state(self, run_id, started, stages, status="completed", target="x.test", program=1):
        states = self.root / "runs" / ".state"
        states.mkdir(parents=True, exist_ok=True)
        order = list(stages)
        (states / f"{run_id}.json").write_text(json.dumps({"schema_version": 2, "run_id": run_id, "program_id": program, "target": target, "status": status, "started_at": started,
                                                          "stage_order": order, "stages": {s: {"status": st} for s, st in stages.items()}}))
        run = self.root / "runs" / run_id
        run.mkdir(exist_ok=True)
        return states / f"{run_id}.json", run

    def test_each_stage_is_compared_with_the_newest_run_where_that_stage_really_completed(self):
        # run1 did everything; run2 was lightweight (no urls) and policy-skipped js_discovery (empty snapshot); run3 is the current full run
        _, r1 = self._state("r1", "2026-01-01", {"discovery": "completed", "historical_urls": "completed", "js_discovery": "completed"})
        _, r2 = self._state("r2", "2026-01-02", {"discovery": "completed", "historical_urls": "skipped", "js_discovery": "skipped"})
        current_path, r3 = self._state("r3", "2026-01-03", {"discovery": "completed", "historical_urls": "completed", "js_discovery": "completed", "static_files": "completed", "change_monitor": "pending"})
        self.write("discovery", [{"category": "subdomain", "value": "a.x.test"}], run=r1)
        self.write("historical_urls", [{"identifier": "a.x.test", "path": "/old"}], run=r1)
        self.write("js_discovery", [{"identifier": "a.x.test", "url": "https://a.x.test/old.js"}], run=r1)
        self.write("discovery", [{"category": "subdomain", "value": "a.x.test"}, {"category": "subdomain", "value": "b.x.test"}], run=r2)
        self.write("historical_urls", [], run=r2)
        self.write("js_discovery", [], run=r2)
        self.write("discovery", [{"category": "subdomain", "value": "a.x.test"}, {"category": "subdomain", "value": "b.x.test"}, {"category": "subdomain", "value": "c.x.test"}], run=r3)
        self.write("historical_urls", [{"identifier": "a.x.test", "path": "/old"}, {"identifier": "a.x.test", "path": "/new"}], run=r3)
        self.write("js_discovery", [{"identifier": "a.x.test", "url": "https://a.x.test/old.js"}], run=r3)
        self.write("static_files", [{"identifier": "a.x.test", "url": "https://a.x.test/db.sql"}], run=r3)
        rows = change_monitor.execute(current_path, {}, []).rows
        found = {(r["kind"], r["value"]) for r in rows}
        self.assertEqual(found, {("new_subdomain", "c.x.test"), ("new_url", "a.x.test/new"), ("baseline", "first run with static_files")})  # no mass "new" from the skipped stages

    def test_first_run_is_a_baseline_and_absent_watched_stages_do_not_matter(self):
        current_path, r1 = self._state("r1", "2026-01-01", {"discovery": "completed", "change_monitor": "pending"})
        self.assertEqual([r["kind"] for r in change_monitor.execute(current_path, {}, []).rows], ["baseline"])
        _, rows, _ = change_monitor.build_input(json.loads(current_path.read_text()), r1, GUARD)
        self.assertEqual(rows[0]["watched"], ["discovery"])

    def test_other_targets_and_programs_are_never_a_baseline(self):
        self._state("r0", "2026-01-01", {"discovery": "completed"}, target="other.test")
        self._state("r00", "2026-01-01", {"discovery": "completed"}, program=2)
        current_path, _ = self._state("r1", "2026-01-02", {"discovery": "completed", "change_monitor": "pending"})
        self.assertEqual(change_monitor.previous_run(current_path, json.loads(current_path.read_text())), None)


if __name__ == "__main__":
    unittest.main()
