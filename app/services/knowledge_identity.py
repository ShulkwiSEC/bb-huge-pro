"""One canonical identity for shared knowledge concepts.

Shared concepts are `namespace:slug` (see knowledge.CONCEPT). Everything that names a concept uses this module: GraphRAG
Builder publication, program semantic linking and lookups, so the same thing is the same node everywhere.
"""

import re

CONCEPT = re.compile(r"[a-z][a-z0-9_-]{0,31}:[a-z0-9][a-z0-9._-]{0,95}\Z")
RELATION = re.compile(r"[A-Z][A-Z0-9_]{0,39}\Z")


def slug(text, limit=95):
    value = re.sub(r"[^a-z0-9._-]+", "-", str(text).casefold()).strip("-._")
    return value[:limit].rstrip("-._")


def concept_id(kind, label):
    """`technology:okta`, `vulnerability:ssrf`. None when either part has no usable characters."""
    namespace = slug(kind, 31)
    namespace = namespace if namespace[:1].isalpha() else ""
    value = slug(label)
    candidate = f"{namespace}:{value}"
    return candidate if namespace and value and CONCEPT.fullmatch(candidate) else None


def relation_kind(text):
    kind = re.sub(r"[^A-Z0-9]+", "_", str(text).upper()).strip("_")[:40]
    return kind if RELATION.fullmatch(kind) else None



def document_title(document_id, lines):
    """Use a bounded heading from the approved source, with a stable fallback."""
    title = next((line[2:].strip() for line in lines[:30]
                  if line.startswith("# ") and line[2:].strip()), document_id)
    return title[:160]


def builder_document_id(source_id):
    return f"gr-{source_id}"
