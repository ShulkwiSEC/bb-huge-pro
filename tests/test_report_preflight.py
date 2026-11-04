"""Tests for the report preflight internal-leak gate.

No test shells out or touches the network: `check_internal_leaks` is called
directly, so the media check (the only network user) never runs.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_report_preflight as preflight  # noqa: E402


def _hits(result):
    return [hit for item in result for hit in item.get("hits", [])]


def _comment_hits(result):
    return [hit for item in result for hit in item.get("comment_hits", [])]


@pytest.mark.parametrize("body, pattern", [
    ("See memory/kb/howtohunt/SSRF/Blind_SSRF.md:11 for the payload.", "memory/"),
    ("Captured in programs/ezviz/notes.md during recon.", "programs/"),
    ("The key lives in secrets.md next to the vault root.", "secrets.md"),
    ("Wrote graphify-out/graph.json after the code change.", "graphify-out/"),
])
def test_flags_vault_and_workspace_paths(body, pattern):
    result = preflight.check_internal_leaks(body)

    assert result[0]["status"] == "FAIL"
    assert pattern in [hit["pattern"] for hit in _hits(result)]


def test_ignores_hyphenated_words():
    result = preflight.check_internal_leaks(
        "The token is kept in-memory/ never on disk; sub-programs/ inherit the scope.")

    assert result[0]["status"] == "PASS"
    assert _hits(result) == []
    assert _comment_hits(result) == []


def test_clean_body_passes():
    result = preflight.check_internal_leaks(
        "# Blind SSRF in the image proxy\n\nThe callback host is attacker controlled.\n")

    assert result[0]["status"] == "PASS"
    assert _hits(result) == []


def test_html_comment_hit_is_info_not_fail():
    result = preflight.check_internal_leaks(
        "# Blind SSRF\n\n<!-- evidence: memory/kb/ssrf.md:11 -->\n\nbody\n")

    assert result[0]["status"] == "PASS"
    assert _hits(result) == []
    assert [hit["pattern"] for hit in _comment_hits(result)] == ["memory/"]


def test_allowed_token_still_allowed():
    result = preflight.check_internal_leaks("The client hashes the code with hex_md5.")

    assert result[0]["status"] == "PASS"
    assert _hits(result) == []


def test_allow_internal_downgrades_to_warn():
    result = preflight.check_internal_leaks("See programs/ezviz/notes.md", allow_internal=True)

    assert result[0]["status"] == "WARN"
