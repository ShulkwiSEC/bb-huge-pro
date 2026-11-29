import json
import tempfile
import unittest
from pathlib import Path

from app.services import program_lifecycle as lc
from app.services import reference_discovery as rd


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.state = Path(tempfile.mkdtemp())
        (self.root / "deployments").mkdir()
        (self.state / "access").mkdir()
        (self.state / "access/users.acl").write_text("user default off\nuser operator on #x ~* &* +@all\n")
        for slug in ("alpha", "beta"):
            d = self.root / "programs" / slug / "recon"
            d.mkdir(parents=True)
            (d / "GRAPH.graphify.json").write_text("{}")

    def test_authorization_is_validated_and_recorded(self):
        for bad in ((self.root, "alpha", 0), (self.root, "alpha", 366), (self.root, "../x", 30), (self.root, "ghost", 30)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lc.authorize(*bad)
        lc.authorize(self.root, "alpha", 30, "tester")
        lc.authorize(self.root, "alpha", 14, "tester")   # re-authorizing replaces, never duplicates
        rows = rd.authorizations(self.root)
        self.assertEqual({k: rows["alpha"][k] for k in ("retention_days", "authorized_by")}, {"retention_days": 14, "authorized_by": "tester"})
        lc.revoke(self.root, "alpha")
        self.assertEqual(rd.authorizations(self.root), {})

    def test_provision_requires_authorization_and_never_grants_wildcards(self):
        with self.assertRaises(PermissionError):
            lc.provision(self.root, "alpha", self.state, load=False)
        lc.authorize(self.root, "alpha", 30)
        out = lc.provision(self.root, "alpha", self.state, load=False)
        self.assertEqual(out["graphs"], ["bb_program_alpha", "bb_semantic_alpha", "bb_insight_alpha"])
        acl = (self.state / "access/users.acl").read_text()
        ro = next(l for l in acl.splitlines() if l.startswith("user prog_alpha_ro "))
        rw = next(l for l in acl.splitlines() if l.startswith("user prog_alpha_rw "))
        self.assertIn("~bb_approved_shared ~bb_program_alpha ~bb_semantic_alpha ~bb_insight_alpha", ro)
        self.assertNotIn("bb_approved_shared", rw)
        self.assertNotIn("~*", ro.split() + rw.split())
        self.assertNotIn("password", acl.lower())  # only hashes ever reach the ACL file
        self.assertEqual(oct((self.state / "prog_alpha_rw.secret").stat().st_mode & 0o777), "0o600")
        self.assertIn("user operator on #x ~* &* +@all", acl)  # unrelated users untouched
        self.assertTrue(lc.provisioned("alpha", self.state))
        lc.deprovision("alpha", self.state, load=False)
        self.assertFalse(lc.provisioned("alpha", self.state))
        self.assertFalse((self.state / "prog_alpha_ro.secret").exists())

    def test_service_accounts_are_least_privilege_and_idempotent(self):
        self.assertTrue(lc.ensure_service_accounts(self.state))
        self.assertFalse(lc.ensure_service_accounts(self.state))
        acl = {l.split()[1]: l for l in (self.state / "access/users.acl").read_text().splitlines() if l.startswith("user ")}
        self.assertTrue(acl["lifecycle"].endswith("-@all +acl|load +info +ping"))   # ACL LOAD + read-only INFO, nothing else
        self.assertNotIn("~", acl["lifecycle"])
        self.assertNotIn("bb_program", acl["agent"] + acl["discovery"])       # no service account sees a program graph

    def test_discover_reads_metadata_only(self):
        lc.authorize(self.root, "beta", 30)
        rows = {r["slug"]: r for r in lc.discover(self.root, self.state)}
        self.assertEqual((rows["alpha"]["authorized"], rows["beta"]["authorized"], rows["beta"]["synced"]), (False, True, False))
        (self.state / "program-beta.sha256").write_text("x")
        self.assertAlmostEqual(lc.discover(self.root, self.state)[1]["retention_left_days"], 30, delta=0.1)

    def test_intended_policy_gives_programs_only_their_own_layers(self):
        lc.authorize(self.root, "alpha", 30)
        lc.authorize(self.root, "beta", 30)
        policy = lc.intended_policy(self.root)
        own_a = {"bb_program_alpha", "bb_semantic_alpha", "bb_insight_alpha"}
        self.assertEqual(policy["prog_alpha_rw"], {"ro": set(), "rw": own_a})
        self.assertEqual(policy["prog_alpha_ro"]["ro"], own_a | {"bb_approved_shared"})
        self.assertTrue(own_a.isdisjoint(policy["prog_beta_ro"]["ro"] | policy["prog_beta_rw"]["rw"]))
        for service in ("publisher", "discovery", "agent", "lifecycle"):
            for mode in ("ro", "rw"):
                self.assertFalse({g for g in policy[service][mode] if "program" in g or "semantic" in g or "insight" in g})

    def test_standing_authorization_covers_future_programs_with_opt_out(self):
        lc.set_standing(self.root, 30, "tester")
        self.assertEqual(lc.auto_authorize(self.root), ["alpha", "beta"])          # every present program
        self.assertEqual(lc.auto_authorize(self.root), [])                          # idempotent
        gamma = self.root / "programs/gamma/recon"
        gamma.mkdir(parents=True)
        (gamma / "GRAPH.graphify.json").write_text("{}")
        self.assertEqual(lc.auto_authorize(self.root), ["gamma"])                   # a program that appears later
        rows = rd.authorizations(self.root)
        self.assertEqual(rows["gamma"]["retention_days"], 30)
        self.assertIn("standing authorization", rows["gamma"]["authorized_by"])
        lc.revoke(self.root, "beta")                                                # opt-out sticks
        self.assertEqual(lc.auto_authorize(self.root), [])
        self.assertNotIn("beta", rd.authorizations(self.root))
        lc.authorize(self.root, "beta", 7, "tester")                                # explicit re-authorization lifts the opt-out
        self.assertIn("beta", rd.authorizations(self.root))
        lc.set_standing(self.root, 30, "tester", enabled=False)
        (self.root / "programs/delta/recon").mkdir(parents=True)
        (self.root / "programs/delta/recon/GRAPH.graphify.json").write_text("{}")
        self.assertEqual(lc.auto_authorize(self.root), [])                          # standing authorization off
        with self.assertRaises(ValueError):
            lc.set_standing(self.root, 0)

    def test_findings_without_an_artifact_are_listed_not_hidden(self):
        import sqlite3
        (self.root / "instance").mkdir()
        con = sqlite3.connect(self.root / "instance/bb_huge.db")
        con.execute("create table programs (id integer, workspace_slug text)")
        con.execute("create table findings (id integer, program_id integer)")
        con.executemany("insert into programs values (?,?)", [(1, "alpha"), (2, "gamma"), (3, "delta"), (4, "../bad")])
        con.executemany("insert into findings values (?,?)", [(1, 1), (2, 2), (3, 2), (4, 4)])
        con.commit(); con.close()
        rows = lc.awaiting_artifact(self.root)
        self.assertEqual([(r["slug"], r["findings"]) for r in rows], [("gamma", 2)])   # alpha has an artifact; delta has no findings; bad slug ignored
        self.assertEqual(lc.awaiting_artifact(Path(tempfile.mkdtemp())), [])            # no database: nothing, no error

    def test_resource_guard(self):
        self.assertFalse(lc.resource_ok(2 << 30)[0])
        self.assertIsInstance(lc.resource_ok(1)[0], bool)


if __name__ == "__main__":
    unittest.main()
