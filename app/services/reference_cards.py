"""Reference cards: small, source-attributed pointers into knowledge that already lives in the repository.

A card holds a title, license, original URL, repository path, a short summary and a section outline with line numbers, plus
canonical concepts. The library itself stays stored once (memory/kb, .opencode/skills); the shared graph gets one navigable,
attributed entry per document instead of a second copy.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from .knowledge_identity import concept_id, slug
from .knowledge_taxonomy import class_concept, find, resolve, tech_concept

SUMMARY_CHARS = 300
OUTLINE_ITEMS = 14


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return {}, text
    meta = {k: v.strip().strip("'\"") for k, v in re.findall(r"^([A-Za-z_]+):\s*(.*)$", match.group(1), re.M)}
    return meta, text[match.end():]


def outline(text):
    """Headings with their line numbers in the original file (frontmatter included), so a reader can jump straight there."""
    items, fenced = [], False
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("```"):
            fenced = not fenced
        match = re.match(r"(#{1,3})\s+(.+?)\s*#*$", line)
        if match and not fenced and len(items) < OUTLINE_ITEMS:
            items.append(f"{match.group(2)[:90]} (L{number})")
    return items


def summary(body):
    for block in re.split(r"\n\s*\n", re.sub(r"```.*?```", "", body, flags=re.S)):
        text = " ".join(line.lstrip("> ").strip() for line in block.splitlines() if not line.lstrip().startswith(("#", "|", "![", "- [", "* [")))
        text = re.sub(r"\s+", " ", re.sub(r"[*_`]", "", text)).strip()
        if len(text) > 40:
            return text[:SUMMARY_CHARS]
    return ""


def concepts_for(vuln_class, *names):
    """Canonical concepts for a document: its class (frontmatter first, then title and path words) and the technologies named."""
    found, haystack = [], " ".join(str(n) for n in names if n)
    keys = [resolve("classes", vuln_class)] if vuln_class else []
    keys = [k for k in keys if k] or find("classes", haystack, 2)
    found += [class_concept(k) for k in keys]
    found += [tech_concept(k) for k in find("technologies", haystack, 3)]
    return [c for c in dict.fromkeys(found) if c]


def card_text(title, provenance, summary_text, items, classes):
    lines = [f"# {title}", "", provenance]
    if classes:
        lines.append(f"Covers: {', '.join(classes)}")
    if summary_text:
        lines += ["", summary_text]
    if items:
        lines += ["", "Sections: " + "; ".join(items)]
    return "\n".join(lines) + "\n"


def collection_cards(root, manifest_path):
    """Cards for every file of the approved reference collections, read from the pinned Git commit."""
    approval = json.loads(Path(manifest_path).read_text())
    commit = approval["commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Reference collections must be pinned to an exact Git commit")
    cards = []
    for collection in approval["collections"]:
        base = collection["root"]
        if not re.fullmatch(r"memory/kb/[a-z0-9._-]+", base):
            raise ValueError("Reference collections live under memory/kb")
        listing = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", commit, base], cwd=root, text=True).splitlines()
        for path in sorted(p for p in listing if p.endswith(".md")):
            text = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=root, text=True, errors="replace")
            meta, body = frontmatter(text)
            title = next((m.group(1).strip() for m in re.finditer(r"^#\s+(.+)$", body, re.M)), Path(path).stem)
            name = collection["name"]
            origin = meta.get("source_path") or path
            concepts = concepts_for(meta.get("vuln_class"), title, origin)
            ref = concept_id("reference", name)
            card_concepts = [ref, *concepts]
            license_name = meta.get("license") or collection.get("license", "unknown")
            provenance = f"Collection {name} ({license_name}). Original: {meta.get('source_url', '')} {origin}. Repository: {path}"
            classes = [c.split(":", 1)[1] for c in concepts]
            digest = hashlib.sha1(path.encode()).hexdigest()[:8]
            doc_id = f"ref-{slug(name, 14)}-{digest}-{slug(Path(path).stem, 50)}"[:95].rstrip("-._")
            cards.append({
                "id": doc_id, "path": f"reference/{name}/{doc_id}.md", "concepts": sorted(set(card_concepts)),
                "entities": {ref: {"label": name, "type": "Reference"}},
                "attribution": f"{name} {meta.get('source_url', '')} {origin} @{commit[:12]} license {license_name}"[:240],
                "text": card_text(title, provenance, summary(body), outline(text), classes),
            })
    return cards


def skill_card(root, name, description_hint=""):
    """A card for one skill; the original SKILL.md stays where it is and is read in bounded slices."""
    path = Path(root) / ".opencode" / "skills" / name / "SKILL.md"
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,80}", name) or not path.is_file():
        return None
    text = path.read_text(errors="replace")
    meta, body = frontmatter(text)
    description = re.sub(r"\s+", " ", meta.get("description") or description_hint or summary(body))[:400]
    concepts = [concept_id("skill", name), *concepts_for(None, name, description)]
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    return {
        "concepts": [c for c in dict.fromkeys(concepts) if c], "entities": {concept_id("skill", name): {"label": name, "type": "Skill"}},
        "attribution": f"BB-HUGE skill library .opencode/skills/{name}/SKILL.md sha256:{digest}",
        "text": card_text(f"Skill {name}", f"Original: .opencode/skills/{name}/SKILL.md (read it in sections with bb knowledge read {name} --line N)",
                          description, outline(text), [c.split(":", 1)[1] for c in concepts_for(None, name, description)]),
    }
