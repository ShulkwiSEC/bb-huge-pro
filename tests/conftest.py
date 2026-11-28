import pytest


@pytest.fixture(autouse=True)
def _no_policy_bypass(monkeypatch):
    # create_app() loads the operator's .env into os.environ for the rest of the session; the bypass must never leak into policy tests.
    monkeypatch.delenv("BB_HUGE_IGNORE_PROGRAM_POLICY", raising=False)


@pytest.fixture(scope="class", autouse=True)
def _no_policy_bypass_class():
    # setUpClass hooks (site build, gate demo) run outside the per-test fixture above and would see a bypass leaked by an earlier create_app().
    import os
    os.environ.pop("BB_HUGE_IGNORE_PROGRAM_POLICY", None)
