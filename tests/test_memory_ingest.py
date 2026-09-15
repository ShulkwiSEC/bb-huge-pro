"""Knowledge-base ingestion + sharded-index tests (network-free).

Exercises the core of scripts/ingest_corpus.py by pointing its module-level
KB_ROOT/MANIFEST at a temp dir (same seam _demo uses), and checks that
build_memory_index shards on the manifest (one line per corpus, never per file).
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class IngestCorpusTests(unittest.TestCase):
    def setUp(self):
        self.ic = _load("ingest_corpus")
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.src = tmp / "src"
        (self.src / "Bypass").mkdir(parents=True)
        (self.src / "SQL Injection.md").write_text("# SQL Injection\n\nUNION SELECT payloads\n")
        (self.src / "Bypass" / "WAF.md").write_text("---\nstale: yes\n---\n# WAF Bypass\n\ntricks\n")
        (self.src / "image.png").write_bytes(b"\x89PNG not text")
        (self.src / "LICENSE").write_text("MIT License\n")
        # redirect the module's write targets into the temp tree
        self.ic.KB_ROOT = tmp / "kb"
        self.ic.MANIFEST = self.ic.KB_ROOT / "manifest.json"
        self.entry = self.ic.ingest_from_dir(self.src, "demo", "https://example/demo", "c0ffee" * 7)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_text_notes_ingested(self):
        self.assertEqual(self.entry["file_count"], 2)  # 2 md, png skipped
        self.assertFalse((self.ic.KB_ROOT / "demo" / "image.png").exists())

    def test_provenance_frontmatter_and_body_preserved(self):
        note = (self.ic.KB_ROOT / "demo" / "SQL Injection.md").read_text()
        self.assertTrue(note.startswith("---\nsource: demo\n"))
        self.assertIn("vuln_class: sql-injection", note)
        self.assertIn("UNION SELECT payloads", note)  # original body kept verbatim

    def test_existing_frontmatter_stripped_not_nested(self):
        note = (self.ic.KB_ROOT / "demo" / "Bypass" / "WAF.md").read_text()
        self.assertEqual(note.count("---\n"), 2)      # exactly one fm block
        self.assertNotIn("stale: yes", note)

    def test_hub_index_wikilinks_every_note(self):
        idx = (self.ic.KB_ROOT / "demo" / "INDEX.md").read_text()
        self.assertIn("[[kb/demo/SQL Injection|SQL Injection]]", idx)
        self.assertIn("[[kb/demo/Bypass/WAF|WAF Bypass]]", idx)

    def test_license_preserved_and_manifest_written(self):
        self.assertTrue((self.ic.KB_ROOT / "demo" / "LICENSE").is_file())
        man = json.loads(self.ic.MANIFEST.read_text())
        self.assertEqual(man["demo"]["file_count"], 2)
        self.assertTrue(man["demo"]["commit"].startswith("c0ffee"))

    def test_reingest_is_idempotent(self):
        again = self.ic.ingest_from_dir(self.src, "demo", "https://example/demo", "c0ffee" * 7)
        self.assertEqual(again["file_count"], 2)
        # no duplicate/orphan files from the second run
        notes = [p for p in (self.ic.KB_ROOT / "demo").rglob("*.md")]
        self.assertEqual(len(notes), 3)  # 2 notes + INDEX.md


class IndexShardingTests(unittest.TestCase):
    def test_collect_kb_is_one_line_per_corpus(self):
        b = _load("build_memory_index")
        with tempfile.TemporaryDirectory() as tmp:
            kb = Path(tmp) / "kb"
            (kb / "alpha").mkdir(parents=True)
            (kb / "alpha" / "INDEX.md").write_text("# alpha (knowledge base)\n")
            (kb / "manifest.json").write_text(json.dumps({
                "alpha": {"url": "u", "commit": "abc123", "file_count": 999,
                          "license": "MIT", "ingested_at": "2026-01-01"}
            }))
            b.KB_ROOT = kb
            out = b.collect_kb()
        self.assertEqual(len(out.splitlines()), 1)          # sharded: 1 line for 999 notes
        self.assertIn("[[kb/alpha/INDEX|alpha (knowledge base)]]", out)
        self.assertIn("999 notes", out)


if __name__ == "__main__":
    unittest.main()
