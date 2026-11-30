"""Approved knowledge is traversable from program entities: bounded, evidence-backed, provenance-labelled, never stored."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import create_app, db
from app.models import Program, TargetEntity
from app.services import knowledge_neighborhood as hood, knowledge_overlay as overlay, recon_graph as rg, semantic_graph as sg

MANIFEST = [
    {"id": "ref-a", "path": "reference/x/a.md", "attribution": "collection x", "concepts": ["reference:x", "vulnerability:xss", "technology:wordpress"]},
    {"id": "ref-b", "path": "reference/x/b.md", "attribution": "collection y", "concepts": ["vulnerability:xss"]},
    {"id": "gr-1", "path": "builder/gr-1.md", "attribution": "skill", "concepts": ["skill:xss-skill", "vulnerability:xss"]},
    {"id": "knowledge-taxonomy", "path": "taxonomy/t.md", "attribution": "taxonomy",
     "concepts": ["vulnerability:xss", "cwe:cwe-79", "owasp:a03-2021", "technology:wordpress", "technology:empty"],
     "relations": [["vulnerability:xss", "CLASSIFIED_AS", "cwe:cwe-79"], ["vulnerability:xss", "CLASSIFIED_AS", "owasp:a03-2021"]],
     "entities": {"vulnerability:xss": {"label": "Cross-site scripting", "type": "Vulnerability"}, "cwe:cwe-79": {"label": "CWE-79", "type": "Weakness"},
                  "technology:wordpress": {"label": "WordPress", "type": "Technology"}, "technology:empty": {"label": "Empty", "type": "Technology"}}},
]


def manifest_file(extra=()):
    path = Path(tempfile.mkdtemp()) / "approved-manifest.json"
    path.write_text(json.dumps(MANIFEST + list(extra)))
    return path


class NeighbourhoodTests(unittest.TestCase):
    def test_counts_exclude_the_taxonomy_and_reach_documents_through_typed_relations(self):
        index = hood.load(manifest_file())
        self.assertEqual(index["technology:wordpress"]["documents"], 1)       # the taxonomy is vocabulary, not knowledge
        self.assertEqual(index["technology:empty"]["documents"], 0)
        cwe = index["cwe:cwe-79"]
        self.assertEqual(cwe["documents"], 3)                                  # a CWE reaches the documents of its class
        self.assertEqual([(r["id"], r["direction"]) for r in cwe["related"]], [("vulnerability:xss", "in")])
        self.assertEqual(len(cwe["related"][0]["docs"]), hood.MAX_RELATED_DOCS)
        self.assertEqual(index["vulnerability:xss"]["name"], "Cross-site scripting")
        self.assertEqual(hood.load(Path("/nonexistent/manifest.json")), {})

    def test_every_list_is_bounded(self):
        extra = [{"id": f"d{i}", "path": f"p/{i}.md", "attribution": "a", "concepts": ["vulnerability:xss"]} for i in range(30)]
        extra.append({"id": "knowledge-taxonomy", "path": "t.md", "attribution": "t", "concepts": ["vulnerability:xss"] + [f"cwe:c{i}" for i in range(20)],
                      "relations": [["vulnerability:xss", "CLASSIFIED_AS", f"cwe:c{i}"] for i in range(20)]})
        info = hood.load(manifest_file(extra))["vulnerability:xss"]
        self.assertLessEqual(len(info["docs"]), hood.MAX_DOCS)
        self.assertLessEqual(len(info["related"]), hood.MAX_RELATED)
        self.assertEqual(info["documents"], 33)                                # the count is honest even when the list is capped


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.index = hood.load(manifest_file())

    def entity(self, kind, label, **meta):
        return {"ref": f"{kind}:{label.lower()}", "kind": kind, "label": label, "metadata": meta}

    def test_provenance_classes_and_evidence_only_linking(self):
        nodes, edges = overlay.expand([
            self.entity("tech", "WordPress"), self.entity("tech", "Empty"), self.entity("tech", "UnknownThing"),
            self.entity("finding", "Reflected XSS", cwe="CWE-79"), self.entity("cve", "CVE-1", cwe="CWE-79"),
            self.entity("endpoint", "GET a.test/x?q=1&page=2", )], self.index)
        by = {(e["source_ref"], e["predicate"]): e for e in edges}
        self.assertEqual(by[("tech:wordpress", "REFERENCES_CONCEPT")]["derivation"], "inferred")
        self.assertEqual(by[("tech:wordpress", "REFERENCES_CONCEPT")]["review_status"], "needs_review")
        self.assertEqual(by[("finding:reflected xss", "REFERENCES_CONCEPT")]["derivation"], "human")
        self.assertEqual(by[("cve:cve-1", "REFERENCES_CONCEPT")]["derivation"], "observed")
        suggest = by[("endpoint:get a.test/x?q=1&page=2", "SUGGESTS_TESTING")]
        self.assertEqual((suggest["derivation"], suggest["props"]["param"]), ("inferred", "q"))   # `page` is not a suggestion
        self.assertNotIn("tech:empty", {e["source_ref"] for e in edges})       # no approved document behind it: no link
        self.assertNotIn("tech:unknownthing", {e["source_ref"] for e in edges})
        self.assertTrue(all(n["metadata"]["virtual"] for n in nodes))
        self.assertTrue(all(e["props"]["virtual"] for e in edges))
        chain = {(e["source_ref"], e["predicate"], e["target_ref"]) for e in edges}
        self.assertIn(("concept:cwe:cwe-79", "DOCUMENTED_BY", "knowledge_doc:ref-a"), chain)           # through the class: finding -> CWE -> class -> docs
        self.assertIn(("concept:vulnerability:xss", "CLASSIFIED_AS", "concept:cwe:cwe-79"), chain)
        self.assertFalse([n for n in nodes if n["kind"] == "finding"])         # inference never creates a finding

    def test_node_budget_holds(self):
        extra = [{"id": f"d{i}", "path": f"p/{i}.md", "attribution": "a", "concepts": [f"technology:t{i}"]} for i in range(120)]
        index = hood.load(manifest_file(extra))
        nodes, _ = overlay.expand([self.entity("tech", "WordPress")] + [self.entity("tech", f"t{i}") for i in range(120)], index)
        self.assertLessEqual(len(nodes), overlay.MAX_NODES + overlay.MAX_CONCEPTS)


class HuntGraphIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app = create_app(SimpleNamespace(TESTING=True, SECRET_KEY="k" * 40, SQLALCHEMY_DATABASE_URI=f"sqlite:///{temp.name}/t.db",
                                              UPLOAD_FOLDER=temp.name, PROGRAMS_ROOT=temp.name, WORKSPACE_SYNC_ASYNC=False, DEV_KEY="d"))
        self.manifest = manifest_file()

    def test_query_graph_continues_into_knowledge_and_back(self):
        with self.app.app_context(), patch.object(hood, "_manifest_path", return_value=self.manifest):
            overlay._load.cache_clear()
            program = Program(name="P", workspace_slug="p")
            db.session.add(program)
            db.session.flush()
            for kind, key, label, meta in (("tech", "wordpress", "WordPress", {}), ("finding", "9", "Reflected XSS", {"cwe": "CWE-79"})):
                entity = TargetEntity(program_id=program.id, kind=kind, canonical_key=key, label=label)
                entity.details = meta
                db.session.add(entity)
            db.session.commit()
            result = rg.query_graph(program.id, ref="tech:wordpress", depth=1, direction="both")
            self.assertEqual(result["knowledge"]["source"], "bb_approved_shared")
            self.assertIn("tech:wordpress -[REFERENCES_CONCEPT inferred/needs_review]-> concept:technology:wordpress", result["text"])
            plain = rg.query_graph(program.id, ref="tech:wordpress", depth=1, direction="both", knowledge=False)
            self.assertNotIn("knowledge", plain)
            back = rg.query_graph(program.id, ref="concept:technology:wordpress")
            self.assertIn("tech:wordpress", [n["ref"] for n in back["nodes"]])
            self.assertEqual(rg.query_graph(program.id, ref="concept:nope:nothing")["nodes"], [])
            self.assertEqual(db.session.scalar(db.select(db.func.count()).select_from(TargetEntity)), 2)   # nothing was stored


class MaterialisationTests(unittest.TestCase):
    def test_semantic_layer_materialises_a_bounded_neighbourhood_with_provenance(self):
        from tests.test_semantic_graph import fixture
        index = hood.load(manifest_file())
        path = Path(tempfile.mkdtemp()) / "a.json"
        findings = [{"id": 5, "title": "Reflected XSS", "severity": "high", "status": "open", "cwe": "79", "target": "https://api.demo.gov/x"}]
        path.write_text(json.dumps(fixture()))
        sem, insight, report = sg.derive(path, findings=findings, scope="demo", shared_concepts=index)
        edges = sem["edges"]
        self.assertIn(("shareddoc:ref-a", "ABOUT", "shared:vulnerability:xss"), edges)
        self.assertEqual(edges[("shareddoc:ref-a", "ABOUT", "shared:vulnerability:xss")]["assertion"], "structural")
        relates = edges[("shared:vulnerability:xss", "RELATES", "shared:cwe:cwe-79")]
        self.assertEqual((relates["assertion"], relates["kind"]), ("human", "CLASSIFIED_AS"))
        self.assertIn(("finding:5", "REFERENCES_SHARED", "shared:cwe:cwe-79"), edges)   # finding -> CWE -> class -> documents
        doc = sem["nodes"]["shareddoc:ref-a"]["props"]
        self.assertEqual((doc["shared_graph"], doc["path"], doc["materialized"]), ("bb_approved_shared", "reference/x/a.md", True))
        self.assertNotIn("text", doc)                                                   # pointers only, never content
        self.assertEqual([n for n in sem["nodes"] if n.startswith("finding:")], ["finding:5"])
        self.assertIn("hub:knowledge", insight["nodes"])
        with patch.object(sg, "MATERIALISED", 2):
            small, _, _ = sg.derive(path, findings=findings, scope="demo", shared_concepts=index)
            self.assertLessEqual(sum(1 for k in small["nodes"] if k.startswith("shareddoc:")), 2)


if __name__ == "__main__":
    unittest.main()
