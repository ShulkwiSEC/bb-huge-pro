"""The public site: it builds, it never publishes a blocked name or a private screenshot, and its links work."""

import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402


class SiteBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "_site"
        cls.pages = build_site.build(cls.out, use_local_slugs=False)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_main_pages_exist(self):
        for page in ("index.html", "slides.html", "policy.html", "404.html", "docs/index.html", "research/index.html",
                     "docs/hunter-guide.html", "docs/recon-engine.html", "research/scope-safe-checklist.html"):
            self.assertIn(page, self.pages)
        for asset in ("style.css", "tool_policy.py", "stages.json", ".nojekyll"):
            self.assertTrue((self.out / asset).exists(), asset)

    def test_no_page_mentions_a_blocked_program(self):
        blocked = build_site.blocked_words(False)
        self.assertIn("ezviz", blocked)
        for page in self.out.rglob("*.html"):
            text = page.read_text(encoding="utf-8").lower()
            for word in blocked:
                self.assertIsNone(re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text), f"{page.name} mentions {word}")

    def test_the_guard_refuses_a_blocked_word(self):
        with self.assertRaises(SystemExit):
            build_site.check_publishable("x.md", "we hunted on Ezviz last week", {"ezviz"})
        build_site.check_publishable("x.md", "a clean page", {"ezviz"})  # no error

    def test_only_listed_images_are_published(self):
        self.assertEqual({p.name for p in (self.out / "assets").iterdir()}, {n for n in build_site.PUBLIC_IMAGES if (ROOT / "assets/images" / n).is_file()})
        self.assertFalse((self.out / "assets" / "target-leads.png").exists(), "target-leads.png can show a real program and must stay off the site")

    def test_every_published_doc_exists_and_none_is_a_retro_of_a_real_hunt(self):
        for _, source, _ in build_site.DOCS:
            self.assertTrue((ROOT / source).is_file(), source)
            self.assertNotIn("retro", source)

    def test_relative_links_resolve_inside_the_site(self):
        broken = []
        for page in self.out.rglob("*.html"):
            for link in re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8")):
                if link.startswith(("http://", "https://", "#", "mailto:", "data:")) or "{" in link:
                    continue
                target = (page.parent / link.split("#")[0]).resolve()
                if not target.exists():
                    broken.append(f"{page.relative_to(self.out)} -> {link}")
        self.assertEqual(broken, [])

    def test_links_to_unpublished_repo_files_point_at_github(self):
        text = (self.out / "docs" / "hunter-guide.html").read_text(encoding="utf-8")
        self.assertIn(build_site.REPO_URL + "/blob/main/", text + (self.out / "docs" / "recon-engine.html").read_text(encoding="utf-8"))

    def test_stage_table_matches_the_pipeline(self):
        state = ast.parse((ROOT / "app/pipelines/checkpoint/state.py").read_text(encoding="utf-8"))
        stages = next(ast.literal_eval(n.value) for n in state.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "STAGES")
        rows = {r["stage"]: r for r in build_site.stage_table()}
        self.assertEqual(list(rows), list(stages))
        self.assertEqual(rows["port_scan"]["kind"], "gated")
        self.assertEqual(rows["static_files"]["tool"], "staticprobe")
        self.assertEqual(rows["param_mining"]["kind"], "partly")  # Arjun is the gated part of an otherwise passive stage
        self.assertEqual(rows["discovery"]["kind"], "free")
        self.assertEqual(sum(1 for r in rows.values() if r["kind"] == "gated"), 11)

    def test_the_policy_page_ships_the_real_parser(self):
        self.assertEqual((self.out / "tool_policy.py").read_text(encoding="utf-8"), (ROOT / "scripts/tool_policy.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
