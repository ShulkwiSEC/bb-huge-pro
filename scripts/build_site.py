#!/usr/bin/env python3
"""Build the public GitHub Pages site into ./_site.

    python scripts/build_site.py [--out _site]

Pages: a landing page, a slide deck, a policy checker (the real scripts/tool_policy.py running in the browser through
Pyodide), and a curated set of docs. Only the documents listed in DOCS are published. Everything else in documentations/
stays in the repository. The build fails if a published page names a program from site/blocklist.txt or from the local
programs/ folder, so a private target can't leak through the docs.
"""

from __future__ import annotations

import argparse
import ast
import html
import os
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPO_URL = "https://github.com/ShulkwiSEC/bb-huge-pro"
PYODIDE = "314.0.8"
# Images the public site may use. Demo data only (reserved .test domains). Add to this list deliberately.
PUBLIC_IMAGES = ("hero.svg", "bb_huge.svg", "target-leads.jpg", "social-preview.jpg")

# (section, source path, nav title override or None). Order is the order in the sidebar.
DOCS: list[tuple[str, str, str | None]] = [
    ("docs", "documentations/hunter-guide.md", None),
    ("docs", "documentations/bb-cli-manual.md", None),
    ("docs", "documentations/system/01-architecture.md", None),
    ("docs", "documentations/system/02-lifecycles.md", None),
    ("docs", "documentations/system/03-workflows.md", None),
    ("docs", "documentations/system/04-components.md", None),
    ("docs", "documentations/system/05-memory.md", None),
    ("docs", "documentations/system/09-deployment.md", None),
    ("docs", "documentations/system/12-troubleshooting.md", None),
    ("docs", "documentations/system/14-ux-and-interfaces.md", None),
    ("docs", "documentations/system/15-platform-reporting.md", None),
    ("docs", "documentations/system/16-report-export.md", None),
    ("docs", "documentations/system/17-adding-a-platform.md", None),
    ("docs", "documentations/system/20-recon-engine.md", None),
    ("docs", "documentations/system/21-opencode-persona-roster.md", None),
    ("docs", "documentations/identity-subsystem/README.md", None),
    ("docs", "documentations/recon/automated-reconnaissance.md", None),
    ("research", "documentations/launch/scope-safe-checklist.md", None),
    ("research", "documentations/referee.md", None),
    ("research", "documentations/referee-art.md", None),
    ("research", "documentations/agent-orchestration/README.md", None),
    ("research", "documentations/system/18-training-gym.md", None),
    ("research", "documentations/system/19-harness-research.md", None),
    ("research", "documentations/vulnerability-evaluation/README.md", None),
    ("research", "documentations/vulnerability-evaluation/01-architecture.md", None),
    ("research", "documentations/vulnerability-evaluation/02-evaluation-contract.md", None),
]
SECTION_INTRO = {
    "docs": "How bb-huge works and how to run it.",
    "research": "The thinking behind it: coordination between agents, evaluation, and what we learned measuring them.",
}
# Words that look like program names in programs/ but are not.
NOT_PROGRAMS = {"graphify-out", "opencode", "copilot", "agents", "readme"}
PLATFORM_WORDS = {"hackerone", "bugcrowd", "intigriti", "yeswehack", "inspectiv", "hackenproof", "bugbountysa", "bugbounty-sa"}


def literal_assignment(path: Path, name: str):
    """Read a plain literal (dict, tuple) assigned at module level, without importing the module."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(f"{name} not found in {path}")


def stage_table() -> list[dict]:
    """Every stage with its gate tool and rate, straight from the pipeline's own source of truth."""
    stages = literal_assignment(ROOT / "app/pipelines/checkpoint/state.py", "STAGES")
    policy = ROOT / "app/pipelines/checkpoint/policy.py"
    gated, rates = literal_assignment(policy, "GATED"), literal_assignment(policy, "GATE_RATE")
    rate_only = literal_assignment(policy, "RATE_ONLY")
    active_unit = literal_assignment(policy, "ACTIVE_UNIT_TOOL")
    rows = []
    for stage in stages:
        if stage in gated:
            rows.append({"stage": stage, "kind": "gated", "tool": gated[stage], "rate": rates[stage]})
        elif stage in active_unit:  # checked before rate_only: param_mining is in both, and its active tool is the gated one
            rows.append({"stage": stage, "kind": "partly", "tool": active_unit[stage], "rate": 2.0})
        elif stage in rate_only:
            rows.append({"stage": stage, "kind": "rate", "tool": rate_only[stage], "rate": None})
        else:
            rows.append({"stage": stage, "kind": "free", "tool": None, "rate": None})
    return rows


def blocked_words(use_local: bool = True) -> set[str]:
    words = {line.strip().lower() for line in (SITE / "blocklist.txt").read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")}
    programs = ROOT / "programs"
    if use_local and programs.is_dir():
        for entry in programs.iterdir():
            slug = entry.name.lower()
            if entry.is_dir() and not slug.startswith(".") and len(slug) >= 5 and slug not in NOT_PROGRAMS and slug not in PLATFORM_WORDS:
                words.add(slug)
    return words


def check_publishable(label: str, text: str, words: set[str]) -> None:
    lowered = text.lower()
    for word in sorted(words):
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", lowered):
            raise SystemExit(f"refusing to publish {label}: it contains the blocked word {word!r} (see site/blocklist.txt)")


def title_of(text: str, fallback: str) -> str:
    match = re.search(r"^#\s+(.+)$", text, re.M)
    return re.sub(r"[`*_]", "", match.group(1)).strip() if match else fallback


def out_path(section: str, source: str) -> str:
    stem = Path(source).stem
    parent = Path(source).parent.name
    if stem.lower() == "readme" and parent not in {"documentations", ""}:
        stem = parent
    stem = re.sub(r"^\d+-", "", stem).lower()
    return f"{section}/{stem}.html"


def rel(from_page: str, to_page: str) -> str:
    return os.path.relpath(to_page, os.path.dirname(from_page) or ".").replace(os.sep, "/")


def rewrite_links(body: str, source: str, page: str, published: dict[str, str]) -> str:
    def fix(match: re.Match) -> str:
        attr, link = match.group(1), match.group(2)
        if link.startswith(("http://", "https://", "#", "mailto:")) or not link:
            return match.group(0)
        path, _, anchor = link.partition("#")
        target = os.path.normpath(os.path.join(os.path.dirname(source), path)).replace(os.sep, "/")
        suffix = f"#{anchor}" if anchor else ""
        if target in published:
            return f'{attr}="{rel(page, published[target])}{suffix}"'
        if (ROOT / target).exists():
            kind = "tree" if (ROOT / target).is_dir() else "blob"
            return f'{attr}="{REPO_URL}/{kind}/main/{target}{suffix}"'
        return f'{attr}="#dead-link"'  # points at a file that does not exist: shown as plain text below

    body = re.sub(r'(href|src)="([^"]*)"', fix, body)
    return re.sub(r'<a href="#dead-link"[^>]*>(.*?)</a>', r"\1", body, flags=re.S)


def render_markdown(text: str) -> str:
    return markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"], output_format="html5")


def shell(root: str, title: str, content: str, *, active: str = "", sidebar: str = "", description: str = "") -> str:
    nav = [("index.html", "Home", "home"), ("docs/index.html", "Docs", "docs"), ("research/index.html", "Research", "research"),
           ("slides.html", "Slides", "slides"), ("policy.html", "Policy checker", "policy")]
    links = "".join(f'<a href="{root}{href}"{" class=on" if key == active else ""}>{label}</a>' for href, label, key in nav)
    side = f'<aside class="side">{sidebar}</aside>' if sidebar else ""
    desc = html.escape(description or "An open-source workbench for hunting bugs with AI agents.")
    return (SITE / "template.html").read_text(encoding="utf-8").format(
        root=root, title=html.escape(title), nav=links, content=content, side=side, desc=desc, repo=REPO_URL,
        layout="with-side" if sidebar else "plain")


def build(out: Path, use_local_slugs: bool = True) -> list[str]:
    words = blocked_words(use_local_slugs)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    published = {src: out_path(section, src) for section, src, _ in DOCS}
    pages: dict[str, tuple[str, str, str]] = {}  # output path -> (section, title, html body)

    for section, src, override in DOCS:
        text = (ROOT / src).read_text(encoding="utf-8")
        check_publishable(src, text, words)
        page = published[src]
        pages[page] = (section, override or title_of(text, Path(src).stem), rewrite_links(render_markdown(text), src, page, published))

    for section in ("docs", "research"):
        entries = [(p, t) for p, (s, t, _) in pages.items() if s == section]
        listing = "".join(f'<li><a href="{Path(p).name}">{html.escape(t)}</a></li>' for p, t in entries)
        index = f"<h1>{section.title()}</h1><p>{SECTION_INTRO[section]}</p><ul class=list>{listing}</ul>"
        (out / section).mkdir(exist_ok=True)
        (out / section / "index.html").write_text(shell("../", section.title(), index, active=section), encoding="utf-8")

    for page, (section, title, body) in pages.items():
        side = "".join(f'<a href="{Path(p).name}"{" class=on" if p == page else ""}>{html.escape(t)}</a>'
                       for p, (s, t, _) in pages.items() if s == section)
        (out / page).write_text(shell("../", title, f'<article class="doc">{body}</article>', active=section, sidebar=side), encoding="utf-8")

    for name, active in (("index.html", "home"), ("slides.html", "slides"), ("policy.html", "policy")):
        text = (SITE / name).read_text(encoding="utf-8")
        check_publishable(name, text, words)
        if name == "slides.html":  # the deck is a full-screen page with its own chrome
            (out / name).write_text(text.replace("{{root}}", "").replace("{{repo}}", REPO_URL), encoding="utf-8")
        else:
            title = title_of(text, name) if "<h1" not in text else re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S).group(1)
            body = text.replace("{{root}}", "").replace("{{repo}}", REPO_URL).replace("{{pyodide}}", PYODIDE)
            (out / name).write_text(shell("", re.sub(r"<[^>]+>", "", title).strip(), body, active=active), encoding="utf-8")

    shutil.copy(SITE / "style.css", out / "style.css")
    shutil.copy(ROOT / "scripts/tool_policy.py", out / "tool_policy.py")
    import json
    (out / "stages.json").write_text(json.dumps(stage_table(), indent=1), encoding="utf-8")
    media = out / "assets"
    media.mkdir()
    # An explicit list, never the whole folder: other images may be screenshots of real programs.
    for name in PUBLIC_IMAGES:
        image = ROOT / "assets/images" / name
        if image.is_file() and not image.read_bytes()[:40].startswith(b"version https://git-lfs"):
            shutil.copy(image, media / name)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "404.html").write_text(shell("", "Not found", '<h1>Not found</h1><p>That page does not exist. <a href="index.html">Home</a></p>'), encoding="utf-8")
    return sorted(str(p.relative_to(out)) for p in out.rglob("*.html"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default=str(ROOT / "_site"))
    parser.add_argument("--no-local-slugs", action="store_true", help="skip the programs/ blocklist (CI has no programs/)")
    args = parser.parse_args()
    built = build(Path(args.out), use_local_slugs=not args.no_local_slugs)
    print(f"built {len(built)} pages into {args.out}")
