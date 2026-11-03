#!/usr/bin/env python3
"""Bounded, scope-guarded runner for policy-gated bb-huge tool profiles.

Never accepts a free-form command: --tool must resolve to a profile under
.opencode/skills/bb-huge/references/tools/profiles/. Every run passes, in order: profile validity, the
tool_policy verdict for the program (imported as a module — DENY exits 2
with the deciding quote; ALLOW_WITH_LIMITS without an explicit --rate also
exits 2), a scope guard over scope.yaml + Scope.txt + Out-of-Scope.txt
(exit 4, out-of-scope rules matched literally from bullet lines), tool
availability (exit 3), then mechanical limits (rate/threads/budget) before
one shell-free Popen in its own session, killed as a process group on
budget timeout. Output is normalized through the profile parser into
normalized.jsonl and a manifest.json records the full run.

Exit codes:
  0  success (or a passing --dry-run)
  1  bad arguments / missing profile / missing wordlist / templates
  2  policy DENY, or ALLOW_WITH_LIMITS without explicit --rate
  3  tool binary not installed (install hint from the profile)
  4  scope refusal (target out of scope, or out-of-scope rule matched)
  5  the run itself failed (non-zero tool exit, timeout kill, spawn error)

Usage:
  scripts/toolrun.py --program <slug> --tool <name> --target <host-or-url>
      [--targets-file PATH] [--class CLASS] [--rate RPS] [--threads N]
      [--budget-seconds S] [--budget-requests N] [--templates DIR]
      [--wordlist PATH] [--out DIR] [--dry-run] [--json]
"""

import argparse
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import tool_inventory  # noqa: E402  (probe_version)
import tool_policy  # noqa: E402  (evaluate — never shell out to it)

PROFILES_DIR = ROOT / ".opencode" / "skills" / "bb-huge" / "references" / "tools" / "profiles"
DEFAULT_OUT = ROOT / ".opencode" / "skills" / "bb-huge" / "references" / "tools" / "runs"
DEFAULT_WORDLIST = ROOT / ".opencode" / "skills" / "bb-huge" / "references" / "tools" / "wordlists" / "common-small.txt"
MAX_OUTPUT_LINES = 5000

EXIT_ARGS = 1
EXIT_POLICY = 2
EXIT_NO_TOOL = 3
EXIT_SCOPE = 4
EXIT_RUN = 5

HOST_RE = re.compile(
    r"^(?:\*\.)?[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$"
)
PLACEHOLDER_RE = re.compile(r"\{[A-Z_]+\}")


def die(code, msg):
    print(f"toolrun: {msg}", file=sys.stderr)
    sys.exit(code)


def _utcnow():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- scope ----

def host_from_target(target):
    s = target.strip()
    if not s:
        return None
    if "://" in s:
        host = urlparse(s).hostname
    else:
        s = s.split("/")[0]
        s = s.split(":")[0]
        host = s or None
    return host.lower().rstrip(".") if host else None


def _pattern_token(line):
    """Bare host/wildcard entry from a list line, else None."""
    s = line.strip()
    s = re.sub(r"^[-*]\s+", "", s)
    s = s.split("#", 1)[0].strip()
    s = s.strip().strip("`").strip('"').strip("'")
    if HOST_RE.match(s):
        return s.lower()
    return None


def load_scope(program):
    """Parse in-scope patterns and out-of-scope rules for a program.

    In-scope: bare hosts/wildcards from scope.yaml and Scope.txt.
    Out-of-scope: hosts/wildcards found ONLY on bullet lines of
    Out-of-Scope.txt (the file is authoritative; continuation prose such as
    the Ezviz re-inclusion note is not a bullet and is never treated as a
    ban — t/test/pb prefixes are NOT an automatic ban).
    """
    ws = ROOT / "programs" / program
    in_patterns = []  # (pattern, source)
    oos_rules = []  # (pattern, rule_line)
    missing = []

    for name in ("scope.yaml", "Scope.txt"):
        path = ws / name
        if not path.is_file():
            missing.append(name)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for raw in text.splitlines():
            tok = _pattern_token(raw)
            if tok and (tok, name) not in in_patterns:
                in_patterns.append((tok, name))

    oos_path = ws / "Out-of-Scope.txt"
    if not oos_path.is_file():
        missing.append("Out-of-Scope.txt")
    else:
        for raw in oos_path.read_text(encoding="utf-8", errors="replace").splitlines():
            st = raw.strip()
            if not (st.startswith("-") or st.startswith("*")):
                continue  # bullet lines only — continuation prose is not a rule
            for m in re.finditer(r"(?:\*\.)?[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}", st):
                tok = m.group(0).lower()
                if HOST_RE.match(tok):
                    oos_rules.append((tok, st))

    return {
        "workspace": str(ws),
        "in_scope_patterns": in_patterns,
        "out_of_scope_rules": oos_rules,
        "missing_scope_files": missing,
    }


def _host_matches(host, pattern):
    if pattern.startswith("*."):
        suffix = pattern[1:]  # ".example.tld"
        return host.endswith(suffix) and len(host) > len(suffix)
    return host == pattern


def scope_check(scope, targets):
    """Return (hosts, matched, None) or die(4) on the first refusal."""
    in_patterns = scope["in_scope_patterns"]
    if not in_patterns:
        die(
            EXIT_SCOPE,
            "scope refusal: no in-scope host patterns could be parsed from "
            "scope.yaml/Scope.txt — fail closed",
        )
    hosts, matched = [], {}
    for t in targets:
        host = host_from_target(t)
        if not host:
            die(EXIT_SCOPE, f"scope refusal for {t!r}: cannot parse a host from target")
        # Out-of-scope wins even when an in-scope wildcard also matches.
        for pat, rule in scope["out_of_scope_rules"]:
            if _host_matches(host, pat):
                die(
                    EXIT_SCOPE,
                    f"scope refusal for {t!r}: matches out-of-scope pattern "
                    f"'{pat}' — rule: {rule}",
                )
        hit = next((p for p, _ in in_patterns if _host_matches(host, p)), None)
        if hit is None:
            pats = ", ".join(p for p, _ in in_patterns)
            die(
                EXIT_SCOPE,
                f"scope refusal for {t!r}: host '{host}' matches no in-scope "
                f"pattern (patterns: {pats})",
            )
        hosts.append(host)
        matched[host] = hit
    return hosts, matched, None


# ------------------------------------------------------------- parsers ----

def _read_lines(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def parse_line_list(path):
    return [{"line": s} for s in (l.strip() for l in _read_lines(path)) if s]


def parse_httpx_json(path):
    recs = []
    for line in _read_lines(path):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            # spec'd logical fields with the installed PD httpx JSON names
            # (status_code/host_ip) plus the spec'd aliases when present
            keys = ("url", "status", "status_code", "title", "tech", "ip",
                    "host_ip", "location")
            rec = {k: obj[k] for k in keys if k in obj}
            recs.append(rec or obj)
    return recs


def parse_jsonl(path, subset=None):
    recs = []
    for line in _read_lines(path):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            recs.append({"line": line})
            continue
        if subset and isinstance(obj, dict):
            rec = {k: obj[k] for k in subset if k in obj}
            recs.append(rec or obj)
        else:
            recs.append(obj)
    return recs


def parse_ffuf_json(path):
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    results = data.get("results", []) if isinstance(data, dict) else data
    recs = []
    for r in results or []:
        if isinstance(r, dict):
            recs.append({
                k: r[k]
                for k in ("url", "status", "length", "words", "lines", "redirectlocation")
                if k in r
            } or r)
    return recs


def parse_whatweb_json(path):
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    return data if isinstance(data, list) else [data]


def parse_nikto_json(path):
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    if isinstance(data, dict):
        host = {k: data[k] for k in ("host", "ip", "port") if k in data}
        vulns = data.get("vulnerabilities") or []
        return [{**host, "vulnerability": v} for v in vulns]
    if isinstance(data, list):
        return data
    return [{"raw": data}]


def parse_wfuzz_json(path):
    data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    return data if isinstance(data, list) else [data]


def parse_gobuster_line(path):
    recs = []
    for raw in _read_lines(path):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^(\S+)\s+\(Status:\s*(\d{3})\)(?:\s+\[Size:\s*(\d+)\])?", s)
        if m:
            rec = {"path": m.group(1), "status": int(m.group(2))}
            if m.group(3):
                rec["size"] = int(m.group(3))
            recs.append(rec)
        else:
            recs.append({"line": s})
    return recs


def parse_ferox_line(path):
    recs = []
    for raw in _read_lines(path):
        s = raw.strip()
        if not s:
            continue
        m = re.match(r"^(\d{3})\s+(\d+)\s+(\S+)", s)
        if m:
            recs.append({"status": int(m.group(1)), "size": int(m.group(2)), "url": m.group(3)})
        else:
            recs.append({"line": s})
    return recs


def parse_masscan_line(path):
    recs = []
    for raw in _read_lines(path):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) >= 4 and parts[0] == "open":
            recs.append({
                "state": parts[0],
                "proto": parts[1],
                "port": int(parts[2]) if parts[2].isdigit() else parts[2],
                "ip": parts[3],
            })
        else:
            recs.append({"line": s})
    return recs


def parse_nmap_gnmap(path):
    recs = []
    for raw in _read_lines(path):
        if not raw.startswith("Host:"):
            continue
        m = re.match(r"^Host:\s+(\S+)", raw)
        host = m.group(1) if m else "?"
        pm = re.search(r"Ports:\s+([^\t]+)", raw)
        if not pm:
            continue
        for entry in pm.group(1).split(","):
            entry = entry.strip()
            if not entry or "/open/" not in entry:
                continue
            fields = entry.split("/")
            # port/state/proto/owner/service/version/rpc/info
            recs.append({
                "host": host,
                "port": int(fields[0]) if fields[0].isdigit() else fields[0],
                "state": fields[1],
                "proto": fields[2],
                "service": fields[4] if len(fields) > 4 else "",
            })
    return recs


def parse_sqlmap_log(path):
    markers = (
        "might be injectable",
        "is vulnerable",
        "payload:",
        "back-end dbms",
        "identified the following injection",
    )
    recs = []
    for raw in _read_lines(path):
        s = raw.strip()
        low = s.lower()
        if "not injectable" in low or "does not seem" in low:
            continue
        if any(mk in low for mk in markers):
            recs.append({"type": "sqlmap_finding", "line": s})
    return recs


PARSERS = {
    "line_list": parse_line_list,
    "httpx_json": parse_httpx_json,
    "gau_jsonl": lambda p: parse_jsonl(p),
    "nuclei_jsonl": lambda p: parse_jsonl(p),
    "ffuf_json": parse_ffuf_json,
    "whatweb_json": parse_whatweb_json,
    "nikto_json": parse_nikto_json,
    "wfuzz_json": parse_wfuzz_json,
    "gobuster_line": parse_gobuster_line,
    "ferox_line": parse_ferox_line,
    "masscan_line": parse_masscan_line,
    "nmap_gnmap": parse_nmap_gnmap,
    "sqlmap_log": parse_sqlmap_log,
}


# --------------------------------------------------------------- limits ---

def fmt_rate(rate):
    rate = float(rate)
    return str(int(rate)) if rate.is_integer() else str(rate)


def cap_file(path, limit=MAX_OUTPUT_LINES):
    """Cap a capture file at `limit` lines; return (total_lines, truncated)."""
    if not path.is_file():
        return 0, False
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    total = len(lines)
    if total > limit:
        with open(path, "w", encoding="utf-8", errors="replace") as fh:
            fh.writelines(lines[:limit])
        return total, True
    return total, False


def tail_lines(path, n=15):
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-n:])


# ----------------------------------------------------------------- main ---

def build_arg_parser():
    ap = argparse.ArgumentParser(
        description="Bounded, scope-guarded runner for bb-huge tool profiles."
    )
    ap.add_argument("--program", required=True, help="program workspace slug")
    ap.add_argument("--tool", required=True, help="tool name (must have a profile)")
    ap.add_argument("--target", action="append", default=[], help="host or URL (repeatable)")
    ap.add_argument("--targets-file", help="file with one target per line")
    ap.add_argument("--class", dest="class_", help="tool class (default: profile class)")
    ap.add_argument("--rate", type=float, help="rate rps (default: policy ceiling)")
    ap.add_argument("--threads", type=int, help="threads (default: profile)")
    ap.add_argument("--budget-seconds", type=int, default=60, help="wall-clock budget (default 60)")
    ap.add_argument(
        "--budget-requests",
        type=int,
        default=0,
        help="request budget (0 = unset); translated into a rate cap",
    )
    ap.add_argument("--templates", help="nuclei template dir (required by the nuclei profile)")
    ap.add_argument("--wordlist", help="wordlist path (default: common-small.txt)")
    ap.add_argument("--out", help="output root (default: .opencode/skills/bb-huge/references/tools/runs/)")
    ap.add_argument("--dry-run", action="store_true", help="checks 1-4 only, run nothing")
    ap.add_argument("--json", action="store_true", help="JSON summary")
    return ap


def main(argv=None):
    args = build_arg_parser().parse_args(argv)

    # ---- check 1: args + profile -------------------------------------
    tool = args.tool
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", tool):
        die(EXIT_ARGS, f"invalid tool name {tool!r}")
    profile_path = PROFILES_DIR / f"{tool}.json"
    if not profile_path.is_file():
        die(EXIT_ARGS, f"no profile at {profile_path} — unknown tool {tool!r}")
    try:
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        die(EXIT_ARGS, f"profile {profile_path} unreadable: {exc}")

    cls = args.class_ or profile.get("class")
    known_classes = set(tool_policy.TOOL_CLASSES.values())
    if cls not in known_classes:
        die(EXIT_ARGS, f"invalid class {cls!r} (known: {', '.join(sorted(known_classes))})")
    if args.budget_seconds < 1:
        die(EXIT_ARGS, "--budget-seconds must be >= 1")
    if args.budget_requests < 0:
        die(EXIT_ARGS, "--budget-requests must be >= 0")
    if args.threads is not None and args.threads < 1:
        die(EXIT_ARGS, "--threads must be >= 1")
    if args.rate is not None and args.rate <= 0:
        die(EXIT_ARGS, "--rate must be > 0")

    targets = list(args.target)
    if args.targets_file:
        tf = Path(args.targets_file)
        if not tf.is_file():
            die(EXIT_ARGS, f"--targets-file not found: {tf}")
        for line in tf.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                targets.append(s)
    seen = set()
    targets = [t for t in targets if not (t in seen or seen.add(t))]
    if not targets:
        die(EXIT_ARGS, "no targets supplied (--target/--targets-file)")

    argv_template = profile.get("argv") or []
    if not argv_template:
        die(EXIT_ARGS, f"profile {profile_path} has no argv")
    if not isinstance(argv_template, list):
        die(EXIT_ARGS, f"profile {profile_path} argv must be a list")

    # ---- check 2: policy verdict (module import, no shell-out) -------
    verdicts = tool_policy.evaluate(
        args.program, tool=tool, class_=cls, rate=args.rate
    )
    verdict = verdicts[0]
    if verdict["verdict"] == "DENY":
        quote = verdict["deciding_quote"]
        q = f' — deciding quote: "{quote}"' if quote else ""
        die(EXIT_POLICY, f"policy DENY for {tool} ({cls}): {verdict['reason']}{q}")
    if verdict["verdict"] == "ALLOW_WITH_LIMITS" and args.rate is None:
        die(
            EXIT_POLICY,
            f"policy ALLOW_WITH_LIMITS for {tool} ({cls}) requires an explicit "
            f'--rate (fail closed) — deciding quote: "{verdict["deciding_quote"]}"',
        )

    # effective rate: policy ceiling is a hard mechanical cap
    ceiling = verdict["rate_ceiling"]
    rate = args.rate if args.rate is not None else ceiling
    rate_clamped_from = None
    if args.rate is not None and ceiling is not None and args.rate > ceiling:
        rate = ceiling
        rate_clamped_from = args.rate
    if rate is None:  # only reachable via broken verdicts — fail closed
        die(EXIT_POLICY, f"no usable rate ceiling for {tool} — fail closed")

    # ---- check 3: scope guard ----------------------------------------
    scope = load_scope(args.program)
    hosts, matched, _ = scope_check(scope, targets)

    # ---- check 4: tool availability ----------------------------------
    binary = profile.get("binary", tool)
    resolved = shutil.which(binary)
    if not resolved:
        hint = profile.get("install") or "install the tool or fix PATH"
        die(EXIT_NO_TOOL, f"tool binary '{binary}' not found — {hint}")

    # ---- check 5: limits ---------------------------------------------
    threads = args.threads
    if threads is None:
        threads = profile.get("threads_default")
    notes = []
    if profile.get("threads_flag") and threads is None:
        die(EXIT_ARGS, f"profile {tool} expects threads but has no threads_default")
    if args.budget_requests > 0:
        implied = args.budget_requests / args.budget_seconds
        if implied < rate:
            floored = max(1, int(math.floor(implied)))
            if floored < implied:
                notes.append(
                    f"request budget implies {implied:.2f} rps; floored to "
                    f"{floored} (integer tool rate floor)"
                )
            notes.append(
                f"rate capped from {fmt_rate(rate)} to {floored} by "
                f"--budget-requests {args.budget_requests}"
            )
            rate = floored
    rate_max = profile.get("rate_max")
    if rate_max is not None and rate > rate_max:
        notes.append(f"rate capped from {fmt_rate(rate)} to {rate_max} by profile rate_max")
        rate = rate_max

    # wordlist / templates (only required when the argv uses them)
    template_str = "\n".join(str(x) for x in argv_template)
    wordlist = None
    if "{WORDLIST}" in template_str:
        wl = args.wordlist
        wordlist = (
            Path(wl).expanduser().resolve()
            if wl
            else DEFAULT_WORDLIST
        )
        if not wordlist.is_file():
            die(EXIT_ARGS, f"wordlist not found: {wordlist}")
    if "{TEMPLATES}" in template_str:
        if not args.templates:
            die(EXIT_ARGS, f"profile {tool} requires --templates <dir>")
        tdir = Path(args.templates).expanduser().resolve()
        if not tdir.is_dir():
            die(EXIT_ARGS, f"--templates dir not found: {tdir}")
    elif args.templates:
        notes.append("--templates given but profile does not use it (ignored)")

    out_root = Path(args.out).expanduser() if args.out else DEFAULT_OUT
    run_id = f"{_utcnow():%Y%m%dT%H%M%SZ}_{tool}_{uuid.uuid4().hex[:6]}"
    run_dir = out_root / run_id

    # forbidden flags (profile metadata enforced mechanically)
    forbidden = profile.get("forbidden_flags") or []
    for ff in forbidden:
        if ff in argv_template:
            die(EXIT_ARGS, f"profile {profile_path} argv contains forbidden flag {ff}")

    # ---- substitution --------------------------------------------------
    subs = {}
    if "{TARGET}" in template_str:
        if len(targets) != 1:
            die(
                EXIT_ARGS,
                f"profile {tool} runs one target per invocation; pass exactly "
                f"one --target (got {len(targets)})",
            )
        subs["TARGET"] = targets[0]
    if "{TARGETS}" in template_str:
        subs["TARGETS"] = str(run_dir / "targets.txt")
    if "{RATE}" in template_str:
        subs["RATE"] = fmt_rate(rate)
    if "{THREADS}" in template_str:
        subs["THREADS"] = str(int(threads))
    if "{OUT}" in template_str:
        subs["OUT"] = str(run_dir)
    if "{WORDLIST}" in template_str:
        subs["WORDLIST"] = str(wordlist)
    if "{TEMPLATES}" in template_str:
        subs["TEMPLATES"] = str(Path(args.templates).expanduser().resolve())

    def substitute(s):
        s = str(s)
        for key, val in subs.items():
            s = s.replace("{" + key + "}", val)
        return s

    list_argv = [substitute(x) for x in argv_template]
    leftover = [x for x in list_argv if PLACEHOLDER_RE.search(x)]
    if leftover:
        die(EXIT_ARGS, f"unsubstituted placeholder(s) in argv: {leftover}")

    out_spec = profile.get("output") or {}
    output_path = Path(substitute(out_spec.get("path", ""))) if out_spec.get("path") else None
    parser_name = out_spec.get("parser", "line_list")

    limits = {
        "rate_rps": rate,
        "rate_flag": profile.get("rate_flag"),
        "rate_clamped_from": rate_clamped_from,
        "threads": threads,
        "threads_flag": profile.get("threads_flag"),
        "budget_seconds": args.budget_seconds,
        "budget_requests": args.budget_requests or None,
        "max_output_lines": MAX_OUTPUT_LINES,
        "notes": notes,
    }
    scope_result = {
        "targets": targets,
        "hosts": hosts,
        "matched_in_scope": matched,
        "out_of_scope_rules_matched": [],
        "in_scope_patterns": [p for p, _ in scope["in_scope_patterns"]],
        "missing_scope_files": scope["missing_scope_files"],
    }
    policy_result = {
        "verdict": verdict["verdict"],
        "deciding_quote": verdict["deciding_quote"],
        "rate_ceiling": verdict["rate_ceiling"],
        "reason": verdict["reason"],
        "policy_files_read": verdict["policy_files_read"],
    }

    # ---- dry-run: checks 1-4 only ------------------------------------
    if args.dry_run:
        payload = {
            "dry_run": True,
            "program": args.program,
            "tool": tool,
            "class": cls,
            "binary": resolved,
            "argv": list_argv,
            "limits": limits,
            "scope": scope_result,
            "policy": policy_result,
            "would_write_to": str(run_dir),
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"policy: {policy_result['verdict']} "
                  f"(ceiling {policy_result['rate_ceiling']}) "
                  f"quote={policy_result['deciding_quote']!r}")
            for h, pat in matched.items():
                print(f"scope: OK {h} matched {pat}")
            print(f"binary: {resolved}")
            print(f"argv: {json.dumps(list_argv)}")
            print(f"limits: rate={fmt_rate(rate)} threads={threads} "
                  f"budget={args.budget_seconds}s "
                  f"requests={args.budget_requests or 'unset'}")
            print("dry-run: nothing executed")
        return 0

    # ---- check 6: run --------------------------------------------------
    run_dir.mkdir(parents=True, exist_ok=True)
    if "{TARGETS}" in subs:
        (run_dir / "targets.txt").write_text(
            "\n".join(targets) + "\n", encoding="utf-8"
        )

    started_at = _utcnow().isoformat()
    t0 = time.monotonic()
    stdout_path = output_path if out_spec.get("kind") == "stdout" else run_dir / "stdout.log"
    stderr_path = run_dir / "stderr.log"
    timed_out = False
    spawn_error = None
    exit_code = None

    stdout_fh = None
    stderr_fh = None
    try:
        stdout_fh = open(stdout_path, "wb")
        stderr_fh = open(stderr_path, "wb")
        stdin_arg = (
            subprocess.PIPE if profile.get("stdin") == "targets" else subprocess.DEVNULL
        )
        proc = subprocess.Popen(
            list_argv,
            stdout=stdout_fh,
            stderr=stderr_fh,
            stdin=stdin_arg,
            cwd=str(run_dir),
            start_new_session=True,
        )
        if stdin_arg == subprocess.PIPE:
            proc.stdin.write(("\n".join(targets) + "\n").encode("utf-8"))
            proc.stdin.close()
        try:
            proc.wait(timeout=args.budget_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        exit_code = proc.returncode
    except OSError as exc:
        spawn_error = str(exc)
    finally:
        if stdout_fh:
            stdout_fh.close()
        if stderr_fh:
            stderr_fh.close()
    elapsed = time.monotonic() - t0
    ended_at = _utcnow().isoformat()

    # ---- check 7: normalize + manifest --------------------------------
    records, parse_error = [], None
    if output_path is None:
        parse_error = "profile has no output path"
    elif not output_path.is_file():
        parse_error = f"output file missing: {output_path}"
    else:
        parser = PARSERS.get(parser_name)
        if parser is None:
            parse_error = f"unknown parser '{parser_name}'"
        else:
            try:
                records = parser(output_path)
            except Exception as exc:  # parser must never crash the runner
                parse_error = f"{parser_name} failed: {exc}"
                records = []

    normalized_path = run_dir / "normalized.jsonl"
    with open(normalized_path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    stdout_total, stdout_trunc = (0, False)
    if out_spec.get("kind") != "stdout":
        stdout_total, stdout_trunc = cap_file(run_dir / "stdout.log")
    else:
        stdout_total = len(_read_lines(output_path)) if output_path and output_path.is_file() else 0
    stderr_total, stderr_trunc = cap_file(stderr_path)

    manifest = {
        "run_id": run_id,
        "tool": tool,
        "class": cls,
        "binary": resolved,
        "version": tool_inventory.probe_version(resolved),
        "argv": list_argv,
        "stdin": "\n".join(targets) + "\n" if profile.get("stdin") == "targets" else None,
        "policy": policy_result,
        "scope": scope_result,
        "limits": limits,
        "started_at": started_at,
        "ended_at": ended_at,
        "elapsed_seconds": round(elapsed, 3),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "spawn_error": spawn_error,
        "counts": {
            "records": len(records),
            "stdout_lines": stdout_total,
            "stderr_lines": stderr_total,
            "stdout_truncated": stdout_trunc,
            "stderr_truncated": stderr_trunc,
        },
        "parse": {
            "parser": parser_name,
            "output_path": str(output_path) if output_path else None,
            "error": parse_error,
        },
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # ---- check 8: summary ---------------------------------------------
    ok = (
        spawn_error is None
        and not timed_out
        and exit_code == 0
    )
    preview = records[:3]
    stderr_tail = tail_lines(stderr_path) if not ok else ""
    summary = {
        "run_id": run_id,
        "path": str(run_dir),
        "verdict": policy_result["verdict"],
        "tool": tool,
        "elapsed_seconds": round(elapsed, 3),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "spawn_error": spawn_error,
        "record_count": len(records),
        "preview": preview,
        "parse_error": parse_error,
        "limits": limits,
        "argv": list_argv,
    }
    if stderr_tail:
        summary["stderr_tail"] = stderr_tail

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"run_id: {run_id}")
        print(f"path: {run_dir}")
        print(f"verdict: {policy_result['verdict']} (rate {fmt_rate(rate)} rps"
              f"{', clamped from ' + fmt_rate(rate_clamped_from) if rate_clamped_from else ''})")
        print(f"argv: {json.dumps(list_argv)}")
        print(f"elapsed: {elapsed:.2f}s")
        print(f"exit_code: {exit_code}{' (timed out)' if timed_out else ''}")
        print(f"records: {len(records)}" + (f" (parse: {parse_error})" if parse_error else ""))
        for i, rec in enumerate(preview, 1):
            print(f"  [{i}] {json.dumps(rec, ensure_ascii=False)[:300]}")
        if not ok and stderr_tail:
            print("stderr tail:")
            for line in stderr_tail.splitlines()[-15:]:
                print(f"  | {line}")
    return 0 if ok else EXIT_RUN


if __name__ == "__main__":
    sys.exit(main())
