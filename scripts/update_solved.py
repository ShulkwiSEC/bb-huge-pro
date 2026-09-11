#!/usr/bin/env python3
"""Create or update a challenge's `.solved` marker safely.

This exists because hand-writing `.solved` with a text editor is exactly how
a real solve went missing from the dashboard: an agent overwrote a
platform tool's correctly-formatted file while adding the `writeup:` line,
dropping the `flag:` key and the `solved_at:` line in the process (see
docs/references/platforms/cyberxbytes/parity-findings.md and the regression
tests in tests/test_flagyard.py / tests/test_cyberxbytes.py). This script
always merges with whatever fields already exist and always emits the
canonical `key: value` form the dashboard and CLI both parse
(oh_my_ctf.core.status.parse_solved) — it can't produce the malformed
bare-flag-line file that caused that incident.

Usage — after a platform tool (ctfd/rctf/flagyard/cyberxbytes) already wrote
flag+solved_at on submit, just add the writeup once write-writeup finishes:
    python3 "$OH_MY_CTF_PROJECT_ROOT/scripts/update_solved.py" . \\
        --writeup memory/challenges/<event>/<challenge-name>.md

Full write from scratch (only needed if no platform tool exists for this
target, e.g. a manual/offline challenge):
    python3 "$OH_MY_CTF_PROJECT_ROOT/scripts/update_solved.py" . \\
        --flag 'FLAG{...}' --writeup memory/challenges/<event>/<challenge-name>.md

Run from the challenge directory (pass `.`) or give its path explicitly.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from oh_my_ctf.core.status import write_solved  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("challenge_dir", type=Path, help="Challenge directory (e.g. '.')")
    parser.add_argument("--flag", help="The literal accepted flag")
    parser.add_argument("--writeup", help="Path to the writeup (relative to challenge dir or repo root)")
    parser.add_argument("--solved-at", dest="solved_at", help="ISO timestamp (defaults to now if not already recorded)")
    args = parser.parse_args()

    marker = args.challenge_dir / ".solved"
    try:
        fields = write_solved(marker, flag=args.flag, writeup=args.writeup, solved_at=args.solved_at)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {marker}:")
    for key, value in fields.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
