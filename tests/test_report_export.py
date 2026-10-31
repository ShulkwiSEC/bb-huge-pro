"""Run with: .venv/bin/python -m pytest tests/test_report_export.py"""
import tempfile
import unittest
from pathlib import Path

from app import create_app, db
from app.models import Finding, Program
from app.reports import render_report

RICH = """# Demo

## Evidence

```python {linenums="1" hl_lines="2"}
x = 1
print(x)
```

/// warning | Root cause
Unsigned identifier.
///

/// details | Transcript
Long output.
///

/// tab | Local
Works locally.
///
/// tab | Remote
Works remotely.
///

- [x] verified

```mermaid
flowchart LR
    A --> B
```

$\\varphi(n)$
"""


class ReportExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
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
            finding = Finding(
                title="Stored XSS in /profile <bio>", target="app.atlas.test", severity="high",
                cvss=8.1, description=RICH + "\n<script>alert(1)</script>\n\n<img src=x onerror=alert(2)>",
                poc="```html\n<svg onload=alert(3)>\n```",
            )
            db.session.add(finding)
            db.session.commit()
            self.fid = finding.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmp.cleanup()

    def test_rich_markup_is_shared_and_stable(self):
        rendered = render_report(RICH)
        assert 'id="evidence"' in rendered
        assert ' highlight"' in rendered and 'class="hll"' in rendered
        assert 'class="admonition warning"' in rendered
        assert "<details>" in rendered
        assert 'class="tabbed-set tabbed-alternate"' in rendered
        assert 'class="task-list"' in rendered
        assert '<pre class="mermaid">' in rendered
        assert 'class="arithmatex"' in rendered

    def test_raw_html_payloads_are_neutralized(self):
        rendered = render_report("<script>alert(1)</script>\n\n<img src=x onerror=alert(2)>\n\n[x](javascript:alert(3))\n\n`<svg onload=x>`")
        assert "<script" not in rendered and "onerror" not in rendered and "javascript:" not in rendered
        assert "&lt;svg onload=x&gt;" in rendered

    def test_download_is_standalone_branded_attachment(self):
        response = self.client.get(f"/findings/{self.fid}/report.html")
        assert response.status_code == 200
        assert "DRAFT — NOT VALIDATED" in response.get_data(as_text=True)
        assert response.mimetype == "text/html"
        assert response.headers["Content-Disposition"] == (
            f'attachment; filename="bb-huge-finding-{self.fid}-stored_xss_in_profile_bio.html"'
        )
        page = response.get_data(as_text=True)
        assert "Stored XSS in /profile &lt;bio&gt;" in page
        assert 'src="data:image/webp;base64,' in page
        assert 'class="sev-high"' in page and "width:81.0%" in page
        assert "Proof of Concept" in page and 'class="tabbed-set tabbed-alternate"' in page
        assert "<script>alert" not in page and "onerror" not in page

    def test_detail_page_links_export_and_uses_shared_renderer(self):
        page = self.client.get(f"/findings/{self.fid}").get_data(as_text=True)
        assert f'href="/findings/{self.fid}/report.html"' in page
        assert 'class="admonition warning"' in page
        assert 'id="raw-poc"' in page

    def test_download_requires_login(self):
        with self.client.session_transaction() as session:
            session.clear()
        assert self.client.get(f"/findings/{self.fid}/report.html").status_code in (302, 401)


    def test_markdown_export_is_paste_ready_attachment(self):
        response = self.client.get(f"/findings/{self.fid}/report.md")
        assert response.status_code == 200
        assert response.mimetype == "text/markdown"
        assert response.headers["Content-Disposition"] == (
            f'attachment; filename="bb-huge-finding-{self.fid}-stored_xss_in_profile_bio.md"'
        )
        body = response.get_data(as_text=True)
        assert body.startswith("# Stored XSS in /profile <bio>")
        assert "| Severity | high |" in body and "| CVSS | 8.1 |" in body
        assert "## Description" in body and "## Proof of Concept" in body
        assert "```html" in body  # poc markdown is emitted raw, not rendered
        assert f"Finding #{self.fid} \u00b7 Generated" in body or "by bb-huge" in body

    def test_markdown_builder_handles_pipe_and_missing_fields(self):
        from app.reports import finding_markdown
        with self.app.app_context():
            finding = Finding(title="Weird | title", target="t.test", severity="low")
            db.session.add(finding)
            db.session.commit()
            md = finding_markdown(finding)
        assert md.startswith("# Weird | title")
        assert "| Weird \\| title |" not in md  # title heading is not a table cell
        assert "no description or proof of concept" in md.lower()

    def test_detail_page_links_markdown_export(self):
        page = self.client.get(f"/findings/{self.fid}").get_data(as_text=True)
        assert f'href="/findings/{self.fid}/report.md"' in page
        assert f'data-copy-md="/findings/{self.fid}/report.md"' in page

    def test_markdown_export_requires_login(self):
        with self.client.session_transaction() as session:
            session.clear()
        assert self.client.get(f"/findings/{self.fid}/report.md").status_code in (302, 401)

if __name__ == "__main__":
    unittest.main()
