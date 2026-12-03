import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/knowledge-skills"


def test_ranked_locator_uses_published_heading_and_bounds_excerpt():
    tool = runpy.run_path(str(SCRIPT))
    lines = ["# Obsidian", "## Creating a Note", "Create an ordinary note.", "## Callouts",
             "> [!faq]-", "## Embeds", "Embed a document."]
    card = "Sections: Obsidian (L1); Creating a Note (L2); Callouts (L4); Embeds (L6)"
    assert tool["neutral_locator"]("Write an Obsidian FAQ callout.", card, lines) == (
        4, ["4: ## Callouts", "5: > [!faq]-"],
    )
    with pytest.raises(ValueError, match="No approved heading"):
        tool["neutral_locator"]("Callouts", "Sections: Callouts (L2)", lines)


def test_benchmark_uses_reported_model_usage_and_checks_citation(monkeypatch):
    tool = runpy.run_path(str(SCRIPT))["measured_open_code"]
    reported = {"input": 101, "output": 12, "cache": {"read": 42, "write": 0}}
    events = [
        {"type": "step_finish", "part": {"tokens": reported}},
        {"type": "text", "part": {"text": '{"answer":"aliases","line":2}'}},
    ]
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="\n".join(json.dumps(event) for event in events),
    ))
    lines = ["## Properties", "aliases: Alternative names"]
    args = (Path("."), {}, "fixture", "prompt", "aliases", "aliases", lines)
    assert tool(*args, range(1, 3))["usage"] == [reported]
    assert tool(*args, range(1, 3))["completed"]
    assert not tool(*args, range(1, 2))["completed"]
