import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.services import semantic_graph as sg

P = "recon:demo"


def n(kind, label, **m):
    return {"id": f"{P}:{kind}:{label}", "label": label, "recon_kind": kind, "source_file": "programs/demo/recon/G.jsonl",
            **{f"m_{k}": v for k, v in m.items()}}


def e(a, rel, b):
    return {"source": a, "target": b, "relation": rel, "confidence": "EXTRACTED"}


def fixture():
    nodes = [
        n("program", "demo"), n("host", "demo.gov", tier="hot", live="True"), n("host", "api.demo.gov", tier="warm"),
        n("host", "dev.demo.gov"), n("ip", "1.2.3.4"), n("port", "api.demo.gov:443"), n("tech", "apache:2.4.6"),
        n("tech", "apache"), n("cve", "CVE-2017-9788", severity="HIGH"),
        n("observation", "7", status="open", priority="hot", producer="cve_match", summary="Version-matched CVE",
          rationale="apache 2.4.6 · CVSS 9.1 (CRITICAL) · https://nvd.nist.gov/vuln/detail/CVE-2017-9788"),
        n("source_artifact", "dns/resolved.txt", source_path="recon/dns/resolved.txt"), n("pipeline_job", "11", stage="katana"),
        n("recon_entry", "5", category="subdomain", value="api.demo.gov", recon_source="subfinder"),
        n("endpoint", "GET api.demo.gov/u/12?redirect=/x&token=SECRETVALUE12345&id=1", discovered_by="pipeline:run1:katana"),
        n("endpoint", "GET api.demo.gov/u/12?redirect=/y", discovered_by="pipeline:run1:katana"),
        n("endpoint", "GET api.demo.gov/login", discovered_by="pipeline:run1:katana"),
    ]
    h, ep = lambda x: f"{P}:host:{x}", lambda x: f"{P}:endpoint:{x}"
    eps = [x["id"] for x in nodes if x["recon_kind"] == "endpoint"]
    links = [e(f"{P}:program:demo", "contains", h("demo.gov")), e(h("demo.gov"), "contains", h("api.demo.gov")),
             e(h("demo.gov"), "contains", h("dev.demo.gov")), e(h("api.demo.gov"), "resolves_to", f"{P}:ip:1.2.3.4"),
             e(h("api.demo.gov"), "exposes", f"{P}:port:api.demo.gov:443"), e(h("api.demo.gov"), "runs", f"{P}:tech:apache:2.4.6"),
             e(h("api.demo.gov"), "has_observation", f"{P}:observation:7"), e(f"{P}:observation:7", "references", f"{P}:cve:CVE-2017-9788"),
             e(h("api.demo.gov"), "affected_by", f"{P}:cve:CVE-2017-9788"),
             e(f"{P}:source_artifact:dns/resolved.txt", "supports", h("api.demo.gov")),
             e(f"{P}:recon_entry:5", "identifies", h("api.demo.gov"))]
    for x in eps:
        links += [e(h("api.demo.gov"), "serves", x), e(f"{P}:pipeline_job:11", "produced", x)]
    links.append(e(f"{P}:collection:zzz", "organizes", h("api.demo.gov")))  # unknown endpoint: ignored
    return {"directed": True, "nodes": nodes, "links": links}


class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "g.json"
        self.path.write_text(json.dumps(fixture()))

    def derive(self, findings=()):
        return sg.derive(self.path, findings)

    def test_entity_classes_and_asset_roles(self):
        sem, _, report = self.derive()
        c = report["classes"]
        self.assertEqual((c["Domain"], c["Subdomain"], c["IP"], c["Service"], c["Technology"], c["Vulnerability"]),
                         (1, 2, 1, 1, 2, 1))
        self.assertEqual(c["Observation"], 1)
        self.assertNotIn("Finding", c)  # nothing invented from recon observations
        self.assertTrue(sem["nodes"]["host:demo.gov"]["props"]["asset"])
        self.assertEqual(sem["nodes"]["service:api.demo.gov:443"]["props"]["service"], "https")

    def test_endpoint_dedupe_parameters_and_scrubbing(self):
        sem, _, report = self.derive()
        ep = sem["nodes"]["endpoint:GET api.demo.gov/u/12"]["props"]
        self.assertEqual((ep["evidence_count"], ep["param_count"]), (2, 3))
        self.assertEqual(ep["discovered_by"], ["katana"])
        self.assertEqual(sem["nodes"]["param:redirect"]["props"]["tags"], ["redirect"])
        self.assertEqual(sem["nodes"]["param:token"]["props"]["tags"], ["credential-like"])
        self.assertIn(("endpoint:GET api.demo.gov/u/12", "HAS_PARAMETER", "param:redirect"), sem["edges"])
        self.assertNotIn("SECRETVALUE", json.dumps(sem["nodes"], default=str))

    def test_evidence_preserved_and_drill_down(self):
        sem, _, _ = self.derive()
        self.assertEqual(sem["nodes"]["host:api.demo.gov"]["props"]["raw_id"], f"{P}:host:api.demo.gov")
        edge = sem["edges"][("host:api.demo.gov", "HAS_ENDPOINT", "endpoint:GET api.demo.gov/u/12")]
        self.assertEqual((edge["evidence_count"], edge["confidence"], edge["raw_relations"]), (2, "EXTRACTED", {"serves"}))
        self.assertIn(("host:api.demo.gov", "EVIDENCED_BY", "src:tool:subfinder"), sem["edges"])
        self.assertIn(("host:api.demo.gov", "EVIDENCED_BY", "src:artifact:dns/resolved.txt"), sem["edges"])
        discovered = sem["edges"][("src:job:11", "DISCOVERED", "host:api.demo.gov")]
        self.assertEqual(discovered["evidence_count"], 3)  # aggregated over the job's endpoints

    def test_vulnerability_severity_and_product_match(self):
        sem, _, _ = self.derive()
        vuln = sem["nodes"]["vuln:CVE-2017-9788"]["props"]
        self.assertEqual((vuln["severity"], vuln["validated"]), ("CRITICAL", False))
        match = sem["edges"][("vuln:CVE-2017-9788", "MATCHED_PRODUCT", "tech:apache:2.4.6")]
        self.assertEqual((match["basis"], match["confidence"]), ("product+version", "INFERRED"))
        self.assertEqual(sem["nodes"]["obs:7"]["props"]["name"], "CVE-2017-9788 on apache 2.4.6")

    def test_findings_come_only_from_sqlite(self):
        db = self.dir / "t.db"
        con = sqlite3.connect(db)
        con.execute("create table programs (id integer, workspace_slug text)")
        con.execute("create table findings (id integer, program_id integer, title text, target text, severity text, status text, cwe text, cvss real, confidence text, description text)")
        con.execute("insert into programs values (1,'demo'),(2,'other')")
        con.execute("insert into findings values (1,1,'IDOR on API','api.demo.gov','HIGH','VALIDATED','CWE-639',7.5,'high','secret details')")
        con.execute("insert into findings values (2,2,'Other program','x.example','LOW','NEW',NULL,NULL,NULL,'x')")
        con.commit(); con.close()
        findings = sg.sqlite_findings(db, "demo")
        self.assertEqual([f["id"] for f in findings], [1])
        self.assertNotIn("description", findings[0])
        sem, insight, report = self.derive(findings)
        self.assertEqual(report["classes"]["Finding"], 1)
        self.assertIn(("finding:1", "AFFECTS", "host:api.demo.gov"), sem["edges"])
        self.assertEqual(sg.sqlite_findings(self.dir / "missing.db", "demo"), [])

    def test_insight_map_and_determinism(self):
        sem, insight, report = self.derive()
        hubs = {v["props"]["name"]: v["props"]["count"] for v in insight["nodes"].values() if v["labels"] == ["Hub"]}
        self.assertEqual((hubs["SUBDOMAINS"], hubs["TECH STACK"], hubs["PARAMETERS"], hubs["ENDPOINTS"], hubs["FINDINGS"]), (3, 2, 3, 2, 0))
        self.assertEqual(hubs["CRITICAL CANDIDATES"], 1)
        self.assertIn(("hub:critical", "INCLUDES", "vuln:CVE-2017-9788"), insight["edges"])
        self.assertEqual(insight["edges"][("hub:subdomains", "HAS_ENDPOINT", "hub:endpoints")]["count"], 2)
        self.assertEqual(report["generation"], self.derive()[2]["generation"])




class EndpointParsingTests(unittest.TestCase):
    def test_malformed_urls_never_abort_derivation(self):
        for label in ("GET http://[bad/x?a=1", "GET host.example/p?q=%zz&token=1", "POST [::1/api", "GET ", "weird",
                      "GET user:pw@host.example:8080/a#frag", "GET host.example/" + "a/" * 500):
            with self.subTest(label=label):
                method, host, path, params = sg._ep_key(label)
                self.assertTrue(path.startswith("/"))
                self.assertIsInstance(params, list)
        self.assertEqual(sg._ep_key("GET user:pw@host.example:8080/a?x=1#f")[1:], ("host.example", "/a", ["x"]))


class AlignmentIdentityTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def run_derive(self, art, **kw):
        path = self.dir / "a.json"
        path.write_text(json.dumps(art))
        return sg.derive(path, **kw)

    def test_hunt_graph_facts_carried_and_rejected_dropped(self):
        art = fixture()
        for l in art["links"]:
            if l["relation"] == "runs":
                l.update(confidence_score=0.8, m_assertion="observed", m_review_status="supported")
            if l["relation"] == "affected_by":
                l.update(confidence_score=0.5, m_assertion="inferred", m_review_status="needs_review")
            if l["relation"] == "resolves_to":
                l.update(m_review_status="rejected_by_human")
        sem, _, report = self.run_derive(art)
        runs = sem["edges"][("host:api.demo.gov", "RUNS", "tech:apache:2.4.6")]
        self.assertEqual((runs["confidence_score"], runs["assertion"], runs["review_status"]), (0.8, "observed", "supported"))
        affected = sem["edges"][("host:api.demo.gov", "AFFECTED_BY", "vuln:CVE-2017-9788")]
        self.assertEqual((affected["assertion"], affected["review_status"]), ("inferred", "needs_review"))
        self.assertNotIn(("host:api.demo.gov", "RESOLVES_TO", "ip:1.2.3.4"), sem["edges"])  # rejected by a human
        self.assertEqual(report["rejected_links"], 1)
        self.assertGreaterEqual(report["quality"]["review_needs_review"], 1)
        self.assertEqual(sem["nodes"]["host:api.demo.gov"]["props"]["hunt_class"], "host")
        self.assertEqual(sem["nodes"]["tech:apache:2.4.6"]["props"]["hunt_class"], "signal")

    def test_identity_is_stable_scoped_and_normalized(self):
        art = fixture()
        art["nodes"].append(n("ip", "2001:DB8:0:0:0:0:0:1"))
        a, _, _ = self.run_derive(art, scope="alpha")
        b, _, _ = self.run_derive(art, scope="alpha")
        c, _, _ = self.run_derive(art, scope="beta")
        uid = lambda sem: sem["nodes"]["host:api.demo.gov"]["props"]["uid"]
        self.assertEqual(uid(a), uid(b))
        self.assertNotEqual(uid(a), uid(c))  # same entity, different program scope
        self.assertIn("ip:2001:db8::1", a["nodes"])  # one canonical form per IP

    def test_experience_pointers_and_shared_stubs(self):
        mem = self.dir / "memory"
        (mem / "technologies/apache").mkdir(parents=True)
        (mem / "technologies/apache/notes.md").write_text("secret experience body")
        (mem / "programs/demo").mkdir(parents=True)
        (mem / "programs/demo/lessons.md").write_text("private lesson body")
        art = fixture()
        art["nodes"][1]["shared_concepts"] = ["governance:scope", "not:approved"]
        sem, _, report = self.run_derive(art, scope="demo", shared_concepts={"governance:scope"}, memory_root=mem)
        self.assertIn(("tech:apache", "HAS_EXPERIENCE", "exp:technology:apache"), sem["edges"])
        self.assertIn(("program:demo", "HAS_MEMORY", "exp:program:demo/lessons.md"), sem["edges"])
        self.assertIn(("host:demo.gov", "REFERENCES_SHARED", "shared:governance:scope"), sem["edges"])
        self.assertNotIn("shared:not:approved", sem["nodes"])  # only canonical approved concepts become stubs
        blob = json.dumps(sem["nodes"], default=str)
        self.assertNotIn("experience body", blob)
        self.assertNotIn("lesson body", blob)  # pointers only, never content
        self.assertEqual(report["classes"]["ExperienceRef"], 2)
        self.assertNotEqual(sg.memory_digest(mem, "demo"), sg.memory_digest(None, "demo"))

    def test_program_entities_reference_approved_shared_concepts_by_canonical_identity(self):
        info = {"technology:apache-http": {"name": "Apache HTTP Server", "kind": "Technology", "documents": 3, "top": ["a.md"]},
                "vulnerability:open-redirect": {"name": "Open redirect", "kind": "Vulnerability", "documents": 2, "top": []},
                "vulnerability:insecure-direct-object-references": {"name": "IDOR", "kind": "Vulnerability", "documents": 1, "top": []},
                "cwe:cwe-79": {"name": "CWE-79", "kind": "Weakness", "documents": 2, "top": []}, "technology:nginx": {}, "technology:java": {"name": "Java", "documents": 0, "top": []}}
        findings = [{"id": 5, "title": "Reflected XSS", "severity": "high", "status": "open", "cwe": "79", "target": "https://api.demo.gov/x"}]
        sem, _, _ = self.run_derive(fixture(), findings=findings, scope="demo", shared_concepts=info)
        edges = sem["edges"]
        tech = edges[("tech:apache", "REFERENCES_SHARED", "shared:technology:apache-http")]
        self.assertEqual((tech["assertion"], tech["review_status"]), ("inferred", "needs_review"))  # a name match stays reviewable
        suggest = [k for k in edges if k[1] == "SUGGESTS_TESTING"]
        self.assertTrue(any(k[2] == "shared:vulnerability:open-redirect" and k[0].startswith("param:") for k in suggest))
        self.assertTrue(all(edges[k]["assertion"] == "inferred" and edges[k]["review_status"] == "needs_review" for k in suggest))
        cwe = edges[("finding:5", "REFERENCES_SHARED", "shared:cwe:cwe-79")]
        self.assertEqual((cwe["assertion"], cwe["review_status"]), ("human", "supported"))  # data on a reviewed record, not a guess
        stub = sem["nodes"]["shared:technology:apache-http"]["props"]
        self.assertEqual((stub["shared_graph"], stub["documents"], stub["top_documents"]), ("bb_approved_shared", 3, ["a.md"]))
        self.assertIn("technology:apache-http", stub["browse"])
        self.assertNotIn("shared:technology:nginx", sem["nodes"])  # no program entity is nginx
        self.assertNotIn("shared:technology:java", sem["nodes"])  # a concept with no approved document behind it is never linked
        self.assertEqual([n for n in sem["nodes"] if n.startswith("finding:")], ["finding:5"])  # inference never creates findings
        quiet, _, _ = self.run_derive(fixture(), findings=findings, scope="demo", shared_concepts={})
        self.assertFalse([e for e in quiet["edges"] if e[1] in {"REFERENCES_SHARED", "SUGGESTS_TESTING"}])

    def test_content_hash_sees_property_only_changes(self):
        sem, _, _ = self.run_derive(fixture())
        first = sg._content_hash(sem["nodes"], sem["edges"])
        sem["nodes"]["host:demo.gov"]["props"]["tier"] = "cold"
        self.assertNotEqual(first, sg._content_hash(sem["nodes"], sem["edges"]))


if __name__ == "__main__":
    unittest.main()
