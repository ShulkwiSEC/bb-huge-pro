import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.recon_pipeline import js_miner
from app.recon_pipeline.checkpoint import UnitFailure, create_run
from app.recon_pipeline.checkpoint.state import _run_dir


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


if __name__ == "__main__":
    unittest.main()
