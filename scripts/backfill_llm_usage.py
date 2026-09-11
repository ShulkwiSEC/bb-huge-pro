#!/usr/bin/env python3
"""Import exact historical token usage from local Claude session transcripts."""

import argparse
import json
from pathlib import Path

from oh_my_ctf.database import db


def _number(usage: dict, key: str) -> int:
    return max(0, int(usage.get(key, 0) or 0))


def import_usage(claude_dir: Path) -> dict:
    projects = claude_dir.expanduser() / "projects"
    transcript_index = {path.stem: path for path in projects.glob("**/*.jsonl")}
    imported = duplicates = messages = sessions_found = 0

    for session in db.list_agent_sessions():
        session_id = session["sdk_session_id"]
        main = transcript_index.get(session_id)
        if not main:
            continue
        sessions_found += 1
        files = [main]
        companion = main.with_suffix("")
        if companion.is_dir():
            files.extend(companion.glob("**/*.jsonl"))

        for path in files:
            for line in path.read_text(errors="replace").splitlines():
                try:
                    entry = json.loads(line)
                except (TypeError, ValueError):
                    continue
                message = entry.get("message") or {}
                usage = message.get("usage") or {}
                message_id = entry.get("uuid") or message.get("id")
                if not usage or not message_id:
                    continue
                messages += 1
                model = message.get("model") or "unknown"
                input_tokens = _number(usage, "input_tokens")
                output_tokens = _number(usage, "output_tokens")
                cache_read = _number(usage, "cache_read_input_tokens")
                cache_creation = _number(usage, "cache_creation_input_tokens")
                inserted = db.record_llm_usage(
                    session["event_id"], session["challenge_id"],
                    record_key=f"claude-message:{message_id}",
                    session_id=session_id,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cache_read_tokens=cache_read,
                    cache_creation_tokens=cache_creation,
                    # ResultMessage records remain the authoritative cost
                    # source, so transcript imports must not duplicate spend.
                    cost_usd=0,
                    duration_ms=0,
                    turns=0,
                    models={model: {
                        "inputTokens": input_tokens,
                        "outputTokens": output_tokens,
                        "cacheReadInputTokens": cache_read,
                        "cacheCreationInputTokens": cache_creation,
                    }},
                )
                imported += int(inserted)
                duplicates += int(not inserted)

    return {
        "sessions_found": sessions_found,
        "messages_seen": messages,
        "imported": imported,
        "duplicates": duplicates,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=db.DB_PATH)
    parser.add_argument("--claude-dir", type=Path, default=Path.home() / ".claude")
    args = parser.parse_args()
    db.DB_PATH = args.db
    result = import_usage(args.claude_dir)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
