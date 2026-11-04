"""Tests for the vault-recall layer: heading index + make_brief integration.

No test shells out or touches the network; the index is built from temp markdown
and the brief tests monkeypatch the recall call.
"""

import argparse
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import knowledge_recall  # noqa: E402
import make_brief  # noqa: E402


def _write(root, rel, body):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def _args(**over):
    base = dict(
        program="ezviz", agent="recon",
        task="test the image upload path traversal handling",
        budget=20, oracle="", stop=[], evidence=[], scope=[], do_not_repeat=[],
        contract=None, out=None, check=None, self_test=False, no_recall=False,
    )
    base.update(over)
    return argparse.Namespace(**base)


def test_index_skips_fenced_code_headings(tmp_path):
    note = _write(tmp_path, "note.md",
                  "## Heading\n\n```bash\n# not a heading\n```\n")

    entries = knowledge_recall._build_entries(tmp_path, {"note.md": [0, 0]})

    assert entries == [["note.md", 1, "Heading", ["heading"], []]]
    assert knowledge_recall._headings(note.read_text()) == [(1, "Heading", "")]


def test_recall_ranks_heading_over_unrelated(tmp_path):
    _write(tmp_path, "memory/kb/ssrf.md", "## SSRF callback handling\n\nbody\n")
    _write(tmp_path, "memory/kb/pasta.md", "## Cooking pasta\n\nbody\n")

    hits = knowledge_recall.recall(tmp_path, "ssrf callback")

    paths = [h.path for h in hits]
    assert paths[0] == "memory/kb/ssrf.md"
    assert "memory/kb/pasta.md" not in paths  # below the relative threshold


def test_recall_demotes_index_hub(tmp_path):
    _write(tmp_path, "memory/kb/x/INDEX.md", "## SSRF index\n\n- [[ssrf]]\n")
    _write(tmp_path, "memory/kb/x/ssrf.md", "## SSRF payloads\n\nbody\n")

    hits = knowledge_recall.recall(tmp_path, "ssrf webhook")

    assert [h.path for h in hits][0] == "memory/kb/x/ssrf.md"


def test_recall_keeps_program_scoped_note(tmp_path):
    _write(tmp_path, "programs/ezviz/notes.md", "## Lane notes\n\nbody\n")
    _write(tmp_path, "documentations/other.md", "## Unrelated\n\nbody\n")

    hits = knowledge_recall.recall(tmp_path, "webhook ssrf", program="ezviz")

    assert [h.path for h in hits] == ["programs/ezviz/notes.md"]


def test_role_weight_prefers_lesson_over_harness_doc(tmp_path):
    _write(tmp_path, "memory/lessons/smell.md",
           "## Token smell\n\nlesson body\n")
    _write(tmp_path, "documentations/smell.md",
           "## Token smell\n\nharness body\n")

    hits = knowledge_recall.recall(tmp_path, "token smell")

    assert [h.path for h in hits][0] == "memory/lessons/smell.md"


def test_excerpt_refines_ranking(tmp_path):
    _write(tmp_path, "memory/kb/a.md",
           "## Webhook handling\n\ncallback retries are queued\n")
    _write(tmp_path, "memory/kb/b.md",
           "## Webhook handling\n\nmetrics only\n")

    hits = knowledge_recall.recall(tmp_path, "webhook callback")

    assert [h.path for h in hits][0] == "memory/kb/a.md"


def test_index_does_not_duplicate_vault_through_program_symlink(tmp_path):
    _write(tmp_path, "memory/kb/shared.md", "## Shared note\n\nbody\n")
    _write(tmp_path, "programs/ezviz/notes.md", "## Lane notes\n\nbody\n")
    _write(tmp_path, "programs/ezviz/evidence/raw.md", "## Raw artifact\n\nbody\n")
    os.symlink(tmp_path / "memory", tmp_path / "programs/ezviz/memory")

    entries = knowledge_recall._index(tmp_path, "ezviz")
    paths = [entry[0] for entry in entries]

    assert paths.count("memory/kb/shared.md") == 1
    assert not any(p.startswith("programs/ezviz/memory/") for p in paths)
    assert "programs/ezviz/notes.md" in paths          # top level is knowledge
    assert "programs/ezviz/evidence/raw.md" not in paths  # lane artifact


def test_index_cache_rebuilds_when_file_changes(tmp_path):
    note = _write(tmp_path, "memory/kb/note.md", "## First heading\n\nbody\n")
    assert [h.label for h in knowledge_recall.recall(tmp_path, "first heading")] == [
        "First heading"]

    note.write_text("## First heading\n\nbody\n\n## Second heading\n\nbody\n",
                    encoding="utf-8")

    labels = [h.label for h in knowledge_recall.recall(tmp_path, "second heading")]
    assert "Second heading" in labels


def test_recall_raises_when_vault_missing(tmp_path):
    with pytest.raises(knowledge_recall.RecallUnavailable):
        knowledge_recall.recall(tmp_path, "path traversal image proxy")


def test_recall_no_terms_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_recall, "_scan_files",
                        lambda *a, **k: pytest.fail("the vault must not be read"))

    assert knowledge_recall.recall(tmp_path, "the and for scope format report") == []


def test_index_excludes_secret_files(tmp_path):
    _write(tmp_path, "programs/ezviz/secrets.md", "## Session tokens\n\ncookie\n")
    _write(tmp_path, "programs/ezviz/credentials.md", "## Credentials\n\npassword\n")
    _write(tmp_path, "memory/kb/secrets.md", "## Secrets\n\napi token\n")
    _write(tmp_path, "memory/kb/credentials.md", "## Credentials\n\npw\n")
    _write(tmp_path, "memory/kb/.env", "TOKEN=abc\n")

    paths = [entry[0] for entry in knowledge_recall._index(tmp_path, "ezviz")]

    assert not any("secret" in p or "credential" in p or p.endswith(".env")
                   for p in paths)
    assert knowledge_recall.recall(tmp_path, "secrets credentials", "ezviz") == []


def test_secret_rule_keeps_notes_about_credentials(tmp_path):
    files = {
        "memory/kb/howtohunt/Password_Reset_Functionality/Password_Reset_Token_Leakage.md":
            "## Password reset token leakage\n\nbody\n",
        "memory/kb/howtohunt/Broken_Auth_And_Session_Management/Session_based_bugs.md":
            "## Session based bugs\n\nbody\n",
        "memory/kb/allaboutbugbounty/Misc/Account Takeover.md":
            "## Account takeover\n\nbody\n",
        "memory/architecture/identity-subsystem.md":
            "## Identity subsystem\n\nbody\n",
    }
    for rel, body in files.items():
        _write(tmp_path, rel, body)

    indexed = {entry[0] for entry in knowledge_recall._index(tmp_path, "ezviz")}
    assert set(files) <= indexed

    reset = [h.path for h in knowledge_recall.recall(
        tmp_path, "password reset token leakage account takeover")]
    assert any(p.startswith("memory/kb/howtohunt/Password_Reset_Functionality/")
               for p in reset)
    assert "memory/kb/allaboutbugbounty/Misc/Account Takeover.md" in reset
    assert "memory/kb/howtohunt/Broken_Auth_And_Session_Management/Session_based_bugs.md" in [
        h.path for h in knowledge_recall.recall(tmp_path, "session based bugs")]
    assert "memory/architecture/identity-subsystem.md" in [
        h.path for h in knowledge_recall.recall(tmp_path, "identity subsystem")]


def test_secret_rule_excludes_exact_secret_files(tmp_path):
    _write(tmp_path, "memory/kb/secrets.md", "## Secrets\n\nbody\n")
    _write(tmp_path, "memory/kb/credentials.md", "## Credentials\n\nbody\n")
    _write(tmp_path, "memory/kb/private_key.md", "## Private key\n\nbody\n")
    _write(tmp_path, "memory/kb/secret/notes.md", "## Secret notes\n\nbody\n")
    _write(tmp_path, "memory/kb/.env", "TOKEN=abc\n")

    paths = {entry[0] for entry in knowledge_recall._index(tmp_path, "ezviz")}

    assert not any(knowledge_recall._is_secret_path(p) for p in paths)
    assert knowledge_recall.recall(tmp_path, "secret notes credentials") == []


def test_program_secrets_never_recalled(tmp_path):
    _write(tmp_path, "programs/ezviz/secrets.md",
           "## zzzsecretszzz\n\nzzzsecretszzz body\n")

    paths = [entry[0] for entry in knowledge_recall._index(tmp_path, "ezviz")]

    assert "programs/ezviz/secrets.md" not in paths
    assert knowledge_recall.recall(tmp_path, "zzzsecretszzz", "ezviz") == []


def test_index_excludes_program_admin_files(tmp_path):
    for name in ("notes.md", "CONTEXT.md", "PROGRESS.md", "opencode.local.md",
                 "AGENTS.md", "secrets.md"):
        _write(tmp_path, f"programs/ezviz/{name}", f"## {name}\n\nbody\n")

    paths = {entry[0] for entry in knowledge_recall._index(tmp_path, "ezviz")}

    assert paths == {"programs/ezviz/notes.md", "programs/ezviz/CONTEXT.md"}


def test_mirror_copies_deduplicated(tmp_path):
    body = "## File path traversal\n\nbody text\n"
    _write(tmp_path, ".opencode/skills/X/SKILL.md", body)
    _write(tmp_path, ".opencode/skills/skills/X/SKILL.md", body)

    hits = knowledge_recall.recall(tmp_path, "file path traversal")

    assert [h.path for h in hits] == [".opencode/skills/X/SKILL.md"]


def test_body_tokens_raise_score(tmp_path):
    _write(tmp_path, "memory/kb/heading-only.md",
           "## Webhook handling\n\nqueues and metrics\n")
    _write(tmp_path, "memory/kb/body.md",
           "## Webhook handling\n\ncallback retries are queued\n")

    hits = knowledge_recall.recall(tmp_path, "webhook callback")

    assert [h.path for h in hits][0] == "memory/kb/body.md"


def test_relative_threshold_drops_weak_hits(tmp_path):
    _write(tmp_path, "memory/lessons/top.md",
           "## SSRF webhook callback handling\n\nupload retries\n")
    _write(tmp_path, "documentations/drop.md", "## SSRF notes\n\nmisc\n")
    _write(tmp_path, "documentations/keep.md", "## SSRF notes\n\ncallback queue\n")

    paths = [h.path for h in knowledge_recall.recall(
        tmp_path, "ssrf webhook callback upload")]

    assert "documentations/keep.md" in paths
    assert "documentations/drop.md" not in paths


def test_program_notes_capped_at_two(tmp_path):
    for name in ("a", "b", "c"):
        _write(tmp_path, f"memory/programs/ezviz/{name}.md",
               f"## SSRF note {name}\n\ncallback {name}\n")
    _write(tmp_path, "memory/kb/strong.md",
           "## SSRF webhook callback\n\nbody\n")

    hits = knowledge_recall.recall(tmp_path, "ssrf webhook callback", program="ezviz")
    program_hits = [h for h in hits if h.path.startswith("memory/programs/ezviz/")]

    assert len(program_hits) == 2


def test_blind_ssrf_style_note_ranks_in_top(tmp_path):
    _write(tmp_path, "memory/kb/howtohunt/SSRF/Blind_SSRF.md",
           "---\ntitle: x\n---\n\n# Blind SSRF\n\n"
           "Blind SSRF shows no data; use webhook and callback collaborator payloads.\n")
    _write(tmp_path, "memory/kb/cloud.md",
           "## SSRF URL for Cloud Instances\n\nmetadata endpoints\n")

    hits = knowledge_recall.recall(
        tmp_path, "test SSRF via webhook callback URL fetching in the upload preview")

    paths = [h.path for h in hits]
    assert "memory/kb/howtohunt/SSRF/Blind_SSRF.md" in paths[:8]
    assert paths[0] == "memory/kb/howtohunt/SSRF/Blind_SSRF.md"


def test_brief_contains_recalled_knowledge(tmp_path, monkeypatch):
    hit = knowledge_recall.RecallHit(
        label="Use relative paths", path="memory/kb/path.md", line=12,
        excerpt="Reject ../ sequences.")
    monkeypatch.setattr(knowledge_recall, "recall", lambda *a, **k: [hit])

    brief = make_brief.build_brief(_args(), tmp_path / "ws")

    assert "## RECALLED KNOWLEDGE" in brief
    assert "- Use relative paths - memory/kb/path.md:12  Reject ../ sequences." in brief
    assert make_brief.check_brief(brief) == []


def test_brief_check_reports_missing_recalled_heading(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_recall, "recall", lambda *a, **k: [])
    brief = make_brief.build_brief(_args(), tmp_path / "ws")

    lines = brief.splitlines()
    start = lines.index("## RECALLED KNOWLEDGE")
    end = next(i for i, line in enumerate(lines)
               if i > start and line.startswith("## "))
    stripped = "\n".join(lines[:start] + lines[end:])

    problems = make_brief.check_brief(stripped)
    assert any("## RECALLED KNOWLEDGE" in p for p in problems)


def test_brief_fail_open_when_recall_unavailable(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise knowledge_recall.RecallUnavailable("no vault roots under /nope")
    monkeypatch.setattr(knowledge_recall, "recall", boom)

    brief = make_brief.build_brief(_args(), tmp_path / "ws")

    assert "recall unavailable: no vault roots under /nope" in brief
    assert make_brief.check_brief(brief) == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
