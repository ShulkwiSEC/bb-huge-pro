#!/usr/bin/env python3
"""SessionStart hook: surface ingested knowledge-base corpora.

Reads memory/kb/manifest.json and injects a one-line-per-corpus summary as
session context, plus a staleness warning if a registered corpus dir is
missing. Fail-open and fast: any error or missing manifest exits 0 silently so
it can never block session start. (Cross-harness parity for the *instruction*
lives in rules/memory.md; this native hook is the opencode convenience surface.)
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("opencode_PROJECT_DIR", Path(__file__).resolve().parent.parent.parent))
MANIFEST = ROOT / "memory" / "kb" / "manifest.json"


def script_feedback_summary(root: Path) -> str | None:
    if not (root / "memory" / "snippets" / "README.md").is_file():
        return None
    likes = dislikes = 0
    for path in (root / "graphify-out" / "memory").glob("script_feedback_*.md"):
        text = path.read_text(encoding="utf-8", errors="replace")
        likes += 'outcome: "useful"' in text
        dislikes += 'outcome: "dead_end"' in text
    return (f"Script library: {likes} like / {dislikes} dislike. Find with `bb script query|retrieve`; "
            "after verified use run `bb script rate <method> --like|--dislike --reason <safe-reason>`. ")


def main() -> None:
    try:
        lines = []
        if MANIFEST.is_file():
            data = json.loads(MANIFEST.read_text())
            if data:
                lines.append(f"Ingested knowledge bases ({len(data)}) — consult by vuln class before hunting:")
                for slug in sorted(data):
                    e = data[slug]
                    missing = "" if (MANIFEST.parent / slug).is_dir() else "  [STALE: dir missing, re-ingest]"
                    lines.append(f"  - memory/kb/{slug}/ — {e.get('file_count', '?')} notes{missing}")
                lines.append("Ingest more with: python3 scripts/ingest_corpus.py <git-url>")
        feedback = script_feedback_summary(ROOT)
        if feedback:
            lines.append(feedback)
        if not lines:
            return
        context = "\n".join(lines)
        print(json.dumps({
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
        }))
    except Exception:
        pass  # fail-open: never block session start


if __name__ == "__main__":
    main()
    sys.exit(0)
