import sqlite3
import unittest

from app.providers.instructions import hunt_instructions
from scripts.hunt_metrics import metrics


class ResearchImprovementTests(unittest.TestCase):
    def test_all_provider_prompts_include_loop_and_auth_egress(self):
        program = {"scope_in": "target.test", "auth_egress": "https://sso.test/token"}
        for backend in ("claude", "codex", "opencode"):
            prompt = hunt_instructions(backend=backend, program=program)
            self.assertIn("bb_check_existing_work", prompt)
            self.assertIn("https://sso.test/token", prompt)
            self.assertIn("never attack scope", prompt)

    def test_metrics_are_derived_from_stored_records(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE assets(id INTEGER, program_id INTEGER);
            CREATE TABLE endpoints(id INTEGER, asset_id INTEGER);
            CREATE TABLE coverage_checks(endpoint_id INTEGER, status TEXT, required INTEGER,
              duplicate_attempts INTEGER, rationale TEXT, created_at TEXT, updated_at TEXT);
            CREATE TABLE observations(id INTEGER, program_id INTEGER, priority TEXT, created_at TEXT);
            CREATE TABLE hypotheses(id INTEGER, program_id INTEGER, observation_id INTEGER);
            CREATE TABLE findings(id INTEGER, program_id INTEGER, hypothesis_id INTEGER, status TEXT);
            CREATE TABLE runtime_events(program_id INTEGER, subtype TEXT);
            CREATE TABLE agent_sessions(program_id INTEGER, total_cost_usd REAL, total_tokens INTEGER);
            CREATE TABLE report_drafts(finding_id INTEGER, created_at TEXT);
            INSERT INTO assets VALUES(1,7); INSERT INTO endpoints VALUES(2,1);
            INSERT INTO coverage_checks VALUES(2,'passed',1,3,'evidence','2026-01-01 00:00:00','2026-01-01 01:00:00');
            INSERT INTO observations VALUES(3,7,'hot','2026-01-01 00:00:00');
            INSERT INTO hypotheses VALUES(4,7,3); INSERT INTO findings VALUES(5,7,4,'confirmed');
            INSERT INTO runtime_events VALUES(7,'handoff_rejected');
            INSERT INTO agent_sessions VALUES(7,2.5,1000);
            INSERT INTO report_drafts VALUES(5,'2026-01-01 00:30:00');
        """)
        result = metrics(db, 7)
        self.assertEqual(result["coverage"], {"completed": 1, "required": 1})
        self.assertEqual(result["repeated_attempts_prevented"], 3)
        self.assertEqual(result["hot_observation_hit_rate"], 1.0)
        self.assertEqual(result["mean_signal_to_report_seconds"], 1800.0)


if __name__ == "__main__":
    unittest.main()
