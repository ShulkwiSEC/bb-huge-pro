#!/usr/bin/env python3
"""Dependency-free CLI for the bb-huge portal."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.3.0"
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _bbenv import load_env  # noqa: E402

load_env()  # auto-load DEV_KEY/BB_HUGE_URL from the project-root .env
BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500")
DEV_KEY = os.environ.get("DEV_KEY", "bb-huge-dev-key-change-me")
HEADERS = {"Content-Type": "application/json", "X-Dev-Key": DEV_KEY}
REPO_ROOT = Path(__file__).resolve().parents[4]
GRAPH_PATH = REPO_ROOT / "graphify-out" / "graph.json"
GRAPH_PYTHON = REPO_ROOT / "graphify-out" / ".graphify_python"
PROGRAMS_ROOT = Path(os.environ.get("PROGRAMS_ROOT", REPO_ROOT / "programs"))


class CliError(Exception):
    def __init__(self, code, message, fix, exit_code=1, transient=False):
        super().__init__(message)
        self.code, self.fix, self.exit_code, self.transient = code, fix, exit_code, transient


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        return None


def req(method, path, body=None, *, local_only=False):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}/api/v1{path}", data=data, headers=HEADERS, method=method)
    open_request = urllib.request.urlopen
    if local_only:
        origin = urllib.parse.urlsplit(BASE_URL)
        if (origin.scheme not in ("http", "https") or origin.hostname not in ("127.0.0.1", "::1", "localhost")
                or origin.username or origin.password or origin.query or origin.fragment):
            raise CliError("KNOWLEDGE_ORIGIN", "Neutral reference lookup requires a local portal origin", None)
        open_request = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open
    with open_request(request, timeout=10) as response:
        return json.loads(response.read())


def pretty(data):
    print(json.dumps(data, indent=2, default=str))


def emit(data, args, message=None, next_steps=None):
    fields = getattr(args, "fields", None)
    if fields:
        names = fields.split(",")
        if isinstance(data, list):
            data = [{key: row.get(key) for key in names if key in row} for row in data]
        elif isinstance(data, dict):
            data = {key: data.get(key) for key in names if key in data}
    if getattr(args, "json", False):
        pretty({"status": "ok", "schema_version": "1.0", "data": data, "warnings": [], "next_steps": next_steps or []})
        return
    pretty(data) if message is None else print(message)
    if next_steps:
        print("\nNext steps:")
        for step in next_steps:
            print(f"  {step}")


def body_from(args, fields):
    return {field: getattr(args, field) for field in fields if getattr(args, field, None) is not None}


def json_file(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def mutate(args, method, path, body, message, next_steps=None):
    if args.dry_run:
        plan = {"method": method, "path": path, "body": body}
        emit(plan, args, None if args.json else f"Would {message}")
        if not args.json:
            pretty(plan)
        return
    data = req(method, path, body)
    emit(data, args, message, next_steps)


def cmd_stats(args):
    emit(req("GET", "/stats"), args)


def cmd_list(args):
    params = {key: getattr(args, key) for key in ("q", "severity", "status", "agent") if getattr(args, key)}
    query = urllib.parse.urlencode(params)
    data = req("GET", f"/findings{'?' + query if query else ''}")
    if getattr(args, "json", False):
        emit(data, args)
        return
    rows = data if isinstance(data, list) else data.get("findings", data.get("items", []))
    print(f"{'id':>5}  {'severity':<9}{'status':<12}{'title'}")
    print("-" * 78)
    for row in rows:
        print(f"{row.get('id', '')!s:>5}  {str(row.get('severity', ''))[:8]:<9}{str(row.get('status', ''))[:11]:<12}{str(row.get('title', ''))[:60]}")


def cmd_stats(args):
    data = req("GET", "/stats")
    if getattr(args, "json", False):
        emit(data, args)
        return
    if isinstance(data, dict):
        for key, value in data.items():
            print(f"{key}: {value}")
    else:
        pretty(data)


def cmd_get(args):
    emit(req("GET", f"/findings/{args.id}"), args)


def cmd_create(args):
    fields = ("title", "target", "severity", "status", "agent", "platform", "program_id", "hypothesis_id", "cwe", "cvss", "description", "poc")
    mutate(args, "POST", "/findings", body_from(args, fields), "Created finding.")


def cmd_status(args):
    mutate(args, "PATCH", f"/findings/{args.id}/status", {"status": args.new_status}, f"Updated finding {args.id}.")


def cmd_programs(args):
    data = req("GET", "/programs")
    programs = data if isinstance(data, list) else data.get("programs", data)
    if args.json:
        pretty(programs)
        return
    for program in programs:
        active = "●" if program.get("active") else "○"
        print(f"{active} {program['id']:>3}  {program['name'][:34]:<34} {program.get('field',''):<11} "
              f"{program.get('platform',''):<14} {(program.get('scope_in') or '')[:40]!r}")


def cmd_init(args):
    body = {"name": args.name}
    if args.platform:
        body["platform"] = args.platform
    if args.scope_in:
        body["scope_in"] = args.scope_in
    mutate(args, "POST", "/programs", body, f"Initialized program {args.name!r} and scaffolded its workspace.",
           ["Run: bb programs --json to find its id.", "Re-sync later with: bb workspace sync --program <id>."])


def cmd_doctor(args):
    checks = []
    try:
        data = req("GET", "/stats")
        checks.append({"check": "portal_connectivity", "ok": True, "detail": f"{BASE_URL} reachable"})
        total = data.get("total") if isinstance(data, dict) else None
        checks.append({"check": "database", "ok": True,
                       "detail": f"findings tracker reachable ({total} findings tracked)" if total is not None else "findings tracker reachable"})
    except urllib.error.HTTPError as exc:
        checks.append({"check": "portal_connectivity", "ok": False, "detail": f"HTTP {exc.code} from {BASE_URL}"})
        checks.append({"check": "database", "ok": False, "detail": "skipped: portal unreachable"})
    except urllib.error.URLError as exc:
        checks.append({"check": "portal_connectivity", "ok": False,
                       "detail": f"cannot reach {BASE_URL}: {exc.reason} — start it with: python run.py"})
        checks.append({"check": "database", "ok": False, "detail": "skipped: portal unreachable"})
    placeholder = DEV_KEY == "bb-huge-dev-key-change-me"
    checks.append({"check": "dev_key", "ok": not placeholder,
                   "detail": "DEV_KEY is still the placeholder default — set it in .env" if placeholder else "DEV_KEY is set"})
    ok = all(c["ok"] for c in checks)
    if getattr(args, "json", False):
        pretty({"status": "ok" if ok else "error", "schema_version": "1.0", "data": {"checks": checks}, "warnings": [], "next_steps": []})
    else:
        for c in checks:
            print(f"{'OK  ' if c['ok'] else 'FAIL'} {c['check']}: {c['detail']}")
    if not ok:
        raise SystemExit(1)


def cmd_work(args):
    query = urllib.parse.urlencode({"status": args.status}) if args.status else ""
    observations = req("GET", f"/programs/{args.program_id}/observations{'?' + query if query else ''}")
    hypotheses = req("GET", f"/programs/{args.program_id}/hypotheses{'?' + query if query else ''}")
    finding_query = urllib.parse.urlencode({key: value for key, value in {"program_id": args.program_id, "status": args.status}.items() if value is not None})
    findings = req("GET", f"/findings?{finding_query}").get("findings", [])
    items = [*({"kind": "observation", **item} for item in observations),
             *({"kind": "hypothesis", **item} for item in hypotheses),
             *({"kind": "finding", **item} for item in findings)]
    data = {"program_id": args.program_id, "status": args.status, "items": items}
    if args.json:
        pretty(data)
    else:
        for item in items:
            print(f"{item['kind']:<11} {item.get('id', '')!s:>6} {item.get('status', ''):<10} {item.get('title', '')}")


def cmd_inbox(args):
    if args.action == "answer":
        if not args.message_id or not args.answer:
            raise ValueError("inbox answer requires MESSAGE_ID and --answer TEXT")
        data = req("PATCH", f"/inbox/{args.message_id}/answer", {"answer": args.answer})
    else:
        query = urllib.parse.urlencode({key: value for key, value in {"program_id": args.program_id, "status": args.status}.items() if value is not None})
        data = req("GET", f"/inbox{'?' + query if query else ''}")
    if args.json:
        pretty(data)
    elif args.action == "answer":
        print(f"answered {data['id']}")
    else:
        for item in data.get("messages", []):
            print(f"{item['id']} {item['status']:<9} {item['priority']:<8} {item['subject']}")


RESOURCE_FIELDS = {
    "observation": ("title", "summary", "category", "status", "agent", "source_tool", "confidence", "priority", "rationale"),
    "hypothesis": ("observation_id", "title", "weakness_hint", "cwe", "severity_hint", "attack_path", "impact_hypothesis", "status", "agent", "confidence"),
}

# "hypothesis" -> "hypotheses", not "hypothesiss".
RESOURCE_PLURAL = {"observation": "observations", "hypothesis": "hypotheses"}

# Agent-friendly error taxonomy: code -> (category, retryable, safe_to_retry).
ERROR_META = {
    "GRAPH_NOT_FOUND": ("not_found", False, True),
    "PORTAL_UNAVAILABLE": ("internal", True, True),
    "INVALID_INPUT": ("validation", False, True),
    "HTTP_ERROR": ("internal", False, False),
}


def _error_meta(code):
    category, retryable, safe = ERROR_META.get(code, ("internal", False, False))
    # HTTP_ERROR is refined by status code at the call site via _http_error_meta.
    return category, retryable, safe


def _http_error_meta(status):
    if status in (401, 403):
        return "authentication" if status == 401 else "authorization", False, True
    if status == 404:
        return "not_found", False, True
    if status == 409:
        return "conflict", False, True
    if status == 429:
        return "rate_limit", True, True
    if status >= 500:
        return "internal", True, True
    return "validation", False, True


# Progressive-discovery inventory. Single source of truth for `bb capabilities`
# and the help text so the two can never drift apart.
CAPABILITIES = [
    {"name": "stats", "purpose": "Portal-wide counts and health.",
     "use_when": "You need a quick overview of stored records.",
     "do_not_use_when": "You need per-program data.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb stats --json"]},
    {"name": "programs", "purpose": "List registered bug-bounty programs.",
     "use_when": "Orienting at session start or picking a program id.",
     "do_not_use_when": "You already have the program id.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb programs --json"]},
    {"name": "init", "purpose": "Create a program and scaffold its workspace in one step.",
     "use_when": "Onboarding a new target with no program record yet.",
     "do_not_use_when": "The program already exists (use workspace sync instead).",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb init \"Acme Corp\" --platform hackerone --json"]},
    {"name": "doctor", "purpose": "Self-diagnostic: portal connectivity and DB/findings tracker health.",
     "use_when": "Verifying a fresh checkout or debugging why the CLI can't reach the portal.",
     "do_not_use_when": "You already know the portal is up (use stats).",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb doctor --json"]},
    {"name": "work", "purpose": "Combined open observations + hypotheses + findings for one program.",
     "use_when": "Resuming a hunt or triaging the open queue.",
     "do_not_use_when": "You need one record type only (use observation/hypothesis).",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb work list --program 7 --json"]},
    {"name": "list", "purpose": "List findings with optional filters.",
     "use_when": "Searching findings by severity/status/agent.",
     "do_not_use_when": "You need program-scoped observations/hypotheses.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb list --severity high --json"]},
    {"name": "get", "purpose": "Show one finding by id.",
     "use_when": "Inspecting a single finding in full.",
     "do_not_use_when": "You need a list.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb get 42 --json"]},
    {"name": "create", "purpose": "Create a finding record.",
     "use_when": "A confirmed vulnerability needs a portal record.",
     "do_not_use_when": "You only have a hypothesis or observation.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb create --title ... --target ... --severity high --json"]},
    {"name": "status", "purpose": "Change a finding's status.",
     "use_when": "Moving a finding through the lifecycle.",
     "do_not_use_when": "The status change is not yet justified by evidence.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb status 42 confirmed --json"]},
    {"name": "observation", "purpose": "Manage observations (signals) for a program.",
     "use_when": "Recording a new signal or updating one.",
     "do_not_use_when": "You have a confirmed finding (use finding).",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb observation create --program 7 --title ... --json"]},
    {"name": "hypothesis", "purpose": "Manage hypotheses linked to observations.",
     "use_when": "Forming or testing an attack hypothesis.",
     "do_not_use_when": "The hypothesis is already confirmed (promote to finding).",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb hypothesis promote 8 --program 7 --json"]},
    {"name": "inbox", "purpose": "Read and answer operator inbox messages.",
     "use_when": "An operator decision or approval is pending.",
     "do_not_use_when": "No inbox item is pending.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb inbox list --json", "bb inbox answer abc --answer approved"]},
    {"name": "workspace", "purpose": "Sync generated workspace files for a program.",
     "use_when": "Portal state changed and mirrors need regeneration.",
     "do_not_use_when": "Nothing changed.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb workspace sync --program 7 --json"]},
    {"name": "pipeline", "purpose": "Manage recon pipeline runs for a program.",
     "use_when": "Starting, resuming, or syncing recon.",
     "do_not_use_when": "Recon is already complete for this scope.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb pipeline start --program 7 --json"]},
    {"name": "script", "purpose": "Query, retrieve, and rate shared scripts/methods.",
     "use_when": "Looking for a reusable technique or recording feedback.",
     "do_not_use_when": "The method is target-specific and not reusable.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb script query idor --json", "bb script rate authz-sweep --like --reason ..."]},
    {"name": "graph", "purpose": "Retrieve cross-domain methods from Graphify.",
     "use_when": "A natural-language need maps to a known method.",
     "do_not_use_when": "A direct script query already answered it.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb graph retrieve-method \"SSRF against cloud metadata\" --json"]},
    {"name": "hunt-graph", "purpose": "Query a program's typed hunt graph: attack chains, typed neighbours, the predicate ontology.",
     "use_when": "Looking for cross-endpoint or cross-host attack paths, or the typed facts around a host/endpoint/field.",
     "do_not_use_when": "You need cross-domain methods (use `bb graph`) or free-text recon search.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb hunt-graph chains --program-id 7 --outcome ato --json", "bb hunt-graph query host:api.example.com --program-id 7 --predicate LEAKS_FIELD_FROM_INPUT",
                  "bb hunt-graph ontology --program-id 7"]},
    {"name": "evaluation", "purpose": "Run and read pre-submission evaluations.",
     "use_when": "A finding is ready for the vuln-eval gate.",
     "do_not_use_when": "Evidence is still incomplete.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb evaluation run --hypothesis 9 --phase validation --facts-file f.json --json"]},
    {"name": "submission", "purpose": "Prepare an evaluated report draft (no external submission).",
     "use_when": "Evaluation passed and a draft exists.",
     "do_not_use_when": "Evaluation has not passed.",
     "effects": {"read_only": False, "destructive": False},
     "examples": ["bb submission prepare --finding 42 --draft 7 --json"]},
    {"name": "capabilities", "purpose": "Machine-readable inventory of all bb commands.",
     "use_when": "An agent needs to discover available commands and their contract.",
     "do_not_use_when": "You already know the command.",
     "effects": {"read_only": True, "destructive": False},
     "examples": ["bb capabilities --json"]},
]


def cmd_capabilities(args):
    if getattr(args, "json", False):
        pretty({"status": "ok", "schema_version": "1.0", "data": {"commands": CAPABILITIES},
               "warnings": [], "next_steps": []})
        return
    print(f"{'command':<14}{'purpose'}")
    print("-" * 78)
    for c in CAPABILITIES:
        print(f"{c['name']:<14}{c['purpose']}")


def cmd_resource(args):
    plural = RESOURCE_PLURAL[args.resource]
    if args.action == "list":
        query = urllib.parse.urlencode({"status": args.status}) if args.status else ""
        emit(req("GET", f"/programs/{args.program_id}/{plural}{'?' + query if query else ''}"), args)
    elif args.action == "show":
        emit(req("GET", f"/{plural}/{args.id}"), args)
    elif args.action == "create":
        mutate(args, "POST", f"/programs/{args.program_id}/{plural}", body_from(args, RESOURCE_FIELDS[args.resource]),
               f"Created {args.resource}.", [f"bb {args.resource} list --program {args.program_id}"])
    elif args.action == "update":
        mutate(args, "PATCH", f"/{plural}/{args.id}", body_from(args, RESOURCE_FIELDS[args.resource]), f"Updated {args.resource} {args.id}.")
    elif args.action == "promote":
        target = "hypothesis" if args.resource == "observation" else "finding"
        mutate(args, "POST", f"/{plural}/{args.id}/promote", body_from(args, RESOURCE_FIELDS[args.resource]),
               f"Promoted {args.resource} {args.id}.", [f"bb {target} list --program {args.program_id}"])


def cmd_workspace(args):
    mutate(args, "POST", f"/programs/{args.program_id}/workspace/sync", {}, f"Synced program {args.program_id} workspace.",
           ["Open the workspace path returned above.", "Run: rg --files observations hypotheses findings surface"])


def _format_pipeline_state(state):
    lines = [f"run {state['run_id']}  status={state['status']}  state_seq={state['state_seq']}  target={state['target']}"]
    for name in state.get("stage_order", state["stages"]):
        stage = state["stages"][name]
        units = stage.get("units", [])
        lines.append(f"  {name:<18} {stage['status']:<20} {stage.get('last_committed_seq', 0)}/{len(units)} units")
    push = state["sync"]["push"]
    lines.append("  push: " + ", ".join(f"{kind}=chunk {cursor['chunk_seq']}" for kind, cursor in push.items()))
    lines.append(f"  pull: {state['sync']['pull'].get('pulled_at') or 'never'}")
    return "\n".join(lines)


def _workspace_slug(program_id):
    programs = req("GET", "/programs")
    programs = programs if isinstance(programs, list) else programs.get("programs", programs)
    program = next((entry for entry in programs if entry["id"] == program_id), None)
    if not program:
        raise ValueError(f"no program with id {program_id}")
    return program["workspace_slug"]


def _recent_pipeline_runs(program_id):
    workspace = PROGRAMS_ROOT / _workspace_slug(program_id)
    status_path = workspace / "pipelines" / "status.generated.md"
    if not status_path.is_file():
        status_path = workspace / "recon" / "pipeline-status.generated.md"
    if not status_path.is_file():
        return {"program_id": program_id, "runs": [], "note": "no pipeline runs yet"}
    runs = [line[2:] for line in status_path.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]
    return {"program_id": program_id, "runs": runs}


def cmd_pipeline(args):
    if args.action == "start":
        mutate(args, "POST", f"/programs/{args.program_id}/pipelines/start", {},
               "Started pipelines for all in-scope targets.",
               [f"bb pipeline status --program {args.program_id} --run-id <run_id>"])
    elif args.action == "resume":
        mutate(args, "POST", f"/programs/{args.program_id}/pipelines/{args.run_id}/resume", {},
               f"Resumed pipeline {args.run_id} from its last committed work unit.")
    elif args.action == "sync":
        mutate(args, "POST", f"/programs/{args.program_id}/pipelines/{args.run_id}/sync",
               {"direction": args.direction}, f"Synced pipeline {args.run_id} ({args.direction}).")
    elif args.action == "status":
        if args.run_id:
            data = req("GET", f"/programs/{args.program_id}/pipelines/{args.run_id}")
            emit(data, args, None if args.json else _format_pipeline_state(data))
        else:
            emit(_recent_pipeline_runs(args.program_id), args)
    elif args.action == "query":
        graph_path = _recon_graph_path(args.program_id) if args.program_id else GRAPH_PATH
        fix = f"Run: graphify update {_recon_dir(args.program_id)} --no-cluster" if args.program_id else "Run: memory/rebuild.sh"
        data = graph_query(args.question, args.budget, graph_path=graph_path, fix=fix)
        emit(data, args, data["result"], ["Query results are retrieval leads — verify against the cited note or JSONL."])


def _recon_dir(program_id):
    return PROGRAMS_ROOT / _workspace_slug(program_id) / "recon"


def _recon_graph_path(program_id):
    """Per-program graph, populated automatically as the pipeline runs
    (app/pipelines/recon/sync writes it after each stage materializes).

    Scoped to recon/graphify-out, NOT the workspace-root graphify-out: the
    latter is a symlink back to the single shared repo-wide graph (see
    .opencode/rules/memory.md), so indexing there would silently overwrite it
    with a one-program view. recon/ has no such symlink."""
    return _recon_dir(program_id) / "graphify-out" / "graph.json"


def graph_query(question, budget, graph_path=None, fix=None):
    graph_path = graph_path or GRAPH_PATH
    fix = fix or "Run: memory/rebuild.sh"
    if not graph_path.is_file():
        raise CliError("GRAPH_NOT_FOUND", f"knowledge graph not found at {graph_path}", fix, 3)
    command = graphify_command()
    result = subprocess.run(
        [*command, "query", question, "--graph", str(graph_path), "--budget", str(budget)],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip() or f"graphify exited {result.returncode}"
        raise CliError("GRAPH_QUERY_FAILED", detail, f"{fix}, then retry the query")
    return {"query": question, "graph": str(graph_path), "result": result.stdout.strip()}


def graphify_command():
    command = None
    if GRAPH_PYTHON.is_file():
        interpreter = GRAPH_PYTHON.read_text(encoding="utf-8").strip()
        if interpreter and Path(interpreter).is_file():
            command = [interpreter, "-m", "graphify"]
    if command is None:
        executable = shutil.which("graphify")
        if executable:
            command = [executable]
    if command is None:
        raise CliError("GRAPHIFY_NOT_FOUND", "graphify is not installed",
                       "Install graphifyy, then run: memory/rebuild.sh", 78)
    return command


def script_feedback(method):
    records = []
    for path in sorted((REPO_ROOT / "graphify-out" / "memory").glob("script_feedback_*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        header = text.split("---", 2)[1] if text.startswith("---") and text.count("---") >= 2 else ""
        nodes = re.search(r'^source_nodes:\s*(\[.*\])$', header, re.MULTILINE)
        outcome = re.search(r'^outcome:\s*"?([^"\n]+)', header, re.MULTILINE)
        if not nodes or not outcome:
            continue
        try:
            source_nodes = json.loads(nodes.group(1))
        except json.JSONDecodeError:
            continue
        if method in source_nodes:
            records.append({"path": str(path), "outcome": outcome.group(1)})
    return records


def rate_script(args):
    outcome = "useful" if args.like else "dead_end"
    sentiment = "like" if args.like else "dislike"
    question = f"Script library feedback: {args.term}"
    answer = f"{sentiment}: {args.reason}"
    plan = {"method": args.term, "sentiment": sentiment, "outcome": outcome, "reason": args.reason}
    if args.dry_run:
        return emit(plan, args, None if args.json else f"Would rate {args.term}: {sentiment}")
    result = subprocess.run(
        [*graphify_command(), "save-result", "--question", question, "--answer", answer,
         "--type", "script_feedback", "--nodes", args.term, "--outcome", outcome],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip() or f"graphify exited {result.returncode}"
        raise CliError("SCRIPT_FEEDBACK_FAILED", detail, "Check graphify, then retry the rating")
    data = {**plan, "saved": result.stdout.strip()}
    emit(data, args, f"Rated {args.term}: {sentiment}.", [f"Run: bb script score {args.term}"])


def score_script(args):
    records = script_feedback(args.term)
    likes = sum(record["outcome"] == "useful" for record in records)
    dislikes = sum(record["outcome"] == "dead_end" for record in records)
    total = likes + dislikes
    data = {"method": args.term, "likes": likes, "dislikes": dislikes,
            "score": likes - dislikes, "approval_percent": round(likes * 100 / total) if total else None,
            "ratings": total}
    emit(data, args, None if args.json else f"{args.term}: {likes} like, {dislikes} dislike (score {data['score']:+d})",
         [f"Rate after verified use: bb script rate {args.term} --like|--dislike --reason \"...\""])


def cmd_script(args):
    if args.action == "rate":
        return rate_script(args)
    if args.action == "score":
        return score_script(args)
    facet = "vulnerability" if args.action == "query" else "technology"
    data = graph_query(f"memory snippets catalog {facet} {args.term} exploitation script how to hunt escalation playbook", args.budget)
    emit(data, args, data["result"], ["Open the cited method README and verify required context before execution."])


def cmd_graph(args):
    data = graph_query(f"memory snippets catalog offensive security method {args.question}", args.budget)
    emit(data, args, data["result"], ["Open the cited source files; graph results are retrieval leads, not execution approval."])


def cmd_knowledge(args):
    """`bb knowledge search|submit|remember|job`: the shared GraphRAG engine (same path as the portal and MCP).

    submit FILE... queues extraction per file (identical content is stored once); results wait for human review.
    """
    base = "/knowledge/builder"
    if args.action == "locate-neutral":
        if not 1 <= len(args.query.strip()) <= 240:
            raise CliError("INVALID_INPUT", "Provide a question of up to 240 characters", None, 2)
        path = base + "/neutral-reference?" + urllib.parse.urlencode({"query": args.query})
        try:
            data = req("GET", path, local_only=True)
        except urllib.error.HTTPError as error:
            messages = {401: "Knowledge authentication required", 403: "Knowledge scope unavailable",
                        404: "Approved neutral reference is unavailable"}
            raise CliError("NEUTRAL_REFERENCE", messages.get(error.code, "Knowledge service unavailable"),
                           None, 3 if error.code == 404 else 4) from None
        except (TimeoutError, urllib.error.URLError):
            raise CliError("PORTAL_UNAVAILABLE", "Local knowledge service unavailable", None, 75, True) from None
        emit(data, args, f"[{data['document_id']} {data['revision']} {data['locator']}]\n{data['text']}")
    elif args.action == "search":
        data = req("POST", base + "/search", {"query": args.query, "limit": args.limit})
        lines = [
            f"[{fact.get('document_id', fact['source_id'])} revision {fact['revision']}] "
            f"{fact['name']}: {fact['fact']}"
            for fact in data["evidence"]
        ]
        emit(data, args, "\n".join(lines) or "No approved evidence.")
    elif args.action == "submit":
        out = []
        for path in args.files:
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            ext = name.rpartition(".")[2].lower()
            if ext == "pdf":
                raise ValueError("Upload PDFs through the portal.")
            with open(path, encoding="utf-8-sig") as handle:
                out.append(req("POST", base + "/sources", {"name": name, "kind": ext if ext in ("json", "csv") else "text",
                                                           "content": handle.read(), "origin": "cli", "generate": not args.no_generate}))
        emit(out, args)
    elif args.action == "remember":
        facts = [dict(zip(("subject", "relationship", "object"), f.split("|", 2))) for f in args.fact]
        emit(req("POST", base + "/memory", {"title": args.title, "facts": facts, "origin": "cli"}), args)
    elif args.action == "read":
        data = req("GET", f"{base}/skills/{args.name}?line={args.line}")
        emit(data, args, data["text"])
    elif args.action == "context":
        emit(req("GET", f"{base}/context/{args.program_id}"), args)
    else:
        emit(req("GET", f"{base}/jobs/{args.job_id}" if args.job_id else base + "/jobs"), args)


def cmd_hunt_graph(args):
    """`bb hunt-graph chains|query|ontology`: read-only views of the program's typed hunt graph.

    chains: GET /programs/N/graph?mode=chains (filters --outcome, --from-ref, --min-confidence, --host,
    --max-depth, --limit); plain output prints the token-lean chain text, --json the full result.
    query REF: neighbours of a node with --predicate/--direction/--depth/--derivation filters; an unknown
    ref exits 3 (not found). ontology: the predicate registry (plain output is one line per predicate).
    Why a separate group: `bb graph` and `bb pipeline query` talk to Graphify (shared methods memory), not
    to this SQL graph. Edge case: only filters that were given are sent, so server defaults apply.
    """
    base = f"/programs/{args.program_id}/graph"
    if args.action == "ontology":
        data = req("GET", f"{base}/ontology")
        lines = [f"{p['name']:<28} {p['family']:<10} {','.join(p['domain'])} -> {','.join(p['range'])}"
                 f"{'  requires ' + ','.join(p['required']) if p['required'] else ''}" for p in data["predicates"]]
        emit(data, args, "\n".join(lines))
        return
    if args.action == "chains":
        params = {"mode": "chains", "outcome": args.outcome, "from_ref": args.from_ref, "min_confidence": args.min_confidence,
                  "host": args.host, "max_depth": args.max_depth, "limit": args.limit}
    else:
        params = {"ref": args.ref, "predicate": args.predicate, "direction": args.direction, "depth": args.depth,
                  "derivation": args.derivation}
    query = urllib.parse.urlencode({key: value for key, value in params.items() if value is not None})
    data = req("GET", f"{base}?{query}")
    if isinstance(data, dict) and data.get("error"):
        raise CliError("NOT_FOUND", data["error"], "Check the ref with: bb hunt-graph query <substring> --program-id N", 3)
    emit(data, args, data.get("text") or "(empty)")


def _emit_evaluation(data, args):
    if args.json:
        emit(data, args)
        return
    print(f"Decision:   {data.get('decision', 'UNKNOWN')}")
    subject = next((f"{name} #{data.get(name + '_id')}" for name in ("finding", "hypothesis", "observation") if data.get(name + "_id")), "unknown")
    print(f"Subject:    {subject}")
    print(f"Scope:      {data.get('scope', {}).get('status', 'UNKNOWN')}    Policy: {data.get('policy', {}).get('status', 'UNKNOWN')}")
    print(f"Confidence: {data.get('technical_validity', {}).get('confidence_score', 0)}/100    Readiness: {data.get('submission', {}).get('submission_readiness_score', 0)}/100")
    blockers = data.get("missing_evidence", []) + data.get("improvement_hints", [])
    if data.get("rejection_reason"):
        blockers.insert(0, f"{data['rejection_reason']['code']}: {data['rejection_reason']['explanation']}")
    if blockers:
        print("\nBlocked by:")
        for item in blockers:
            print(f"  - {item}")
    if data.get("final_recommendation"):
        print(f"\nNext: {data['final_recommendation']}")


def cmd_evaluation(args):
    if args.action == "run":
        body = {"phase": args.phase, "facts": json_file(args.facts_file), "actor": args.actor}
        for name in ("observation", "hypothesis", "finding"):
            value = getattr(args, name)
            if value:
                body[f"{name}_id"] = value
        if args.draft:
            body["report_draft_id"] = args.draft
        if args.reasoning_file:
            body["reasoning"] = json_file(args.reasoning_file)
        if args.dry_run:
            return emit({"method": "POST", "path": "/evaluations/run", "body": body}, args)
        return _emit_evaluation(req("POST", "/evaluations/run", body), args)
    if args.action == "show":
        if args.id:
            data = req("GET", f"/evaluations/{args.id}")
        else:
            key = "finding_id" if args.finding else "hypothesis_id" if args.hypothesis else "observation_id"
            value = args.finding or args.hypothesis or args.observation
            data = req("GET", f"/evaluations?{urllib.parse.urlencode({key: value, 'latest': 'true'})}").get("evaluations", [])
            data = data[0] if data else {}
        return _emit_evaluation(data, args)
    if args.action in {"list", "history"}:
        params = {key: value for key, value in {
            "program_id": args.program, "finding_id": args.finding,
            "hypothesis_id": args.hypothesis, "observation_id": args.observation,
            "decision": getattr(args, "decision", None),
        }.items() if value}
        data = req("GET", f"/evaluations?{urllib.parse.urlencode(params)}")
        return emit(data, args)


def cmd_submission(args):
    mutate(args, "POST", f"/findings/{args.finding}/prepare-submission", {"report_draft_id": args.draft}, f"Prepared finding {args.finding} draft {args.draft}.")


def output_flags(parser, dry_run=False):
    parser.add_argument("--json", action="store_true", help="emit stable structured JSON")
    parser.add_argument("--fields", help="comma-separated response fields to emit")
    if dry_run:
        parser.add_argument("--dry-run", action="store_true", help="show the request without changing state")


def resource_parser(subcommands, resource):
    parser = subcommands.add_parser(resource, help=f"manage {resource}s")
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help=f"list program {resource}s")
    listing.add_argument("--program", dest="program_id", type=int, required=True); listing.add_argument("--status"); output_flags(listing)
    show = actions.add_parser("show", help=f"show one {resource}"); show.add_argument("id", type=int); output_flags(show)
    for action in ("create", "update", "promote"):
        command = actions.add_parser(action, help=f"{action} a {resource}")
        if action != "create":
            command.add_argument("id", type=int)
        command.add_argument("--program", dest="program_id", type=int, required=action in ("create", "promote"))
        for field in RESOURCE_FIELDS[resource]:
            kwargs = {"dest": field, "required": field == "title" and action == "create"}
            if field == "observation_id":
                kwargs["type"] = int
            command.add_argument("--" + field.replace("_", "-"), **kwargs)
        output_flags(command, dry_run=True)


def build_parser():
    examples = """examples:
  bb programs
  bb observation create --program 7 --title "Unexpected role field" --priority hot
  bb hypothesis promote 8 --program 7 --json --dry-run
  bb workspace sync --program 7 --json
  bb recon start --program 7
  bb recon status --program 7 --run-id example-com-20260918-120301-97a7d10e
  bb recon sync --program 7 --run-id example-com-20260918-120301-97a7d10e --direction both
  bb script query idor
  bb script retrieve aws --json
  bb script rate authz-sweep --like --reason "found the missing role check"
  bb script score authz-sweep --json
  bb graph retrieve-method "SSRF against cloud metadata"
  bb hunt-graph chains --program-id 7 --outcome ato
  bb hunt-graph query host:api.example.com --program-id 7 --predicate LEAKS_FIELD_FROM_INPUT

 exit codes:
   0  success
   2  invalid input / validation error
   3  not found
   4  authentication or authorization error
   5  conflict
   75 portal unavailable
   1  other error

 agent mode:
   In --json mode all output (success and error) is a single JSON object on stdout.
   Exit code and JSON status always agree. Errors include category, retryable,
   safe_to_retry, and remediation fields.
"""
    parser = argparse.ArgumentParser(prog="bb", description="Manage bb-huge portal records and workspace mirrors.", epilog=examples, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    capabilities = sub.add_parser("capabilities", help="machine-readable inventory of all commands"); output_flags(capabilities)
    stats = sub.add_parser("stats"); output_flags(stats)
    listing = sub.add_parser("list"); output_flags(listing)
    for flag in ("q", "severity", "status", "agent"):
        listing.add_argument(f"--{flag}")
    get = sub.add_parser("get"); get.add_argument("id", type=int); output_flags(get)
    create = sub.add_parser("create")
    for field, kwargs in {"title": {"required": True}, "target": {"required": True}, "severity": {"default": "medium"}, "status": {"default": "discovered"}, "agent": {"default": "gemini-cli"}, "platform": {"default": "private"}, "program_id": {"type": int}, "hypothesis_id": {"type": int}, "cwe": {}, "cvss": {"type": float}, "description": {"default": ""}, "poc": {"default": ""}}.items():
        create.add_argument("--" + field, **kwargs)
    output_flags(create, dry_run=True)
    status = sub.add_parser("status"); status.add_argument("id", type=int); status.add_argument("new_status"); output_flags(status, dry_run=True)
    programs = sub.add_parser("programs"); programs.add_argument("action", nargs="?", default="list", choices=["list"]); output_flags(programs)
    init = sub.add_parser("init", help="create a program and scaffold its workspace")
    init.add_argument("name"); init.add_argument("--platform", default="private"); init.add_argument("--scope-in", dest="scope_in")
    output_flags(init, dry_run=True)
    doctor = sub.add_parser("doctor", help="self-diagnostic: portal connectivity and DB/findings tracker health"); output_flags(doctor)
    work = sub.add_parser("work"); work.add_argument("action", nargs="?", default="list", choices=["list"]); work.add_argument("--program", dest="program_id", type=int, required=True); work.add_argument("--status"); output_flags(work)
    inbox = sub.add_parser("inbox"); inbox.add_argument("action", nargs="?", default="list", choices=["list", "answer"]); inbox.add_argument("message_id", nargs="?"); inbox.add_argument("--answer"); inbox.add_argument("--program", dest="program_id", type=int); inbox.add_argument("--status", default="pending"); output_flags(inbox)
    resource_parser(sub, "observation"); resource_parser(sub, "hypothesis")
    workspace = sub.add_parser("workspace", help="manage generated workspace files")
    actions = workspace.add_subparsers(dest="action", required=True)
    sync = actions.add_parser("sync", help="regenerate DB-authoritative workspace files")
    sync.add_argument("--program", dest="program_id", type=int, required=True); output_flags(sync, dry_run=True)
    recon = sub.add_parser("pipeline", aliases=["recon"], help="manage pipeline runs")
    recon_actions = recon.add_subparsers(dest="action", required=True)
    recon_start = recon_actions.add_parser("start", help="start or attach to pipeline runs for all in-scope targets")
    recon_start.add_argument("--program", dest="program_id", type=int, required=True)
    output_flags(recon_start, dry_run=True)
    recon_resume = recon_actions.add_parser("resume", help="resume an interrupted run from its last committed unit")
    recon_resume.add_argument("--program", dest="program_id", type=int, required=True)
    recon_resume.add_argument("--run-id", dest="run_id", required=True); output_flags(recon_resume, dry_run=True)
    recon_sync = recon_actions.add_parser("sync", help="push committed artifacts and/or pull portal mirrors")
    recon_sync.add_argument("--program", dest="program_id", type=int, required=True)
    recon_sync.add_argument("--run-id", dest="run_id", required=True)
    recon_sync.add_argument("--direction", choices=("push", "pull", "both"), default="both")
    output_flags(recon_sync, dry_run=True)
    recon_status = recon_actions.add_parser("status", help="show one run's state, or recent runs for a program")
    recon_status.add_argument("--program", dest="program_id", type=int, required=True)
    recon_status.add_argument("--run-id", dest="run_id"); output_flags(recon_status)
    recon_query = recon_actions.add_parser("query", help="on-demand Graphify query over recon-derived knowledge")
    recon_query.add_argument("question")
    recon_query.add_argument("--program", dest="program_id", type=int,
                              help="query this program's own recon graph instead of the shared repo-wide one")
    recon_query.add_argument("--budget", type=int, default=2000); output_flags(recon_query)
    script = sub.add_parser("script", help="query the shared script repository")
    script_actions = script.add_subparsers(dest="action", required=True)
    for action, help_text in (("query", "find methods by vulnerability"), ("retrieve", "find methods by technology")):
        command = script_actions.add_parser(action, help=help_text)
        command.add_argument("term", help="vulnerability or technology facet")
        command.add_argument("--budget", type=int, default=2000, help="maximum Graphify answer tokens")
        output_flags(command)
    rate = script_actions.add_parser("rate", help="record useful/dead-end feedback for a tried method")
    rate.add_argument("term", help="method slug or cited method label")
    sentiment = rate.add_mutually_exclusive_group(required=True)
    sentiment.add_argument("--like", action="store_true", help="method was useful in the stated context")
    sentiment.add_argument("--dislike", action="store_true", help="method was a dead end in the stated context")
    rate.add_argument("--reason", required=True, help="short safe reason without secrets or target data")
    output_flags(rate, dry_run=True)
    score = script_actions.add_parser("score", help="show accumulated method feedback")
    score.add_argument("term", help="method slug or cited method label")
    output_flags(score)
    graph = sub.add_parser("graph", help="retrieve cross-domain methods from Graphify")
    graph_actions = graph.add_subparsers(dest="action", required=True)
    retrieve = graph_actions.add_parser("retrieve-method", help="find a method from a natural-language need")
    retrieve.add_argument("question", help="method, target, or attack-path description")
    retrieve.add_argument("--budget", type=int, default=2000, help="maximum Graphify answer tokens")
    output_flags(retrieve)
    knowledge = sub.add_parser("knowledge", help="shared GraphRAG knowledge: search, submit, remember, job")
    knowledge_actions = knowledge.add_subparsers(dest="action", required=True)
    k_search = knowledge_actions.add_parser("search", help="search approved knowledge"); k_search.add_argument("query"); k_search.add_argument("--limit", type=int, default=5)
    k_submit = knowledge_actions.add_parser("submit", help="submit files and queue extraction"); k_submit.add_argument("files", nargs="+"); k_submit.add_argument("--no-generate", action="store_true")
    k_remember = knowledge_actions.add_parser("remember", help="contribute facts for review"); k_remember.add_argument("title"); k_remember.add_argument("--fact", action="append", required=True, help="'subject|RELATIONSHIP|object'")
    k_job = knowledge_actions.add_parser("job", help="show one job or the latest jobs"); k_job.add_argument("job_id", nargs="?", type=int)
    k_read = knowledge_actions.add_parser("read", help="read a bounded slice of a migrated skill"); k_read.add_argument("name"); k_read.add_argument("--line", type=int, default=1)
    k_context = knowledge_actions.add_parser("context", help="approved knowledge linked to a program's technologies and findings"); k_context.add_argument("program_id", type=int)
    k_locate = knowledge_actions.add_parser("locate-neutral", help="resolve an approved neutral citation")
    k_locate.add_argument("query")
    for k_cmd in (k_search, k_submit, k_remember, k_job, k_context, k_read, k_locate):
        output_flags(k_cmd)
    hunt = sub.add_parser("hunt-graph", help="query the program's typed hunt graph (chains, neighbours, ontology)")
    hunt_actions = hunt.add_subparsers(dest="action", required=True)
    hunt_chains = hunt_actions.add_parser("chains", help="attack chains: leaked identifiers feeding the next endpoint's required params")
    hunt_chains.add_argument("--outcome", help="outcome label substring, e.g. ato")
    hunt_chains.add_argument("--from-ref", dest="from_ref", help="start from this endpoint ref")
    hunt_chains.add_argument("--min-confidence", dest="min_confidence", type=float, help="minimum chain score 0..1")
    hunt_chains.add_argument("--host"); hunt_chains.add_argument("--max-depth", dest="max_depth", type=int); hunt_chains.add_argument("--limit", type=int)
    hunt_query = hunt_actions.add_parser("query", help="typed neighbours of a node")
    hunt_query.add_argument("ref", help="node ref or unique substring, e.g. host:api.example.com")
    hunt_query.add_argument("--predicate", help="registered predicate(s), comma separated, any case")
    hunt_query.add_argument("--direction", choices=("out", "in", "both", "lineage"))
    hunt_query.add_argument("--depth", type=int); hunt_query.add_argument("--derivation", help="observed,inferred,structural,human")
    hunt_ontology = hunt_actions.add_parser("ontology", help="list registered predicates with domain/range/props")
    for hunt_cmd in (hunt_chains, hunt_query, hunt_ontology):
        hunt_cmd.add_argument("--program-id", "--program", dest="program_id", type=int, required=True); output_flags(hunt_cmd)
    evaluation = sub.add_parser("evaluation", help="run and read pre-submission evaluations")
    evaluation_actions = evaluation.add_subparsers(dest="action", required=True)
    run = evaluation_actions.add_parser("run", help="evaluate stored evidence and policy facts")
    subjects = run.add_mutually_exclusive_group(required=True)
    for name in ("observation", "hypothesis", "finding"):
        subjects.add_argument(f"--{name}", type=int)
    run.add_argument("--phase", choices=("intake", "validation", "submission"), required=True)
    run.add_argument("--draft", type=int); run.add_argument("--facts-file", required=True); run.add_argument("--reasoning-file"); run.add_argument("--actor", default="opencode"); output_flags(run, dry_run=True)
    show = evaluation_actions.add_parser("show", help="show one or the latest subject evaluation")
    show_subject = show.add_mutually_exclusive_group(required=True); show_subject.add_argument("--id", type=int); show_subject.add_argument("--finding", type=int); show_subject.add_argument("--hypothesis", type=int); show_subject.add_argument("--observation", type=int); output_flags(show)
    for action in ("list", "history"):
        listing = evaluation_actions.add_parser(action, help=f"{action} evaluations")
        listing.add_argument("--program", type=int); listing.add_argument("--finding", type=int); listing.add_argument("--hypothesis", type=int); listing.add_argument("--observation", type=int); listing.add_argument("--decision"); output_flags(listing)
    submission = sub.add_parser("submission", help="prepare evaluated report drafts")
    submission_actions = submission.add_subparsers(dest="action", required=True)
    prepare = submission_actions.add_parser("prepare", help="prepare the exact ready draft without external submission")
    prepare.add_argument("--finding", type=int, required=True); prepare.add_argument("--draft", type=int, required=True); output_flags(prepare, dry_run=True)
    return parser


def fail(args, code, message, transient, exit_code, fix=None, status=None, remediation=None):
    fix = fix or "Check DEV_KEY and BB_HUGE_URL, then run: bb stats --json"
    if code == "HTTP_ERROR" and status is not None:
        category, retryable, safe_to_retry = _http_error_meta(status)
    else:
        category, retryable, safe_to_retry = _error_meta(code)
    # transient from caller still wins for retryable when explicitly true
    if transient:
        retryable = True
    envelope = {
        "status": "error",
        "schema_version": "1.0",
        "error": {
            "code": code,
            "category": category,
            "message": message,
            "retryable": retryable,
            "safe_to_retry": safe_to_retry,
            "fix": fix,
            "transient": transient,
            "remediation": remediation if remediation is not None else (
                [{"action": "inspect", "args": {"hint": fix}}] if fix else []
            ),
        },
    }
    if getattr(args, "json", False):
        print(json.dumps(envelope))
    else:
        print(f"Error: {message}\nFix: {fix}", file=sys.stderr)
    return exit_code


def main():
    args = build_parser().parse_args()
    dispatch = {"stats": cmd_stats, "capabilities": cmd_capabilities, "list": cmd_list, "get": cmd_get, "create": cmd_create, "status": cmd_status,
                "programs": cmd_programs, "init": cmd_init, "doctor": cmd_doctor, "work": cmd_work, "inbox": cmd_inbox,
                "observation": cmd_resource, "hypothesis": cmd_resource, "workspace": cmd_workspace,
                "recon": cmd_pipeline, "pipeline": cmd_pipeline,
                "script": cmd_script, "graph": cmd_graph, "knowledge": cmd_knowledge, "hunt-graph": cmd_hunt_graph,
                "evaluation": cmd_evaluation, "submission": cmd_submission}
    if args.cmd in RESOURCE_FIELDS:
        args.resource = args.cmd
    try:
        dispatch[args.cmd](args)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        code = 4 if exc.code in (401, 403) else 3 if exc.code == 404 else 5 if exc.code == 409 else 1
        return fail(args, "HTTP_ERROR", f"portal returned HTTP {exc.code}: {detail}", exc.code >= 500, code, status=exc.code)
    except urllib.error.URLError as exc:
        return fail(args, "PORTAL_UNAVAILABLE", f"cannot reach {BASE_URL}: {exc.reason}", True, 75)
    except ValueError as exc:
        return fail(args, "INVALID_INPUT", str(exc), False, 2)
    except CliError as exc:
        return fail(args, exc.code, str(exc), exc.transient, exc.exit_code, exc.fix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
