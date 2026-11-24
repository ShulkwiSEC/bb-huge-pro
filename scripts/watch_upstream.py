#!/usr/bin/env python3
"""Watch the upstream projects bb-huge depends on, and report what moved since the last baseline.

    python scripts/watch_upstream.py                  # compare, print a markdown report (exit 0)
    python scripts/watch_upstream.py --report out.md  # also write the report to a file (empty file = nothing new)
    python scripts/watch_upstream.py --accept         # record today's versions as the new baseline (after you reviewed)

Two lists are watched, both recorded in upstream.lock.json:
  tools           the recon tools the pipeline calls (latest release tag, else latest tag, else newest commit)
  skill_sources   the repositories behind skills-lock.json (newest commit on the default branch)

It only reports. Agent skills are prompts that your agents will follow, so a skill update is read like a dependency
update that can run code: look at the diff before you accept it. Nothing is downloaded into the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "upstream.lock.json"
TOOLS = {
    "subfinder": "projectdiscovery/subfinder", "httpx": "projectdiscovery/httpx", "dnsx": "projectdiscovery/dnsx",
    "naabu": "projectdiscovery/naabu", "katana": "projectdiscovery/katana", "nuclei": "projectdiscovery/nuclei",
    "tlsx": "projectdiscovery/tlsx", "asnmap": "projectdiscovery/asnmap", "alterx": "projectdiscovery/alterx",
    "mapcidr": "projectdiscovery/mapcidr", "interactsh": "projectdiscovery/interactsh", "puredns": "d3mondev/puredns",
    "massdns": "blechschmidt/massdns", "amass": "owasp-amass/amass", "assetfinder": "tomnomnom/assetfinder",
    "waybackurls": "tomnomnom/waybackurls", "gau": "lc/gau", "subjs": "lc/subjs", "ffuf": "ffuf/ffuf",
    "gospider": "jaeles-project/gospider", "hakrawler": "hakluke/hakrawler", "jsluice": "BishopFox/jsluice",
    "sourcemapper": "denandz/sourcemapper", "subzy": "PentestPad/subzy", "dalfox": "hahwul/dalfox",
    "gitleaks": "gitleaks/gitleaks", "retire.js": "RetireJS/retire.js", "graphw00f": "dolevf/graphw00f",
    "wafw00f": "EnableSecurity/wafw00f", "arjun": "s0md3v/Arjun", "paramspider": "devanshbatham/ParamSpider",
    "s3scanner": "sa7mon/S3Scanner", "cloud_enum": "initstring/cloud_enum", "git-dumper": "arthaud/git-dumper",
    "theHarvester": "laramies/theHarvester", "whatweb": "urbanadventurer/WhatWeb", "trufflehog3": "feeltheajf/trufflehog3",
}


def token() -> str | None:
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def api(path: str):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "bb-huge-upstream-watch"}
    if (t := token()):
        headers["Authorization"] = f"Bearer {t}"
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.github.com{path}", headers=headers), timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def newest(repo: str) -> str | None:
    """Latest release tag, else the newest tag, else the newest commit (short sha)."""
    if (release := api(f"/repos/{repo}/releases/latest")) and release.get("tag_name"):
        return release["tag_name"]
    if (tags := api(f"/repos/{repo}/tags?per_page=1")):
        return tags[0]["name"]
    if (commits := api(f"/repos/{repo}/commits?per_page=1")):
        return commits[0]["sha"][:10]
    return None


def head(repo: str) -> str | None:
    commits = api(f"/repos/{repo}/commits?per_page=1")
    return commits[0]["sha"][:10] if commits else None


def skill_sources() -> list[str]:
    lock = json.loads((ROOT / "skills-lock.json").read_text(encoding="utf-8"))
    return sorted({entry["source"] for entry in lock["skills"].values() if entry.get("sourceType") == "github"})


def snapshot(fetch_newest=newest, fetch_head=head) -> dict:
    return {
        "checked": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "tools": {name: {"repo": repo, "version": fetch_newest(repo)} for name, repo in TOOLS.items()},
        "skill_sources": {repo: {"head": fetch_head(repo)} for repo in skill_sources()},
    }


def diff(old: dict, new: dict) -> dict:
    """What moved. A value that could not be fetched this time (None) is ignored, not reported as a change."""
    tools = [(n, old["tools"].get(n, {}).get("version"), v["version"], v["repo"]) for n, v in new["tools"].items()
             if v["version"] and old["tools"].get(n, {}).get("version") not in (None, v["version"])]
    new_tools = [(n, v["version"], v["repo"]) for n, v in new["tools"].items() if n not in old["tools"] and v["version"]]
    skills = [(r, old["skill_sources"].get(r, {}).get("head"), v["head"]) for r, v in new["skill_sources"].items()
              if v["head"] and old["skill_sources"].get(r, {}).get("head") not in (None, v["head"])]
    return {"tools": tools, "new_tools": new_tools, "skills": skills}


def render(changes: dict) -> str:
    if not any(changes.values()):
        return ""
    out = ["Upstream projects moved since the last baseline. Review, test, then run `python scripts/watch_upstream.py --accept` and commit `upstream.lock.json`.", ""]
    if changes["tools"]:
        out += ["### Recon tools", "", "| Tool | Was | Now | Link |", "|---|---|---|---|"]
        out += [f"| {n} | {a} | {b} | [{repo}](https://github.com/{repo}/releases) |" for n, a, b, repo in changes["tools"]] + [""]
    if changes["new_tools"]:
        out += ["### Tools added to the watch list", ""] + [f"- {n} {v} ([{r}](https://github.com/{r}))" for n, v, r in changes["new_tools"]] + [""]
    if changes["skills"]:
        out += ["### Skill sources", "",
                "Skills are prompts your agents will follow. Read the diff the way you would read a dependency update that can run code.", "",
                "| Source | Was | Now | Diff |", "|---|---|---|---|"]
        out += [f"| {r} | `{a}` | `{b}` | [compare](https://github.com/{r}/compare/{a}...{b}) |" for r, a, b in changes["skills"]] + [""]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report", help="write the markdown report here (empty file when nothing moved)")
    parser.add_argument("--accept", action="store_true", help="record today's versions as the new baseline")
    args = parser.parse_args()
    new = snapshot()
    if not LOCK.exists():
        LOCK.write_text(json.dumps(new, indent=1) + "\n", encoding="utf-8")
        print(f"No baseline yet: recorded {len(new['tools'])} tools and {len(new['skill_sources'])} skill sources in {LOCK.name}.")
        return 0
    old = json.loads(LOCK.read_text(encoding="utf-8"))
    report = render(diff(old, new))
    if args.report:
        Path(args.report).write_text(report, encoding="utf-8")
    print(report or "Nothing new upstream.")
    if args.accept:
        merged = {**new, "tools": {n: {**v, "version": v["version"] or old["tools"].get(n, {}).get("version")} for n, v in new["tools"].items()},
                  "skill_sources": {r: {"head": v["head"] or old["skill_sources"].get(r, {}).get("head")} for r, v in new["skill_sources"].items()}}
        LOCK.write_text(json.dumps(merged, indent=1) + "\n", encoding="utf-8")
        print(f"Baseline updated in {LOCK.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
