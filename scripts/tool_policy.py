#!/usr/bin/env python3
"""Mechanical per-tool policy verdicts for bb-huge hunting lanes.

Reads a program workspace's own rule files (Policy.txt, Out-of-Scope.txt,
Rewards.txt, scope.yaml, PROGRESS.md — whatever exists; missing files are
noted) and returns ALLOW / ALLOW_WITH_LIMITS / DENY per tool. Permission is
never assumed: an unknown tool or an unreadable program policy DENYs with
the reason. Passive classes (discovery/fingerprint) get ALLOW plus a rate
ceiling (explicit "N requests per second" from policy text, else a
conservative 1 rps). Active scanner classes DENY when the rules contain an
automation/high-volume/scan prohibition (the deciding sentence is quoted),
ALLOW_WITH_LIMITS only when the rules explicitly permit scanning (quote
required, caller --rate required, fail closed without it), and otherwise
DENY fail-closed.

Usage:
  scripts/tool_policy.py --program <slug> --tool <name> [--rate N] [--json]
  scripts/tool_policy.py --program <slug> --class <class> [--rate N] [--json]
  scripts/tool_policy.py --program <slug> [--tool/--class ...] --brief

Exit codes: 0 = evaluated, no DENY; 2 = at least one DENY; 1 = cannot
evaluate (missing --program / bad usage). --brief always exits 0 (it is a
rendering request for make_brief.py). toolrun.py imports evaluate() and
does not shell out.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Files read for policy extraction, in priority order (first match wins ties).
POLICY_FILES = [
    "Policy.txt",
    "Out-of-Scope.txt",
    "Rewards.txt",
    "scope.yaml",
    "PROGRESS.md",
]
# Rate-ceiling numbers are only trusted from actual rule text, not from
# PROGRESS.md (an execution log full of stale hunt notes).
CEILING_FILES = ["Policy.txt", "Rewards.txt", "scope.yaml"]

# Every harness tool mapped to exactly one class (fixed list — profiles must match).
TOOL_CLASSES = {
    "subfinder": "passive_discovery",
    "dnsx": "passive_discovery",
    "gau": "passive_discovery",
    "waybackurls": "passive_discovery",
    "katana": "passive_discovery",
    "amass": "passive_discovery",
    "httpx": "fingerprint",
    "whatweb": "fingerprint",
    "wafw00f": "fingerprint",
    "httpx-toolkit": "fingerprint",
    "ffuf": "content_discovery",
    "feroxbuster": "content_discovery",
    "gobuster": "content_discovery",
    "wfuzz": "content_discovery",
    "nuclei": "template_scan",
    "sqlmap": "injection",
    "dalfox": "injection",
    "naabu": "port_scan",
    "nmap": "port_scan",
    "masscan": "port_scan",
    "nikto": "audit",
    # added with the 2026-11 recon flow (ReconX-shaped pipeline)
    "dirb": "content_discovery",         # wordlist brute force of paths
    "arjun": "content_discovery",        # wordlist brute force of parameters
    "paramspider": "passive_discovery",  # web-archive only, never contacts the target
    "theharvester": "passive_discovery",  # OSINT sources only
    "subjs": "fingerprint",              # one GET per page to list its <script src>
    "fuzzhttpbypass": "injection",       # active 403/401 access-control bypass attempts (carlospolop/fuzzhttpbypass)
}
PASSIVE_CLASSES = {"passive_discovery", "fingerprint"}

# Spec'd extraction regex over the rule text (case-insensitive); the matched
# sentence becomes the deciding quote.
EXTRACT_RE = re.compile(
    r"automated scanner|high-volume|wordlist|fuzz|fuzzing|brute|rate limit|"
    r"requests per second|concurrent|parallel|degradation|interrupt|DoS|"
    r"denial of service|noise|hammer|scan",
    re.I,
)
BAN_RE = re.compile(
    r"\bno\b|\bnot\b|\bnever\b|\bprohibit|\bforbid|\bban(?:ned)?\b|\bwithout\b|"
    r"\bavoid\b|\bdisallow|\bmust\s+not\b|\bshould\s+not\b|\bdo\s+not\b",
    re.I,
)
ALLOW_RE = re.compile(
    r"\ballowed?\b|\bpermitted?\b|\bsanctioned\b|\bis acceptable\b|"
    r"\bare acceptable\b|\bfeel\s+free\b|\bwelcome\s+to\b",
    re.I,
)
CEILING_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:requests?\s*per\s*second|requests?/s(?:ec)?|"
    r"reqs?/s(?:ec)?|rps)\b",
    re.I,
)

# Tier 0 wins over tier 3 when several prohibitions match: on a program like
# Ezviz the deciding quote must be the no-scanner rule, not a nearby
# "no degradation/interruption" line.
_TIER_KEYWORDS = (
    (0, ("automated scanner", "automated scan", "high-volume")),
    (1, ("wordlist", "fuzz", "brute", "noise", "hammer", "denial of service", "dos")),
    (2, ("rate limit", "requests per second", "requests/sec", "concurrent", "parallel")),
    (3, ("degradation", "interrupt", "scan")),
)


def _clean_line(raw):
    s = raw.strip()
    s = re.sub(r"^[-*+]\s+", "", s)
    return s.strip()


def load_policy(program):
    """Return ({filename: text}, [missing filenames]) for a program workspace."""
    ws = ROOT / "programs" / program
    texts, missing = {}, []
    for name in POLICY_FILES:
        path = ws / name
        if path.is_file():
            try:
                texts[name] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                missing.append(name)
        else:
            missing.append(name)
    return texts, missing


def _tier(line):
    low = line.lower()
    best = None
    for tier, kws in _TIER_KEYWORDS:
        if any(kw in low for kw in kws):
            if best is None or tier < best:
                best = tier
    return best


def _best_ban(texts):
    """Return (quote, filename) of the highest-priority prohibition sentence."""
    best = None  # (tier, file_idx, line_idx, quote, filename)
    for fi, name in enumerate(POLICY_FILES):
        if name not in texts:
            continue
        for li, raw in enumerate(texts[name].splitlines()):
            line = _clean_line(raw)
            if not line or not EXTRACT_RE.search(line) or not BAN_RE.search(line):
                continue
            tier = _tier(line)
            if tier is None:
                continue
            key = (tier, fi, li)
            if best is None or key < best[0]:
                best = (key, line, name)
    return (best[1], best[2]) if best else None


def _first_allow(texts):
    """Return (quote, filename) of the first explicit scanning-permission line."""
    for fi, name in enumerate(POLICY_FILES):
        if name not in texts:
            continue
        for raw in texts[name].splitlines():
            line = _clean_line(raw)
            if not line or not EXTRACT_RE.search(line):
                continue
            if BAN_RE.search(line) or not ALLOW_RE.search(line):
                continue
            return line, name
    return None


def _ceiling(texts):
    """Return (rate_ceiling, reason) from policy text or the conservative default."""
    for name in CEILING_FILES:
        if name not in texts:
            continue
        for m in CEILING_RE.finditer(texts[name]):
            val = float(m.group(1))
            if val > 0:
                return val, f"explicit rate ceiling {val:g} rps from program rules ({name})"
    return 1, "no explicit rate in program rules — conservative default"


def _missing_note(missing):
    if not missing:
        return ""
    return "; missing policy files: " + ", ".join(missing)


def evaluate(program, tool=None, class_=None, rate=None):
    """Evaluate one tool (optionally with a class override) against program rules.

    Returns a list with one dict per tool:
    {tool, class, verdict, rate_ceiling, reason, deciding_quote, policy_files_read}
    """
    texts, missing = load_policy(program)
    policy_files_read = list(texts)

    if tool is not None:
        tools = [tool]
    else:
        tools = [t for t, c in TOOL_CLASSES.items() if c == class_]

    ban = _best_ban(texts)
    allow = _first_allow(texts)
    ceiling, ceiling_reason = _ceiling(texts)

    results = []
    for t in tools:
        cls = class_ if class_ is not None else TOOL_CLASSES.get(t)
        base = {"tool": t, "class": cls, "policy_files_read": policy_files_read}
        note = _missing_note(missing)

        if not texts:
            results.append({
                **base,
                "verdict": "DENY",
                "rate_ceiling": None,
                "reason": (
                    f"program policy unreadable: none of {', '.join(POLICY_FILES)} "
                    f"found under programs/{program}"
                ),
                "deciding_quote": None,
            })
            continue

        if cls is None:
            results.append({
                **base,
                "verdict": "DENY",
                "rate_ceiling": None,
                "reason": f"unknown tool '{t}' — not in the bb-huge tool class map",
                "deciding_quote": None,
            })
            continue

        if cls in PASSIVE_CLASSES:
            reason = (
                f"passive class ({cls}) — program rules do not prohibit it; "
                f"{ceiling_reason}"
            )
            if rate is not None and rate > ceiling:
                reason += f"; requested {rate:g} rps exceeds ceiling and is clamped"
            results.append({
                **base,
                "verdict": "ALLOW",
                "rate_ceiling": ceiling,
                "reason": reason + note,
                "deciding_quote": None,
            })
            continue

        # Active classes: prohibition wins, explicit permission next, else fail closed.
        if ban:
            results.append({
                **base,
                "verdict": "DENY",
                "rate_ceiling": None,
                "reason": (
                    f"class {cls} is prohibited by the program's automation/"
                    f"high-volume/scan rules" + note
                ),
                "deciding_quote": ban[0],
            })
            continue

        if allow:
            quote, _ = allow
            if rate is None:
                results.append({
                    **base,
                    "verdict": "ALLOW_WITH_LIMITS",
                    "rate_ceiling": None,
                    "reason": (
                        "program rules explicitly permit scanning; fail closed "
                        "until the caller supplies --rate"
                    ) + note,
                    "deciding_quote": quote,
                })
            else:
                eff = rate if ceiling is None else min(rate, ceiling)
                extra = "" if ceiling is None else f" (policy ceiling {ceiling:g} rps)"
                results.append({
                    **base,
                    "verdict": "ALLOW_WITH_LIMITS",
                    "rate_ceiling": eff,
                    "reason": (
                        f"program rules explicitly permit scanning; caller rate "
                        f"{rate:g} rps accepted{extra}"
                    ) + note,
                    "deciding_quote": quote,
                })
            continue

        results.append({
            **base,
            "verdict": "DENY",
            "rate_ceiling": None,
            "reason": (
                f"class {cls} is active and the program rules contain no explicit "
                f"scanning permission — fail closed" + note
            ),
            "deciding_quote": None,
        })
    return results


def render_brief(program, results, rate=None):
    """Markdown `## TOOL POLICY` section for make_brief.py."""
    texts, missing = load_policy(program)
    ceiling, ceiling_reason = _ceiling(texts)
    files_read = ", ".join(texts) if texts else "none"
    missing_str = ", ".join(missing) if missing else "none"

    lines = ["## TOOL POLICY", ""]
    lines.append(f"Program: `{program}`")
    lines.append(f"Policy files read: {files_read}")
    lines.append(f"Missing policy files: {missing_str}")
    lines.append(f"Rate ceiling: {ceiling:g} rps ({ceiling_reason})")
    lines.append("")
    lines.append("| tool | class | verdict | rate ceiling |")
    lines.append("| --- | --- | --- | --- |")
    for r in results:
        rc = r["rate_ceiling"]
        rc_s = f"{rc:g}" if isinstance(rc, (int, float)) else "—"
        lines.append(
            f"| {r['tool']} | {r['class'] or '—'} | {r['verdict']} | {rc_s} |"
        )
    quotes = []
    for r in results:
        q = r["deciding_quote"]
        if q and q not in quotes:
            quotes.append(q)
    if quotes:
        lines.append("")
        lines.append("Deciding quotes:")
        for q in quotes:
            lines.append(f'- "{q}"')
    lines.append("")
    lines.append(
        "policy is enforced mechanically by scripts/toolrun.py — a lane "
        "cannot run a denied tool."
    )
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Mechanical per-tool policy verdict from a program's own rules."
    )
    ap.add_argument("--program", help="program workspace slug under programs/")
    ap.add_argument("--tool", help="tool name to evaluate")
    ap.add_argument(
        "--class",
        action="append",
        dest="classes",
        help="tool class to evaluate (repeatable)",
    )
    ap.add_argument("--rate", type=float, help="rate (rps) the caller wants")
    ap.add_argument("--json", action="store_true", help="JSON output")
    ap.add_argument(
        "--brief",
        action="store_true",
        help="print the ## TOOL POLICY markdown section (for make_brief.py)",
    )
    args = ap.parse_args(argv)

    if not args.program:
        print(
            "tool_policy: policy verdicts require --program <slug> (fail closed)",
            file=sys.stderr,
        )
        return 1
    if not args.tool and not args.classes and not args.brief:
        print("tool_policy: specify --tool, --class, or --brief", file=sys.stderr)
        return 1
    known_classes = set(TOOL_CLASSES.values())
    for c in args.classes or []:
        if c not in known_classes:
            print(f"tool_policy: unknown class '{c}'", file=sys.stderr)
            return 1

    tools = []
    if args.tool:
        tools.append(args.tool)
    for c in args.classes or []:
        tools.extend(t for t, tc in TOOL_CLASSES.items() if tc == c)

    results = []
    for t in tools:
        results.extend(evaluate(args.program, tool=t, rate=args.rate))

    if args.brief:
        selected = results if results else [
            r for t in TOOL_CLASSES for r in evaluate(args.program, tool=t)
        ]
        sys.stdout.write(render_brief(args.program, selected, rate=args.rate))
        return 0

    if args.json:
        payload = results[0] if len(results) == 1 else results
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for r in results:
            rc = r["rate_ceiling"]
            rc_s = f"{rc:g}" if isinstance(rc, (int, float)) else "-"
            print(
                f"{r['verdict']:<19} {r['tool']:<16} "
                f"{(r['class'] or '-'):<20} ceiling={rc_s:<6} "
                f"quote={r['deciding_quote']!r} :: {r['reason']}"
            )
    return 2 if any(r["verdict"] == "DENY" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
