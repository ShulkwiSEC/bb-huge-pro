import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app, db
from app.models import Finding, InboxMessage, Program


class UIFragmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        class Config:
            TESTING = True
            SECRET_KEY = 'fixture'
            DEV_KEY = 'fixture'
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{root / 'test.db'}"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / 'uploads')
            PROGRAMS_ROOT = str(root / 'programs')
            HARNESS_ROOT = str(Path(__file__).resolve().parents[1] / '.opencode')
        self.app = create_app(Config)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session['authenticated'] = True
        with self.app.app_context():
            program = Program(name='Fixture', workspace_slug='fixture')
            finding = Finding(program=program, title='Original <title>', target='fixture.invalid', severity='high', status='open')
            item = InboxMessage(id='a' * 32, agent='opencode', subject='Reply needed', message='Fixture message')
            db.session.add_all([program, finding, item])
            db.session.commit()
            self.pid, self.fid, self.mid = program.id, finding.id, item.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def fragment(self, path, name):
        response = self.client.get(path, headers={'X-BB-Fragment': name})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIsInstance(payload, dict)
        self.assertNotIn('<!DOCTYPE', payload['html'].upper())
        self.assertNotIn('<script', payload['html'])
        self.assertIn('no-store', response.headers['Cache-Control'])
        return response, payload

    def test_inbox_fragment_and_reply_do_not_render_or_redirect_the_page(self):
        _, payload = self.fragment('/inbox', 'inbox')
        self.assertIn('inbox-results', payload['html'])
        response = self.client.post(f'/inbox/{self.mid}/answer', data={'answer': 'Approved'}, headers={'X-BB-Action': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.headers.get('Location'))
        self.assertEqual(response.get_json()['messages'][0][0], 'success')
        _, payload = self.fragment('/inbox?status=answered', 'inbox')
        self.assertIn('Approved', payload['html'])
        self.assertEqual(payload['pending_inbox'], 0)

    def test_findings_fragment_retains_filters_and_escapes_titles(self):
        _, payload = self.fragment('/findings?q=Original&severity=high', 'findings-list')
        self.assertIn('Original &lt;title&gt;', payload['html'])
        _, payload = self.fragment('/findings?severity=critical', 'findings-list')
        self.assertNotIn('Original &lt;title&gt;', payload['html'])

    def test_finding_header_refresh_avoids_unrelated_evaluation_work(self):
        with patch('app.services.evaluation.evaluation_is_stale', side_effect=AssertionError('unrelated evaluation')):
            _, payload = self.fragment(f'/findings/{self.fid}', 'finding-header')
        self.assertIn('finding-header', payload['html'])
        response = self.client.post(f'/findings/{self.fid}/tags/add', data={'tags': 'reviewed'}, headers={'X-BB-Action': '1'})
        self.assertEqual(response.status_code, 200)
        _, payload = self.fragment(f'/findings/{self.fid}', 'finding-header')
        self.assertIn('reviewed', payload['html'])

    def test_pipeline_poll_does_not_query_inventory_or_render_the_shell(self):
        from sqlalchemy import event
        with self.app.app_context():
            engine = db.engine
        statements = []
        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)
        event.listen(engine, 'before_cursor_execute', capture)
        try:
            response, payload = self.fragment(f'/programs/{self.pid}', 'pipeline')
            self.assertIn('pipeline-panel', payload['html'])
            self.assertNotIn('identities', '\n'.join(statements).lower())
            self.assertNotIn('recon_entries', '\n'.join(statements).lower())
            self.assertNotIn('findings', '\n'.join(statements).lower())
            unchanged = self.client.get(f'/programs/{self.pid}', headers={
                'X-BB-Fragment': 'pipeline', 'If-None-Match': response.headers['ETag']})
            self.assertEqual(unchanged.status_code, 304)
        finally:
            event.remove(engine, 'before_cursor_execute', capture)

    def test_fragments_require_login_and_allow_only_known_names(self):
        anonymous = self.app.test_client()
        response = anonymous.get('/inbox', headers={'X-BB-Fragment': 'inbox'})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get('/inbox', headers={'X-BB-Fragment': '../base.html'}).status_code, 400)

    def test_plain_forms_keep_their_redirect_fallback(self):
        response = self.client.post(f'/inbox/{self.mid}/dismiss')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get('/inbox').status_code, 200)

    def test_program_fragments_cover_all_tabs_and_update_counts(self):
        for name in ['identities', 'observations', 'hypotheses', 'artifacts', 'findings', 'logs', 'surface']:
            _, payload = self.fragment(f'/programs/{self.pid}', f'program-{name}')
            self.assertIn('id="', payload['html'])
        response = self.client.post(f'/programs/{self.pid}/observations/add',
            data={'title': 'Fresh observation'}, headers={'X-BB-Action': '1'})
        self.assertEqual(response.status_code, 200)
        _, payload = self.fragment(f'/programs/{self.pid}', 'program-observations')
        self.assertIn('Fresh observation', payload['html'])
        self.assertEqual(payload['counts']['program-observations-count'], 1)
        _, hypothesis = self.fragment(f'/programs/{self.pid}', 'program-hypotheses')
        self.assertIn('Fresh observation', hypothesis['html'])
        self.assertEqual(self.client.get(f'/programs/{self.pid}').status_code, 200)

    def test_fragment_headers_vary_and_plain_pages_remain_html(self):
        for path, name in [('/programs', 'programs-list'), ('/findings', 'findings-list'), ('/inbox', 'inbox')]:
            response, _ = self.fragment(path, name)
            self.assertIn('X-BB-Fragment', response.headers['Vary'])
            plain = self.client.get(path)
            self.assertIn('<!DOCTYPE', plain.get_data(as_text=True).upper())
            self.assertIn('X-BB-Fragment', plain.headers['Vary'])
