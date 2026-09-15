#!/usr/bin/env python3
"""SessionStart hook: surface ingested knowledge-base corpora.

Reads memory/kb/manifest.json and injects a one-line-per-corpus summary as
session context, plus a staleness warning if a registered corpus dir is
missing. Fail-open and fast: any error or missing manifest exits 0 silently so
it can never block session start. (Cross-harness parity for the *instruction*
lives in rules/memory.md; this native hook is the Claude convenience surface.)
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parent.parent.parent))
MANIFEST = ROOT / "memory" / "kb" / "manifest.json"


def main() -> None:
    try:
        if not MANIFEST.is_file():
            return
        data = json.loads(MANIFEST.read_text())
        if not data:
            return
        lines = [f"Ingested knowledge bases ({len(data)}) — consult by vuln class before hunting:"]
        for slug in sorted(data):
            e = data[slug]
            missing = "" if (MANIFEST.parent / slug).is_dir() else "  [STALE: dir missing, re-ingest]"
            lines.append(f"  - memory/kb/{slug}/ — {e.get('file_count', '?')} notes{missing}")
        lines.append("Ingest more with: python3 scripts/ingest_corpus.py <git-url>")
        context = "\n".join(lines)
        print(json.dumps({
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
        }))
    except Exception:
        pass  # fail-open: never block session start


if __name__ == "__main__":
    main()
    sys.exit(0)
