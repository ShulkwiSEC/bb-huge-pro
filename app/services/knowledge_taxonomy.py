"""The reviewed vocabulary that gives shared knowledge its canonical identities (deployments/knowledge-taxonomy.json).

Reference collections, skills and program entities all resolve names through here, so `ssrf`, `server-side-request-forgery` and
an `?url=` parameter end up at the same `vulnerability:server-side-request-forgery` concept.
"""

import functools
import json
import re
from pathlib import Path

from .knowledge_identity import concept_id

TAXONOMY_ID = "knowledge-taxonomy"   # vocabulary and standards, not knowledge about a concept: excluded from document counts
PATH = Path(__file__).resolve().parents[2] / "deployments" / "knowledge-taxonomy.json"


@functools.lru_cache(maxsize=1)
def taxonomy():
    return json.loads(PATH.read_text())


def _norm(text):
    return re.sub(r"[^a-z0-9.+#]+", "-", str(text).casefold()).strip("-")


@functools.lru_cache(maxsize=1)
def _aliases(section):
    table = {}
    for key, entry in taxonomy()[section].items():
        for alias in [key, *entry.get("aliases", [])]:
            table.setdefault(_norm(alias), key)
    return table


def resolve(section, text):
    """Exact alias lookup (a frontmatter value, a product name). `wordpress:7.1.5` resolves by its product part."""
    value = _norm(str(text).split(":")[0] if section == "technologies" else text)
    return _aliases(section).get(value)


def find(section, text, limit=3):
    """Aliases that appear as whole words in a title or name ('SSRF advanced exploitation' -> the SSRF class)."""
    words = [w for w in re.split(r"[^a-z0-9.+#]+", str(text).casefold()) if w]
    found = []
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            key = _aliases(section).get("-".join(words[i:i + size]))
            if key and key not in found:
                found.append(key)
    return found[:limit]


def class_concept(key):
    return concept_id("vulnerability", key)


def tech_concept(key):
    return concept_id("technology", key)


def cwe_concept(cwe):
    value = str(cwe).strip()
    return concept_id("cwe", f"CWE-{value}" if value.isdigit() else value.upper())


def classes_for_parameter(tag, name):
    """Classes a parameter suggests: the semantic layer's heuristic tag, confirmed by a stricter exact-name rule."""
    entry = taxonomy().get("parameter_tags", {}).get(tag)
    if entry and re.fullmatch(entry["confirm"], str(name), re.I):
        return entry["classes"]
    return []


def taxonomy_document():
    """The taxonomy as one reviewed document: classes, aliases, standards and typed CLASSIFIED_AS relations."""
    data = taxonomy()
    concepts, relations, entities, lines = [], [], {}, ["# Knowledge taxonomy", "",
                                                         "Canonical vulnerability classes, the standards they are classified under, and the technologies the reference collections cover.", ""]
    for key, entry in data["classes"].items():
        cid = class_concept(key)
        entities[cid] = {"label": entry["label"], "type": "Vulnerability"}
        concepts.append(cid)
        standards = []
        for cwe in entry.get("cwe", []):
            target = cwe_concept(cwe)
            entities[target] = {"label": cwe, "type": "Weakness"}
            concepts.append(target)
            relations.append([cid, "CLASSIFIED_AS", target])
            standards.append(cwe)
        for item in entry.get("owasp", []):
            target = concept_id("owasp", item)
            entities[target] = {"label": f"OWASP Top 10 {item}", "type": "Standard"}
            concepts.append(target)
            relations.append([cid, "CLASSIFIED_AS", target])
            standards.append(f"OWASP {item}")
        lines.append(f"- {entry['label']} ({cid}): {', '.join(standards) or 'no standard mapped'}; aliases {', '.join(entry.get('aliases', []))}")
    lines += ["", "Technologies:"]
    for key, entry in data["technologies"].items():
        cid = tech_concept(key)
        entities[cid] = {"label": entry["label"], "type": "Technology"}
        concepts.append(cid)
        lines.append(f"- {entry['label']} ({cid}): aliases {', '.join(entry.get('aliases', []))}")
    concepts = sorted(set(concepts))
    return {"id": TAXONOMY_ID, "path": "taxonomy/knowledge-taxonomy.md", "concepts": concepts,
            "relations": [list(r) for r in sorted(set(map(tuple, relations)))], "entities": dict(sorted(entities.items())),
            "attribution": f"BB-HUGE reviewed taxonomy deployments/knowledge-taxonomy.json v{data['version']}",
            "text": "\n".join(lines) + "\n"}
