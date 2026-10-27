import json
import os
import tempfile
import unittest
import warnings
from app import create_app, db
from app.models import Finding, Program, ReportRating
from app.services import report_intelligence
from sqlalchemy.exc import LegacyAPIWarning

warnings.filterwarnings("ignore", category=LegacyAPIWarning)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    DEV_KEY = "test-dev-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "txt", "md", "xml", "json", "html", "zip"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_NAME = "bb_huge_test"


class ReportRatingsApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, "test.db")
        upload_dir = os.path.join(self.tmpdir.name, "uploads")
        programs_root = os.path.join(self.tmpdir.name, "programs")
        os.makedirs(upload_dir, exist_ok=True)
        os.makedirs(programs_root, exist_ok=True)

        class Config(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
            UPLOAD_FOLDER = upload_dir
            PROGRAMS_ROOT = programs_root

        self.app = create_app(Config)
        self.client = self.app.test_client()
        self.headers = {"X-Dev-Key": Config.DEV_KEY, "Content-Type": "application/json"}

        with self.app.app_context():
            program = Program(name="Acme Corp", workspace_slug="acme")
            db.session.add(program)
            db.session.flush()

            # write report file (must be >= 200 bytes per resolve_report_path)
            report_file = os.path.join(programs_root, "acme", "findings", "1-idor-invoices.md")
            os.makedirs(os.path.dirname(report_file), exist_ok=True)
            with open(report_file, "w", encoding="utf-8") as f:
                f.write(
                    "# IDOR in Invoices\n\n"
                    "## Summary\n"
                    "An insecure direct object reference vulnerability in the invoice export endpoint allows "
                    "authenticated regular users to download arbitrary organization invoices by tampering with "
                    "the invoice ID parameter.\n\n"
                    "## Steps to Reproduce\n"
                    "1. Login as User A and send GET /api/v1/invoices/999\n"
                    "2. Notice invoice belonging to User B is returned with sensitive PII.\n"
                )

            finding = Finding(
                program_id=program.id,
                title="IDOR in Order Invoices",
                target="https://target.acme.com",
                platform="Bugbounty.sa",
                field="api",
                severity="high",
                status="confirmed",
                report_path="findings/1-idor-invoices.md",
            )
            db.session.add(finding)
            db.session.commit()
            self.program_id = program.id
            self.finding_id = finding.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def test_create_rating_validation_and_success(self):
        # Invalid stars
        res = self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 6, "reason": "Too many stars"},
        )
        self.assertEqual(res.status_code, 400)

        res = self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": True, "reason": "Booleans are not star scores"},
        )
        self.assertEqual(res.status_code, 400)

        # Missing reason
        res = self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 4, "reason": ""},
        )
        self.assertEqual(res.status_code, 400)

        # Successful 5-star rating with tags
        res = self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={
                "stars": 5,
                "reason": "Outstanding impact section and concise steps",
                "tags": ["sharp_impact", "clean_poc"],
                "section_ratings": {"impact": 5, "poc": 5},
            },
        )
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertEqual(data["stars"], 5)
        self.assertTrue(data.get("exemplar_eligible"))
        self.assertIn("publish_hint", data)

    def test_list_ratings_and_average(self):
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 4, "reason": "Good"},
        )
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 5, "reason": "Excellent"},
        )

        res = self.client.get(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(len(data["ratings"]), 2)
        self.assertEqual(data["average_stars"], 4.5)

    def test_get_report_guidance_analysis(self):
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={
                "stars": 5,
                "reason": "Loved the curl command and role comparison",
                "tags": ["sharp_impact", "clean_poc"],
            },
        )

        res = self.client.get(
            "/api/v1/reports/guidance?bug_class=IDOR&platform=Bugbounty.sa",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["total_ratings"], 1)
        self.assertEqual(data["average_stars"], 5.0)
        self.assertIn("sharp_impact", data["common_positive_tags"])
        self.assertEqual(len(data["top_exemplars"]), 1)
        self.assertEqual(data["top_exemplars"][0]["finding_id"], self.finding_id)

    def test_three_star_feedback_is_neutral(self):
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 3, "reason": "Useful but average", "tags": ["friendly"]},
        )

        data = self.client.get("/api/v1/reports/guidance", headers=self.headers).get_json()

        self.assertNotIn("friendly", data["common_negative_tags"])
        self.assertEqual(data["bottom_pitfalls"], [])

    def test_list_rated_reports_ranking(self):
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 5, "reason": "Superb"},
        )

        res = self.client.get(
            "/api/v1/reports/ratings?ranking=top",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["finding_id"], self.finding_id)

    def test_get_report_exemplar_content(self):
        res = self.client.get(
            f"/api/v1/reports/exemplars/{self.finding_id}",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["finding_id"], self.finding_id)
        self.assertIn("IDOR in Invoices", data["report_content"])

    def test_sanitization_and_exemplar_blueprint_generation(self):
        raw_report = """# IDOR Vulnerability in Acme Invoices
**Endpoint:** https://target.acme.com/api/v1/invoices/999
**Authorization:** Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.secretpayload
**Victim Email:** victim.john@acme.com

Send this request:
```http
GET /api/v1/invoices/999 HTTP/1.1
Host: target.acme.com
Cookie: session=secretcookie123
```
"""
        with self.app.app_context():
            finding = Finding.query.get(self.finding_id)
            blueprint = report_intelligence.sanitize_report_to_blueprint(raw_report, finding)
            self.assertNotIn("target.acme.com", blueprint)
            self.assertIn("target-system.example.com", blueprint)
            self.assertNotIn("eyJhbGci", blueprint)
            self.assertIn("<REDACTED_BEARER_TOKEN>", blueprint)
            self.assertNotIn("secretcookie123", blueprint)
            self.assertIn("<REDACTED_SESSION_COOKIES>", blueprint)
            self.assertNotIn("victim.john@acme.com", blueprint)
            self.assertIn("<redacted-user@example.com>", blueprint)
            self.assertIn("# Report Exemplar:", blueprint)
            self.assertIn("Reference only", blueprint)
            self.assertNotIn("Structural Blueprint Template", blueprint)

    def test_publish_requires_five_stars_and_marks_only_five_star_ratings(self):
        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 3, "reason": "Average"},
        )
        res = self.client.post(
            f"/api/v1/findings/{self.finding_id}/publish-exemplar",
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 400)

        self.client.post(
            f"/api/v1/findings/{self.finding_id}/ratings",
            headers=self.headers,
            json={"stars": 5, "reason": "Excellent"},
        )

        with self.app.app_context():
            success, error, _ = report_intelligence.publish_finding_as_memory_exemplar(
                self.finding_id,
                base_dir=self.tmpdir.name,
            )
            self.assertTrue(success, error)
            ratings = ReportRating.query.order_by(ReportRating.stars).all()
            self.assertFalse(ratings[0].is_published_exemplar)
            self.assertTrue(ratings[1].is_published_exemplar)
