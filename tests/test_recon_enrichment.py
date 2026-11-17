"""Enriched liveness, port stage gate, host dossier, change diff and the autopilot scheduler.

Everything runs against fixtures: no network, no scanner binaries, no AI.
"""

import json
import os
import tempfile
from datetime import datetime, timezone
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app, db
from app.models import PipelineJob, Program
from app.pipelines import scheduler
from app.pipelines.checkpoint import DEFAULT_STAGES, STAGES, create_run, load_state, mutate_state
from app.pipelines.checkpoint.executor import _apply_policy
from app.pipelines.recon import dossier
from app.pipelines.recon.liveness import _dns_rows, _http_row, flags_for
from tests.test_api import TestConfig


NO_CHANGES = {key: [] for key in ("new_live", "went_down", "new_ports", "new_flags", "new_cves", "newly_verified")}


class LivenessEnrichmentTest(unittest.TestCase):
    def test_default_pipeline_excludes_nuclei_but_registry_keeps_it(self):
        self.assertNotIn("misconfig_scan", DEFAULT_STAGES)
        self.assertIn("misconfig_scan", STAGES)
        self.assertEqual(list(DEFAULT_STAGES[:5]), ["discovery", "liveness", "cve_match", "cve_verify", "port_scan"])

    def test_flags_are_deterministic_hints(self):
        self.assertEqual(flags_for({"identifier": "staging.example.test", "status_code": 403, "resolved": True}),
                         ["forbidden", "interesting-name"])
        self.assertEqual(flags_for({"identifier": "a.example.test", "title": "Welcome to nginx!", "status_code": 200, "resolved": True}), ["default-page"])
        # dangling CNAME to a takeover-prone service: unresolved => candidate
        self.assertEqual(flags_for({"identifier": "docs.example.test", "resolved": False, "cname": ["old.herokuapp.com."]}),
                         ["takeover-candidate:heroku"])
        # same CNAME but the site answers 200: not a candidate
        self.assertEqual(flags_for({"identifier": "docs.example.test", "resolved": True, "status_code": 200, "cname": ["x.herokuapp.com"]}), [])

    def test_dns_and_http_rows_keep_the_fingerprint_and_drop_screenshot_bytes(self):
        dns = _dns_rows([json.dumps({"host": "www.example.test", "a": ["192.0.2.7"], "cname": ["edge.example.net"]}), "plain.example.test [A]"])
        self.assertEqual(dns["www.example.test"], {"ips": ["192.0.2.7"], "cname": ["edge.example.net"]})
        self.assertIn("plain.example.test", dns)
        row = _http_row({
            "host": "www.example.test", "url": "https://www.example.test", "status_code": 200, "title": "Home", "tech": ["nginx", "PHP"],
            "webserver": "nginx/1.25", "a": ["192.0.2.7"], "cdn": True, "cdn_name": "cloudflare", "time": "386.37ms",
            "content_length": 577, "hash": {"body_md5": "abc"}, "screenshot_bytes": "AAAA" * 1000,
            "screenshot_path_rel": "www.example.test/x.png", "tls": {"tls_version": "tls13", "issuer_cn": "R3", "subject_an": ["www.example.test"]},
        }, Path("/unused"), dns["www.example.test"])
        self.assertTrue(row["live"])
        self.assertEqual((row["server"], row["cdn"], row["response_ms"]), ("nginx/1.25", "cloudflare", 386))
        self.assertEqual(row["screenshot"], "httpx/screenshot/www.example.test/x.png")
        self.assertNotIn("screenshot_bytes", json.dumps(row))
        self.assertEqual(row["cname"], ["edge.example.net"])


class PortStagePolicyGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "prog"
        workflow = [{"name": name, "phase": "recon", "kind": "recon"} for name in DEFAULT_STAGES]
        self.state_path, _, _ = create_run(self.workspace, 1, "example.test", ["example.test"], workflow=workflow)

    def test_deny_skips_the_stage_with_the_reason_and_leaves_an_empty_output(self):
        verdict = {"verdict": "DENY", "tool": "naabu", "reason": "automated scanners prohibited", "deciding_quote": "No automated scanners."}
        with patch("app.pipelines.checkpoint.executor.stage_verdict", return_value=verdict):
            self.assertFalse(_apply_policy(self.state_path, "port_scan"))
        state = load_state(self.state_path)
        stage = state["stages"]["port_scan"]
        self.assertEqual(stage["status"], "skipped")
        self.assertIn("automated scanners prohibited", stage["errors"][0]["warning"])
        self.assertEqual((self.state_path.parent.parent / state["run_id"] / "ports.jsonl").read_text(), "")

    def test_allow_with_limits_records_the_policy_rate_for_the_stage(self):
        verdict = {"verdict": "ALLOW_WITH_LIMITS", "tool": "naabu", "rate_ceiling": 5.0, "deciding_quote": "Scanning is permitted."}
        with patch("app.pipelines.checkpoint.executor.stage_verdict", return_value=verdict):
            self.assertTrue(_apply_policy(self.state_path, "port_scan"))
        self.assertEqual(load_state(self.state_path)["policy"]["port_scan"]["rate"], 5.0)
        self.assertEqual(load_state(self.state_path)["stages"]["port_scan"]["status"], "pending")

    def test_passive_stage_is_never_gated(self):
        self.assertTrue(_apply_policy(self.state_path, "liveness"))

    def test_unreadable_policy_fails_closed_for_the_real_tool_policy(self):
        self.assertFalse(_apply_policy(self.state_path, "port_scan"))  # no programs/<slug> policy files => DENY


def _import_tool_policy():
    import sys
    scripts = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import tool_policy  # noqa: F401  (patched by name in the tests below, exactly as policy.py imports it)


class ExplicitRateCeilingTest(PortStagePolicyGateTest):
    """A program that states a request ceiling is obeyed by passive stages too; no stated ceiling changes nothing."""

    def setUp(self):
        super().setUp()
        _import_tool_policy()

    def _verdict(self, reason, rate=2):
        return {"verdict": "ALLOW", "tool": "httpx", "reason": reason, "rate_ceiling": rate}

    def test_stated_ceiling_is_recorded_for_passive_stages_and_never_skips_them(self):
        with patch("tool_policy.evaluate", return_value=[self._verdict("passive class — explicit rate ceiling 2 rps from program rules (Policy.txt)")]):
            for stage in ("liveness", "historical_urls", "js_secret_mining"):
                self.assertTrue(_apply_policy(self.state_path, stage))
        policy = load_state(self.state_path)["policy"]
        self.assertEqual({stage: policy[stage]["rate"] for stage in policy}, {"liveness": 2.0, "historical_urls": 2.0, "js_secret_mining": 2.0})

    def test_default_conservative_rate_is_not_treated_as_a_program_rule(self):
        with patch("tool_policy.evaluate", return_value=[self._verdict("passive class — no explicit rate in program rules — conservative default", 1)]):
            self.assertTrue(_apply_policy(self.state_path, "liveness"))
        self.assertNotIn("liveness", load_state(self.state_path).get("policy", {}))

    def test_unreadable_policy_does_not_block_passive_stages(self):
        deny = {"verdict": "DENY", "tool": "httpx", "reason": "program policy unreadable", "rate_ceiling": None}
        with patch("tool_policy.evaluate", return_value=[deny]):
            self.assertTrue(_apply_policy(self.state_path, "liveness"))

    def test_liveness_and_katana_commands_carry_the_ceiling(self):
        from app.pipelines.recon import historical, liveness
        mutate = __import__("app.pipelines.checkpoint", fromlist=["mutate_state"]).mutate_state
        mutate(self.state_path, lambda s: s.setdefault("policy", {}).update(liveness={"rate": 2.0}, historical_urls={"rate": 2.0}))
        seen = []

        def fake_run(state_path, stage, unit, args, **kw):
            seen.append((stage, args, kw))
            return []
        with patch("app.pipelines.recon.liveness._run_command", fake_run), patch("app.pipelines.recon.liveness._binary", side_effect=lambda n: f"/bin/{n}"), \
             patch("app.pipelines.recon.liveness._dns_rows", return_value={"a.example.test": {"ips": ["192.0.2.1"], "cname": []}}), \
             patch("app.pipelines.recon.liveness._run_dir", return_value=Path(self.temp.name)):
            liveness.execute(self.state_path, {"seq": 1}, ["a.example.test"])
        httpx = next(args for _, args, _ in seen if args[0].endswith("httpx"))
        self.assertEqual(httpx[httpx.index("-threads") + 1], "1")
        self.assertEqual(httpx[httpx.index("-rl") + 1], "2")
        seen.clear()
        with patch("app.pipelines.recon.historical._run_command", fake_run), patch("app.pipelines.recon.historical._binary", side_effect=lambda n: f"/bin/{n}"):
            historical.execute(self.state_path, {"seq": 1, "source": "katana"}, [{"identifier": "a.example.test"}])
        katana = seen[0][1]
        self.assertEqual([katana[katana.index(f) + 1] for f in ("-rl", "-c", "-p")], ["2", "1", "1"])


class DossierTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ws = Path(self.temp.name)

    def _run(self, name, live_rows, port_rows=()):
        run = self.ws / "pipelines" / name
        run.mkdir(parents=True)
        (run / "liveness.jsonl").write_text("".join(json.dumps(r) + "\n" for r in live_rows))
        (run / "ports.jsonl").write_text("".join(json.dumps(r) + "\n" for r in port_rows))

    def test_newest_probe_wins_ports_attach_and_live_hosts_sort_first(self):
        self._run("run-1", [
            {"identifier": "a.example.test", "live": True, "resolved": True, "status_code": 200, "server": "nginx", "tech": ["nginx"], "ips": ["192.0.2.1"],
             "flags": [], "screenshot": "httpx/screenshot/a.png", "checked_at": "2026-11-01T00:00:00Z"},
            {"identifier": "dead.example.test", "live": False, "resolved": False, "flags": [], "checked_at": "2026-11-01T00:00:00Z"},
        ], [{"identifier": "a.example.test", "port": 8443, "web": {"status_code": 200}}])
        self._run("run-2", [{"identifier": "a.example.test", "live": False, "resolved": True, "flags": [], "checked_at": "2026-11-09T00:00:00Z"}])
        hosts = dossier.build(self.ws)
        self.assertEqual([h["host"] for h in hosts], ["a.example.test", "dead.example.test"])  # same liveness => alphabetical
        a = hosts[0]
        self.assertFalse(a["live"])  # run-2 is newer
        self.assertEqual(a["ports"], [{"port": 8443, "web": {"status_code": 200}}])

    def test_write_reports_changes_once_and_never_on_the_first_build(self):
        self._run("run-1", [{"identifier": "a.example.test", "live": True, "resolved": True, "flags": [], "checked_at": "2026-11-01T00:00:00Z", "screenshot": "httpx/screenshot/a.png"}])
        self.assertEqual(dossier.write(self.ws), NO_CHANGES)
        self._run("run-2", [
            {"identifier": "a.example.test", "live": True, "resolved": True, "flags": ["forbidden"], "checked_at": "2026-11-09T00:00:00Z"},
            {"identifier": "b.example.test", "live": True, "resolved": True, "flags": [], "checked_at": "2026-11-09T00:00:00Z"},
        ], [{"identifier": "a.example.test", "port": 9000, "web": None}])
        changes = dossier.write(self.ws)
        self.assertEqual(changes["new_live"], ["b.example.test"])
        self.assertEqual(changes["new_ports"], [{"host": "a.example.test", "ports": [9000]}])
        self.assertEqual(changes["new_flags"], [{"host": "a.example.test", "flags": ["forbidden"]}])
        self.assertIn("b.example.test", (self.ws / "recon" / "DOSSIER.md").read_text())
        self.assertEqual(dossier.write(self.ws)["new_live"], [])  # nothing new the third time


class DossierCveTest(DossierTest):
    def test_cves_attach_to_live_hosts_verified_wins_and_diff_reports_new_and_newly_confirmed(self):
        host = {"identifier": "a.example.test", "live": True, "resolved": True, "flags": [], "checked_at": "2026-11-01T00:00:00Z"}
        cve = {"identifier": "a.example.test", "cve": "CVE-2021-23017", "score": 7.7, "severity": "HIGH", "product": "nginx", "version": "1.18.0", "template": "/t.yaml", "nvd_url": "u"}
        self._run("run-1", [host])
        (self.ws / "pipelines" / "run-1" / "cves.jsonl").write_text(json.dumps(cve) + "\n")
        dossier.write(self.ws)
        self.assertEqual(dossier.build(self.ws)[0]["cves"][0]["verified"], None)  # candidate only
        self._run("run-2", [{**host, "checked_at": "2026-11-09T00:00:00Z"}])
        (self.ws / "pipelines" / "run-2" / "cves.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (cve, {**cve, "cve": "CVE-2022-41741", "score": 7.0})))
        (self.ws / "pipelines" / "run-2" / "cve-verified.jsonl").write_text(json.dumps({"identifier": "a.example.test", "cve": "CVE-2021-23017", "verified": True}) + "\n")
        changes = dossier.write(self.ws)
        self.assertEqual(changes["new_cves"], [{"host": "a.example.test", "cves": ["CVE-2022-41741"]}])
        self.assertEqual(changes["newly_verified"], [{"host": "a.example.test", "cves": ["CVE-2021-23017"]}])
        listed = dossier.build(self.ws)[0]["cves"]
        self.assertEqual([(c["cve"], c["verified"]) for c in listed], [("CVE-2021-23017", True), ("CVE-2022-41741", None)])  # confirmed first
        self.assertIn("CVE-2021-23017 (7.7)✓", (self.ws / "recon" / "DOSSIER.md").read_text())

    def test_a_dead_host_shows_no_cves(self):
        self._run("run-1", [{"identifier": "a.example.test", "live": False, "resolved": True, "flags": [], "checked_at": "2026-11-01T00:00:00Z"}])
        (self.ws / "pipelines" / "run-1" / "cves.jsonl").write_text(json.dumps({"identifier": "a.example.test", "cve": "CVE-1", "score": 9, "severity": "CRITICAL", "product": "x", "version": "1.0"}) + "\n")
        self.assertEqual(dossier.build(self.ws)[0]["cves"], [])


class SchedulerTest(unittest.TestCase):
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

    def test_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BB_AUTORECON", None)
            self.assertIsNone(scheduler.start(self.app))

    def test_never_starts_a_program_nobody_ran_unless_asked_then_respects_the_interval(self):
        self.client.post("/api/v1/programs", json={"name": "Sched", "scope_in": "example.test"}, headers=self.headers)
        with self.app.app_context(), patch("app.pipelines.scheduler._launch") as launch:
            os.environ.pop("BB_AUTORECON_NEW", None)
            self.assertEqual(scheduler.tick(self.app, 24), 0)
            with patch.dict(os.environ, {"BB_AUTORECON_NEW": "1"}):
                self.assertEqual(scheduler.tick(self.app, 24), 1)
                self.assertEqual(launch.call_count, 1)
                job = PipelineJob.query.one()
                self.assertEqual(job.triggered_by, "scheduler")
                self.assertEqual(scheduler.tick(self.app, 24), 0)  # live run exists => no duplicate
                job.status, job.finished_at = "completed", datetime.now(timezone.utc).replace(tzinfo=None)
                db.session.commit()
                self.assertEqual(scheduler.tick(self.app, 24), 0)  # finished just now => not due
                self.assertEqual(scheduler.tick(self.app, 0), 1)  # interval elapsed => due again

    def test_resume_relaunches_interrupted_runs_only_on_startup(self):
        self.client.post("/api/v1/programs", json={"name": "Resume", "scope_in": "example.test"}, headers=self.headers)
        with self.app.app_context(), patch("app.pipelines.scheduler._launch") as launch, patch.dict(os.environ, {"BB_AUTORECON_NEW": "1"}):
            scheduler.tick(self.app, 24)  # creates the run (launch is mocked: job stays "pending")
            launch.reset_mock()
            self.assertEqual(scheduler.tick(self.app, 24), 0)
            self.assertEqual(scheduler.tick(self.app, 24, resume=True), 1)


class RecoveryTest(SchedulerTest):
    def _running_job(self, name):
        self.client.post("/api/v1/programs", json={"name": name, "scope_in": "example.test"}, headers=self.headers)
        with self.app.app_context(), patch.dict(os.environ, {"BB_AUTORECON_NEW": "1"}), patch("app.pipelines.scheduler._launch"):
            scheduler.tick(self.app, 24)
            job = PipelineJob.query.order_by(PipelineJob.id.desc()).first()
            from app.workspaces import ensure_program_workspace
            path = ensure_program_workspace(job.program) / "pipelines" / ".state" / f"{job.run_id}.json"
            job.status = "running"
            db.session.commit()
            return job.id, path

    def test_restart_marks_orphaned_runs_paused_and_is_idempotent(self):
        import socket
        job_id, path = self._running_job("Orphan")
        mutate_state(path, lambda s: s.update(status="running", lease_owner={"host": socket.gethostname(), "pid": 999999, "generation": 1}))
        self.assertEqual(scheduler.recover_interrupted(self.app), 1)
        with self.app.app_context():
            job = db.session.get(PipelineJob, job_id)
            self.assertEqual((job.status, job.error), ("paused", scheduler.RECOVERED))
        recovered = load_state(path)
        self.assertEqual((recovered["status"], recovered["lease_owner"]), ("paused", None))
        self.assertEqual(scheduler.recover_interrupted(self.app), 0)

    def test_a_run_whose_lease_belongs_to_another_live_process_is_not_touched(self):
        import socket
        job_id, path = self._running_job("Live")
        mutate_state(path, lambda s: s.update(status="running", lease_owner={"host": socket.gethostname(), "pid": os.getppid(), "generation": 1}))
        self.assertEqual(scheduler.recover_interrupted(self.app), 0)
        self.assertEqual(load_state(path)["status"], "running")

    def test_autopilot_resumes_only_restart_recovered_runs_never_ones_a_human_paused(self):
        job_id, path = self._running_job("Resume")
        mutate_state(path, lambda s: s.update(status="running", lease_owner=None))
        scheduler.recover_interrupted(self.app)
        with self.app.app_context(), patch("app.pipelines.scheduler._launch") as launch:
            self.assertEqual(scheduler.tick(self.app, 24, resume=True), 1)
            job = db.session.get(PipelineJob, job_id)
            job.error = "paused by the operator"
            db.session.commit()
            launch.reset_mock()
            self.assertEqual(scheduler.tick(self.app, 24, resume=True), 0)


class WebSurfaceTest(SchedulerTest):
    """Pipeline tab button, assets tab sections and screenshot serving."""

    def _login(self):
        with self.client.session_transaction() as session:
            session["authenticated"] = True

    def _program(self, name, scope="example.test"):
        return self.client.post("/api/v1/programs", json={"name": name, "scope_in": scope}, headers=self.headers).get_json()

    def test_one_button_runs_every_stage_and_continues_paused_runs(self):
        from app.workspaces import ensure_program_workspace
        program = self._program("RunAll", "*.example.test")
        self._login()
        base = f"/programs/{program['id']}"
        self.assertRegex(self.client.get(base).get_data(as_text=True), r"</svg>Run all\s*</button>")
        job_ids = []
        with patch("app.routes.programs._ui_start_pipeline_thread", side_effect=lambda job, state_path: job_ids.append(job.id)) as launch:
            self.assertEqual(self.client.post(f"{base}/pipelines/start").status_code, 302)
            self.assertEqual(launch.call_count, 1)
            job_id = job_ids[0]
            with self.app.app_context():
                path = ensure_program_workspace(db.session.get(Program, program["id"])) / "pipelines" / ".state" / f"{db.session.get(PipelineJob, job_id).run_id}.json"
            self.assertEqual(load_state(path)["stage_order"], list(DEFAULT_STAGES))  # whole chain, nothing hand-picked
            mutate_state(path, lambda s: s.update(status="paused", pause_requested=True))
            self.client.post(f"{base}/pipelines/start")
            resumed = load_state(path)
            self.assertEqual((resumed["status"], resumed["pause_requested"]), ("pending", False))  # continued, not silently re-paused

    def test_every_web_kind_gets_the_same_screenshot_table_and_other_kinds_get_notes(self):
        from app.models import Asset
        program = self._program("Kinds")
        with self.app.app_context():
            for kind, name, live in (("subdomain", "a.example.test", True), ("domain", "example.test", None), ("api_host", "api.example.test", False), ("mobile_app", "com.example.app", None)):
                db.session.add(Asset(program_id=program["id"], kind=kind, identifier=name, live=live, notes="Android app" if kind == "mobile_app" else ""))
            db.session.commit()
        self._login()
        html = self.client.get(f"/programs/{program['id']}?fragment=program-surface").get_data(as_text=True)
        self.assertEqual(html.count("Sort by Preview"), 3)  # subdomain, domain, api host share one table design
        self.assertEqual(html.count("Sort by Notes"), 1)    # the mobile app
        for placeholder in ("not probed", "offline"):
            self.assertIn(placeholder, html)
        self.assertIn("with screenshot", html)
        self.assertLess(html.index("Subdomain"), html.index("Api Host"))  # fixed, meaningful order

    def test_table_renders_preview_status_flags_cves_and_the_route_serves_only_pipeline_pngs(self):
        from app.models import Asset
        program = self._program("Shots")
        rel = "pipelines/run1/httpx/screenshot/a.example.test/x.png"
        from app.workspaces import ensure_program_workspace
        with self.app.app_context():
            png = ensure_program_workspace(db.session.get(Program, program["id"])) / rel
            png.parent.mkdir(parents=True)
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
            (png.parents[5] / "recon").mkdir(exist_ok=True)
            (png.parents[5] / "recon" / "dossier.json").write_text(json.dumps([{"host": "a.example.test", "cves": [
                {"cve": "CVE-2021-23017", "score": 7.7, "product": "nginx", "version": "1.18.0", "verified": True, "nvd_url": "https://nvd.nist.gov/vuln/detail/CVE-2021-23017"}]}]))
            db.session.add(Asset(program_id=program["id"], kind="subdomain", identifier="a.example.test", live=True, last_status_code=200, technologies_json='["nginx"]',
                                 probe_json=json.dumps({"screenshot": rel, "server": "nginx", "flags": ["takeover-candidate:heroku"]})))
            db.session.add(Asset(program_id=program["id"], kind="subdomain", identifier="dead.example.test", live=False, probe_json=json.dumps({"resolved": False})))
            db.session.commit()
        self._login()
        base = f"/programs/{program['id']}"
        html = self.client.get(f"{base}?fragment=program-surface").get_data(as_text=True)
        for needle in (f"{base}/screenshots/{rel}", "live · 200", "takeover-candidate:heroku", "no DNS", "shot-empty", "CVE-2021-23017 ✓"):
            self.assertIn(needle, html)
        self.assertEqual(self.client.get(f"{base}/screenshots/{rel}").status_code, 200)
        for bad in ("pipelines/run1/other/x.png", "pipelines/run1/httpx/screenshot/a/x.txt", "../../etc/passwd.png", "pipelines/run1/httpx/screenshot/../../../x.png"):
            self.assertEqual(self.client.get(f"{base}/screenshots/{bad}").status_code, 404, bad)
        with self.client.session_transaction() as session:
            session.clear()
        self.assertEqual(self.client.get(f"{base}/screenshots/{rel}").status_code, 302)  # login required


if __name__ == "__main__":
    unittest.main()
