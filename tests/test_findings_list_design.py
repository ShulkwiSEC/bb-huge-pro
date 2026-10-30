import csv
import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import db
from app.models import Finding, VulnerabilityEvaluation
from tests import test_ui_fragments as fixtures


class FindingsListDesignTests(unittest.TestCase):
    setUp = fixtures.UIFragmentTests.setUp
    tearDown = fixtures.UIFragmentTests.tearDown
    fragment = fixtures.UIFragmentTests.fragment

    def test_quick_views_have_database_counts_and_combine_with_search(self):
        with self.app.app_context():
            db.session.add_all([
                Finding(program_id=self.pid, title='Critical closed', target='closed.invalid', severity='critical', status='denied'),
                Finding(program_id=self.pid, title='Medium active', target='active.invalid', severity='medium', status='debugging'),
            ])
            db.session.commit()
        _, all_rows = self.fragment('/findings', 'findings-list')
        self.assertEqual(all_rows['counts']['finding-view-all-count'], 3)
        self.assertEqual(all_rows['counts']['finding-view-active-count'], 2)
        self.assertEqual(all_rows['counts']['finding-view-critical-high-count'], 2)
        _, active = self.fragment('/findings?view=active', 'findings-list')
        self.assertNotIn('Critical closed', active['html'])
        _, urgent = self.fragment('/findings?view=critical-high&q=closed', 'findings-list')
        self.assertIn('Critical closed', urgent['html'])
        self.assertNotIn('Original &lt;title&gt;', urgent['html'])
        self.assertEqual(urgent['counts']['finding-list-count'], 1)
        _, empty = self.fragment('/findings?platform=nonexistent', 'findings-list')
        self.assertIn('No matching findings', empty['html'])

    def test_needs_evaluation_uses_latest_decision_without_double_counting(self):
        with self.app.app_context():
            for offset, decision in [(0, 'NEEDS_VALIDATION'), (1, 'READY_FOR_SUBMISSION')]:
                db.session.add(VulnerabilityEvaluation(program_id=self.pid, finding_id=self.fid,
                    phase='validation', decision=decision, subject_fingerprint='fixture',
                    evidence_fingerprint='fixture', policy_fingerprint='fixture',
                    created_at=datetime.now(timezone.utc) + timedelta(seconds=offset)))
            db.session.commit()
        with patch('app.services.evaluation.evaluation_is_stale', return_value=False):
            _, payload = self.fragment('/findings?view=needs-evaluation', 'findings-list')
        self.assertEqual(payload['counts']['finding-view-all-count'], 1)
        self.assertEqual(payload['counts']['finding-view-needs-evaluation-count'], 0)
        self.assertNotIn('Original &lt;title&gt;', payload['html'])

    def test_selected_export_contains_only_requested_findings_and_keeps_filters(self):
        with self.app.app_context():
            db.session.add(Finding(program_id=self.pid, title='Unselected', target='fixture.invalid', severity='low', status='discovered'))
            db.session.commit()
        with patch('app.routes.findings._current_finding_evaluations', return_value={}) as evaluations:
            response = self.client.get(f'/findings?export=csv&finding_ids={self.fid}&finding_ids=invalid&finding_ids=%C2%B2')
        self.assertEqual([finding.id for finding in evaluations.call_args.args[0]], [self.fid])
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual([row['title'] for row in rows], ['Original <title>'])
        filtered = self.client.get(f'/findings?export=csv&finding_ids={self.fid}&severity=low')
        self.assertEqual(list(csv.DictReader(io.StringIO(filtered.get_data(as_text=True)))), [])

    def test_bulk_assignment_validates_agent_and_does_not_touch_unselected_rows(self):
        with self.app.app_context():
            other = Finding(program_id=self.pid, title='Untouched', target='fixture.invalid', severity='low', status='discovered', agent='manual')
            db.session.add(other); db.session.commit(); oid = other.id
        response = self.client.post('/findings/bulk', data={'finding_ids':str(self.fid), 'action':'agent_opencode'}, headers={'X-BB-Action':'1'})
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.get(Finding,self.fid).agent, 'opencode')
            self.assertEqual(db.session.get(Finding,oid).agent, 'manual')
        invalid = self.client.post('/findings/bulk', data={'finding_ids':str(self.fid), 'action':'agent_unknown'}, headers={'X-BB-Action':'1'})
        self.assertEqual(invalid.get_json()['messages'][0][0], 'error')
        with self.app.app_context():
            self.assertEqual(db.session.get(Finding,self.fid).agent, 'opencode')

    def test_bulk_status_keeps_existing_evaluation_gate_and_rolls_back(self):
        from app.services.vuln_eval import EvaluationV2Error
        with patch('app.services.vuln_eval.apply_legacy_status', side_effect=EvaluationV2Error('Blocked','fixture')):
            response = self.client.post('/findings/bulk', data={'finding_ids':str(self.fid), 'action':'status_confirmed'}, headers={'X-BB-Action':'1'})
        self.assertEqual(response.get_json()['messages'][0][0], 'error')
        with self.app.app_context():
            self.assertEqual(db.session.get(Finding,self.fid).status, 'open')
