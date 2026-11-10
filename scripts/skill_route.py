#!/usr/bin/env python3
"""Route a task string to the skills that cover it.

The failure this fixes: 399 skills are advertised to the model as name +
description only. Nothing forces a lookup, so an agent runs a lane with
whatever it happens to remember and the skill library never fires unless a
human names the skill. This makes the lookup deterministic and one command.

Deterministic TF-IDF over each SKILL.md's name, description and H2 headings.
No model, no network, no cache to invalidate — 399 small files read per call
(~0.3s), which is cheaper than one stale index.

    python3 scripts/skill_route.py "hunt IDOR on a graphql API" --limit 3
    python3 scripts/skill_route.py --json "ssrf in a pdf renderer"

Exit: 0 = ranked (possibly empty), 2 = no skills directory.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".opencode" / "skills"

STOP = set("""a an and are as at be by for from how in into is it its of on or
that the their then there these this to use used using when where which who
with you your skill should asks user wants need needs""".split())

TOKEN = re.compile(r"[a-z0-9][a-z0-9_.+-]*", re.I)


def tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN.findall(text) if len(t) >= 3 and t.lower() not in STOP]


def frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out: dict[str, str] = {}
    key = ""
    for line in text[3:end].splitlines():
        if ":" in line and not line[0].isspace():
            key, _, val = line.partition(":")
            key = key.strip()
            out[key] = val.strip()
        elif key and line.strip():
            out[key] += " " + line.strip()
    return out


def load(skills_root: Path) -> list[dict]:
    docs = []
    for path in sorted(skills_root.glob("*/SKILL.md")):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        fm = frontmatter(text)
        name = fm.get("name") or path.parent.name
        desc = fm.get("description", "")
        heads = [ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")]
        tf: dict[str, int] = {}
        # name is the strongest signal, then the description, then structure.
        # Hyphens split too: "race-condition" must answer "race condition".
        name_words = name.replace("-", " ").replace("_", " ").replace(".", " ")
        for weight, text_ in ((4, name_words + " " + name), (2, desc), (1, " ".join(heads[:40]))):
            for t in tokens(text_):
                tf[t] = tf.get(t, 0) + weight
        docs.append({
            "name": name,
            "path": str(path.relative_to(ROOT)),
            "desc": desc.strip(),
            "tf": tf,
            "exact": {name.lower(), name.replace("-", " ").replace("_", " ").lower()},
        })
    return docs


def route(root: Path, task: str, limit: int = 5) -> list[dict]:
    docs = load(root / ".opencode" / "skills")
    if not docs:
        return []
    q = tokens(task)
    if not q:
        return []
    n = len(docs)
    df: dict[str, int] = {}
    for d in docs:
        for t in set(d["tf"]) & set(q):
            df[t] = df.get(t, 0) + 1
    lens = [sum(d["tf"].values()) for d in docs]
    avg = sum(lens) / len(lens)
    k1, b = 1.2, 0.75
    scored = []
    for d, dl in zip(docs, lens):
        score, hits = 0.0, []
        for t in set(q):
            tf = d["tf"].get(t, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - df.get(t, 0) + 0.5) / (df.get(t, 0) + 0.5))
            # an exact skill-name match outranks a generic word that merely
            # appears in a longer name ("xss" beats "…-comment-templates")
            score += (2.0 if t in d["exact"] else 1.0) * idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avg))
            hits.append(t)
        if not score:
            continue
        scored.append({
            "name": d["name"],
            "path": d["path"],
            "score": round(score, 3),
            "matched": sorted(hits, key=lambda t: -df.get(t, 0))[:8],
            "desc": d["desc"],
        })
    scored.sort(key=lambda r: (-r["score"], r["name"]))
    return scored[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description="Route a task to matching skills.")
    ap.add_argument("task", nargs="+", help="task text, quoted")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not SKILLS.is_dir():
        print(f"no skills directory at {SKILLS}", file=sys.stderr)
        return 2
    hits = route(ROOT, " ".join(args.task), limit=args.limit)
    if args.json:
        print(json.dumps(hits, indent=1))
        return 0
    if not hits:
        print("no skill matched — continue with vault recall "
              "(`scripts/knowledge_recall.py`) and record a SKILL GAP.")
        return 0
    for i, h in enumerate(hits, 1):
        print(f"{i}. {h['name']}  ->  {h['path']}")
        print(f"   matched: {', '.join(h['matched'])}")
        if h["desc"]:
            print(f"   {h['desc'][:160]}")
    print("\nRead the top skill before the first probe; it is cheaper than rediscovering "
          "the technique. Widen to --limit 8 if the top hit only partially covers the task.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
