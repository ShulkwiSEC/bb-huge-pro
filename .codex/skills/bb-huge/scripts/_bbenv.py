"""Shared stdlib .env loader for the bb-huge CLI/helper scripts.

No python-dotenv dependency, so `bb` stays runnable under a bare interpreter.
`load_env()` finds the project-root `.env` (walking up from this file's real
path, so it works through the `~/.local/bin/bb` symlink) and fills in
`DEV_KEY`/`BB_HUGE_URL`/etc. for any key not already set in the real
environment. Real environment variables always win, so an operator who exports
them in their shell keeps that behaviour; everyone else gets them from `.env`
automatically with no manual setup.
"""

import os
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:5500"


def find_env_file() -> Path | None:
    start = Path(__file__).resolve().parent
    for directory in (start, *start.parents):
        candidate = directory / ".env"
        if candidate.is_file():
            return candidate
    return None


def load_env(default_url: str = DEFAULT_URL) -> None:
    env_file = find_env_file()
    if env_file:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            key, _, value = line.partition("=")
            key = key.strip()
            if key and key not in os.environ:
                os.environ[key] = value.strip().strip('"').strip("'")
    os.environ.setdefault("BB_HUGE_URL", default_url)


def _selftest() -> None:
    import tempfile
    sample = 'DEV_KEY="ab=cd=="\nexport BB_HUGE_URL=http://x:5500\n# c\nEMPTY=\n'
    d = tempfile.mkdtemp()
    Path(d, ".env").write_text(sample, encoding="utf-8")
    global find_env_file
    original, find_env_file = find_env_file, lambda: Path(d) / ".env"
    for key in ("DEV_KEY", "BB_HUGE_URL", "EMPTY"):
        os.environ.pop(key, None)
    load_env()
    find_env_file = original
    assert os.environ["DEV_KEY"] == "ab=cd==", os.environ["DEV_KEY"]
    assert os.environ["BB_HUGE_URL"] == "http://x:5500", os.environ["BB_HUGE_URL"]
    assert os.environ["EMPTY"] == ""
    print("selftest OK")


if __name__ == "__main__":
    import sys as _sys
    if "--selftest" in _sys.argv:
        _selftest()
    else:
        # `python _bbenv.py` prints where config resolves from — handy for users.
        load_env()
        print(f"env file : {find_env_file() or '(none — using defaults)'}")
        print(f"BB_HUGE_URL: {os.environ.get('BB_HUGE_URL')}")
        print(f"DEV_KEY  : {'<set>' if os.environ.get('DEV_KEY') else '<missing>'}")
