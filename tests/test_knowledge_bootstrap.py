import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.services import knowledge_bootstrap as kb


class BootstrapTests(unittest.TestCase):
    def test_fresh_state_is_least_privilege_and_never_overwritten(self):
        state = Path(tempfile.mkdtemp()) / "state"
        created = kb.bootstrap_state(state)
        self.assertIn("access/users.acl", created)
        acl = (state / "access/users.acl").read_text()
        self.assertIn("user default off", acl)
        operator = next(l for l in acl.splitlines() if l.startswith("user operator "))
        self.assertIn("~bb_*", operator.split())                       # glob over bb_ graphs, never the wildcard
        self.assertNotIn("~*", operator.split())
        self.assertNotIn("+@all", operator)                            # read-only
        self.assertNotIn("graph.query", operator)
        for secret in ("operator", "publisher", "lifecycle", "agent", "discovery"):
            self.assertEqual(stat.S_IMODE((state / f"{secret}.secret").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
        before = (state / "access/users.acl").read_text(), (state / "operator.secret").read_text()
        self.assertEqual(kb.bootstrap_state(state), [])                # second run changes nothing
        self.assertEqual((state / "access/users.acl").read_text(), before[0])
        self.assertEqual((state / "operator.secret").read_text(), before[1])

    def test_existing_acl_is_left_alone(self):
        state = Path(tempfile.mkdtemp())
        (state / "access").mkdir()
        (state / "access/users.acl").write_text("user default off\nuser operator on #x ~* &* +@all\n")
        kb.bootstrap_state(state)
        self.assertIn("user operator on #x ~* &* +@all", (state / "access/users.acl").read_text())

    def test_git_hooks_are_extended_not_replaced_and_idempotent(self):
        repo = Path(tempfile.mkdtemp())
        subprocess.check_call(["git", "init", "-q"], cwd=repo)
        hook = repo / ".git/hooks/post-commit"
        hook.write_text("#!/bin/sh\n# existing graphify block\necho existing\nexit 0\n")
        self.assertEqual(kb.install_git_hooks(repo), list(kb.HOOKS))
        kb.install_git_hooks(repo)
        text = hook.read_text()
        self.assertEqual(text.count(kb.BLOCK_START), 1)                # idempotent
        self.assertLess(text.index(kb.BLOCK_START), text.index("exit 0"))   # runs before any early exit
        self.assertIn("echo existing", text)
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertTrue((repo / ".git/hooks/post-rewrite").exists())
        # the block must be valid shell and not fail the hook when the trigger script is absent
        self.assertEqual(subprocess.run(["sh", str(hook)], cwd=repo, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
