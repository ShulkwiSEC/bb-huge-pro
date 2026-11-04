"""Run with: .venv/bin/python -m unittest discover -s tests -p test_program_knowledge.py"""
import tempfile
import unittest
from pathlib import Path

from app import create_app, db
from app.models import Program


class ProgramKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.vault = root / "vault"
        self.vault.mkdir()
        self.programs_root = root / "programs"
        self.programs_root.mkdir()

        class Config:
            TESTING = True
            SECRET_KEY = "test"
            DEV_KEY = "test"
            SQLALCHEMY_DATABASE_URI = "sqlite://"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            UPLOAD_FOLDER = str(root / "uploads")
            PROGRAMS_ROOT = str(self.programs_root)
            HARNESS_ROOT = str(root / "harness")
            MEMORY_VAULT_ROOT = str(self.vault)

        self.app = create_app(Config)
        self.client = self.app.test_client()
        with self.client.session_transaction() as session:
            session["authenticated"] = True

        # A vault with one note that matches an upload/traversal task, and one
        # secret-bearing note that must never leave the recall layer.
        (self.vault / "memory" / "patterns").mkdir(parents=True)
        (self.vault / "memory" / "patterns" / "upload.md").write_text(
            "# Image upload traversal\n\nThe upload handler joined the client filename without normalising it.\n",
            encoding="utf-8")
        (self.vault / "memory" / "patterns" / "credentials.md").write_text(
            "# Credentials\n\nThe upload traversal handler leaked a Cookie: session=zzz.\n",
            encoding="utf-8")
        notes_dir = self.vault / "memory" / "programs" / "atlas"
        notes_dir.mkdir(parents=True)
        (notes_dir / "secrets.md").write_text(
            "# Secrets\n\nupload traversal credentials for atlas\n", encoding="utf-8")

        workspace = self.programs_root / "atlas"
        workspace.mkdir()
        (workspace / "notes.md").write_text(
            "# Atlas — Session Notes\n\n"
            "- Portal program_id: 1\n\n"
            "## Status\n- [x] Workspace initialized\n- Login flow mapped\n\n"
            "## Dead ends\n\n"
            "## Priorities next session\n- Test the image upload handler\n",
            encoding="utf-8")

        with self.app.app_context():
            program = Program(name="Atlas", workspace_slug="atlas", platform="hackerone")
            db.session.add(program)
            db.session.commit()
            self.pid = program.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def _lesson_path(self):
        return self.vault / "memory" / "programs" / "atlas" / "lessons.md"

    def test_detail_page_renders_knowledge_tab(self):
        page = self.client.get(f"/programs/{self.pid}")
        self.assertEqual(page.status_code, 200)
        for marker in [b'id="knowledge-tab-btn"', b'id="tab-knowledge"',
                       b"What a lane would be told", b"Program notes",
                       b"Session notes", b"Capture a lesson",
                       b"'#knowledge': 'knowledge-tab-btn'"]:
            self.assertIn(marker, page.data)
        # Session notes are parsed from the workspace notes.md, not the vault.
        self.assertIn(b"Login flow mapped", page.data)
        self.assertIn(b"Priorities next session", page.data)
        # An empty `## Dead ends` section is dropped.
        self.assertNotIn(b"Dead ends", page.data)

    def test_recall_returns_hits_and_rejects_empty_task(self):
        response = self.client.post(f"/programs/{self.pid}/knowledge/recall",
                                    json={"task": "image upload traversal handling"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["task"], "image upload traversal handling")
        self.assertIsInstance(payload["hits"], list)
        self.assertEqual(payload["count"], len(payload["hits"]))
        self.assertTrue(payload["hits"])
        hit = payload["hits"][0]
        self.assertEqual(set(hit), {"label", "path", "line", "excerpt"})
        self.assertIn("memory/patterns/upload.md", [h["path"] for h in payload["hits"]])

        empty = self.client.post(f"/programs/{self.pid}/knowledge/recall", json={"task": "   "})
        self.assertEqual(empty.status_code, 400)
        self.assertIn("error", empty.get_json())

    def test_recall_never_returns_secret_notes(self):
        response = self.client.post(f"/programs/{self.pid}/knowledge/recall",
                                    json={"task": "upload traversal credentials secrets atlas"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        for hit in payload["hits"]:
            self.assertNotIn("secret", hit["path"].casefold())
            self.assertNotIn(Path(hit["path"]).stem.casefold(),
                             {"secrets", "secret", "credentials", "credential"})
        self.assertNotIn(b"memory/programs/atlas/secrets.md", response.data)
        self.assertNotIn(b"memory/patterns/credentials.md", response.data)

    def test_lesson_is_written_to_the_vault_and_listed(self):
        posted = self.client.post(f"/programs/{self.pid}/knowledge/lesson", data={
            "title": "Upload handler trusts the client filename",
            "detail": "The resumable upload path keeps the client-side name. Try a ../ segment next.",
        })
        self.assertEqual(posted.status_code, 302)
        self.assertTrue(posted.headers["Location"].endswith(f"/programs/{self.pid}#knowledge"))

        path = self._lesson_path()
        self.assertTrue(path.is_file())
        body = path.read_text(encoding="utf-8")
        self.assertTrue(body.startswith("# Lessons — Atlas\n\n"))
        self.assertIn("## Upload handler trusts the client filename\n\n", body)
        self.assertIn("Try a ../ segment next.", body)

        page = self.client.get(f"/programs/{self.pid}")
        self.assertIn(b"Lesson saved", page.data)  # flash survives the redirect
        self.assertIn(b"Upload handler trusts the client filename", page.data)
        self.assertIn(b"memory/programs/atlas/lessons.md", page.data)

        # A second lesson appends rather than replacing the first.
        self.client.post(f"/programs/{self.pid}/knowledge/lesson",
                         data={"title": "Second lesson", "detail": "Keep it."})
        body = path.read_text(encoding="utf-8")
        self.assertEqual(body.count("## "), 2)
        self.assertLess(body.index("Upload handler"), body.index("Second lesson"))

    def test_knowledge_fragment_serves_the_panel_it_refreshes(self):
        fragment = self.client.get(f"/programs/{self.pid}",
                                   headers={"X-BB-Fragment": "program-knowledge"})
        self.assertEqual(fragment.status_code, 200)
        html = fragment.get_json()["html"]
        self.assertIn('id="tab-knowledge"', html)
        self.assertIn('data-bb-fragment="program-knowledge"', html)
        self.assertIn("What a lane would be told", html)
        self.assertNotIn('id="tab-notes"', html)

        # The rendered fragment is what patchNode() receives, so a second
        # request must show the lesson the first save wrote.
        self.client.post(f"/programs/{self.pid}/knowledge/lesson",
                         data={"title": "Fragment sees this", "detail": "Written mid-test."})
        html = self.client.get(f"/programs/{self.pid}",
                               headers={"X-BB-Fragment": "program-knowledge"}).get_json()["html"]
        self.assertIn("Fragment sees this", html)

    def test_lesson_save_answers_the_fragment_action_contract(self):
        response = self.client.post(f"/programs/{self.pid}/knowledge/lesson",
                                    data={"title": "Action contract", "detail": "Posted with the header."},
                                    headers={"X-BB-Action": "1", "Accept": "application/json"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["redirect"].endswith(f"/programs/{self.pid}#knowledge"))
        self.assertEqual(payload["messages"], [["success", "Lesson saved ✓"]])
        self.assertTrue(self._lesson_path().is_file())

        refused = self.client.post(f"/programs/{self.pid}/knowledge/lesson",
                                   data={"title": "Cookie replay", "detail": "session=abc"},
                                   headers={"X-BB-Action": "1", "Accept": "application/json"})
        self.assertEqual(refused.status_code, 200)
        messages = refused.get_json()["messages"]
        self.assertEqual([category for category, _ in messages], ["error"])
        self.assertIn("credentials or session material", messages[0][1])

    def test_lesson_with_session_material_is_refused(self):
        response = self.client.post(f"/programs/{self.pid}/knowledge/lesson", data={
            "title": "Cookie replay",
            "detail": "Send the request again with Cookie: session=abc and it works.",
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Refused: lesson looks like it contains credentials or session material.", response.data)
        self.assertFalse(self._lesson_path().exists())

    def test_lesson_requires_a_title(self):
        response = self.client.post(f"/programs/{self.pid}/knowledge/lesson",
                                    data={"title": "   ", "detail": "no title"},
                                    follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Refused: a lesson needs a title.", response.data)
        self.assertFalse(self._lesson_path().exists())


if __name__ == "__main__":
    unittest.main()
