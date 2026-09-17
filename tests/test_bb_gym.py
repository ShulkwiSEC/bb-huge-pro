import unittest

from scripts.bb_gym import extract_usage, harness_digest


class BbGymTraceTests(unittest.TestCase):
    def test_harness_digest_is_stable_sha256(self):
        self.assertRegex(harness_digest(), r"^[0-9a-f]{64}$")
        self.assertEqual(harness_digest(), harness_digest())

    def test_usage_extracts_total_and_cache_metrics(self):
        usage = extract_usage(
            "input tokens 10,000\ncached input tokens 7,500\n"
            "output tokens 500\ntokens used\n10,500\n"
        )
        self.assertEqual(usage["total_tokens"], 10500)
        self.assertEqual(usage["cached_input_tokens"], 7500)
        self.assertEqual(usage["cache_hit_ratio"], 0.75)


if __name__ == "__main__":
    unittest.main()
