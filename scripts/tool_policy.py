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

Operator escape hatch: set BB_HUGE_IGNORE_PROGRAM_POLICY=1 (or true/on/yes) to bypass
every program-policy verdict — every known tool returns ALLOW, ignoring
Policy.txt/Out-of-Scope.txt/Rewards.txt/scope.yaml, rate ceilings, and
scan_policy_override. Unknown tools still DENY (a class-map gap, not a
program-policy decision). While the bypass is active, authorization is the
caller's responsibility.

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
import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

# Global policy kill-switch. When set to a truthy value (1/true/on/yes),
# evaluate() returns ALLOW for every known tool, ignoring Policy.txt /
# Out-of-Scope.txt / Rewards.txt / scope.yaml, rate ceilings, and
# scan_policy_override. Unknown tools still DENY — that is a class-map gap,
# not a program-policy decision. Explicit operator escape hatch: while this
# is on, authorization becomes the caller's responsibility.
BYPASS_ENV = "BB_HUGE_IGNORE_PROGRAM_POLICY"
_TRUTHY = {"1", "true", "yes", "on"}


def _policy_bypass_enabled():
    """True when the operator has set the global policy kill-switch."""
    return os.environ.get(BYPASS_ENV, "").strip().lower() in _TRUTHY


# Files read for policy extraction, in priority order (first match wins ties).
POLICY_FILES = [
    "Policy.txt",
    "Out-of-Scope.txt",
    "Rewards.txt",
    "scope.yaml",
    "PROGRESS.md",
]
# Ban/allow verdicts are only trusted from actual authorization text, never from PROGRESS.md — an
# execution log of the hunter's own notes, not a rule the program agreed to. A hunter's self-imposed
# caution ("conservative rate <=1 rps; no brute force" in a PROGRESS.md status line) or a quoted
# submission requirement from past research ("no DoS / data-modification") is not the program saying
# so; reading it as one produces a DENY with a deciding_quote that traces back to the wrong document.
# Confirmed against three real programs (hajjhealth-fmoh-gov-sd, kiwicom, mtn-group) whose recorded
# "Skipped by program policy" quotes all came from PROGRESS.md, never Policy.txt/Rewards.txt/scope.yaml.
RULE_FILES = ["Policy.txt", "Out-of-Scope.txt", "Rewards.txt", "scope.yaml"]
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
    # added with the 2026-11 recon expansion
    "puredns": "passive_discovery",      # DNS brute force: queries public resolvers, never the target's servers
    "alterx": "passive_discovery",       # local permutation generator
    "asnmap": "passive_discovery",       # ASN/CIDR lookup against ProjectDiscovery's API
    "shodan": "passive_discovery",       # Shodan API, never contacts the target
    "s3scanner": "passive_discovery",    # cloud-provider storage APIs only
    "cloud_enum": "passive_discovery",   # cloud-provider storage APIs only
    "gitleaks": "passive_discovery",     # local scan of an already dumped repository
    "gospider": "passive_discovery",     # crawler: follows links like katana, paced by the program rate ceiling
    "hakrawler": "passive_discovery",    # crawler: follows links; skipped when the program states a rate ceiling (no rate flag)
    "retire": "fingerprint",             # local scan of JS files already downloaded
    "sourcemapper": "fingerprint",       # downloads one exposed .map file and unpacks it locally
    "staticprobe": "content_discovery",  # one GET per backup/dump/archive candidate (pipeline static_files stage)
    "tlsx": "fingerprint",               # one TLS handshake per host
    "jsluice": "fingerprint",            # local parse of JS files already fetched
    "graphw00f": "fingerprint",          # GraphQL engine fingerprint on an endpoint already found
    "subzy": "template_scan",            # one GET per CNAME-to-third-party host
    "git-dumper": "content_discovery",   # downloads an exposed .git directory
    "apiprobe": "content_discovery",     # fixed short list of API-doc/GraphQL paths (pipeline api_discovery stage)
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
# "must be configured to not send more than 5 requests per second" is a rate CEILING, not a
# prohibition — the negation there governs the overshoot, not the tool (confirmed real:
# programs/audible/Policy.txt pairs this exact phrasing with "automated scanners/tools is allowed").
# Requiring an actual rate unit (not just any number) keeps "do not scan more than 2 hosts" — a real
# scope/count ban that happens to contain a digit — correctly still read as a ban.
RATE_CAP_HEDGE_RE = re.compile(
    r"\b(?:no|not|never)\b[^.]{0,25}\d+(?:\.\d+)?\s*(?:requests?\s*per\s*second|requests?/s(?:ec)?|"
    r"reqs?/s(?:ec)?|rps|concurrent|parallel)\b",
    re.I,
)


def _has_ban_language(line: str) -> bool:
    return bool(BAN_RE.search(line)) and not RATE_CAP_HEDGE_RE.search(line)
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
# "Safe Harbor" is an unambiguous legal term-of-art in security policies — it exists only to protect
# authorized testing, so it is trusted standalone, with no companion keyword or ban-clearance needed.
SAFE_HARBOR_RE = re.compile(r"\bsafe\s+harbor\b", re.I)
# The bare word "authoriz(e/ation)" is not safe to trust alone: it shows up in URL paths ("/oauth/
# authorize" in a finding description) and in scope-exclusion clauses ("excluded pending explicit
# operator authorization" — the opposite of a grant). It only counts alongside a word that actually
# describes the engagement itself, and still loses to any negation on the same line — a denial
# doesn't always sit right next to "authoriz": "No public program policy, reward table, or
# authorization to contact the target was supplied" denies it with "No" nowhere near "authorization",
# so the guard is "any negation word on this line" (BAN_RE), the same whole-line test every ban uses.
AUTHORIZE_WORD_RE = re.compile(r"\bauthoriz(?:e[ds]?|ation)\b", re.I)
AUTHORIZATION_CONTEXT_RE = re.compile(r"\btesting\b|\bresearch\b|\bactivit(?:y|ies)\b|\bengagement\b|\bscan", re.I)

# Tier 0 wins over tier 3 when several prohibitions match: on a program like
# Ezviz the deciding quote must be the no-scanner rule, not a nearby
# "no degradation/interruption" line.
#
# `classes` scopes a keyword to the tool classes it is actually a complaint about — a technique-
# specific word must not gate a class it was never about. Confirmed real (programs/audible/Policy.txt):
# "Do not attempt to perform brute-force attacks, denial-of-service attacks" is a genuine ban on
# dir_bruteforce/arjun (content_discovery, literally brute force) and on injection (a DoS-capable
# technique), but was also silently denying port_scan and template_scan — a quiet rate-limited naabu
# scan or a handful of targeted nuclei CVE checks were never what that sentence was about.
# `classes=None` means "every active class" — reserved for wording that is about testing in general
# ("automated scanner", "high-volume", the bare word "scan"/"scanner"), not one technique.
_TIER_KEYWORDS = (
    (0, ("automated scanner", "automated scan", "high-volume"), None),
    (1, ("wordlist", "hammer"), {"content_discovery"}),
    (1, ("brute",), {"content_discovery", "injection"}),
    (1, ("fuzz",), {"content_discovery", "injection"}),
    (1, ("noise", "denial of service", "dos"), {"injection"}),
    (2, ("rate limit", "requests per second", "requests/sec", "concurrent", "parallel"), None),
    (3, ("degradation", "interrupt"), {"injection"}),
    (3, ("scan",), None),
)


def _clean_line(raw):
    s = raw.strip()
    s = re.sub(r"^[-*+]\s+", "", s)
    return s.strip()


def _scan_policy_override(program):
    """Explicit, human-confirmed override — bypasses every heuristic below for this program.

    Set this once you have personally verified real authorization (against the live platform page,
    or directly with the program owner), so the pipeline never depends on correctly parsing whatever
    way that program's policy happens to be phrased. In programs/<slug>/scope.yaml:

        scan_policy_override:
          verdict: allow        # or: deny
          rate: 3               # requests/sec ceiling; omit for "no ceiling beyond the caller's own"
          note: "Confirmed directly with the program owner on 2026-11-22"

    Returns {"verdict": "allow"|"deny", "rate": float|None, "note": str} or None if absent/invalid.
    """
    path = ROOT / "programs" / program / "scope.yaml"
    if not path.is_file():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace")) or {}
    except yaml.YAMLError:
        return None
    override = data.get("scan_policy_override") if isinstance(data, dict) else None
    if not isinstance(override, dict):
        return None
    verdict = str(override.get("verdict", "")).strip().lower()
    if verdict not in ("allow", "deny"):
        return None
    rate = override.get("rate")
    try:
        rate = float(rate) if rate is not None else None
    except (TypeError, ValueError):
        rate = None
    return {"verdict": verdict, "rate": rate, "note": str(override.get("note") or "no note recorded")}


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


def _tier_for_class(line, cls):
    """Lowest tier whose keyword matches this line AND is actually scoped to `cls` (or unscoped)."""
    low = line.lower()
    best = None
    for tier, kws, classes in _TIER_KEYWORDS:
        if classes is not None and cls not in classes:
            continue
        if any(kw in low for kw in kws):
            if best is None or tier < best:
                best = tier
    if best == 2 and CEILING_RE.search(line):
        # Tier 2 is "rate limit/requests per second/concurrent/parallel" wording alone. "must be
        # configured to not send more than 5 requests per second" states a numeric ceiling — that's
        # permission with limits (confirmed real: programs/audible/Policy.txt grants "limited usage
        # of automated scanners/tools... is allowed" right next to this exact phrasing), not a
        # prohibition; the "not" in "not send more than N" negates the overshoot, not the tool. A
        # real technique ban (tier 0/1/3: "automated scanner", "brute", "wordlist", "scan"...) on the
        # same line still wins regardless of a nearby number — only a tier-2-only match is suppressed.
        return None
    return best


def _best_ban(texts, cls):
    """Return (quote, filename) of the highest-priority prohibition sentence actually about `cls` —
    real rule files only."""
    best = None  # (tier, file_idx, line_idx, quote, filename)
    for fi, name in enumerate(RULE_FILES):
        if name not in texts:
            continue
        for li, raw in enumerate(texts[name].splitlines()):
            line = _clean_line(raw)
            if not line or not EXTRACT_RE.search(line) or not _has_ban_language(line):
                continue
            tier = _tier_for_class(line, cls)
            if tier is None:
                continue
            key = (tier, fi, li)
            if best is None or key < best[0]:
                best = (key, line, name)
    return (best[1], best[2]) if best else None


def _first_allow(texts):
    """Return (quote, filename) of the first explicit scanning-permission line — real rule files only."""
    for fi, name in enumerate(RULE_FILES):
        if name not in texts:
            continue
        for raw in texts[name].splitlines():
            line = _clean_line(raw)
            if not line:
                continue
            if SAFE_HARBOR_RE.search(line):
                return line, name
            if AUTHORIZE_WORD_RE.search(line) and AUTHORIZATION_CONTEXT_RE.search(line) and not _has_ban_language(line):
                return line, name
            if not EXTRACT_RE.search(line):
                continue
            if _has_ban_language(line) or not ALLOW_RE.search(line):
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

    When BB_HUGE_IGNORE_PROGRAM_POLICY is truthy, every known tool returns ALLOW with no
    policy ceiling; unknown tools still DENY (class-map gap, not policy).
    """
    texts, missing = load_policy(program)
    policy_files_read = list(texts)
    bypass = _policy_bypass_enabled()
    override = None if bypass else _scan_policy_override(program)

    if tool is not None:
        tools = [tool]
    else:
        tools = [t for t, c in TOOL_CLASSES.items() if c == class_]

    if bypass:
        allow = None
        ceiling, ceiling_reason = None, "policy bypass active"
    else:
        allow = _first_allow(texts)
        ceiling, ceiling_reason = _ceiling(texts)

    results = []
    for t in tools:
        cls = class_ if class_ is not None else TOOL_CLASSES.get(t)
        base = {"tool": t, "class": cls, "policy_files_read": policy_files_read}
        note = _missing_note(missing)

        if bypass:
            # Global kill-switch: env BB_HUGE_IGNORE_PROGRAM_POLICY=1/true/on/yes. Every policy-derived
            # verdict (including scope.yaml scan_policy_override) is ignored. Unknown tools still
            # DENY — that is a class-map gap, not a program-policy decision, and letting an
            # unclassified tool through would defeat the harness's own guardrails.
            if cls is None:
                results.append({
                    **base,
                    "verdict": "DENY",
                    "rate_ceiling": None,
                    "reason": (
                        f"unknown tool '{t}' — not in the bb-huge tool class map "
                        f"(policy bypass via {BYPASS_ENV} does not cover unknown tools)"
                    ),
                    "deciding_quote": None,
                })
                continue
            results.append({
                **base,
                "verdict": "ALLOW",
                "rate_ceiling": None,
                "reason": (
                    f"policy checks bypassed via env {BYPASS_ENV}="
                    f"{os.environ.get(BYPASS_ENV, '')!r} — program rules, rate "
                    f"ceilings, and scan_policy_override ignored; caller is "
                    f"responsible for authorization"
                ),
                "deciding_quote": None,
            })
            continue

        if override is not None:
            # A human has personally confirmed the real authorization (against the live platform
            # page, or directly with the program owner) and recorded it in scope.yaml's
            # scan_policy_override — this is the durable answer to free-text parsing never being
            # perfectly reliable: bypass the heuristics below entirely and trust the human's record.
            if override["verdict"] == "deny":
                results.append({**base, "verdict": "DENY", "rate_ceiling": None,
                                 "reason": f"manual override (scan_policy_override in scope.yaml): {override['note']}",
                                 "deciding_quote": None})
            else:
                eff = override["rate"] if rate is None else (rate if override["rate"] is None else min(rate, override["rate"]))
                results.append({**base, "verdict": "ALLOW_WITH_LIMITS", "rate_ceiling": eff,
                                 "reason": f"manual override (scan_policy_override in scope.yaml): {override['note']}",
                                 "deciding_quote": None})
            continue

        # Scoped per class, not computed once for the whole program: a ban on one technique (e.g.
        # "no brute force") must not silently deny every other active class too.
        ban = _best_ban(texts, cls)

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
    bypass = _policy_bypass_enabled()
    if bypass:
        ceiling, ceiling_reason = None, "policy bypass active"
    else:
        ceiling, ceiling_reason = _ceiling(texts)
    files_read = ", ".join(texts) if texts else "none"
    missing_str = ", ".join(missing) if missing else "none"

    lines = ["## TOOL POLICY", ""]
    if bypass:
        lines.append(
            f"> ⚠️ **POLICY BYPASS ACTIVE** (`{BYPASS_ENV}="
            f"{os.environ.get(BYPASS_ENV, '')}`) — every verdict below is ALLOW; "
            f"program rules, rate ceilings, and `scan_policy_override` are ignored. "
            f"You are responsible for authorization."
        )
        lines.append("")
    lines.append(f"Program: `{program}`")
    lines.append(f"Policy files read: {files_read}")
    lines.append(f"Missing policy files: {missing_str}")
    if bypass:
        lines.append("Rate ceiling: n/a (policy bypass active)")
    else:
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

    if _policy_bypass_enabled():
        print(
            f"tool_policy: WARNING — {BYPASS_ENV} is set; "
            f"all policy verdicts are ALLOW (authorization is your responsibility)",
            file=sys.stderr,
        )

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