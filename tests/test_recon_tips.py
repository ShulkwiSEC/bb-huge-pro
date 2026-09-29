import json
import tempfile
import unittest
from pathlib import Path

from app.pipelines.recon.tips import generate_tips


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


class ReconTipsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.recon_dir = Path(self.temp.name)

    def test_api_route_detector_fires(self):
        _write_jsonl(self.recon_dir / "js_miner" / "endpoints.jsonl", [
            {"path": "/api/v1/user", "bundle_url": "https://target.test/app.js"},
        ])
        tips = generate_tips(self.recon_dir, policy=None)
        categories = [t["category"] for t in tips]
        self.assertIn("content_discovery", categories)

    def test_ssrf_param_detector_fires(self):
        _write_jsonl(self.recon_dir / "historical" / "urls.jsonl", [
            {"identifier": "target.test", "path": "/fetch?url=http://example.com", "protocol": "https"},
        ])
        tips = generate_tips(self.recon_dir, policy=None)
        categories = [t["category"] for t in tips]
        self.assertIn("ssrf_open_redirect", categories)

    def test_prohibited_automated_scanners_never_names_a_tool(self):
        _write_jsonl(self.recon_dir / "js_miner" / "endpoints.jsonl", [
            {"path": "/api/v1/user", "bundle_url": "https://target.test/app.js"},
        ])
        _write_jsonl(self.recon_dir / "historical" / "urls.jsonl", [
            {"identifier": "target.test", "path": "/fetch?redirect=http://example.com", "protocol": "https"},
        ])
        policy = {"prohibited_testing_methods": ["automated_scanners", "destructive_testing"]}
        tips = generate_tips(self.recon_dir, policy)
        self.assertTrue(tips)
        banned_tools = ("ffuf", "gobuster", "dirsearch", "wfuzz", "nuclei", "nikto")
        for tip in tips:
            lowered = tip["tip"].lower()
            for tool in banned_tools:
                self.assertNotIn(tool, lowered, f"{tool!r} leaked into policy-gated tip: {tip['tip']}")

    def test_missing_policy_fails_closed_to_manual_phrasing(self):
        _write_jsonl(self.recon_dir / "js_miner" / "endpoints.jsonl", [
            {"path": "/api/v1/user", "bundle_url": "https://target.test/app.js"},
        ])
        tips = generate_tips(self.recon_dir, policy=None)
        self.assertIn("prohibits automated scanners", tips[0]["tip"])


if __name__ == "__main__":
    unittest.main()
