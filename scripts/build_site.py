#!/usr/bin/env python3
"""Build the slides: a Reveal.js presentation, written to ./_site/slides/index.html.

The docs site (mkdocs-material) is the Pages root; these slides are published at /slides/ alongside it.

    python scripts/build_site.py [--out _site/slides]

The deck is site/slides.html. Everything on it that could drift is computed here instead of typed:

  * the gate demo and the worked examples are the real scripts/tool_policy.py run on example policy text;
  * the stage table is read from the pipeline's own source (state.py and policy.py);
  * the evaluation numbers come from site/data/evaluation.json (see scripts/site_eval_data.py).

The build fails if the page names a program from site/blocklist.txt or from the local programs/ folder.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPO_URL = "https://github.com/ShulkwiSEC/bb-huge-pro"
SITE_URL = "https://shulkwisec.github.io/bb-huge-pro/slides/"  # docs (mkdocs-material) is root; slides live at /slides/
# Images the public site may use. Demo data only (reserved .test domains). Add to this list deliberately.
PUBLIC_IMAGES = ("social-preview.jpg", "hunt-graph.jpg")

# Example policies for the gate demo. The verdicts shown on the slide are computed from these, not typed.
GATE_POLICIES = [
    ("A", "Bans automation", "Automated scanners and brute forcing are not allowed on this program. Please test manually."),
    ("B", "Allows, with a limit", "Automated scanning is allowed, but please keep it under 5 requests per second."),
    ("C", "Allows, bans brute force", "Limited use of automated scanners is allowed, up to 5 requests per second.\nDo not attempt brute-force attacks."),
    ("D", "Says nothing", "Please be respectful and do not access other users' data."),
]
# (policy text, tool, what the slide calls it). Computed at build time for the "reading policy text" slide.
READING_EXAMPLES = [
    ("Automated scanners are not allowed.", "nuclei", "template scan"),
    ("Limited use of automated scanners is allowed, up to 5 requests per second.\nDo not attempt brute-force attacks.", "naabu", "port scan"),
    ("Limited use of automated scanners is allowed, up to 5 requests per second.\nDo not attempt brute-force attacks.", "dirb", "directory brute force"),
    ("Do not attempt brute-force attacks. Limited use of automated scanners is allowed, up to 5 requests per second.", "naabu", "port scan"),
    ("Please do not send more than 2 requests per second.", "subfinder", "passive discovery"),
    ("Please do not send more than 2 requests per second.", "naabu", "port scan"),
]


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


def _load_policy_module():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tool_policy

    return tool_policy


def evaluate_text(text: str, tool: str, rate: float | None = None) -> dict:
    """Run the real gate on one policy text for one tool."""
    tool_policy = _load_policy_module()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / "programs" / "demo").mkdir(parents=True)
        (root / "programs" / "demo" / "Policy.txt").write_text(text, encoding="utf-8")
        previous, tool_policy.ROOT = tool_policy.ROOT, root
        try:
            return tool_policy.evaluate("demo", tool=tool, rate=rate)[0]
        finally:
            tool_policy.ROOT = previous


def clean_reason(reason: str) -> str:
    return re.sub(r";?\s*missing policy files:.*$", "", reason)


def gate_demo() -> list[dict]:
    """For each example policy, what each of the 24 stages would do: run, run limited, or be skipped."""
    rows = stage_table()
    demo = []
    for key, title, text in GATE_POLICIES:
        stages = []
        for row in rows:
            if row["tool"] is None:
                stages.append({"stage": row["stage"], "state": "run", "why": "passive, no gate"})
                continue
            verdict = evaluate_text(text, row["tool"], row["rate"] or 1.0)
            quote, why = verdict.get("deciding_quote"), clean_reason(verdict["reason"])
            if row["kind"] == "gated":
                if verdict["verdict"] == "DENY":
                    stages.append({"stage": row["stage"], "state": "skip", "why": why, "quote": quote})
                else:
                    stages.append({"stage": row["stage"], "state": "limit", "rate": verdict.get("rate_ceiling"), "why": why, "quote": quote})
            elif row["kind"] == "partly":
                stages.append({"stage": row["stage"], "state": "run", "why": "runs; the active tool (" + row["tool"] + ") " + ("is skipped" if verdict["verdict"] == "DENY" else "runs too")})
            else:
                capped = "explicit rate ceiling" in verdict["reason"]
                stages.append({"stage": row["stage"], "state": "limit" if capped else "run", "rate": verdict.get("rate_ceiling") if capped else None,
                               "why": "passive; capped by the stated rate limit" if capped else "passive, no limit stated"})
        demo.append({"key": key, "title": title, "text": text, "stages": stages,
                     "skipped": sum(1 for s in stages if s["state"] == "skip"), "total": len(stages)})
    return demo


def reading_examples() -> list[dict]:
    out = []
    for text, tool, label in READING_EXAMPLES:
        verdict = evaluate_text(text, tool, 5.0 if tool in {"dirb", "naabu", "nuclei"} else None)
        out.append({"text": text, "tool": tool, "label": label, "verdict": verdict["verdict"], "rate": verdict.get("rate_ceiling"),
                    "quote": verdict.get("deciding_quote"), "why": clean_reason(verdict["reason"])})
    return out


def blocked_words(use_local: bool = True) -> set[str]:
    words = {line.strip().lower() for line in (SITE / "blocklist.txt").read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")}
    programs = ROOT / "programs"
    not_programs = {"graphify-out", "opencode", "copilot", "agents", "readme"}
    platforms = {"hackerone", "bugcrowd", "intigriti", "yeswehack", "inspectiv", "hackenproof", "bugbountysa", "bugbounty-sa"}
    if use_local and programs.is_dir():
        for entry in programs.iterdir():
            slug = entry.name.lower()
            if entry.is_dir() and not slug.startswith(".") and len(slug) >= 5 and slug not in not_programs and slug not in platforms:
                words.add(slug)
    return words


def check_publishable(label: str, text: str, words: set[str]) -> None:
    lowered = text.lower()
    for word in sorted(words):
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", lowered):
            raise SystemExit(f"refusing to publish {label}: it contains the blocked word {word!r} (see site/blocklist.txt)")


def repo_counts() -> dict[str, int]:
    """Counts quoted on the slides, read from the repository so they cannot drift."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import harness_eval

    tools = set(re.findall(r'"name":\s*"(bb_\w+)"', (ROOT / "mcp_server.py").read_text(encoding="utf-8")))
    refs = ROOT / ".opencode/skills/bb-huge/references"
    arsenal = (refs / "tool-arsenal.md").read_text(encoding="utf-8")
    installed_line = arsenal.split("## Installed (this box)", 1)[1].strip().split("\n\n", 1)[0]
    installed = {t for t in re.findall(r"[a-z][a-z0-9-]+", installed_line.replace('"$HOME/.go/bin/httpx"', "httpx")) if t not in {"curl", "jq", "home", "go", "bin"}}
    profiled = {f.stem for f in (refs / "tools/profiles").glob("*.json")}
    kb = json.loads((ROOT / "memory/kb/manifest.json").read_text(encoding="utf-8"))
    payload_rules = (ROOT / ".opencode/rules/payloads.md").read_text(encoding="utf-8")
    return {
        "N_TOOLS_PROFILED": len(installed | profiled),
        "N_TOOLS_CATALOG": len(re.findall(r"^\s*[-*] \[", (refs / "awesome-bugbounty-tools.md").read_text(encoding="utf-8"), re.M)),
        "N_TOOLKIT_SCRIPTS": sum(1 for f in (refs / "tools/bug-hunter-toolkit").rglob("*") if f.suffix in {".sh", ".py"}),
        "N_KB_FILES": sum(v["file_count"] for v in kb.values()),
        "N_KB_SOURCES": len(kb),
        "N_PAYLOAD_SECTIONS": len(re.findall(r"^## ", payload_rules, re.M)),
        "N_PLAYBOOKS": len(list((refs / "playbooks").iterdir())),
        "N_WEBHOOK_TOOLS": sum(1 for t in tools if "webhook" in t or "oob" in t),
        "N_AGENTS": len(json.loads((ROOT / ".opencode/coordinators.json").read_text(encoding="utf-8"))["coordinators"]),
        "N_SKILLS": len(list((ROOT / ".opencode/skills").glob("*/SKILL.md"))),
        "N_RULES": len(list((ROOT / ".opencode/rules").glob("*.md"))),
        "N_MCP_TOOLS": len(tools),
        "N_HARNESS_CASES": len(harness_eval.CASES),
        "N_REPORT_STYLES": len(list((ROOT / ".opencode/references").glob("report-style-*"))),
    }


def fill(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", str(value))
    left = re.findall(r"\{\{[A-Z0-9_]+\}\}", template)
    if left:
        raise SystemExit(f"unfilled placeholders in slides.html: {sorted(set(left))}")
    return template


def build(out: Path, use_local_slugs: bool = True, prefix: str | None = None) -> Path:
    if prefix is not None and not re.fullmatch(r"[A-Za-z0-9-]{16,}", prefix):
        raise SystemExit("--prefix must be at least 16 letters, digits or dashes")
    words = blocked_words(use_local_slugs)
    data = json.loads((SITE / "data" / "evaluation.json").read_text(encoding="utf-8"))
    op, controls, tests = data["operational"], data["controls"], data["tests"]
    rows = stage_table()
    values = {
        "REPO": REPO_URL,
        "SITE_URL": SITE_URL + (prefix + "/" if prefix else ""),
        "GENERATED": data["generated"],
        "RUNS": op["runs"], "PROGRAMS": op["programs"], "PROGRAMS_REFUSED": op["programs_with_a_refusal"],
        "PERIOD_START": op["period"][0], "PERIOD_END": op["period"][1],
        "GATED_TOTAL": op["gated_stage_executions"], "GATED_RAN": op["gated_ran"], "GATED_REFUSED": op["gated_refused"],
        "REFUSED_PCT": f"{op['refused_share'] * 100:.0f}",
        "NEG_REQUESTS": controls["negative_control"]["requests"], "NEG_OURS": controls["negative_control"]["content_proof_flags"],
        "POS_SEEDED": controls["positive_control"]["seeded"], "POS_FOUND": controls["positive_control"]["found"],
        "TESTS_TOTAL": tests["total"], "POLICY_TESTS": tests["policy_parser"],
        "N_STAGES": len(rows), "N_GATED": sum(1 for r in rows if r["kind"] == "gated"),
        **repo_counts(),
        "DATA_JSON": json.dumps({"eval": data, "gate": gate_demo(), "reading": reading_examples(), "stages": rows}, ensure_ascii=False).replace("</", "<\\/"),
    }
    html = fill((SITE / "slides.html").read_text(encoding="utf-8"), values)
    check_publishable("slides.html", html, words)

    if prefix:
        html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex, nofollow">', 1)
    if out.exists():
        shutil.rmtree(out)
    site = out / prefix if prefix else out
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text(html, encoding="utf-8")
    for name in PUBLIC_IMAGES:
        image = ROOT / "assets/images" / name
        if image.is_file() and not image.read_bytes()[:40].startswith(b"version https://git-lfs"):
            shutil.copy(image, site / "assets" / name)
    if (ROOT / "assets/hunt-graph.jpg").is_file():
        shutil.copy(ROOT / "assets/hunt-graph.jpg", site / "assets/hunt-graph.jpg")
    if (ROOT / "documentations/assets/bb-huge-mark.webp").is_file():
        shutil.copy(ROOT / "documentations/assets/bb-huge-mark.webp", site / "assets/bb-huge-mark.webp")
    if (ROOT / "documentations/assets/favicon.ico").is_file():
        shutil.copy(ROOT / "documentations/assets/favicon.ico", site / "assets/favicon.ico")
    if (ROOT / "documentations/assets/target-leads.jpg").is_file():
        shutil.copy(ROOT / "documentations/assets/target-leads.jpg", site / "assets/target-leads.jpg")
    if (ROOT / "documentations/assets/bb-huge-cadence.gif").is_file():
        shutil.copy(ROOT / "documentations/assets/bb-huge-cadence.gif", site / "assets/bb-huge-cadence.gif")
    if (ROOT / "documentations/assets/ui").is_dir():
        shutil.copytree(ROOT / "documentations/assets/ui", site / "assets/ui", dirs_exist_ok=True)
    if prefix:
        (out / "404.html").write_text('<!doctype html><meta charset="utf-8"><title>404</title><p>404</p>', encoding="utf-8")
    else:
        (out / "404.html").write_text('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=./"><a href="./">Back to the slides</a>', encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return site / "index.html"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", default=str(ROOT / "_site/slides"))
    parser.add_argument("--prefix", default=None, help="optional unguessable prefix path")
    parser.add_argument("--no-local-slugs", action="store_true", help="skip the programs/ blocklist (CI has no programs/)")
    args = parser.parse_args()
    page = build(Path(args.out), use_local_slugs=not args.no_local_slugs, prefix=args.prefix or None)
    print(f"built {page} ({page.stat().st_size // 1024} KB)")
