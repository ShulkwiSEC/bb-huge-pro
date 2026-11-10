#!/usr/bin/env python3
"""Audit skill descriptions for the defect that stops them firing.

A skill is advertised to a model as `name` + `description` and nothing else. If
the description never names the skill's own subject, a model that does not
match on the bare name has nothing to go on and the skill stays dark until a
human names it by hand.

One defect, one mechanical fix:

  A — the description contains none of the skill's own name words.
      Fix: prefix the document's own H1 title (or the name, spaced), which
      restores the class word without touching the author's sentence.

Deliberately NOT done: appending "Use when the task involves …" from H2
headings. The template headings ("when to use", "prerequisites", "workflow")
produce noise that weakens matching, and a bad clause is worse than no clause.

    python3 scripts/check_skill_descriptions.py           # report
    python3 scripts/check_skill_descriptions.py --fix     # rewrite in place
    python3 scripts/check_skill_descriptions.py --check   # exit 1 if any defect
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".opencode" / "skills"
NUM = re.compile(r"^(\d+[.)]\s*|phase\s*\d+\s*[—-]\s*|step\s*\d+\s*[—-]\s*)", re.I)
# leftover YAML/markdown decoration some earlier tool left in front of a description
JUNK = re.compile(r"^(?:>\s*[+-]?\s*|\|\s*|[-*]\s+)")


def split_fm(text: str):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    return (text[3:end], text[end + 4:]) if end != -1 else None


def get_field(fm: str, key: str) -> str:
    m = re.search(rf"^{key}:[ \t]*(.*(?:\n[ \t]+.*)*)", fm, re.M)
    if not m:
        return ""
    val = re.sub(r"\n[ \t]+", " ", m.group(1)).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
        val = val[1:-1].replace('\\"', '"')
    return JUNK.sub("", val.strip()).strip()


def is_block_scalar(fm: str) -> bool:
    m = re.search(r"^description:[ \t]*([|>][-+]?)[ \t]*$", fm, re.M)
    return bool(m)


def name_words(name: str) -> list[str]:
    return [w for w in re.split(r"[-_.\s]+", name.lower()) if len(w) >= 3]


def title_of(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def has_class_word(desc: str, name: str) -> bool:
    low, flat = desc.lower(), norm(desc)
    return any(w in low for w in name_words(name)) or norm(name) in flat


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    rows, fixed = [], 0
    for path in sorted(SKILLS.glob("*/SKILL.md")):
        text = path.read_text(errors="replace")
        parts = split_fm(text)
        if not parts:
            continue
        fm, body = parts

        name = get_field(fm, "name") or path.parent.name
        desc = get_field(fm, "description")
        if not desc or has_class_word(desc, name):
            continue
        rows.append((name, desc[:80]))
        if not (args.fix and not is_block_scalar(fm)):
            continue
        label = title_of(body)
        if not has_class_word(label, name):
            # a single-token name has no readable expansion; leave it to a human
            if not re.search(r"[-_.]", name):
                continue
            label = name.replace("-", " ").replace("_", " ").title()
        if not has_class_word(label, name):
            continue
        new = f"{label}: {desc}"
        new = '"' + new.replace("\\", "\\\\").replace('"', '\\"') + '"'
        path.write_text(re.sub(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)$",
                               lambda _m: f"description: {new}", fm, count=1, flags=re.M)
                        .join(["---", "\n---" + body]))
        fixed += 1

    for name, desc in rows:
        print(f"{name:40} {desc}")
    print(f"\n{len(rows)} description(s) missing their own class word"
          + (f", {fixed} rewritten" if args.fix else ""))

    return 1 if (args.check and rows) else 0


if __name__ == "__main__":
    sys.exit(main())
