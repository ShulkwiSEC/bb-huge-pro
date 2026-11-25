"""The talk (site/slides.html): it builds, it never publishes a blocked name or a private screenshot, every slide has speaker
notes, and every number on a slide matches the code or the data it came from."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402
import eval_controls  # noqa: E402


class TalkBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "_site"
        cls.page = build_site.build(cls.out, use_local_slugs=False)
        cls.html = cls.page.read_text(encoding="utf-8")
        cls.data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', cls.html, re.S).group(1))
        cls.slides = re.findall(r'<section class="slide[^"]*"[^>]*data-title="([^"]*)"[^>]*>(.*?)</section>', cls.html, re.S)
        cls.evaluation = json.loads((ROOT / "site/data/evaluation.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_site_is_just_the_talk(self):
        names = sorted(p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file())
        self.assertEqual(names, [".nojekyll", "404.html", "assets/hunt-graph.jpg", "assets/social-preview.jpg", "index.html"])

    def test_every_slide_has_a_title_and_real_speaker_notes(self):
        self.assertGreaterEqual(len(self.slides), 20)
        for title, body in self.slides:
            notes = re.search(r'<aside class="notes">(.*?)</aside>', body, re.S)
            self.assertTrue(notes, f"slide {title!r} has no speaker notes")
            self.assertGreaterEqual(len(re.sub(r"<[^>]+>", " ", notes.group(1)).split()), 25, f"notes for {title!r} are too thin to speak from")

    def test_no_placeholder_is_left_and_no_blocked_word_is_published(self):
        self.assertNotRegex(self.html, r"\{\{[A-Z0-9_]+\}\}")
        for word in build_site.blocked_words(False):
            self.assertIsNone(re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", self.html.lower()), word)

    def test_the_guard_refuses_a_blocked_word(self):
        with self.assertRaises(SystemExit):
            build_site.check_publishable("x", "we hunted on Ezviz last week", {"ezviz"})
        build_site.check_publishable("x", "a clean page", {"ezviz"})

    def test_only_the_social_preview_image_is_published(self):
        self.assertEqual(build_site.PUBLIC_IMAGES, ("social-preview.jpg", "hunt-graph.jpg"))
        self.assertNotIn("target-leads.png", self.html, "that screenshot shows a real program")

    def test_the_gate_demo_is_the_real_engine_output(self):
        gate = {g["key"]: g for g in self.data["gate"]}
        gated = {r["stage"] for r in build_site.stage_table() if r["kind"] == "gated"}
        skipped = lambda key: {s["stage"] for s in gate[key]["stages"] if s["state"] == "skip"}  # noqa: E731
        self.assertEqual(skipped("A"), gated)  # automation banned: every gated stage is skipped
        self.assertEqual(skipped("D"), gated)  # silence is not permission
        self.assertEqual(skipped("B"), set())
        self.assertTrue(all(s["rate"] == 5.0 for s in gate["B"]["stages"] if s["stage"] == "port_scan" and s["state"] == "limit"))
        # "no brute force" is class-scoped: only content discovery and injection stages are skipped, scans still run
        self.assertEqual(skipped("C"), {"dir_bruteforce", "content_fuzz", "source_leaks", "api_discovery", "static_files", "vuln_probes", "fuzz_bypass"})

    def test_the_line_is_the_unit_of_analysis(self):
        verdicts = [(r["tool"], r["verdict"]) for r in self.data["reading"]]
        self.assertEqual(verdicts, [("nuclei", "DENY"), ("naabu", "ALLOW_WITH_LIMITS"), ("dirb", "DENY"), ("naabu", "DENY"), ("subfinder", "ALLOW"), ("naabu", "DENY")])
        same_text = [r for r in self.data["reading"] if r["tool"] == "naabu" and "brute-force" in r["text"]]
        self.assertEqual(len(same_text), 2)  # the same two sentences, on separate lines and on one line
        self.assertNotEqual(same_text[0]["verdict"], same_text[1]["verdict"])

    def test_the_numbers_on_the_slides_come_from_the_data(self):
        op = self.evaluation["operational"]
        self.assertEqual(op["gated_ran"] + op["gated_refused"], op["gated_stage_executions"])
        self.assertEqual(sum(v["refused"] for v in op["by_stage"].values()), op["gated_refused"])
        self.assertEqual(sum(v["ran"] for v in op["by_stage"].values()), op["gated_ran"])
        abstract = re.sub(r"<[^>]+>", " ", dict(self.slides)["Abstract"])
        for expected in (op["runs"], op["programs"], op["gated_refused"], op["gated_stage_executions"]):
            self.assertIn(str(expected), abstract)

    def test_the_committed_control_numbers_still_match_what_the_experiment_measures(self):
        self.assertEqual(eval_controls.run(), self.evaluation["controls"])

    def test_the_stage_table_matches_the_pipeline(self):
        rows = {r["stage"]: r for r in build_site.stage_table()}
        self.assertEqual(sum(1 for r in rows.values() if r["kind"] == "gated"), 11)
        self.assertEqual(rows["param_mining"]["kind"], "partly")
        self.assertEqual(rows["static_files"]["tool"], "staticprobe")
        self.assertEqual([r["stage"] for r in self.data["stages"]], list(rows))

    def test_the_talk_has_the_structure_the_script_and_the_docs_rely_on(self):
        titles = [t for t, _ in self.slides]
        for needed in ("Component map", "What a harness is", "The lead never hunts", "The gate in action",
                       "BB-Huge🤗: computing and data", "BB-Huge🤗: AI and data science", "BB-Huge🤗: vulnerability discovery", "The blind spot", "The Hunt Graph"):
            self.assertIn(needed, titles)  # the gate demo's key handler matches on its title; docs name it
        html = (build_site.SITE / "slides.html").read_text(encoding="utf-8")
        self.assertEqual(len(set(re.findall(r'data-tracks="([^"]+)"', html)) - {"cs ai sec full", "cs ai full", "ai sec full", "cs sec full", "ai cs full", "cs full", "ai full", "sec full", "full"}), 0)
        self.assertEqual(html.count('data-comp="'), len(re.findall(r'data-comp="[HPRMEIGT ]*"', html)))

    def test_a_prefixed_build_hides_the_talk_behind_the_prefix(self):
        prefix = "0123456789abcdef-0123456789abcdef"
        with tempfile.TemporaryDirectory() as temp:
            page = build_site.build(Path(temp) / "out", use_local_slugs=False, prefix=prefix)
            out = Path(temp) / "out"
            self.assertEqual(page, out / prefix / "index.html")
            self.assertEqual(sorted(p.name for p in out.iterdir()), sorted([".nojekyll", "404.html", prefix]))
            self.assertNotIn("index.html", [p.name for p in out.iterdir()])
            html = page.read_text(encoding="utf-8")
            self.assertIn('name="robots" content="noindex', html)
            self.assertIn(f"/{prefix}/assets/social-preview.jpg", html)
            self.assertNotIn(prefix, (out / "404.html").read_text(encoding="utf-8"))
        with self.assertRaises(SystemExit):
            build_site.build(Path("/tmp/never"), use_local_slugs=False, prefix="short")

if __name__ == "__main__":
    unittest.main()
