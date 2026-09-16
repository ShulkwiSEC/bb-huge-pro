import unittest

from scripts.bb_gym import harness_digest


class BbGymTraceTests(unittest.TestCase):
    def test_harness_digest_is_stable_sha256(self):
        self.assertRegex(harness_digest(), r"^[0-9a-f]{64}$")
        self.assertEqual(harness_digest(), harness_digest())


if __name__ == "__main__":
    unittest.main()
