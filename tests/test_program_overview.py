"""Numbers behind the programs list: surface, findings by severity, scan progress. Fixtures only."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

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
