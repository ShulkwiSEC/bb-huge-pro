"""Version-exact CVE matching and the two CVE stages. NVD and nuclei are faked: no network, no binaries."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.pipelines.checkpoint import ScopeGuard, UnitFailure, create_run, load_state
from app.pipelines.checkpoint.executor import _apply_policy
from app.pipelines.recon import cve_match as match_stage
from app.pipelines.recon import cve_verify as verify_stage
from app.services import cve_match as svc

VULN = {"cve": {
    "id": "CVE-2021-23017", "descriptions": [{"lang": "en", "value": "resolver off-by-one"}], "published": "2021-06-01T00:00:00",
    "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 7.7, "baseSeverity": "HIGH"}}]},
    "configurations": [{"nodes": [{"cpeMatch": [
        {"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:*:*:*:*:*:*:*:*", "versionStartIncluding": "0.6.18", "versionEndExcluding": "1.20.1"},
        {"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:1.23.0:*:*:*:open_source:*:*:*"},
        {"vulnerable": True, "criteria": "cpe:2.3:a:oracle:goldengate:*:*:*:*:*:*:*:*", "versionEndExcluding": "21.4"}]}]}],
}}
LOW = {"cve": {"id": "CVE-2000-0001", "descriptions": [], "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 3.1, "baseSeverity": "LOW"}}]},
               "configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:*:*:*:*:*:*:*:*"}]}]}]}}


class VersionMatchingTest(unittest.TestCase):
    def test_range_boundaries_and_exact_pins(self):
        rng = {"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:*:*:*:*:*:*:*:*", "versionStartIncluding": "0.6.18", "versionEndExcluding": "1.20.1"}
        self.assertTrue(svc.version_in_match("1.18.0", rng))
        self.assertTrue(svc.version_in_match("0.6.18", rng))      # start is inclusive
        self.assertFalse(svc.version_in_match("1.20.1", rng))     # end is exclusive
        self.assertFalse(svc.version_in_match("0.6.17", rng))
        self.assertTrue(svc.version_in_match("1.9", {"vulnerable": True, "criteria": "x", "versionEndIncluding": "1.9.0"}))  # 1.9 == 1.9.0
        pin = {"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:1.23.0:*:*:*:*:*:*:*"}
        self.assertTrue(svc.version_in_match("1.23.0", pin))
        self.assertFalse(svc.version_in_match("1.23.1", pin))

    def test_it_refuses_to_guess(self):
        wildcard = {"vulnerable": True, "criteria": "cpe:2.3:a:f5:nginx:*:*:*:*:*:*:*:*"}
        self.assertFalse(svc.version_in_match("1.18.0", wildcard))  # no range, no pinned version
        self.assertFalse(svc.version_in_match("7.4p1", {"vulnerable": True, "criteria": "x", "versionEndExcluding": "8.0"}))  # not a plain dotted number
        self.assertFalse(svc.version_in_match("1.0", {"vulnerable": True, "criteria": "x", "versionStartIncluding": "r22"}))  # unparsable bound
        self.assertFalse(svc.version_in_match("1.18.0", {"vulnerable": False, "criteria": "x", "versionEndExcluding": "2.0"}))

    def test_products_come_from_tech_and_server_header_and_need_a_version_and_a_known_cpe(self):
        got = svc.parse_products(["Nginx:1.18.0", "jQuery:3.6.0", "Cloudflare", "SomethingUnmapped:9.9"], "nginx/1.18.0 (Ubuntu)")
        self.assertEqual([(p["vendor"], p["product"], p["version"]) for p in got], [("jquery", "jquery", "3.6.0"), ("f5", "nginx", "1.18.0")])
        self.assertEqual(svc.parse_products(["PHP"], "Apache"), [])  # names without versions never match
        self.assertEqual(svc.parse_products([], "Microsoft-IIS/10.0")[0]["product"], "internet_information_services")


class NvdFetchTest(unittest.TestCase):
    def setUp(self):
        self.cache = Path(tempfile.mkdtemp())
        patcher = patch("app.services.cve_match.time.sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _response(self, vulns, total=None, status=200):
        response = MagicMock(status_code=status, headers={})
        response.json.return_value = {"vulnerabilities": vulns, "totalResults": len(vulns) if total is None else total}
        return response

    def test_match_keeps_only_this_products_ranges_and_high_scores_and_caches_on_disk(self):
        with patch("app.services.cve_match.requests.get", return_value=self._response([VULN, LOW])) as get:
            hits = svc.match_version("f5", "nginx", "1.18.0", cache_dir=self.cache)
            again = svc.match_version("f5", "nginx", "1.23.0", cache_dir=self.cache)
        self.assertEqual([h["cve"] for h in hits], ["CVE-2021-23017"])
        self.assertEqual(hits[0]["score"], 7.7)
        self.assertEqual([h["cve"] for h in again], ["CVE-2021-23017"])  # exact pin 1.23.0
        self.assertEqual(svc.match_version("f5", "nginx", "1.27.4", cache_dir=self.cache), [])
        self.assertEqual(get.call_count, 1)  # LOW dropped, oracle range ignored, 2nd/3rd served from cache

    def test_pagination_collects_every_page(self):
        pages = [self._response([VULN], total=2), self._response([{**VULN, "cve": {**VULN["cve"], "id": "CVE-2022-41741"}}], total=2)]
        with patch("app.services.cve_match.requests.get", side_effect=pages) as get:
            self.assertEqual(len(svc.fetch_product("f5", "nginx", cache_dir=self.cache)), 2)
        self.assertEqual(get.call_count, 2)

    def test_throttling_and_errors_raise_instead_of_recording_no_cves(self):
        for status in (429, 503, 500):
            with patch("app.services.cve_match.requests.get", return_value=self._response([], status=status)):
                with self.assertRaises(svc.NvdError):
                    svc.fetch_product("f5", "nginx", cache_dir=self.cache)
        self.assertEqual([p for p in self.cache.iterdir() if p.name != ".nvd_pace"], [])  # failures are never cached as "clean"


class CveStagesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name)
        (self.run_dir / "liveness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
            {"identifier": "a.example.test", "url": "https://a.example.test", "live": True, "tech": ["Nginx:1.18.0"], "server": "nginx/1.18.0"},
            {"identifier": "b.example.test", "url": "https://b.example.test", "live": True, "tech": ["Nginx"], "server": "nginx"},      # no version
            {"identifier": "c.example.test", "live": False, "tech": ["Nginx:1.18.0"]},                                                  # dead
            {"identifier": "out.other.test", "url": "https://out.other.test", "live": True, "tech": ["Nginx:1.18.0"]},                 # out of scope
        ]))
        self.guard = ScopeGuard(["*.example.test"])
        self.state = {"chunk_sizes": {"cve_match": 20, "cve_verify": 5}}

    def test_match_stage_only_considers_live_in_scope_hosts_with_a_known_versioned_product(self):
        _, rows, units = match_stage.build_input(self.state, self.run_dir, self.guard)
        self.assertEqual([r["identifier"] for r in rows], ["a.example.test"])
        self.assertEqual(len(units), 1)

    def test_match_stage_attaches_the_installed_nuclei_template_and_turns_nvd_failure_into_a_retryable_unit_failure(self):
        hit = {"cve": "CVE-2021-23017", "severity": "HIGH", "score": 7.7, "summary": "x", "published": "", "nvd_url": "u"}
        _, rows, _ = match_stage.build_input(self.state, self.run_dir, self.guard)
        with patch("app.pipelines.recon.cve_match.cve_match.match_version", return_value=[hit]), \
             patch("app.pipelines.recon.cve_match.cve_match.template_index", return_value={"CVE-2021-23017": "/t/CVE-2021-23017.yaml"}):
            out = match_stage.execute(Path("unused"), {}, rows).rows
        self.assertEqual((out[0]["identifier"], out[0]["cve"], out[0]["template"]), ("a.example.test", "CVE-2021-23017", "/t/CVE-2021-23017.yaml"))
        with patch("app.pipelines.recon.cve_match.cve_match.match_version", side_effect=svc.NvdError("throttled", retry_after=90)), \
             patch("app.pipelines.recon.cve_match.cve_match.template_index", return_value={}):
            with self.assertRaises(UnitFailure) as raised:
                match_stage.execute(Path("unused"), {}, rows)
        self.assertTrue(raised.exception.retryable)
        self.assertEqual(raised.exception.retry_after, 90)

    def test_verify_stage_touches_only_template_backed_candidates_and_records_tested_negatives(self):
        (self.run_dir / "cves.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [
            {"identifier": "a.example.test", "url": "https://a.example.test", "cve": "CVE-2021-23017", "template": "/t/CVE-2021-23017.yaml"},
            {"identifier": "a.example.test", "url": "https://a.example.test", "cve": "CVE-2022-41741", "template": "/t/CVE-2022-41741.yaml"},
            {"identifier": "a.example.test", "url": "https://a.example.test", "cve": "CVE-2023-44487", "template": None},          # no template => never probed
            {"identifier": "z.other.test", "url": "https://z.other.test", "cve": "CVE-2021-23017", "template": "/t/x.yaml"},      # out of scope
        ]))
        _, rows, _ = verify_stage.build_input(self.state, self.run_dir, self.guard)
        self.assertEqual(len(rows), 1)
        self.assertEqual([c["cve"] for c in rows[0]["cves"]], ["CVE-2021-23017", "CVE-2022-41741"])
        nuclei_hit = json.dumps({"template-id": "cve-2021-23017", "matched-at": "https://a.example.test/", "info": {"severity": "high", "name": "nginx resolver"}})
        with patch("app.pipelines.recon.cve_verify._run_command", return_value=[nuclei_hit]) as run, \
             patch("app.pipelines.recon.cve_verify._binary", return_value="/usr/bin/nuclei"), \
             patch("app.pipelines.recon.cve_verify.load_state", return_value={}):
            out = verify_stage.execute(Path("unused"), {"seq": 1}, rows).rows
        command = run.call_args.args[3]
        self.assertEqual(command[command.index("-c") + 1], "1")                       # one at a time
        self.assertLessEqual(int(command[command.index("-rl") + 1]), 5)                # gentle
        self.assertEqual([command[i + 1] for i, a in enumerate(command) if a == "-t"], ["/t/CVE-2021-23017.yaml", "/t/CVE-2022-41741.yaml"])
        self.assertEqual({(r["cve"], r["verified"]) for r in out}, {("CVE-2021-23017", True), ("CVE-2022-41741", False), ("CVE-2023-44487", False)})
        self.assertEqual({r["cve"] for r in out if not r["tested"]}, {"CVE-2023-44487"})  # no template: reported as untested, host never probed for it

    def test_verify_is_policy_gated_and_cve_match_is_not(self):
        workspace = Path(self.temp.name) / "prog"
        wf = [{"name": n, "phase": "recon", "kind": "recon"} for n in ("cve_match", "cve_verify")]
        path, _, _ = create_run(workspace, 1, "example.test", ["example.test"], workflow=wf)
        self.assertTrue(_apply_policy(path, "cve_match"))
        self.assertFalse(_apply_policy(path, "cve_verify"))  # no policy files => fail closed
        self.assertEqual(load_state(path)["stages"]["cve_verify"]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
