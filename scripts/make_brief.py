#!/usr/bin/env python3
"""Generate (or check) a dispatch brief for a bb-huge specialist lane.

The brief carries eleven mandatory sections, in order, so no lane silently skips
the harness rules:

  ## ROLE  ## MISSION  ## RECALLED KNOWLEDGE  ## SCOPE & POLICY  ## TOOL POLICY
  ## KNOWN EVIDENCE  ## RULES THAT MUST NOT BE SKIPPED  ## BUDGET & ORACLE
  ## DO NOT REDO  ## DELIVERABLE CONTRACT  ## STATE RULES

Sources are read from the program workspace (programs/<slug>/) and the repo
rule files; missing sources are reported as "not present in workspace" and
never invented.

The recalled-knowledge section is filled by `scripts/knowledge_recall.py` and
fails open: when the vault graph is missing or stale the brief still builds and
says so explicitly.

Modes: generate (default), --check <file>, --self-test.
Exit: 0 = ok, 1 = missing sections / self-test failure / bad arguments.
"""

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import knowledge_recall
except ImportError:  # the section reports the gap instead of failing the brief
    knowledge_recall = None
try:
    import skill_route
except ImportError:  # skills line is optional; the lane still runs
    skill_route = None

HEADINGS = [
    "## ROLE",
    "## MISSION",
    "## RECALLED KNOWLEDGE",
    "## SCOPE & POLICY",
    "## TOOL POLICY",
    "## KNOWN EVIDENCE",
    "## RULES THAT MUST NOT BE SKIPPED",
    "## BUDGET & ORACLE",
    "## DO NOT REDO",
    "## DELIVERABLE CONTRACT",
    "## STATE RULES",
]

DEFAULT_STOPS = [
    "out-of-scope destination",
    "WAF/429 block",
    "budget exhausted",
    "any sign of service degradation",
]

MISSING = "not present in workspace"


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def workspace_files(ws):
    return {name: read_text(ws / name) for name in
            ("PROGRESS.md", "Scope.txt", "Out-of-Scope.txt", "Policy.txt",
             "scope.yaml", "Rewards.txt")}


def current_goal(progress_text):
    """Extract the '## Current goal' section from PROGRESS.md."""
    if not progress_text:
        return None
    m = re.search(r"^## Current goal\s*\n(.*?)(?=^## |\Z)", progress_text,
                  re.M | re.S)
    if not m:
        return None
    text = re.sub(r"\s+", " ", m.group(1)).strip()
    return text[:600] + ("..." if len(text) > 600 else "")


HOST_TOKEN = re.compile(r"^(?:\*\.)?[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+$")


def host_like(token):
    token = token.strip().strip('"').strip("'")
    if token.startswith("*."):
        return HOST_TOKEN.match(token[2:]) is not None
    return HOST_TOKEN.match(token) is not None


def backtick_hosts(text):
    """Host-like tokens inside backticks, in order, deduped."""
    out = []
    if not text:
        return out
    for m in re.finditer(r"`([^`\n]+)`", text):
        tok = m.group(1).strip()
        if host_like(tok) and tok not in out:
            out.append(tok)
    return out


def scope_hosts(scope_flag, scope_txt, scope_yaml):
    hosts = []
    for h in scope_flag or []:
        if h not in hosts:
            hosts.append(h)
    for src in (scope_txt, scope_yaml):
        for tok in backtick_hosts(src):
            if tok not in hosts:
                hosts.append(tok)
    # scope.yaml plain assets ("Hardware found on https://...").
    if scope_yaml:
        in_block = False
        for line in scope_yaml.splitlines():
            if re.match(r"^in_scope:\s*$", line):
                in_block = True
                continue
            if in_block:
                m = re.match(r"^\s*-\s*(.+?)\s*$", line)
                if not m:
                    if line.strip() and not line.startswith((" ", "\t", "#")):
                        in_block = False
                    continue
                item = m.group(1).strip().strip('"').strip("'")
                if item.startswith(("#", "##")):
                    continue
                clean = item[1:-1] if item.startswith("`") and item.endswith("`") else item
                if host_like(clean):
                    val = clean
                elif "http" in item:
                    val = item
                else:
                    continue
                if val not in hosts:
                    hosts.append(val)
    return hosts


def policy_rules(policy_text):
    """Quote the program's own rule lines matching the four harness keywords."""
    if policy_text is None:
        return None
    patterns = (r"own accounts", r"scanner", r"destruction", r"disclosure", r"rate limit")
    hits = []
    for line in policy_text.splitlines():
        low = line.lower()
        if any(re.search(p, low) for p in patterns):
            cleaned = line.strip()
            if cleaned and cleaned not in hits:
                hits.append(cleaned)
    return hits


def severity_classes(*texts):
    """Lines that define severity classes ('- CRITICAL: ...')."""
    out = []
    for text in texts:
        if not text:
            continue
        for line in text.splitlines():
            m = re.match(r"^\s*-\s*(CRITICAL|HIGH|MEDIUM|LOW|INFORMATIONAL)\s*:\s*\S", line, re.I)
            if m:
                cleaned = line.strip()
                if len(cleaned) > 220:
                    cleaned = cleaned[:217] + "..."
                if cleaned not in out:
                    out.append(cleaned)
    return out


def negative_artifacts(ws):
    """Pointers to a negative-coverage artifact, if one exists in the workspace."""
    ws = Path(ws)
    if not ws.is_dir():
        return []
    name_hits = sorted(
        str(p.relative_to(ws)) for p in ws.rglob("*")
        if p.is_file() and re.search(r"(negative|do-not|exhaust)", p.name, re.I)
    )
    if name_hits:
        return name_hits[:3]
    content_hits = []
    for p in sorted(ws.rglob("*.md")):
        try:
            body = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r"do not repeat|do-not-repeat|do not re-run", body, re.I):
            content_hits.append(str(p.relative_to(ws)))
            if len(content_hits) >= 3:
                break
    return content_hits


def role_line(agent, registry_path):
    doc = None
    try:
        doc = json.loads(Path(registry_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    desc = ""
    if isinstance(doc, dict):
        desc = str((doc.get("agents") or {}).get(agent, {}).get("description", "") or "")
    if desc:
        first = re.split(r"(?<=[.!?])\s|\n", desc.strip())[0].strip()
        return first[:200]
    return "owns this lane per the contract file (no registry description on disk)"


def skill_lines(task):
    """Skills that cover this lane, chosen mechanically from the task text.

    Prose tells an agent to 'load the right skill' and it skips that; naming the
    three paths in the brief is the part that actually gets them loaded.
    """
    if skill_route is None:
        return ["- Skills: router unavailable (`scripts/skill_route.py` missing)"]
    try:
        hits = skill_route.route(ROOT, task, limit=3)
    except Exception as exc:  # noqa: BLE001 — routing must never break a dispatch
        return [f"- Skills: router failed ({exc}) — pick one by hand"]
    if not hits:
        return ["- Skills: no skill covers this lane — record a SKILL GAP for bb-skill-master"]
    first, *rest = hits
    return [f"- Skill to load first: `{first['path']}` ({first['name']})"] + [
        f"- Also relevant: `{h['path']}` ({h['name']})" for h in rest
    ] + ["- Load the skill before the first probe; do not rediscover a documented technique."]


def recall_section(args):
    """The RECALLED KNOWLEDGE body. Fail-open, never silently empty."""
    head = ["Retrieved from the vault by `scripts/knowledge_recall.py`; "
            "open a cited note before repeating a technique."]
    if getattr(args, "no_recall", False):
        return head + ["- recall skipped by `--no-recall` - the lane starts with "
                       "no recalled knowledge."]
    if knowledge_recall is None:
        return head + ["- recall unavailable: knowledge_recall module not found - "
                       "the lane starts with no recalled knowledge."]
    try:
        hits = knowledge_recall.recall(
            ROOT, args.task, program=args.program or "", agent=args.agent or "",
            limit=8)
    except knowledge_recall.RecallUnavailable as exc:
        return head + [f"- recall unavailable: {exc} - the lane starts with "
                       f"no recalled knowledge."]
    except Exception as exc:  # noqa: BLE001 — a recall bug must not break dispatch
        return head + [f"- recall unavailable: {exc} - the lane starts with "
                       f"no recalled knowledge."]
    if not hits:
        return head + ["- no vault note matched this lane's terms - the lane "
                       "starts with no recalled knowledge."]
    return head + [f"- {h.label} - {h.path}:{h.line}  {h.excerpt}" for h in hits]


def build_brief(args, ws):
    files = workspace_files(ws)
    contract = args.contract or f".opencode/oh-my-opencode-slim/{args.agent}.md"
    contract_note = "" if Path(contract).is_file() else " (not found on disk)"

    # 1 ROLE
    role = [
        f"- Agent: `{args.agent}`",
        f"- Read the contract first: `{contract}`{contract_note}",
        f"- Role owns: {role_line(args.agent, '.opencode/oh-my-opencode-slim.json')}",
    ] + skill_lines(args.task)

    # 2 MISSION
    mission = [args.task.strip(), ""]
    goal = current_goal(files["PROGRESS.md"])
    mission.append(f"Program current goal (PROGRESS.md): {goal}" if goal
                   else f"Program current goal (PROGRESS.md): {MISSING}")

    # 3 SCOPE & POLICY
    scope = ["**In-scope hosts** (`--scope` + workspace files):"]
    hosts = scope_hosts(args.scope, files["Scope.txt"], files["scope.yaml"])
    scope += [f"- {h}" for h in hosts] if hosts else [f"- {MISSING}"]
    scope += ["", "**Out of scope** (`Out-of-Scope.txt`):"]
    if files["Out-of-Scope.txt"] is None:
        scope.append(f"- {MISSING}")
    else:
        oos = backtick_hosts(files["Out-of-Scope.txt"])
        scope += [f"- {h}" for h in oos] if oos else ["- (no host tokens found — read the file itself)"]
        scope.append(f"- full text: {ws / 'Out-of-Scope.txt'}")
    scope += ["", "**Program rules (quoted from `Policy.txt`):"]
    rules = policy_rules(files["Policy.txt"])
    if rules is None:
        scope.append(f"- {MISSING}")
    elif not rules:
        scope.append("- no matching rule lines found in Policy.txt")
    else:
        scope += [f"- \"{r}\"" for r in rules]
    scope += ["", "**Severity classes** (`Policy.txt` / `Rewards.txt`):"]
    classes = severity_classes(files["Policy.txt"], files["Rewards.txt"])
    if files["Policy.txt"] is None and files["Rewards.txt"] is None:
        scope.append(f"- {MISSING}")
    elif not classes:
        scope.append("- no severity-class lines found in workspace files")
    else:
        scope += [f"- {c}" for c in classes]

    # 4 TOOL POLICY (generated by scripts/tool_policy.py — fail closed)
    toolpol = []
    tp_script = Path("scripts/tool_policy.py")
    if not tp_script.is_file():
        toolpol = [f"- TOOL POLICY UNAVAILABLE (`{tp_script}` missing) — treat ALL active "
                   f"tool classes (content_discovery, template_scan, injection, port_scan, "
                   f"audit) as DENY; only passive_discovery/fingerprint at 1 rps."]
    else:
        try:
            import subprocess
            proc = subprocess.run(
                [sys.executable, str(tp_script), "--program", args.program, "--brief"],
                capture_output=True, text=True, timeout=60)
            body = (proc.stdout or "").strip()
            if proc.returncode != 0 or not body:
                toolpol = [f"- TOOL POLICY COULD NOT BE EVALUATED (exit {proc.returncode}: "
                           f"{(proc.stderr or '').strip()[:200]}) — fail closed: treat ALL "
                           f"active tool classes as DENY; only passive classes at 1 rps."]
            else:
                # strip a leading "## TOOL POLICY" line if present — the parts loop
                # emits the heading itself (HEADINGS[3]).
                lines_out = body.splitlines()
                if lines_out and lines_out[0].strip() == "## TOOL POLICY":
                    lines_out = lines_out[1:]
                while lines_out and not lines_out[0].strip():
                    lines_out.pop(0)
                toolpol = lines_out
        except Exception as exc:  # noqa: BLE001 — any failure fails closed
            toolpol = [f"- TOOL POLICY COULD NOT BE EVALUATED ({exc}) — fail closed: treat "
                       f"ALL active tool classes as DENY; only passive classes at 1 rps."]
    toolpol = ["Verdicts below are generated from this program's own rules and are "
               "enforced mechanically at run time by `scripts/toolrun.py` — a lane "
               "cannot run a denied tool, escalate its rate, or bypass the scope guard.",
               ""] + toolpol

    # 5 KNOWN EVIDENCE
    evidence = []
    if args.evidence:
        for p in args.evidence:
            exists = "exists on disk" if Path(p).is_file() else "MISSING on disk"
            evidence.append(f"- `{p}` ({exists})")
        evidence.append("")
        evidence.append("Read every artifact above before probing; do not re-run work already covered there.")
    else:
        evidence = ["- none supplied — pass `--evidence <path>` for artifacts the lane must read first."]

    # RECALLED KNOWLEDGE
    recalled = recall_section(args)

    # 5 RULES THAT MUST NOT BE SKIPPED
    rules_sec = [
        "- Browser/impact media before any draft — `.opencode/skills/bb-huge/references/poc-capture-by-class.md`: capture the impact, not the trigger.",
        "- Nothing internal in anything published — `.opencode/rules/published-no-internal-refs.md`: no `evidence/`, `findings/`, `recon/`, `reports/` paths, harness IDs, hashes, or capture file names in a published body; the rule greps at file level.",
        "- Every image through `postimages_upload` first; paste the returned markdown byte-for-byte — `.opencode/rules/report-images.md`.",
        "- Own accounts only; never foreign data.",
        "- No automated scanners or high-volume tools; stay at the program's rate limit.",
        "- No disclosure (incl. partial) of anything found.",
        "- No lifecycle mutations unless the role owns them.",
        "- State explicitly what is NOT demonstrated and name the flip conditions — `.opencode/rules/reporting.md`.",
    ]

    # 6 BUDGET & ORACLE
    oracle = args.oracle.strip() if args.oracle and args.oracle.strip() else \
        "not specified — write the oracle down before the first request"
    budget = [
        f"- Request budget: {args.budget} (hard stop — do not exceed).",
        f"- Oracle: {oracle}",
    ]
    if args.stop:
        budget.append("- Stop conditions (supplied):")
        budget += [f"  - {s}" for s in args.stop]
    budget.append("- Default stop list (always active): " + "; ".join(DEFAULT_STOPS) + ".")

    # 7 DO NOT REDO
    redo = []
    if args.do_not_repeat:
        redo += [f"- {d}" for d in args.do_not_repeat]
    else:
        redo.append("- none supplied — check PROGRESS.md and evidence/ before repeating old probes.")
    negs = negative_artifacts(ws)
    if negs:
        redo.append("- Negative-coverage artifact(s), read before probing:")
        redo += [f"  - {ws / n}" for n in negs]
    else:
        redo.append(f"- Negative-coverage artifact: {MISSING}")

    # 8 DELIVERABLE CONTRACT
    deliver = [
        "- Evidence-first summary: every claim backed by a preserved request/response pair.",
        "- Verdict classes: CONFIRMED / CONTROLLED NEGATIVE / BLOCKED — with reasons either way.",
        "- Artifacts go under `programs/" + str(ws.name) + "/evidence/<lane>/` (workspace-relative).",
        "- Portal: log what the role is allowed to log; claim/observations only — no lifecycle writes unless the role owns them.",
        "- Honesty: never inflate severity; no severity claim above demonstrated facts; name what would change the assessment; no internal paths in anything submitted.",
    ]

    # 9 STATE RULES
    state = [
        "- Claim the task before working; renew long work with the same owner.",
        "- Stay within the request budget above.",
        f"- Update `{ws / 'PROGRESS.md'}` at handoff.",
        "- Do not mutate lifecycle state unless the role owns it.",
        "- Return a focused result to the lead: evidence, verdict, next action.",
    ]

    parts = [
        (HEADINGS[0], role),
        (HEADINGS[1], mission),
        (HEADINGS[2], recalled),
        (HEADINGS[3], scope),
        (HEADINGS[4], toolpol),
        (HEADINGS[5], evidence),
        (HEADINGS[6], rules_sec),
        (HEADINGS[7], budget),
        (HEADINGS[8], redo),
        (HEADINGS[9], deliver),
        (HEADINGS[10], state),
    ]
    out = [f"# Dispatch brief: {args.agent} @ {args.program}", ""]
    for heading, body in parts:
        out.append(heading)
        out.append("")
        out.extend(body)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def check_brief(text):
    """Return a list of problems (empty = all eleven headings present, in order)."""
    lines = [l.strip() for l in text.splitlines()]
    problems = []
    idx = []
    for h in HEADINGS:
        if h in lines:
            idx.append(lines.index(h))
        else:
            problems.append(f"missing heading: {h}")
    if not problems and idx != sorted(idx):
        problems.append("headings out of order: " + " > ".join(
            HEADINGS[i] for i in sorted(range(len(idx)), key=lambda i: idx[i])))
    return problems


def main():
    ap = argparse.ArgumentParser(
        description="Generate or verify an eleven-section bb-huge dispatch brief.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit: 0 = ok, 1 = missing sections / self-test failure / bad arguments.",
    )
    ap.add_argument("--program", help="program workspace slug (programs/<slug>); required to generate")
    ap.add_argument("--agent", help="specialist agent name; required to generate")
    ap.add_argument("--task", help="mission text (verbatim in the brief); required to generate")
    ap.add_argument("--budget", type=int, default=20, help="request budget (default: %(default)s)")
    ap.add_argument("--oracle", help="expected distinguishable outcome for the lane's probes")
    ap.add_argument("--stop", action="append", default=[], metavar="TEXT",
                    help="extra stop condition (repeatable)")
    ap.add_argument("--evidence", action="append", default=[], metavar="PATH",
                    help="evidence artifact the lane must read first (repeatable)")
    ap.add_argument("--scope", action="append", default=[], metavar="HOST",
                    help="in-scope host (repeatable; merged with workspace scope files)")
    ap.add_argument("--do-not-repeat", action="append", default=[], metavar="TEXT",
                    help="known negative / exhausted probe (repeatable)")
    ap.add_argument("--contract", help="contract file path (default: .opencode/oh-my-opencode-slim/<agent>.md)")
    ap.add_argument("--out", metavar="FILE", help="write the brief to FILE instead of stdout")
    ap.add_argument("--no-recall", action="store_true",
                    help="skip the vault recall call (the section states it was skipped)")
    ap.add_argument("--check", metavar="FILE",
                    help="validate an existing brief: exit 1 if any of the eleven sections is missing or out of order")
    ap.add_argument("--self-test", action="store_true",
                    help="build a brief for --program (default ezviz), check it, print PASS/FAIL")
    args = ap.parse_args()

    if args.check:
        text = read_text(args.check)
        if text is None:
            print(f"FAIL: cannot read {args.check}", file=sys.stderr)
            return 1
        problems = check_brief(text)
        if problems:
            print(f"FAIL: {args.check}")
            for p in problems:
                print(f"  - {p}")
            return 1
        print(f"OK: {args.check} has all {len(HEADINGS)} sections in order")
        return 0

    if args.self_test:
        program = args.program or "ezviz"
        agent = args.agent or "recon"
        task = args.task or "self-test smoke"
        ws = Path("programs") / program
        if not ws.is_dir():
            print(f"SELF-TEST: FAIL (workspace not found: {ws})", file=sys.stderr)
            return 1
        args.program, args.agent, args.task = program, agent, task
        args.no_recall = True  # self-test must never shell out to graphify
        brief = build_brief(args, ws)
        tmpdir = "/tmp/opencode" if Path("/tmp/opencode").is_dir() else None
        fd, tmp = tempfile.mkstemp(prefix="brief-", suffix=".md", dir=tmpdir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(brief)
            problems = check_brief(read_text(tmp) or "")
        finally:
            os.unlink(tmp)
        if "## RECALLED KNOWLEDGE" not in brief:
            problems.append("missing heading: ## RECALLED KNOWLEDGE")
        if problems:
            print("SELF-TEST: FAIL")
            for p in problems:
                print(f"  - {p}")
            return 1
        print(f"SELF-TEST: PASS ({len(HEADINGS)} sections, program={program}, agent={agent}, "
              f"{len(brief.splitlines())} lines)")
        return 0

    # generate mode
    missing = [flag for flag, val in (("--program", args.program),
                                      ("--agent", args.agent),
                                      ("--task", args.task)) if not val]
    if missing:
        ap.error("required for generation: " + ", ".join(missing) + " (or use --check/--self-test)")
    ws = Path("programs") / args.program
    if not ws.is_dir():
        print(f"ERROR: workspace not found: {ws}", file=sys.stderr)
        return 1
    brief = build_brief(args, ws)
    problems = check_brief(brief)  # belt and braces: a generated brief must pass its own checker
    if problems:
        print("ERROR: generated brief failed its own check: " + "; ".join(problems), file=sys.stderr)
        return 1
    if args.out:
        Path(args.out).write_text(brief, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(brief)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # downstream `head` closed the pipe — not a tool failure
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
