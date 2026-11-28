import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.recon import js_miner
from app.pipelines.checkpoint import UnitFailure, create_run
from app.pipelines.checkpoint.state import _run_dir


class JsMinerTrufflehogCrashTest(unittest.TestCase):
    def _fake_fetch_js(self, bodies):
        """fetch_js stand-in: a dict url -> body (None = not fetchable) or one body for every url."""
        def fetch_js(run_dir, url, *args, **kwargs):
            body = bodies.get(url) if isinstance(bodies, dict) else bodies
            if body is None:
                return None
            path = Path(self.temp.name) / (str(abs(hash(url))) + ".js")
            path.write_text(body, encoding="utf-8")
            return path
        return fetch_js

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.state_path, state, _ = create_run(
            self.workspace, 1, "example.test", ["example.test"],
        )
        (_run_dir(self.state_path, state) / ".parts" / "js_secret_mining").mkdir(parents=True)

    def test_one_item_trufflehog_crash_does_not_discard_other_rows(self):
        items = [
            {"url": "https://a.example.test/one.js"},
            {"url": "https://a.example.test/two.js"},
        ]
        bodies = {
            items[0]["url"]: 'var x={api_key:"AAAAAAAAAAAAAAAAAAAAAAAA"};',
            items[1]["url"]: 'var y={api_key:"BBBBBBBBBBBBBBBBBBBBBBBB"};',
        }
        unit = {"seq": 1}

        with patch.object(js_miner, "fetch_js", self._fake_fetch_js(bodies)), \
             patch.object(js_miner, "_binary", return_value="/fake/trufflehog3"), \
             patch.object(js_miner, "_run_command", side_effect=UnitFailure("while scanning a tag: expected ' '")):
            result = js_miner.execute(self.state_path, unit, items)

        secret_rows = [row for row in result.rows if row["kind"] == "secret_candidate"]
        self.assertEqual({row["bundle_url"] for row in secret_rows}, set(bodies))
        self.assertTrue(any("trufflehog3 failed" in warning for warning in result.warnings))


class JsMinerRobustnessTest(JsMinerTrufflehogCrashTest):
    def test_trufflehog3_gets_a_directory_never_the_file_and_its_json_array_is_parsed_and_redacted(self):
        body = 'var k="AKIAIOSFODNN7EXAMPLE";'
        seen = {}

        def fake_run(state_path, stage, unit, args, **kw):
            target = Path(args[-1])
            seen["is_dir"], seen["files"] = target.is_dir(), sorted(p.name for p in target.iterdir()) if target.is_dir() else None
            return ["[", '{"rule": {"id": "amazon.aws-api-key"}, "secret": "AKIAIOSFODNN7EXAMPLE"}', "]"]

        with patch.object(js_miner, "fetch_js", self._fake_fetch_js(body)), patch.object(js_miner, "_binary", return_value="/fake/trufflehog3"), \
             patch.object(js_miner, "_run_command", side_effect=fake_run):
            result = js_miner.execute(self.state_path, {"seq": 1}, [{"url": "https://a.example.test/x.js"}])
        self.assertTrue(seen["is_dir"])  # a file argument is parsed as trufflehog3's *config* and crashes
        self.assertEqual(seen["files"], ["bundle.js"])
        found = [r for r in result.rows if r["pattern"] == "amazon.aws-api-key"]
        self.assertEqual(len(found), 1)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", found[0]["excerpt_redacted"])  # never store the secret itself
        self.assertEqual(result.warnings, [])
        self.assertFalse(list((self.state_path.parent.parent / self.state_path.stem / ".parts" / "js_secret_mining" / ".raw").iterdir()))  # temp dir cleaned

    def test_a_dead_bundle_is_skipped_with_a_warning_and_the_chunk_goes_on(self):
        items = [{"url": "https://a.example.test/gone.js"}, {"url": "https://a.example.test/ok.js"}]
        bodies = {items[0]["url"]: None, items[1]["url"]: 'var y={api_key:"CCCCCCCCCCCCCCCCCCCCCCCC"};'}
        with patch.object(js_miner, "fetch_js", self._fake_fetch_js(bodies)), patch.object(js_miner, "_binary", return_value=None):
            result = js_miner.execute(self.state_path, {"seq": 1}, items)
        self.assertEqual({r["bundle_url"] for r in result.rows if r["kind"] == "secret_candidate"}, {"https://a.example.test/ok.js"})
        self.assertTrue(any("gone.js" in w for w in result.warnings))
        self.assertTrue(all(r["identifier"] == "a.example.test" for r in result.rows))  # rows are attributable to a host

    def test_portal_endpoint_fallback_rows_always_carry_a_warning(self):
        items = [{"url": "https://a.example.test/p.js", "source": "portal-endpoints"}]
        with patch.object(js_miner, "fetch_js", self._fake_fetch_js(None)), patch.object(js_miner, "_binary", return_value=None):
            result = js_miner.execute(self.state_path, {"seq": 1}, items)
        self.assertTrue(any("portal-endpoints" in w for w in result.warnings))


if __name__ == "__main__":
    unittest.main()
