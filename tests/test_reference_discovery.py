import json
import unittest

from app.services import reference_discovery as rd

CFG = {"commit": "a" * 40}
OK = {"documentations/system/a.md": "b1"}


def node(i, path, **extra):
    return {"id": i, "label": i, "file_type": "document", "source_file": path, "source_location": "L1", **extra}


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.artifact = {"directed": False, "hyperedges": [{"id": "h"}], "nodes": [
            node("a", "documentations/system/a.md", frontmatter={"k": [1]}),
            node("b", "documentations/system/a.md"),
            node("c", "app/private.py"),  # not approved
        ], "links": [
            {"source": "a", "target": "b", "relation": "references", "confidence": "INFERRED", "source_location": "L2"},
            {"source": "a", "target": "b", "relation": "references", "confidence": "INFERRED", "source_location": "L2"},
            {"source": "b", "target": "c", "relation": "calls", "confidence": "EXTRACTED"},
            {"source": "a", "target": "b", "relation": "x; DROP", "confidence": "EXTRACTED"},
        ]}

    def test_scope_parallel_edges_and_report(self):
        nodes, edges, report = rd.project(self.artifact, OK, CFG)
        self.assertEqual([n["id"] for n in nodes], ["a", "b"])
        self.assertEqual(len(edges), 2)
        self.assertEqual(len({e["id"] for e in edges}), 2)  # parallel edges stay distinct
        self.assertEqual(report["skipped"], {"outside_scope": 1, "bad_type": 1})
        self.assertEqual(report["hyperedges_unsupported"], 1)
        self.assertEqual(json.loads(nodes[0]["extra"]), {"frontmatter": {"k": [1]}})
        self.assertEqual(nodes[0]["revision"], "b1")

    def test_deterministic(self):
        first = rd.project(self.artifact, OK, CFG)[2]["generation"]
        self.assertEqual(first, rd.project(json.loads(json.dumps(self.artifact)), OK, CFG)[2]["generation"])

    def test_unapproved_graph_names_rejected(self):
        for name in ("bb_approved_shared", "bb_synthetic_program_3"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                import tempfile, pathlib
                d = pathlib.Path(tempfile.mkdtemp()); (d / "deployments").mkdir()
                (d / "deployments/reference-discovery-sources.json").write_text(
                    json.dumps({"graph": name, "commit": "a" * 40, "prefixes": ["documentations/system/"]}))
                rd.load_allowlist(d)




def program_artifact(prefix, drop=None, **extra):
    nodes = [node("n1", "recon/a.md", **extra), node("n2", "recon/a.md"), node("n3", "recon/b.md")]
    links = [{"source": "n1", "target": "n2", "relation": "calls", "source_location": "L1"},
             {"source": "n1", "target": "n2", "relation": "calls", "source_location": "L1"},
             {"source": "n2", "target": "n3", "relation": "references"}]
    if drop:
        nodes = [n for n in nodes if n["id"] != drop]
    return {"nodes": nodes, "links": links}


class ProgramCompatibilityTests(unittest.TestCase):
    def setUp(self):
        import pathlib, tempfile
        self.root = pathlib.Path(tempfile.mkdtemp())
        (self.root / "graphify-out").mkdir()
        (self.root / "graphify-out/graph.json").write_text("{}")
        for slug in ("alpha", "beta"):
            d = self.root / "programs" / slug / "recon"
            d.mkdir(parents=True)
            (d / "GRAPH.graphify.json").write_text("{}")
        # A program whose graphify-out style link leads to the shared root graph must be refused.
        d = self.root / "programs/linked/recon"
        d.mkdir(parents=True)
        (d / "GRAPH.graphify.json").symlink_to(self.root / "graphify-out/graph.json")

    def test_explicit_artifact_and_isolated_names(self):
        self.assertTrue(str(rd.program_artifact(self.root, "alpha")).endswith("programs/alpha/recon/GRAPH.graphify.json"))
        self.assertNotEqual(rd.program_graph("alpha"), rd.program_graph("beta"))
        for bad in ("../alpha", "linked", "missing", "A B"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rd.program_artifact(self.root, bad)

    def test_colliding_ids_parallel_edges_and_deletion(self):
        a1 = rd.project_program(program_artifact("a"), "alpha")
        a2 = rd.project_program(program_artifact("a"), "alpha")
        self.assertEqual(a1[2]["generation"], a2[2]["generation"])  # stable
        self.assertEqual(len([e for e in a1[1] if e["relation"] == "calls"]), 2)  # parallel kept
        b = rd.project_program(program_artifact("b", drop="n3"), "beta")  # same ids, other scope
        self.assertEqual({n["id"] for n in b[0]}, {"n1", "n2"})
        self.assertNotEqual(a1[2]["generation"], b[2]["generation"])
        self.assertNotEqual(a1[2]["graph"], b[2]["graph"])
        self.assertTrue(all(e["target"] != "n3" for e in b[1]))  # deleted record gone with its edges

    def test_shared_references_must_be_canonical(self):
        art = program_artifact("a", shared_concepts=["governance:scope"])
        _, _, report = rd.project_program(art, "alpha", {"governance:scope"})
        self.assertEqual(report["shared_references"], [{"node": "n1", "concept": "governance:scope"}])
        with self.assertRaises(ValueError):
            rd.project_program(art, "alpha", {"storage:sqlite"})

    def test_operational_publish_is_disabled(self):
        nodes, edges, report = rd.project_program(program_artifact("a"), "alpha")
        for config in ({}, {"TESTING": True}, {"KNOWLEDGE_PRIVATE_LAB": True},
                       {"KNOWLEDGE_PROGRAM_IMPORT_ENABLED": True}):  # enabled but nobody authorized
            with self.assertRaises(PermissionError):
                rd.publish_program(config, self.root, "alpha", nodes, edges, report)


class AuthorizationTests(unittest.TestCase):
    def test_authorization_file_and_acl(self):
        import pathlib, tempfile
        root = pathlib.Path(tempfile.mkdtemp()); (root / "deployments").mkdir()
        self.assertEqual(rd.authorized_programs(root), set())
        (root / "deployments/program-graph-authorizations.json").write_text(
            json.dumps({"programs": [{"slug": "alpha", "authorized_by": "operator", "authorized_at": "2026-01-01", "retention_days": 30}]}))
        on = {"KNOWLEDGE_PROGRAM_IMPORT_ENABLED": True}
        self.assertTrue(rd.program_import_allowed(on, root, "alpha"))
        self.assertFalse(rd.program_import_allowed(on, root, "beta"))
        self.assertFalse(rd.program_import_allowed({}, root, "alpha"))  # flag also required
        (root / "deployments/program-graph-authorizations.json").write_text(
            json.dumps({"programs": [{"slug": "alpha", "authorized_by": "o", "authorized_at": "d"}]}))
        with self.assertRaises(ValueError):  # retention terms are mandatory
            rd.authorizations(root)
        ro, rw = rd.program_acl("alpha", "h1", "h2")
        self.assertIn("~bb_approved_shared ~bb_program_alpha", ro)
        self.assertNotIn("bb_approved_shared", rw)
        self.assertNotIn("+graph.query", ro)


class RetentionTests(unittest.TestCase):
    def test_purge_reasons(self):
        import pathlib, tempfile, time
        root = pathlib.Path(tempfile.mkdtemp())
        (root / "deployments").mkdir()
        (root / "programs/alpha/recon").mkdir(parents=True)
        (root / "programs/alpha/recon/GRAPH.graphify.json").write_text("{}")
        auth = root / "deployments/program-graph-authorizations.json"
        marker = root / "program-alpha.sha256"
        marker.write_text("x")
        now = time.time()
        self.assertEqual(rd.purge_reason(root, "alpha", root, now), "authorization revoked")
        auth.write_text(json.dumps({"programs": [{"slug": "alpha", "authorized_by": "o", "authorized_at": "d", "retention_days": 1}]}))
        self.assertIsNone(rd.purge_reason(root, "alpha", root, now))
        self.assertEqual(rd.purge_reason(root, "alpha", root, now + 2 * 86400), "retention lapsed without a fresh sync")
        (root / "programs/alpha/recon/GRAPH.graphify.json").unlink()
        self.assertEqual(rd.purge_reason(root, "alpha", root, now), "artifact missing")


class ReviewWorkflowTests(unittest.TestCase):
    def setUp(self):
        import pathlib, subprocess, tempfile
        self.root = pathlib.Path(tempfile.mkdtemp())
        run = lambda *a: subprocess.check_output(a, cwd=self.root).decode().strip()
        run("git", "init", "-q")
        run("git", "config", "user.email", "t@example.invalid")
        run("git", "config", "user.name", "t")
        (self.root / "docs").mkdir()
        (self.root / "docs/ok.md").write_text("# ok\n")
        (self.root / "docs/leak.md").write_text("api_key = abcdef123456789\n")
        (self.root / "memory/raw").mkdir(parents=True)
        (self.root / "memory/raw/x.md").write_text("# raw\n")
        run("git", "add", "-A")
        run("git", "commit", "-qm", "x")
        self.cfg = {"graph": "bb_reference_discovery", "commit": run("git", "rev-parse", "HEAD"), "prefixes": [],
                    "approvals": []}
        (self.root / "deployments").mkdir()
        self.artifact = {"nodes": [node(f"n{i}", p) for i, p in enumerate(
            ["docs/ok.md", "docs/leak.md", "memory/raw/x.md"])], "links": []}

    def test_approval_gate(self):
        rd.approve(self.root, self.cfg, self.artifact, ["docs/ok.md"], "tester", "2026-01-01")
        self.assertEqual([a["path"] for a in self.cfg["approvals"]], ["docs/ok.md"])
        for path in ("docs/leak.md", "memory/raw/x.md", "docs/missing.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                rd.approve(self.root, self.cfg, self.artifact, [path], "tester", "2026-01-01")

    def test_changed_reviewed_blob_needs_reapproval(self):
        rd.approve(self.root, self.cfg, self.artifact, ["docs/ok.md"], "tester", "2026-01-01")
        approved, drifted = rd.approved_files(self.root, self.cfg)
        self.assertEqual(list(approved), ["docs/ok.md"])
        (self.root / "docs/ok.md").write_text("# changed\n")
        approved, drifted = rd.approved_files(self.root, self.cfg)
        self.assertEqual((approved, drifted), ({}, ["docs/ok.md"]))

    def test_status_verdicts(self):
        report = {"generation": "g1", "artifact_sha256": "a", "approved_paths": []}
        self.assertEqual(rd.status(self.root, self.cfg, report, [], None, 0)["state"], "unpublished")
        self.assertEqual(rd.status(self.root, self.cfg, report, [], ["g1", "c", "a"], 0)["state"], "current")
        verdict = rd.status(self.root, self.cfg, report, ["p.md"], ["g0", "c", "b"], 0)
        self.assertEqual(verdict["state"], "stale")
        self.assertEqual(len(verdict["reasons"]), 3)

    def test_policy_denies_prefixes(self):
        self.assertTrue(rd.denied("memory/kb/payloadsallthethings/a.md"))
        self.assertTrue(rd.denied("programs/x/recon/a.md"))
        self.assertFalse(rd.denied("documentations/system/a.md"))


if __name__ == "__main__":
    unittest.main()
