import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipelines.recon import js_miner
from app.pipelines.checkpoint import UnitFailure, create_run
from app.pipelines.checkpoint.state import _run_dir


class JsMinerTrufflehogCrashTest(unittest.TestCase):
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

        with patch.object(js_miner, "_http_text", side_effect=lambda url, **kw: bodies[url]), \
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

        with patch.object(js_miner, "_http_text", return_value=body), patch.object(js_miner, "_binary", return_value="/fake/trufflehog3"), \
             patch.object(js_miner, "_run_command", side_effect=fake_run):
            result = js_miner.execute(self.state_path, {"seq": 1}, [{"url": "https://a.example.test/x.js"}])
        self.assertTrue(seen["is_dir"])  # a file argument is parsed as trufflehog3's *config* and crashes
        self.assertEqual(seen["files"], ["bundle.js"])
        found = [r for r in result.rows if r["pattern"] == "amazon.aws-api-key"]
        self.assertEqual(len(found), 1)
        self.assertNotIn("AKIAIOSFODNN7EXAMPLE", found[0]["excerpt_redacted"])  # never store the secret itself
        self.assertEqual(result.warnings, [])
        self.assertFalse(list((self.state_path.parent.parent / self.state_path.stem / ".parts" / "js_secret_mining" / ".raw").iterdir()))  # temp dir cleaned

    def test_a_dead_bundle_is_skipped_but_a_throttled_one_still_retries_the_unit(self):
        def fetch(url, **kw):
            if url.endswith("gone.js"):
                raise UnitFailure("HTTP 404 for https://a.example.test/gone.js")
            return 'var y={api_key:"CCCCCCCCCCCCCCCCCCCCCCCC"};'

        items = [{"url": "https://a.example.test/gone.js"}, {"url": "https://a.example.test/ok.js"}]
        with patch.object(js_miner, "_http_text", side_effect=fetch), patch.object(js_miner, "_binary", return_value=None):
            result = js_miner.execute(self.state_path, {"seq": 1}, items)
        self.assertEqual({r["bundle_url"] for r in result.rows if r["kind"] == "secret_candidate"}, {"https://a.example.test/ok.js"})
        self.assertTrue(any("gone.js" in w and "404" in w for w in result.warnings))
        with patch.object(js_miner, "_http_text", side_effect=UnitFailure("HTTP 429", retryable=True, retry_after=30)), patch.object(js_miner, "_binary", return_value=None):
            with self.assertRaises(UnitFailure):
                js_miner.execute(self.state_path, {"seq": 1}, items)


if __name__ == "__main__":
    unittest.main()
