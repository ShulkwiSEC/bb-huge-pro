import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("nested,restart,missing", [
    (False, False, False), (True, True, False), (True, False, True),
])
def test_installed_opencode_runs_one_canonical_knowledge_trigger(tmp_path, nested, restart, missing):
    opencode = shutil.which("opencode")
    if not opencode or subprocess.check_output([opencode, "--version"], text=True).strip() != "opencode v2.4.0":
        pytest.skip("Fixture targets installed OpenCode v2.4.0")

    repo = tmp_path / "repo"
    harness = repo / ".opencode"
    config = json.loads((ROOT / ".opencode/opencode.json").read_text())
    plugin = next(entry for entry in config["plugin"] if entry.endswith("/bb-knowledge-sync"))
    shutil.copytree(ROOT / ".opencode" / plugin, harness / plugin)
    (harness / "opencode.json").write_text(json.dumps({"plugin": [plugin]}))
    subprocess.run(["git", "init", "--quiet", repo], check=True)

    trigger = repo / "scripts/knowledge-trigger"
    trigger.parent.mkdir()
    trigger.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$PLUGIN_TEST_LOG"\n')
    trigger.chmod(0o755)
    if missing:
        trigger.unlink()

    workspace = repo / "programs" / "documents"
    workspace.mkdir(parents=True)
    for directory in (workspace.parent, workspace):
        (directory / ".opencode").symlink_to(harness, target_is_directory=True)

    home = tmp_path / "home"
    home.mkdir()
    log = tmp_path / "trigger.log"
    for attempt in range(2 if restart else 1):
        result = subprocess.run(
            [opencode, "--standalone", "--print-logs", "debug", "agents"],
            cwd=workspace if nested else repo,
            env={"HOME": str(home), "PATH": os.environ["PATH"], "XDG_RUNTIME_DIR": str(home),
                 "PLUGIN_TEST_LOG": str(log), "OPENCODE_DISABLE_MODELS_FETCH": "1"},
            text=True, capture_output=True, timeout=25,
        )
        assert result.returncode == 0, result.stderr
        assert isinstance(json.loads(result.stdout), list)
        assert "failed to load plugin" not in result.stderr
        if missing:
            assert "missing-trigger" in result.stderr
            assert not log.exists()
        else:
            assert "trigger_finished" in result.stderr
            assert log.read_text().splitlines() == ["--min-interval 300"] * (attempt + 1)
