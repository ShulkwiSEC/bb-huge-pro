"""Numbers behind the programs list: surface, findings by severity, scan progress. Fixtures only."""

import os
import socket
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import create_app, db
from app.models import Asset, Endpoint, Finding, PipelineJob, Program
from app.pipelines.background import prepare_pipeline_jobs
from app.pipelines.checkpoint import DEFAULT_STAGES, SimulatedInterruption, execute_run, mutate_state
from app.services.program_overview import overview
from tests.test_api import TestConfig
from tests.test_recon_pipeline import FakeExecutor

SCOPE = ["example.test", "*.example.test"]


class ProgramOverviewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = self.temp.name

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root}/test.db"
            UPLOAD_FOLDER = f"{root}/uploads"
            PROGRAMS_ROOT = f"{root}/programs"
            HARNESS_ROOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".opencode")
            MEMORY_VAULT_ROOT = f"{root}/vault"

        os.makedirs(Config.UPLOAD_FOLDER)
        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY}

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()

    def _program(self, name):
        pid = self.client.post("/api/v1/programs", json={"name": name, "scope_in": "*.example.test"}, headers=self.headers).get_json()["id"]
        return db.session.get(Program, pid)

    def _scan(self, program, kind, stage=None):
        (job, path, state, _), = prepare_pipeline_jobs(program, "test")
        if kind == "done":
            execute_run(path, SCOPE, executor=FakeExecutor())
            job.status, job.finished_at = "completed", datetime.now(timezone.utc) - timedelta(hours=3)
        elif kind == "failed":
            job.status, job.finished_at = "failed", datetime.now(timezone.utc) - timedelta(hours=1)
        else:  # running / paused, frozen at `stage`
            def freeze(s):
                s["status"] = kind
                reached = False
                for name in DEFAULT_STAGES:
                    reached = reached or name == stage
                    s["stages"][name]["status"] = "running" if name == stage else "pending" if reached else "completed"
                if kind == "running":  # a run in flight holds a lease; without one it only counts if a worker can pick it up
                    s["lease_owner"] = {"host": socket.gethostname(), "pid": os.getpid(), "generation": 1}
            mutate_state(path, freeze)
            job.status = kind
        db.session.commit()

    def test_surface_counts_only_hosts_and_live_ones_and_endpoints_through_assets(self):
        with self.app.app_context():
            p = self._program("Surface")
            db.session.add_all([Asset(program_id=p.id, kind="subdomain", identifier="a.example.test", live=True),
                                Asset(program_id=p.id, kind="subdomain", identifier="b.example.test", live=False),
                                Asset(program_id=p.id, kind="domain", identifier="example.test", live=None),
                                Asset(program_id=p.id, kind="mobile_app", identifier="com.example.app", live=True)])  # an app is not a host
            api = Asset(program_id=p.id, kind="api_host", identifier="api.example.test", live=True)
            db.session.add(api)
            db.session.flush()
            db.session.add_all([Endpoint(asset_id=api.id, method="GET", path=f"/v1/{i}", protocol="https") for i in range(3)])
            db.session.commit()
            self.assertEqual(overview([p])[p.id]["surface"], {"hosts": 4, "live": 2, "endpoints": 3})
            empty = self._program("Empty")
            self.assertEqual(overview([empty])[empty.id]["surface"], {"hosts": 0, "live": 0, "endpoints": 0})

    def test_severity_counts_skip_denied_duplicate_and_na_findings(self):
        with self.app.app_context():
            p = self._program("Sev")
            for severity, status in (("critical", "confirmed"), ("critical", "denied"), ("high", "discovered"), ("high", "duplicate"), ("low", "n/a"), ("medium", "reported")):
                db.session.add(Finding(program_id=p.id, title=f"{severity}-{status}", target="x", severity=severity, status=status))
            db.session.commit()
            got = overview([p])[p.id]["severity"]
            self.assertEqual((got["critical"], got["high"], got["medium"], got["low"]), (1, 1, 1, 0))

    def test_scan_states_running_paused_done_failed_none(self):
        with self.app.app_context():
            programs = {name: self._program(name) for name in ("run", "pause", "done", "fail", "none")}
            self._scan(programs["run"], "running", "cve_match")
            self._scan(programs["pause"], "paused", "port_scan")
            self._scan(programs["done"], "done")
            self._scan(programs["fail"], "failed")
            scans = {name: overview([p])[p.id]["scan"] for name, p in programs.items()}
            run = scans["run"]
            at = DEFAULT_STAGES.index("cve_match")
            self.assertEqual((run["kind"], run["finished"], run["total"]), ("running", at, len(DEFAULT_STAGES)))
            self.assertEqual(run["label"], "Now: CVE match")
            self.assertEqual([s["state"] for s in run["segments"]][at - 1:at + 2], ["done", "running", "pending"])
            self.assertEqual((scans["pause"]["kind"], scans["pause"]["label"]), ("paused", "Paused at port scan"))
            self.assertIn("paused", [s["state"] for s in scans["pause"]["segments"]])
            self.assertEqual((scans["done"]["kind"], scans["done"]["finished"]), ("done", len(DEFAULT_STAGES)))
            self.assertAlmostEqual(scans["done"]["age"], 3 * 3600, delta=60)
            self.assertEqual(scans["fail"]["kind"], "failed")
            self.assertEqual((scans["none"]["kind"], scans["none"]["label"]), ("none", "No scan yet"))

    def test_a_paused_run_nobody_touched_for_weeks_is_history_not_a_scan_in_flight(self):
        with self.app.app_context():
            p = self._program("Stale")
            self._scan(p, "paused", "liveness")
            job = PipelineJob.query.filter_by(program_id=p.id).one()
            job.started_at = datetime.now(timezone.utc) - timedelta(days=30)
            db.session.commit()
            self.assertEqual(overview([p])[p.id]["scan"]["kind"], "none")  # no finished job either

    def test_a_dead_run_is_not_shown_as_scanning(self):
        with self.app.app_context():
            p = self._program("Dead")
            self._scan(p, "running", "liveness")
            job = PipelineJob.query.filter_by(program_id=p.id).one()
            state_path = Path(self.app.config["PROGRAMS_ROOT"]) / p.workspace_slug / "pipelines" / ".state" / f"{job.run_id}.json"
            mutate_state(state_path, lambda s: s.update(lease_owner={"host": socket.gethostname(), "pid": 999999, "generation": 1}))
            self.assertNotEqual(overview([p])[p.id]["scan"]["kind"], "running")  # dead lease: nothing runs
            state_path.unlink()  # manifest wiped by the crash: still must not claim a scan
            self.assertEqual(overview([p])[p.id]["scan"]["kind"], "none")

    def test_stage_state_across_several_targets(self):
        from app.services.program_overview import _stage_state
        self.assertEqual(_stage_state(["completed", "completed_with_errors"]), "done")
        self.assertEqual(_stage_state(["completed", "running"]), "running")
        self.assertEqual(_stage_state(["completed", "pending"]), "running")  # one target through, the next about to start
        self.assertEqual(_stage_state(["skipped", "skipped"]), "skipped")
        self.assertEqual(_stage_state(["failed", "completed"]), "failed")
        self.assertEqual(_stage_state([]), "pending")

    def test_programs_page_shows_the_scan_strip_surface_and_severity_and_query_count_stays_flat(self):
        from sqlalchemy import event
        with self.app.app_context():
            p = self._program("Page")
            self._scan(p, "running", "liveness")
            db.session.add(Asset(program_id=p.id, kind="subdomain", identifier="a.example.test", live=True))
            db.session.add(Finding(program_id=p.id, title="c", target="x", severity="critical", status="confirmed"))
            db.session.commit()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        html = self.client.get("/programs").get_data(as_text=True)
        for needle in ("scan-strip", "seg-running", "Now: DNS and HTTP probe", f"1 of {len(DEFAULT_STAGES)}", "1 scanning now", "1 critical or high", "pr-surface", "sev-critical"):
            self.assertIn(needle, html)

        def count_queries():
            seen = []
            with self.app.app_context():
                event.listen(db.engine, "before_cursor_execute", lambda *a: seen.append(1))
                self.client.get("/programs")
            return len(seen)

        before = count_queries()
        with self.app.app_context():
            for i in range(6):
                q = self._program(f"More{i}")
                db.session.add(Finding(program_id=q.id, title="x", target="x", severity="low", status="discovered"))
            db.session.commit()
        self.assertLessEqual(count_queries(), before + 2)  # more programs, (almost) no more queries


    def test_the_card_scan_button_matches_the_state_and_posts_to_the_full_pipeline_start(self):
        with self.app.app_context():
            programs = {name: self._program(name) for name in ("Idle", "Running", "Queued", "Paused", "Done", "NoScope")}
            programs["NoScope"].scope_in = ""
            self._scan(programs["Running"], "running", "liveness")
            self._scan(programs["Paused"], "paused", "liveness")
            self._scan(programs["Done"], "done")
            self._scan(programs["Queued"], "running", "discovery")
            PipelineJob.query.filter_by(program_id=programs["Queued"].id).one().status = "queued"
            db.session.commit()
            ids = {name: p.id for name, p in programs.items()}
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        html = self.client.get("/programs").get_data(as_text=True)

        def card(name):
            start = html.index(f'data-live-key="program-{ids[name]}"')
            return html[start:html.index("</article>", start)]

        self.assertIn(">Scan</button>", card("Idle"))
        self.assertIn("Scanning</button>", card("Running"))
        self.assertIn("disabled>Scanning", card("Running"))
        self.assertIn("Queued</button>", card("Queued"))
        self.assertIn("Queued, 1 of 1 in line", card("Queued"))
        self.assertIn(">Resume</button>", card("Paused"))
        self.assertIn(">Rescan</button>", card("Done"))
        self.assertIn("No scope</button>", card("NoScope"))
        self.assertIn(f'action="/programs/{ids["Idle"]}/pipelines/start"', card("Idle"))
        self.assertIn('data-bb-action="programs-list"', card("Idle"))  # submits in place and refreshes the list, no page change
        self.assertNotIn("<form", card("Running").replace('<form class="pr-scan-form"', "", 1).split("</form>")[-1])  # one button per card
        self.assertIn("1 queued", html)


if __name__ == "__main__":
    unittest.main()


class AssetTabAndPromiseOrderTest(ProgramOverviewTest):
    def _login(self):
        with self.client.session_transaction() as session:
            session["authenticated"] = True

    def test_asset_fragment_shows_only_that_hosts_rows_and_caveat(self):
        import json
        with self.app.app_context():
            p = self._program("AssetTab")
            self._scan(p, "completed", "completed")
            run_id = PipelineJob.query.filter_by(program_id=p.id).first().run_id
            pid = p.id
            run_dir = Path(self.app.config["PROGRAMS_ROOT"]) / p.workspace_slug / "pipelines" / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "liveness.jsonl").write_text("\n".join(json.dumps({"identifier": h, "status": 200}) for h in ("a.example.test", "b.example.test")))
        self._login()
        html = self.client.get(f"/programs/{pid}?asset=a.example.test", headers={"X-BB-Fragment": "asset"}).get_data(as_text=True)
        self.assertIn("a.example.test", html)
        self.assertNotIn("b.example.test", html)
        self.assertIn("is not proof the host is clean", html)

    def test_promise_first_order_live_then_cves_then_name(self):
        from app.services.asset_detail import sort_by_promise
        mk = lambda ident, live: Asset(identifier=ident, live=live, probe_json='{"status": 200}')
        dead, live_a, live_cve = mk("a.x", False), mk("b.x", True), mk("c.x", True)
        ordered = sort_by_promise([dead, live_a, live_cve], {"c.x": ["CVE-1"]})
        self.assertEqual([a.identifier for a in ordered], ["c.x", "b.x", "a.x"])

    def test_priority_explains_its_score(self):
        from app.services.asset_detail import priority
        hot = Asset(identifier="admin.x", live=True, last_status_code=403, probe_json='{"flags": ["takeover-candidate"], "ports": [{"port": 443}, {"port": 6379}]}')
        cold = Asset(identifier="www.x", live=False, probe_json="{}")
        p_hot, p_cold = priority(hot, [{"verified": True}]), priority(cold, [])
        self.assertEqual(p_hot["tier"], 1)
        self.assertEqual(p_cold["tier"], 4)
        for reason in ("takeover candidate", "1 verified CVE", "exposed redis (6379)", "interesting name: admin", "auth-gated (403)"):
            self.assertIn(reason, p_hot["reasons"])
        self.assertIn("not live", p_cold["reasons"])

    def test_host_list_filters_sorts_and_pages_on_the_server(self):
        from app.services.asset_detail import host_list, host_start
        mk = lambda ident, live, probe="{}", status=None: Asset(identifier=ident, kind="subdomain", live=live, last_status_code=status, probe_json=probe)
        hosts = [mk("www.x", True, status=200), mk("admin.x", True, '{"flags": ["takeover-candidate"]}', 403), mk("old.x", False), mk("db.x", True, '{"ports": [{"port": 6379}]}', 200)]
        names = lambda spec: [a.identifier for a in host_list(hosts, {}, spec)["rows"]]
        self.assertEqual(names({})[0], "admin.x")                                    # hottest first
        self.assertEqual(names({"sort": "name"}), ["admin.x", "db.x", "old.x", "www.x"])
        self.assertEqual(names({"filters": ["auth"]}), ["admin.x"])
        self.assertEqual(names({"filters": ["live", "ports"]}), ["db.x"])            # filters combine
        self.assertEqual(names({"q": "6379"}), ["db.x"])                             # search reaches port numbers
        self.assertEqual(names({"hide": ["admin.x"]})[0], "db.x")
        self.assertEqual(names({"starred": ["www.x"]})[0], "www.x")                  # starred sort first
        page = host_list(hosts, {}, {"sort": "name", "limit": 3})
        self.assertEqual((len(page["rows"]), page["total"], page["next"]), (3, 4, 3))
        self.assertEqual(host_start(hosts, {}, ["admin.x"]), "db.x")                 # skips touched + dead hosts

    def test_findings_and_logs_panels_are_not_hidden(self):
        """#tab-findings / #tab-logs are `.tab-panel`s, which CSS hides unless they carry `active`; each is the only
        content of its main tab, so a missing `active` made the findings table and the run logs vanish."""
        from app.models import Finding
        with self.app.app_context():
            program = self._program("Visible")
            db.session.add(Finding(program_id=program.id, title="Reflected XSS", target="app.example.test", severity="high"))
            db.session.commit()
            pid = program.id
        self._login()
        html = self.client.get(f"/programs/{pid}").get_data(as_text=True)
        for panel in ("tab-findings", "tab-logs"):
            tag = html[html.index(f'id="{panel}"'):].split(">", 1)[0]
            if "tab-panel" in tag:  # #tab-logs is a plain wrapper inside #main-tab-logs (which carries the .tab-panel)
                self.assertIn("tab-panel active", tag, panel)
        findings = html[html.index('id="tab-findings"'):html.index('id="main-tab-intel"')]
        self.assertIn("<table", findings)
        self.assertIn("Reflected XSS", findings)

