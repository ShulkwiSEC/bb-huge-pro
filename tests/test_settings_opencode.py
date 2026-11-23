import json
import tempfile
import unittest
from pathlib import Path

from app.services import opencode_config as oc


class OpencodeConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        oc.ROOT = Path(self.tmp.name)
        skill = oc.ROOT / "skills" / "recon"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: recon\ndescription: Map targets\n---\nbody")
        (oc.ROOT / "opencode.json").write_text(json.dumps({
            "permission": {"*": "allow"}, "other": 1,
            "mcp": {"a": {"type": "local", "command": ["x", "y"], "environment": {"TOKEN": "secret"}}}}))

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self):
        return json.loads((oc.ROOT / "opencode.json").read_text())

    def test_skill_state_roundtrip(self):
        self.assertEqual(oc.list_skills()[0]["state"], "allow")
        oc.set_skill_state("recon", "deny")
        self.assertEqual(self.cfg()["permission"], {"*": "allow", "skill": {"recon": "deny"}})
        self.assertEqual(oc.list_skills()[0]["state"], "deny")
        oc.set_skill_state("recon", "allow")
        self.assertEqual(self.cfg()["permission"], {"*": "allow"})
        self.assertEqual(self.cfg()["other"], 1)
        with self.assertRaises(ValueError):
            oc.set_skill_state("nope", "deny")

    def test_builtin_flag(self):
        self.assertTrue(oc.is_builtin("bb-huge") and oc.is_builtin("bb-skill-recalls"))
        self.assertFalse(oc.is_builtin("recon"))

    def test_mcp_manage_hides_secrets(self):
        s = oc.list_mcp()[0]
        self.assertEqual((s["target"], s["env_keys"]), ("x y", ["TOKEN"]))
        self.assertNotIn("secret", json.dumps(s))
        oc.toggle_mcp("a")
        self.assertFalse(self.cfg()["mcp"]["a"]["enabled"])
        oc.add_mcp("b", "remote", "https://m.example/mcp")
        oc.add_mcp("c", "local", "npx -y 'pkg name'")
        self.assertEqual(self.cfg()["mcp"]["c"]["command"], ["npx", "-y", "pkg name"])
        for bad in (("b", "remote", "https://x"), ("../x", "local", "ls"), ("d", "remote", "ftp://x")):
            with self.assertRaises(ValueError):
                oc.add_mcp(*bad)
        oc.delete_mcp("a")
        self.assertNotIn("a", self.cfg()["mcp"])


if __name__ == "__main__":
    unittest.main()
