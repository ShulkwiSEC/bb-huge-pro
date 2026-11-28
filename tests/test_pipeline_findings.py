"""Hunter-facing view of the newer stages: leads, surface, intel, changes. Rows are in the exact shape each stage writes."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.services import pipeline_findings as pf
from app.services.asset_detail import host_facets, host_list, priority

NOW = "2026-11-24T10:00:00Z"


def write(workspace: Path, run: str, **files):
    run_dir = workspace / "pipelines" / run
    run_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in files.items():
        (run_dir / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def fixture(workspace: Path):
    write(workspace, "run-1",
          **{"takeover.jsonl": [{"identifier": "old.x.test", "service": "heroku", "cname": ["x.herokuapp.com"], "verdict": "vulnerable", "checked_at": NOW}],
             "leaks.jsonl": [{"identifier": "app.x.test", "kind": "exposed_env", "url": "https://app.x.test/.env", "checked_at": NOW},
                             {"identifier": "app.x.test", "kind": "exposed_git", "url": "https://app.x.test/.git/HEAD", "checked_at": NOW}],
             "static-files.jsonl": [{"identifier": "app.x.test", "kind": "static_file", "url": "https://app.x.test/db.sql", "proof": "sql dump", "content_type": "text/plain", "checked_at": NOW}],
             "probes.jsonl": [{"identifier": "www.x.test", "kind": "open_redirect", "url": "https://www.x.test/go?next=/", "param": "next", "evidence": "https://bb/x", "checked_at": NOW},
                              {"identifier": "www.x.test", "kind": "cors", "url": "https://www.x.test/", "credentials": True, "evidence": "ACAO=…", "checked_at": NOW}],
             "api.jsonl": [{"identifier": "api.x.test", "kind": "graphql", "url": "https://api.x.test/graphql", "introspection": True, "engine": "Graphene", "checked_at": NOW},
                           {"identifier": "api.x.test", "kind": "openapi", "url": "https://api.x.test/openapi.json", "paths": 42, "title": "T", "checked_at": NOW}],
             "js-deep.jsonl": [{"identifier": "www.x.test", "kind": "vulnerable_library", "bundle_url": "https://www.x.test/a.js", "component": "jquery", "version": "1.8.1", "severity": "medium", "cves": ["CVE-2012-6708"], "checked_at": NOW},
                               {"identifier": "www.x.test", "kind": "dangling_script_host", "value": "gone.example", "found_on": "https://www.x.test/", "checked_at": NOW}],
             "js-endpoints.jsonl": [{"identifier": "www.x.test", "kind": "endpoint", "value": "/api/v1/u", "params": ["id", "sort"], "bundle_url": "https://www.x.test/a.js", "checked_at": NOW},
                                    {"identifier": "www.x.test", "kind": "endpoint", "value": "/api/v1/v", "params": ["id"], "bundle_url": "https://www.x.test/a.js", "checked_at": NOW}],
             "cloud.jsonl": [{"identifier": "x.test", "provider": "aws", "bucket": "x-backup", "access": "anonymous-read", "ownership": "unverified", "checked_at": NOW}],
             "content.jsonl": [{"identifier": "www.x.test", "kind": "dirs", "url": "https://www.x.test/admin", "status": 403, "size": 10, "found_at": NOW},
                               {"identifier": "www.x.test", "kind": "dirs", "url": "https://www.x.test/ok", "status": 200, "size": 10, "found_at": NOW},
                               {"identifier": "www.x.test", "kind": "vhost", "url": "https://1.2.3.4/", "vhost": "internal.x.test", "status": 200, "found_at": NOW}],
             "intel.jsonl": [{"identifier": "www.x.test", "kind": "waf", "value": "Cloudflare", "checked_at": NOW},
                             {"identifier": "www.x.test", "kind": "cert_name", "value": "hidden.x.test", "checked_at": NOW},
                             {"identifier": "www.x.test", "kind": "asn", "value": "AS123", "org": "Org", "cidr": "1.2.3.0/24", "checked_at": NOW},
                             {"identifier": "www.x.test", "kind": "favicon_cluster", "value": "999", "hosts": ["www.x.test", "api.x.test"], "checked_at": NOW}],
             "changes.jsonl": [{"identifier": "new.x.test", "kind": "new_subdomain", "value": "new.x.test", "checked_at": NOW},
                               {"identifier": "x.test", "kind": "baseline", "value": "first run", "checked_at": NOW}]})


class FindingsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name)
        fixture(self.ws)
        self.data = pf.program_findings(self.ws)

    def test_leads_are_strongest_first_and_carry_evidence_and_a_next_step(self):
        sevs = [l["sev"] for l in self.data["leads"]]
        self.assertEqual(sevs, sorted(sevs, key=pf.SEV_RANK.get))
        self.assertEqual(self.data["leads"][0]["title"], "Exposed .env file")
        self.assertTrue(all(l["next"] for l in self.data["leads"] if l["sev"] != "info"))

    def test_expected_leads_per_host(self):
        by = {h: {l["kind"] for l in ls} for h, ls in self.data["by_host"].items()}
        self.assertEqual(by["old.x.test"], {"takeover"})
        self.assertTrue({"exposed_env", "exposed_git", "static_file"} <= by["app.x.test"])
        self.assertTrue({"open_redirect", "cors", "vulnerable_library", "dangling_script_host"} <= by["www.x.test"])
        self.assertTrue({"graphql", "openapi"} <= by["api.x.test"])
        self.assertIn("x.test", self.data["by_host"])  # the open bucket hangs off the program root

    def test_severity_rules(self):
        titles = {l["title"]: l["sev"] for l in self.data["leads"]}
        self.assertEqual(titles["Sensitive file served (sql dump)"], "high")
        self.assertEqual(titles["Open aws bucket x-backup"], "high")
        self.assertEqual(titles["CORS reflects any Origin with credentials"], "medium")
        self.assertEqual(titles["Open redirect via ?next"], "low")
        self.assertEqual(titles["GraphQL endpoint with introspection on"], "low")

    def test_surface_collects_the_map_a_hunter_tests_from(self):
        www = self.data["surface"]["www.x.test"]
        self.assertEqual(www["js_endpoints"], 2)
        self.assertEqual(www["js_params"], ["id", "sort"])
        self.assertEqual([d["status"] for d in www["dirs"]], [200, 403])  # 200 first
        self.assertEqual(www["vhosts"][0]["vhost"], "internal.x.test")
        self.assertEqual(www["waf"], ["Cloudflare"])
        self.assertEqual(self.data["surface"]["api.x.test"]["favicon_hosts"], ["www.x.test"])

    def test_intel_and_changes(self):
        intel = self.data["intel"]
        self.assertEqual(intel["cert_names"], {"hidden.x.test": ["www.x.test"]})
        self.assertEqual(intel["asn"][0]["cidrs"], ["1.2.3.0/24"])
        self.assertEqual(intel["cloud"][0]["bucket"], "x-backup")
        self.assertEqual([c["kind"] for c in self.data["changes"]], ["new_subdomain"])  # the baseline row is not a change

    def test_newest_run_wins_and_results_are_cached_until_a_file_changes(self):
        self.assertIs(pf.program_findings(self.ws), self.data)
        write(self.ws, "run-2", **{"leaks.jsonl": [{"identifier": "app.x.test", "kind": "exposed_env", "url": "https://app.x.test/.env", "checked_at": "2026-11-25T00:00:00Z"}]})
        fresh = pf.program_findings(self.ws)
        self.assertIsNot(fresh, self.data)
        envs = [l for l in fresh["by_host"]["app.x.test"] if l["kind"] == "exposed_env"]
        self.assertEqual(len(envs), 1)
        self.assertEqual(envs[0]["at"], "2026-11-25T00:00:00Z")


class ProvenanceAndOrderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name)

    def state(self, run, started):
        state_dir = self.ws / "pipelines" / ".state"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / f"{run}.json").write_text(json.dumps({"run_id": run, "started_at": started}), encoding="utf-8")

    def test_newest_run_wins_by_started_at_not_by_run_id_and_the_lead_keeps_its_provenance(self):
        row = {"identifier": "app.x.test", "kind": "exposed_env", "url": "https://app.x.test/.env"}
        write(self.ws, "zzz-older-name-but-newer-run", **{"leaks.jsonl": [{**row, "checked_at": "2026-11-26T00:00:00Z"}]})
        write(self.ws, "aaa-newer-name-but-older-run", **{"leaks.jsonl": [{**row, "checked_at": "2026-11-20T00:00:00Z"}]})
        self.state("zzz-older-name-but-newer-run", "2026-11-26T00:00:00Z")
        self.state("aaa-newer-name-but-older-run", "2026-11-20T00:00:00Z")
        leads = pf.program_findings(self.ws)["leads"]
        self.assertEqual(len(leads), 1)  # de-duplicated across runs
        self.assertEqual((leads[0]["run_id"], leads[0]["stage"], leads[0]["at"]), ("zzz-older-name-but-newer-run", "source_leaks", "2026-11-26T00:00:00Z"))

    def test_same_severity_sorts_newest_first_and_a_row_without_a_time_uses_its_run_start(self):
        write(self.ws, "r1", **{"probes.jsonl": [{"identifier": "a.x.test", "kind": "open_redirect", "param": "n", "url": "https://a.x.test/1", "checked_at": "2026-11-01T00:00:00Z"},
                                              {"identifier": "b.x.test", "kind": "open_redirect", "param": "n", "url": "https://b.x.test/1", "checked_at": "2026-11-03T00:00:00Z"}],
                                "cloud.jsonl": [{"identifier": "x.test", "provider": "aws", "bucket": "b", "access": "r", "ownership": "unverified"}]})
        self.state("r1", "2026-11-02T00:00:00Z")
        leads = pf.program_findings(self.ws)["leads"]
        self.assertEqual([l["sev"] for l in leads], ["high", "low", "low"])
        self.assertEqual(leads[0]["at"], "2026-11-02T00:00:00Z")  # the bucket row has no timestamp: the run's start
        self.assertEqual([l["host"] for l in leads[1:]], ["b.x.test", "a.x.test"])

    def test_js_findings_and_verified_cves_are_leads_but_unverified_cves_are_not(self):
        write(self.ws, "r1", **{"js-findings.jsonl": [{"identifier": "www.x.test", "kind": "secret_candidate", "bundle_url": "https://www.x.test/a.js", "pattern": "aws_key", "excerpt_redacted": "AKIA****"}],
                                "cve-verified.jsonl": [{"identifier": "www.x.test", "cve": "CVE-2024-1", "verified": True, "severity": "critical", "name": "RCE"},
                                                       {"identifier": "www.x.test", "cve": "CVE-2024-2", "verified": False, "tested": False}]})
        titles = {l["title"]: (l["sev"], l["stage"]) for l in pf.program_findings(self.ws)["leads"]}
        self.assertEqual(titles["Verified CVE-2024-1"], ("critical", "cve_verify"))
        self.assertEqual(titles["Secret-like string in JavaScript: aws_key"], ("medium", "js_secret_mining"))
        self.assertEqual(len(titles), 2)

    def test_signature_moves_when_any_stage_file_is_written(self):
        write(self.ws, "r1", **{"leaks.jsonl": []})
        before = pf.pipeline_findings_signature(self.ws)
        self.assertEqual(before, pf.pipeline_findings_signature(self.ws))
        write(self.ws, "r1", **{"leaks.jsonl": [{"identifier": "a.x.test", "kind": "exposed_env", "url": "https://a.x.test/.env"}]})
        self.assertNotEqual(before, pf.pipeline_findings_signature(self.ws))


class PriorityTest(unittest.TestCase):
    def asset(self, host="a.x.test"):
        return SimpleNamespace(identifier=host, probe={}, live=True, last_status_code=200, technologies=[], kind="subdomain", last_title="", created_at=None)

    def test_a_host_with_a_high_lead_outranks_the_same_host_without(self):
        leads = [{"sev": "high", "title": "Exposed .git directory"}]
        base, boosted = priority(self.asset()), priority(self.asset(), (), leads)
        self.assertGreater(boosted["score"], base["score"])
        self.assertIn("Exposed .git directory", " ".join(boosted["reasons"]))

    def test_points_are_capped_so_one_noisy_host_cannot_exceed_100_or_drown_others(self):
        many = [{"sev": "critical", "title": f"t{i}"} for i in range(30)]
        self.assertLessEqual(priority(self.asset(), (), many)["score"], 100)
        points, _ = pf.lead_points(many)
        self.assertLessEqual(points, pf.SEV_POINTS["critical"] + 20)

    def test_host_list_filters_sorts_and_searches_by_leads(self):
        a, b = self.asset("a.x.test"), self.asset("b.x.test")
        leads = {"b.x.test": [{"sev": "high", "title": "Exposed .env file", "kind": "exposed_env"}], "a.x.test": [{"sev": "info", "title": "API documentation UI", "kind": "api_docs_ui"}]}
        page = host_list([a, b], {}, {"filters": ["leads"]}, leads)
        self.assertEqual([r.identifier for r in page["rows"]], ["b.x.test"])  # info-only leads do not count
        self.assertEqual([r.identifier for r in host_list([a, b], {}, {"q": "env"}, leads)["rows"]], ["b.x.test"])
        self.assertEqual(host_list([a, b], {}, {"sort": "priority"}, leads)["rows"][0].identifier, "b.x.test")
        self.assertEqual(host_facets([a, b], {}, leads)["leads"], 1)


class TargetTabRenderTest(unittest.TestCase):
    """The real Target tab, rendered from stage files: what a hunter sees must come from the new stages' rows."""

    def setUp(self):
        from app import create_app, db
        from app.models import Asset, Program

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_DATABASE_URI = "sqlite://"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / "uploads")
            PROGRAMS_ROOT = str(root / "programs")
            HARNESS_ROOT = str(root / "harness")

        self.app = create_app(Config)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        with self.app.app_context():
            program = Program(name="Demo", workspace_slug="demo", scope_in="*.x.test")
            db.session.add(program)
            db.session.flush()
            for host in ("www.x.test", "app.x.test", "api.x.test", "quiet.x.test", "x.test"):
                db.session.add(Asset(program_id=program.id, kind="subdomain", identifier=host, live=True, last_status_code=200))
            db.session.commit()
            from app.workspaces import ensure_program_workspace
            fixture(ensure_program_workspace(program))

    def tearDown(self):
        from app import db

        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_host_navigator_and_program_panels_show_the_leads(self):
        html = self.client.get("/programs/1").get_data(as_text=True)
        self.assertIn("hosts with leads", html)
        self.assertIn('data-filter="leads"', html)
        self.assertIn("th-lead-badge sev-critical", html)  # app.x.test: exposed .env
        for panel in ('id="tab-leads"', 'id="tab-intel"', 'id="tab-changes"'):
            self.assertIn(panel, html)
        self.assertIn("Exposed .env file", html)
        self.assertIn('data-open-run="run-1"', html)  # lead provenance links to that run's log
        self.assertIn('id="leads-live"', html)
        self.assertIn("new candidate", html)  # hidden.x.test is on a certificate but is not a target yet
        self.assertIn("new subdomain", html)

    def test_host_inspector_lists_leads_with_next_steps_and_surface(self):
        html = self.client.get("/programs/1?asset=www.x.test&fragment=asset").get_data(as_text=True)
        self.assertIn("Leads from the pipelines", html)
        self.assertIn("jquery 1.8.1 has 1 known CVEs", html)
        self.assertIn("Next", html)
        self.assertIn("Attack surface and intel", html)
        self.assertIn("internal.x.test", html)  # vhost

    def test_logs_tab_renders_cards_with_controls_and_the_tail_endpoint_serves_run_logs(self):
        from app import db
        from app.models import PipelineJob
        from app.pipelines.checkpoint import run_log_path
        from app.workspaces import ensure_program_workspace

        with self.app.app_context():
            program = db.session.get(__import__("app.models", fromlist=["Program"]).Program, 1)
            db.session.add_all([PipelineJob(program_id=1, status="queued", run_id="run-q", resumable=True), PipelineJob(program_id=1, status="killed", run_id="run-k", resumable=True)])
            db.session.commit()
            state_path = ensure_program_workspace(program) / "pipelines" / ".state" / "run-q.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text("{}", encoding="utf-8")  # the route locates a run's logs through its manifest
            log = run_log_path(state_path)
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("line one\nline two\n", encoding="utf-8")
            job_id = PipelineJob.query.filter_by(run_id="run-q").one().id
        html = self.client.get("/programs/1?fragment=program-logs", headers={"X-BB-Fragment": "program-logs"}).get_json()["html"]
        self.assertNotIn("tab-panel", html.split("data-bb-visible")[0].split('id="tab-logs"')[1])  # root is not its own tab panel, so hidden-tab polling stops
        self.assertNotIn("<script", html)  # fragments carry no scripts; detail.html loads pipeline-logs.js once
        self.assertIn("js/pipeline-logs.js", self.client.get("/programs/1").get_data(as_text=True))
        self.assertNotIn("function filterLogs", html)  # the script moved out of the fragment
        card = html.split('data-live-key="job-%d"' % job_id)[1].split("</details>")[0]
        self.assertIn('data-live="1"', card)
        self.assertIn("/pipelines/run-q/kill", card)
        self.assertNotRegex(card.split("/pipelines/run-q/kill")[1].split("</form>")[0], "disabled")  # a queued run is always killable
        data = self.client.get(f"/programs/1/pipelines/jobs/{job_id}/log?source=run").get_json()
        self.assertTrue(data["exists"])
        self.assertEqual(data["chunk"], "line one\nline two\n")
        self.assertIn("run", data["sources"])
        self.assertFalse(self.client.get(f"/programs/1/pipelines/jobs/{job_id}/log?source=job").get_json()["exists"])
        download = self.client.get(f"/programs/1/pipelines/jobs/{job_id}/log/download?source=run")
        self.assertEqual(download.status_code, 200)
        self.assertIn("attachment", download.headers["Content-Disposition"])

    def test_leads_json_and_host_filter(self):
        data = self.client.get("/programs/1/leads.json").get_json()
        self.assertEqual(data["leads"][0]["title"], "Exposed .env file")
        self.assertIn("hidden.x.test", data["intel"]["cert_names"])
        page = self.client.post("/programs/1/hosts", json={"filters": ["leads"]}).get_json()
        self.assertNotIn("quiet.x.test", page["html"])
        self.assertIn("app.x.test", page["html"])
        self.assertEqual(page["total"], 4)  # every host but quiet.x.test has an actionable lead


if __name__ == "__main__":
    unittest.main()
