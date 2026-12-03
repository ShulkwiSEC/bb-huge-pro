"""Revision-bound navigation for the approved neutral documentation fixture."""

import hashlib
import json
import re

NEUTRAL_SKILL = "obsidian-markdown"


def neutral_reference(root, state):
    """Resolve one reviewed neutral source and verify its published digest before reading."""
    manifest = (state / "approved-manifest.json").read_bytes()
    snapshot = json.loads((state / "approved-snapshot.json").read_bytes())
    if snapshot["manifest"] != hashlib.sha256(manifest).hexdigest():
        raise ValueError("The approved snapshot is stale")
    relative = f".opencode/skills/{NEUTRAL_SKILL}/SKILL.md"
    path = root / relative
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    attribution = f"BB-HUGE skill library {relative} sha256:{digest}"
    accepted = {row["id"] for row in json.loads(manifest) if row["attribution"] == attribution}
    matches = [(key, row) for key, row in snapshot["documents"].items()
               if key in accepted and row["attribution"] == attribution]
    if len(matches) != 1:
        raise ValueError("The benchmark source is not approved at its current revision")
    key, row = matches[0]
    if row["revision"] != hashlib.sha256(row["text"].encode()).hexdigest():
        raise ValueError("The approved benchmark card revision does not match its contents")
    return key, row["revision"], text.splitlines(), row["text"]


def neutral_locator(question, card, lines):
    """Rank the published outline against the question, then verify the line locator."""
    generic = {"obsidian", "markdown", "note", "notes", "key", "names", "which", "what",
               "how", "does", "for", "the", "with", "and", "write", "use"}
    terms = {word.removesuffix("s") for word in re.findall(r"[a-z]{3,}", question.casefold()) if word not in generic}
    sections = next((line.removeprefix("Sections: ") for line in card.splitlines()
                     if line.startswith("Sections: ")), "")
    ranked = []
    for name, number in re.findall(r"(?:^|; )([^;]+?) \(L([0-9]+)\)", sections):
        words = {word.removesuffix("s") for word in re.findall(r"[a-z]+", name.casefold())}
        index = int(number) - 1
        overlap = terms & words
        if overlap and 0 <= index < len(lines) and lines[index].startswith("#") and name in lines[index]:
            ranked.append((len(overlap), -index, index))
    if not ranked:
        raise ValueError("No approved heading matched the task question")
    start = max(ranked)[2]
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    excerpt = []
    remaining = 1200
    for i in range(start, end):
        line = f"{i + 1}: {lines[i]}"
        if len(line) + 1 > remaining:
            break
        excerpt.append(line)
        remaining -= len(line) + 1
    return start + 1, excerpt


def locate(root, state, question):
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 240:
        raise ValueError("Provide a question of up to 240 characters")
    key, revision, lines, card = neutral_reference(root, state)
    line, excerpt = neutral_locator(question, card, lines)
    return {
        "document_id": key, "revision": revision, "locator": f"L{line}",
        "original": f".opencode/skills/{NEUTRAL_SKILL}/SKILL.md",
        "from_line": line, "to_line": line + len(excerpt) - 1, "text": "\n".join(excerpt),
    }
