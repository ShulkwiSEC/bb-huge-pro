"""Program detail page against a seeded temp DB: queued/running/paused/killed/blocked runs, every control form, the
log-tail endpoint and the logs-tab card controls. No scanner runs; worker presence is patched."""

import json
import re
from unittest.mock import patch

from app import db
from app.models import PipelineJob, Program
from app.pipelines.background import prepare_pipeline_jobs
from app.pipelines.checkpoint import mutate_state, run_log_path
from tests.test_scan_queue import QueueFixture

SCOPE = "*.seed.example.test"
FORM = re.compile(r'<form[^>]*action="([^"]+)"[^>]*>(.*?)</form>', re.S)


class PipelineUiRenderTest(QueueFixture):
    def setUp(self):
        super().setUp()
        with self.client.session_transaction() as session:
            session["authenticated"] = True
        worker = patch("app.pipelines.queue.worker_running", return_value=True)
        worker.start()
        self.addCleanup(worker.stop)
        self.pid = self.client.post("/api/v1/programs", json={"name": "Seed", "scope_in": SCOPE}, headers=self.headers).get_json()["id"]

    def seed(self, statuses):
        """One run per status (force_new gives each its own manifest); returns [(job_id, run_id, state_path)]."""
        out = []
        with self.app.app_context():
            program = db.session.get(Program, self.pid)
            for status in statuses:
                (job, path, _, _), *_ = prepare_pipeline_jobs(program, "test", force_new=True)
                job.status = status
                if status != "queued":
                    mutate_state(path, lambda s, st=status: s.update(status=st))
                out.append((job.id, job.run_id, path))
            db.session.commit()
        return out

    def page(self):
        res = self.client.get(f"/programs/{self.pid}")
        self.assertEqual(res.status_code, 200)
        return res.get_data(as_text=True)

    def test_kill_all_is_enabled_by_a_lone_queued_job_and_disabled_when_idle(self):
        def kill_all(html):
            return next(m for m in re.finditer(r'<form[^>]*pipelines/all/kill[^>]*>.*?</form>', html, re.S)).group(0)
        self.assertIn("disabled", re.search(r"<button.*?</button>", kill_all(self.page()), re.S).group(0))
        self.seed(["queued"])
        self.assertNotIn("disabled", re.search(r"<button.*?</button>", kill_all(self.page()), re.S).group(0))

    def test_every_tool_row_has_run_pause_kill_forms_matching_its_flags(self):
        runs = self.seed(["queued", "running", "paused", "killed", "queued"])
        mutate_state(runs[4][2], lambda s: s["stages"]["port_scan"].update(status="blocked_upstream", error="blocked: requires liveness"))
        html = self.page()
        self.assertNotIn("TemplateNotFound", html)
        from app.routes.programs import _pipeline_context
        with self.app.app_context():
            ctx = _pipeline_context(db.session.get(Program, self.pid))
        rows = [r for ph in ctx["structured_phases"] for r in ph["tools"]]
        self.assertGreater(len(rows), 40)
        self.assertEqual(len({r["key"] for r in rows}), len(rows))
        self.assertIn("blocked", {r["status"] for r in rows})
        forms = {}
        for action, body in FORM.findall(html):
            m = re.search(r"/pipelines/stages/([^/]+)/tools/([^/]+)/(\w+)$", action)
            if m:
                forms.setdefault(f"{m[1]}:{m[2]}", {})[m[3]] = "disabled" not in re.search(r"<button[^>]*>", body).group(0)
        for row in rows:
            got = forms[row["key"]]
            self.assertEqual(got.get("pause"), row["can_pause"], row["key"])
            self.assertEqual(got.get("kill"), row["can_kill"], row["key"])
            self.assertEqual(got.get("resume") if row["can_resume"] else got.get("run"), row["can_resume"] or row["can_run"], row["key"])
            self.assertEqual(set(got), {"run" if not row["can_resume"] else "resume", "pause", "kill"}, row["key"])  # exactly three forms

    def test_logs_tab_cards_and_log_tail_for_a_seeded_run(self):
        runs = self.seed(["queued", "running", "paused", "killed", "queued"])
        job_id, run_id, path = runs[0]
        log = run_log_path(path)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("hello <script>alert(1)</script>\nAuthorization: Bearer s3cr3tvalue12345\n", encoding="utf-8")
        html = self.page()
        for jid, rid, _ in runs:
            card = html.split('data-live-key="job-%d"' % jid)[1].split("</details>")[0]
            self.assertRegex(card, rf"/pipelines/{rid}/(run|resume)\"")  # a paused card offers Resume in place of Run
            for action in ("pause", "kill"):
                self.assertIn(f"/pipelines/{rid}/{action}", card)
        data = self.client.get(f"/programs/{self.pid}/pipelines/jobs/{job_id}/log?source=run").get_json()
        self.assertTrue(data["exists"])
        self.assertIn("hello", data["chunk"])
        down = self.client.get(f"/programs/{self.pid}/pipelines/jobs/{job_id}/log/download?source=run")
        self.assertIn("attachment", down.headers["Content-Disposition"])
        self.assertIn("hello", down.get_data(as_text=True))
        self.assertNotIn("s3cr3tvalue12345", down.get_data(as_text=True))  # download redacts exactly like the tail
        self.assertNotIn("s3cr3tvalue12345", json.dumps(data))
        self.assertNotIn("alert(1)", html)  # log text is never inlined into the page
        for bad in ("../../etc/passwd", "RUN", "a/b", "..", "run%00"):
            self.assertIn(self.client.get(f"/programs/{self.pid}/pipelines/jobs/{job_id}/log", query_string={"source": bad}).status_code, (400, 404), bad)

    def test_hosts_version_moves_when_a_stage_writes_a_lead_file(self):
        from app.services.asset_detail import hosts_version
        from app.workspaces import ensure_program_workspace
        with self.app.app_context():
            ws = ensure_program_workspace(db.session.get(Program, self.pid))
            before = hosts_version(self.pid, ws)
            run = ws / "pipelines" / "r1"
            run.mkdir(parents=True)
            (run / "leaks.jsonl").write_text('{"identifier": "a.seed.example.test", "kind": "exposed_env", "url": "https://a.seed.example.test/.env"}\n', encoding="utf-8")
            self.assertNotEqual(before, hosts_version(self.pid, ws))
            self.assertEqual(hosts_version(self.pid), hosts_version(self.pid))  # no workspace: asset-only marker, as before
