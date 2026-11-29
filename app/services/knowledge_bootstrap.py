"""First-run setup for the knowledge stack, and the git trigger hooks. Idempotent: existing state is never overwritten."""

import os
import secrets
from pathlib import Path

from app.services import program_lifecycle as lc

BASE_ACL = (
    "user default off",
    "user seed off",
    # Read-only over every bb_ graph (glob, never the wildcard ~*), so new programs appear in the Browser automatically.
    "user operator on #{operator} -@all ~bb_* +info +ping +graph.list +graph.ro_query +graph.explain",
    "user publisher on #{publisher} -@all ~bb_approved_shared +info +graph.query",
)
HOOKS = ("post-commit", "post-merge", "post-checkout", "post-rewrite")
BLOCK_START, BLOCK_END = "# bb-knowledge-trigger-start", "# bb-knowledge-trigger-end"
BLOCK = f"""{BLOCK_START}
# Nudges the knowledge sync (throttled, non-blocking). Installed by scripts/install-knowledge-services.
_bb_root="$(git rev-parse --show-toplevel 2>/dev/null)"
[ -x "$_bb_root/scripts/knowledge-trigger" ] && ("$_bb_root/scripts/knowledge-trigger" --min-interval 60 >/dev/null 2>&1 &)
{BLOCK_END}
"""


def _write_secret(path, mode=0o600):
    path = Path(path)
    if path.exists():
        return False
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_urlsafe(32) + "\n")
    return True


def bootstrap_state(state):
    """Create the state directory, secrets and base ACL if they are missing. Returns what was created."""
    import hashlib

    state, created = Path(state), []
    for d in (state, state / "socket", state / "access"):
        d.mkdir(parents=True, exist_ok=True)
    os.chmod(state, 0o700)
    os.chmod(state / "socket", 0o777)       # the container's Unix socket must be reachable
    if _write_secret(state / "access/browser.secret", 0o644):   # read inside the container through a read-only mount
        created.append("access/browser.secret")
    for name in ("operator", "publisher"):
        if _write_secret(state / f"{name}.secret"):
            created.append(f"{name}.secret")
    acl = state / "access/users.acl"
    if not acl.exists():
        digest = {n: hashlib.sha256((state / f"{n}.secret").read_text().strip().encode()).hexdigest() for n in ("operator", "publisher")}
        acl.write_text("\n".join(line.format(**digest) for line in BASE_ACL) + "\n")
        created.append("access/users.acl")
    if lc.ensure_service_accounts(state):
        created.append("service accounts (discovery, agent, lifecycle)")
    return created


def install_git_hooks(repo):
    """Add the trigger block right after the shebang of each hook (before any block that could `exit`). Idempotent."""
    hooks, done = Path(repo) / ".git/hooks", []
    if not hooks.is_dir():
        return done
    for name in HOOKS:
        path = hooks / name
        text = path.read_text() if path.exists() else "#!/bin/sh\n"
        if BLOCK_START in text:
            head, _, rest = text.partition(BLOCK_START)
            _, _, tail = rest.partition(BLOCK_END + "\n")
            text = head + tail
        first, _, rest = text.partition("\n")
        path.write_text(f"{first}\n{BLOCK}{rest}")
        path.chmod(0o755)
        done.append(name)
    return done
