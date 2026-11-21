"""probe_endpoint/probe_endpoints: status code, liveness, and auth, per path — mocked network only."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.services.endpoint_probe import probe_endpoint, probe_endpoints


def _endpoint(method="GET", path="/admin", protocol="https"):
    return SimpleNamespace(method=method, path=path, protocol=protocol,
                            asset=SimpleNamespace(identifier="target.example.test"),
                            status_code=None, live=None, auth_required=None, checked_at=None)


class EndpointProbeTest(unittest.TestCase):
    def test_reachable_open_endpoint(self):
        ep = _endpoint()
        with patch("app.services.endpoint_probe.requests.request", return_value=SimpleNamespace(status_code=200)) as req:
            probe_endpoint(ep)
        req.assert_called_once_with("GET", "https://target.example.test/admin", timeout=10, allow_redirects=False, verify=False)
        self.assertEqual(ep.status_code, 200)
        self.assertTrue(ep.live)
        self.assertFalse(ep.auth_required)
        self.assertIsNotNone(ep.checked_at)

    def test_401_marks_authenticated(self):
        ep = _endpoint()
        with patch("app.services.endpoint_probe.requests.request", return_value=SimpleNamespace(status_code=401)):
            probe_endpoint(ep)
        self.assertTrue(ep.live)
        self.assertTrue(ep.auth_required)

    def test_unreachable_is_not_live_and_auth_unknown(self):
        ep = _endpoint()
        with patch("app.services.endpoint_probe.requests.request", side_effect=requests.ConnectionError("refused")):
            probe_endpoint(ep)
        self.assertFalse(ep.live)
        self.assertIsNone(ep.status_code)
        self.assertIsNone(ep.auth_required)

    def test_path_without_leading_slash_is_normalized(self):
        ep = _endpoint(path="admin")
        with patch("app.services.endpoint_probe.requests.request", return_value=SimpleNamespace(status_code=200)) as req:
            probe_endpoint(ep)
        self.assertEqual(req.call_args[0][1], "https://target.example.test/admin")

    def test_probe_many_bounded_pool_covers_all(self):
        eps = [_endpoint(path=f"/p{i}") for i in range(5)]
        with patch("app.services.endpoint_probe.requests.request", return_value=SimpleNamespace(status_code=204)):
            probe_endpoints(eps)
        self.assertTrue(all(e.live and e.status_code == 204 for e in eps))


if __name__ == "__main__":
    unittest.main()
