#!/usr/bin/env python3
"""Recall vault notes relevant to a dispatch brief from a local heading index.

The vault is the markdown under `memory/`, `documentations/`,
`.opencode/skills/`, plus `notes.md` and `CONTEXT.md` at the top of
`programs/<slug>/`. Program workspaces symlink the root vault as
`programs/<slug>/memory`; symlinked directories are never followed. Secret
material is excluded from the index and rejected again before any hit is
returned, because an excerpt is copied into a dispatch brief.

A single scan indexes every ATX heading with its file, line, and precomputed
scoring tokens from the section body (600 chars, fenced code stripped); the
index is cached in `.tmp/heading-index.json` and rebuilt when any file is
added, changed, or removed. No graphify call, no subprocess, no network.

Candidates are scored locally: heading/body/path token overlap, a directory
role weight, a hub penalty for `INDEX.md`, and a small program-scope bonus.
Notes mirrored by the plugin packaging (identical content) are collapsed to the
shorter path. A relative threshold drops weak hits; program notes are exempt
but capped at two slots. Each note contributes its best-scoring heading only.

Public API:
  recall(root, task, program="", agent="", limit=8)
  recall_lines(...)            # same, formatted as brief bullet lines
  RecallHit(label, path, line, excerpt)
  RecallUnavailable            # raised when no vault root exists

CLI:
  python3 scripts/knowledge_recall.py --task "<text>" [--program <slug>]
      [--agent <name>] [--limit N]

Exit: 0 = hits printed or no match, 1 = vault unavailable.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

TOKEN_RE = re.compile(r"[\w-]+")
ATX_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")

STOP_WORDS = {
    "the", "and", "for", "are", "was", "were", "with", "from", "this", "that",
    "when", "what", "where", "which", "into", "only", "have", "has", "not",
    "all", "but", "then", "than", "its", "it's", "you", "your", "our", "out",
    "any", "can", "may", "will", "would", "should", "could", "how", "why",
    "who", "whose", "them", "they", "their", "there", "here", "about", "over",
    "under", "after", "before", "between", "each", "more", "most", "some",
    "such", "also", "just", "one", "two", "new", "now", "get", "got", "via",
    "per", "off", "own", "same", "well", "make", "made", "need", "must",
}

# Domain words every brief contains; they carry no discriminating power.
DOMAIN_STOP_WORDS = {
    "scope", "format", "program", "platform", "report", "target", "request",
    "response", "evidence", "finding", "findings", "vulnerability",
    "vulnerabilities", "test", "testing", "tool", "tools", "lane", "brief",
    "memory", "knowledge", "recall", "hunt", "hunting", "technique",
    "techniques", "result", "results", "page", "site", "check", "using", "use",
}

VAULT_ROOTS = ("memory", "documentations", ".opencode/skills")
PROGRAM_FILES = {"notes.md", "context.md"}
SKIP_DIRS = {"node_modules", ".git", "graphify-out", ".tmp", "vendor",
             "instance", "__pycache__"}

# Secret MATERIAL only: exact filenames and secret-named directories. Notes
# *about* credentials (password reset, session bugs, account takeover) stay.
SECRET_STEMS = {"secret", "secrets", "credential", "credentials", "private_key"}

INDEX_VERSION = 3  # v3 stores precomputed heading/body tokens
INDEX_PATH = Path(".tmp") / "heading-index.json"

MAX_TERMS = 10
EXCERPT_MAX = 220
BODY_MAX = 600
RELATIVE_THRESHOLD = 0.35
PROGRAM_SLOTS = 2
_EMPHASIS = "*_`~> "

_ROLE_WEIGHTS = (
    ("memory/technologies/", 2.5), ("memory/lessons/", 2.5),
    ("memory/patterns/", 2.5), ("memory/failures/", 2.5),
    ("memory/observations/", 2.5), ("memory/decisions/", 2.5),
    ("memory/research/", 2.5),
    ("memory/snippets/", 2.0), ("memory/tools/", 2.0),
    ("memory/hunting/", 2.0), ("memory/platforms/", 2.0),
    ("memory/kb/", 1.5),
    (".opencode/skills/", 1.5),
    ("documentations/", 1.0),
)


@dataclass
class RecallHit:
    label: str
    path: str
    line: int
    excerpt: str


class RecallUnavailable(Exception):
    """Raised when the vault cannot be consulted. Reason is the message."""


def _terms(task, program, agent):
    """Query terms: program slug first, then task/agent tokens minus noise."""
    terms = []
    seen = set()
    slug = (program or "").strip().casefold()
    if slug:
        terms.append(slug)
        seen.add(slug)
    for text in (task or "", agent or ""):
        for token in TOKEN_RE.findall(text.casefold()):
            token = token.strip("-")
            if len(token) < 3 or token in seen:
                continue
            if token in STOP_WORDS or token in DOMAIN_STOP_WORDS:
                continue
            seen.add(token)
            terms.append(token)
            if len(terms) >= MAX_TERMS:
                return terms
    return terms


def _tokens(text):
    """Scoring tokens: the word plus its hyphen/underscore sub-parts."""
    tokens = set()
    for token in TOKEN_RE.findall((text or "").casefold()):
        token = token.strip("-")
        if len(token) < 3:
            continue
        tokens.add(token)
        for part in re.split(r"[-_]+", token):
            if len(part) >= 3:
                tokens.add(part)
    return tokens


def _is_secret_path(path):
    """True only for secret material: env files, exact secret stems, secret dirs."""
    parts = Path(path).parts
    name = parts[-1].casefold()
    if name.startswith(".env") or name.endswith(".env"):
        return True
    if Path(name).stem in SECRET_STEMS:
        return True
    return any("secret" in part.casefold() for part in parts[:-1])


def _section_body(lines):
    """Section text with fenced code removed, whitespace collapsed, capped."""
    kept = []
    fence = None  # (character, run length)
    for raw in lines:
        if fence:
            char, length = fence
            stripped = raw.strip()
            if (stripped.startswith(char * length)
                    and not stripped.strip(char)):
                fence = None
            continue
        fence_match = FENCE_RE.match(raw)
        if fence_match:
            run = fence_match.group(1)
            fence = (run[0], len(run))
            continue
        text = raw.strip()
        if text:
            kept.append(text)
    return re.sub(r"\s+", " ", " ".join(kept)).strip()[:BODY_MAX]


def _headings(text):
    """ATX headings as (line, text, section body); anything fenced is ignored."""
    lines = text.splitlines()
    marks = []
    fence = None
    for number, raw in enumerate(lines, 1):
        if fence:
            char, length = fence
            stripped = raw.strip()
            if (stripped.startswith(char * length)
                    and not stripped.strip(char)):
                fence = None
            continue
        fence_match = FENCE_RE.match(raw)
        if fence_match:
            run = fence_match.group(1)
            fence = (run[0], len(run))
            continue
        match = ATX_RE.match(raw)
        if not match:
            continue
        heading = re.sub(r"[ \t]+#+$", "", match.group(2)).strip()
        if heading:
            marks.append((number, heading))
    found = []
    for position, (number, heading) in enumerate(marks):
        end = marks[position + 1][0] - 1 if position + 1 < len(marks) else len(lines)
        found.append((number, heading, _section_body(lines[number:end])))
    return found


def _vault_roots(root, program):
    """Walkable roots, plus the program's top-level directory (scanned shallowly)."""
    roots = [root / name for name in VAULT_ROOTS if (root / name).is_dir()]
    program_root = None
    if program:
        candidate = root / "programs" / program
        if candidate.is_dir():
            program_root = candidate
    if not roots and program_root is None:
        raise RecallUnavailable(f"no vault roots under {root}")
    return roots, program_root


def _remember(files, root, path):
    rel = path.relative_to(root).as_posix()
    if _is_secret_path(rel):
        return
    try:
        stat = path.stat()
    except OSError:
        return
    files[rel] = [stat.st_mtime_ns, stat.st_size]


def _scan_files(root, roots, program_root=None):
    """Repo-relative markdown path -> [mtime_ns, size].

    Directories are walked without following symlinks (the vault is symlinked
    from program workspaces). The program root contributes `notes.md` and
    `CONTEXT.md` only; no lane artifact or admin file is knowledge.
    """
    files = {}
    for base in roots:
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = sorted(
                name for name in dirnames
                if name not in SKIP_DIRS
                and "secret" not in name.casefold()
                and not os.path.islink(os.path.join(dirpath, name)))
            for name in sorted(filenames):
                if name.endswith(".md"):
                    _remember(files, root, Path(dirpath) / name)
    if program_root is not None:
        for entry in sorted(os.scandir(program_root), key=lambda item: item.name):
            if (entry.name.casefold() in PROGRAM_FILES
                    and entry.is_file()):
                _remember(files, root, Path(entry.path))
    return files


def _build_entries(root, files):
    entries = []
    for rel in sorted(files):
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line, heading, body in _headings(text):
            entries.append([rel, line, heading,
                            sorted(_tokens(heading)), sorted(_tokens(body))])
    return entries


def _load_index(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != INDEX_VERSION:
        return None
    files, entries = data.get("files"), data.get("entries")
    if not isinstance(files, dict) or not isinstance(entries, list):
        return None
    for entry in entries:
        if (not isinstance(entry, list) or len(entry) != 5
                or not isinstance(entry[0], str)
                or not isinstance(entry[1], int)
                or not isinstance(entry[2], str)
                or not isinstance(entry[3], list)
                or not isinstance(entry[4], list)
                or not all(isinstance(t, str) for t in entry[3])
                or not all(isinstance(t, str) for t in entry[4])):
            return None
    return data


def _save_index(path, files, entries):
    payload = {"version": INDEX_VERSION, "files": files, "entries": entries}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent),
                                   prefix="heading-index-", suffix=".tmp")
    except OSError:
        return
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _index(root, program):
    """Current heading entries, reusing the cache only while every file matches."""
    roots, program_root = _vault_roots(root, program)
    files = _scan_files(root, roots, program_root)
    cache = root / INDEX_PATH
    if cache.is_file():
        cached = _load_index(cache)
        if cached is not None and cached["files"] == files:
            return cached["entries"]
    entries = _build_entries(root, files)
    _save_index(cache, files, entries)
    return entries


def _is_program_note(path, program):
    """A note belonging to the current program: vault subtree or top-level file."""
    if not program:
        return False
    if path.startswith(f"memory/programs/{program}/"):
        return True
    prefix = f"programs/{program}/"
    return path.startswith(prefix) and "/" not in path[len(prefix):]


def _role_weight(path, program):
    if _is_program_note(path, program):
        return 2.0
    if path.startswith("memory/programs/"):
        return 1.5  # another program's notes: discoverable, but below this one
    for prefix, weight in _ROLE_WEIGHTS:
        if path.startswith(prefix):
            return weight
    return 0.5


def _excerpt(root, hit):
    """First meaningful line after the heading; the heading when unreadable."""
    try:
        lines = (root / hit.path).read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return hit.label
    if hit.line < 1 or hit.line > len(lines):
        return hit.label
    for raw in lines[hit.line:]:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        text = text.strip(_EMPHASIS).strip()
        if text:
            return text[:EXCERPT_MAX]
    return hit.label


def _score(path, path_tokens, heading_tokens, body_tokens, query_tokens, program):
    """Local relevance for one heading: heading, body, path, role, bonus."""
    score = (2 * len(query_tokens.intersection(heading_tokens))
             + len(query_tokens.intersection(body_tokens))
             + len(query_tokens.intersection(path_tokens))
             + _role_weight(path, program))
    if Path(path).name == "INDEX.md":
        score -= 2
    if _is_program_note(path, program):
        score += 1
    return score


def _preferred(path, other):
    """Fewer path segments wins, then the lexicographically smaller path."""
    if len(Path(path).parts) != len(Path(other).parts):
        return len(Path(path).parts) < len(Path(other).parts)
    return path < other


def _fingerprints(root, path):
    full = root / path
    real = os.path.realpath(full)
    try:
        with full.open("rb") as handle:
            digest = hashlib.sha1(handle.read(4096)).hexdigest()
    except OSError:
        digest = None
    return real, digest


def _dedupe_mirrors(root, items):
    """Collapse notes that are the same file or identical mirrored content."""
    kept = []
    real_index = {}
    digest_index = {}
    for item in items:
        real, digest = _fingerprints(root, item[2])
        prior = real_index.get(real)
        if prior is None and digest is not None:
            prior = digest_index.get(digest)
        if prior is None:
            index = len(kept)
            kept.append(item)
            real_index[real] = index
            if digest is not None:
                digest_index[digest] = index
        elif _preferred(item[2], kept[prior][2]):
            kept[prior] = item
            real_index[real] = prior
            if digest is not None:
                digest_index[digest] = prior
    kept.sort(key=lambda item: (-item[0], item[1]))
    return kept


def recall(root, task, program="", agent="", limit=8, **kw):
    """Return locally ranked vault hits for a lane."""
    root = Path(root).resolve()
    terms = _terms(task, program, agent)
    if not terms:
        return []
    query_tokens = set()
    for term in terms:
        query_tokens |= _tokens(term)

    best = {}
    path_tokens_cache = {}
    for order, (path, line, heading, heading_tokens, body_tokens) in enumerate(
            _index(root, program)):
        if _is_secret_path(path):
            continue  # defence in depth; _scan_files already excludes these
        path_tokens = path_tokens_cache.get(path)
        if path_tokens is None:
            path_tokens = _tokens(path)
            path_tokens_cache[path] = path_tokens
        score = _score(path, path_tokens, heading_tokens, body_tokens,
                       query_tokens, program)
        if score <= 0:
            continue
        # One hit per note: a long note must not fill the brief with its headings.
        current = best.get(path)
        if current is None or score > current[0]:
            best[path] = (score, order, path, line, heading)
    scored = sorted(best.values(), key=lambda item: (-item[0], item[1]))
    if not scored:
        return []

    top = scored[0][0]
    kept = [item for item in scored
            if (_is_program_note(item[2], program)
                or item[0] >= RELATIVE_THRESHOLD * top)]
    kept = _dedupe_mirrors(root, kept)

    program_items = [item for item in kept if _is_program_note(item[2], program)]
    if len(program_items) > PROGRAM_SLOTS:
        allowed = {id(item) for item in program_items[:PROGRAM_SLOTS]}
        kept = [item for item in kept
                if not _is_program_note(item[2], program) or id(item) in allowed]

    hits = []
    for _score_value, _order, path, line, heading in kept[:limit]:
        hit = RecallHit(label=heading, path=path, line=line, excerpt="")
        hit.excerpt = _excerpt(root, hit)
        if _is_secret_path(hit.path):  # hard guarantee: secrets never leave
            raise AssertionError(f"secret-bearing note must never be recalled: {hit.path}")
        hits.append(hit)
    return hits


def recall_lines(root, task, program="", agent="", limit=8, **kw):
    """Same hits, formatted for a brief bullet list."""
    return [f"{h.label} - {h.path}:{h.line}  {h.excerpt}"
            for h in recall(root, task, program=program, agent=agent,
                            limit=limit, **kw)]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Recall vault notes relevant to a dispatch brief.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit: 0 = printed or no match, 1 = vault unavailable.",
    )
    ap.add_argument("--task", required=True, help="lane mission text")
    ap.add_argument("--program", default="", help="program slug (kept as a query term)")
    ap.add_argument("--agent", default="", help="specialist agent name")
    ap.add_argument("--limit", type=int, default=8, help="max hits (default: %(default)s)")
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parents[1]
    try:
        hits = recall(root, args.task, args.program, args.agent, limit=args.limit)
    except RecallUnavailable as exc:
        print(f"recall unavailable: {exc}", file=sys.stderr)
        return 1
    if not hits:
        print("no vault note matched")
        return 0
    for hit in hits:
        print(f"{hit.label} - {hit.path}:{hit.line}  {hit.excerpt}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
