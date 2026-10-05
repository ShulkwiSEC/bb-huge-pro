#!/usr/bin/env python3
"""Package the repo's provider harnesses and the custom Copilot harness into zip files."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / "artifacts" / "harness-packages"
HOME = Path.home()
COPILOT_HARNESS = HOME / ".copilot" / "harness"

PACKAGES = [
    ("claude", REPO / ".claude", "bb-huge-claude-harness"),
    ("opencode", REPO / ".opencode", "bb-huge-opencode-harness"),
    ("codex", REPO / ".codex", "bb-huge-codex-harness"),
    ("copilot", COPILOT_HARNESS, "bb-huge-copilot-harness"),
]


def _archive(path: Path, name: str, output_zip: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Missing harness: {path}")
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(path.rglob("*")):
            if file_path.is_dir():
                continue
            arcname = Path(name) / file_path.relative_to(path)
            zf.write(file_path, arcname.as_posix())
        zf.writestr(
            (Path(name) / "README.txt").as_posix(),
            "Battle-ready agent harness package. Use it as an independent provider bundle.\n"
            "This package is intentionally lean and mission-focused.\n",
        )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for _, source, name in PACKAGES:
        output = OUT_DIR / f"{name}.zip"
        _archive(source, name, output)
        print(f"Wrote {output}")


if __name__ == "__main__":
    main()
