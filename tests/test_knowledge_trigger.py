import os
from pathlib import Path
import subprocess


TRIGGER = Path(__file__).resolve().parents[1] / "scripts/knowledge-trigger"


def test_knowledge_trigger_retries_failed_submission_then_throttles(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    manager = tmp_path / "systemctl"
    manager.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$BB_TEST_CALLS"\n'
        'if [ -f "$BB_TEST_FAIL" ]; then echo "manager unavailable" >&2; exit 1; fi\n'
    )
    manager.chmod(0o755)
    fail = tmp_path / "fail"
    calls = tmp_path / "calls"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "BB_BROWSER_STATE_DIR": str(state),
        "BB_TEST_CALLS": str(calls),
        "BB_TEST_FAIL": str(fail),
    }
    command = [TRIGGER, "--min-interval", "300"]

    fail.touch()
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=5)
    assert result.returncode != 0
    assert "manager unavailable" in result.stderr
    assert not (state / "trigger.last").exists()

    fail.unlink()
    subprocess.run(command, env=env, check=True, timeout=5)
    assert (state / "trigger.last").is_file()
    subprocess.run(command, env=env, check=True, timeout=5)
    assert calls.read_text().splitlines() == ["--user start --no-block knowledge-sync.service"] * 2
