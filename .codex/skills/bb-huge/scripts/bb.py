#!/usr/bin/env python3
"""Dependency-free CLI for the bb-huge portal."""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.1.0"
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from _bbenv import load_env  # noqa: E402

load_env()  # auto-load DEV_KEY/BB_HUGE_URL from the project-root .env
BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500")
DEV_KEY = os.environ.get("DEV_KEY", "bb-huge-dev-key-change-me")
HEADERS = {"Content-Type": "application/json", "X-Dev-Key": DEV_KEY}


def req(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}/api/v1{path}", data=data, headers=HEADERS, method=method)
    with urllib.request.urlopen(request, timeout=10) as response:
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
        pretty({"status": "ok", "data": data, "warnings": [], "next_steps": next_steps or []})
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
    emit(req("GET", f"/findings{'?' + query if query else ''}"), args)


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


def cmd_resource(args):
    plural = f"{args.resource}s"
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
    body = {"decision": args.decision, "reason": open(args.reason_file, encoding="utf-8").read(), "actor": args.actor}
    if args.rejection_reason:
        body["rejection_reason"] = args.rejection_reason
    mutate(args, "POST", f"/evaluations/{args.id}/review", body, f"Reviewed evaluation {args.id}.")


def cmd_submission(args):
    mutate(args, "POST", f"/findings/{args.finding}/prepare-submission", {"report_draft_id": args.draft}, f"Prepared finding {args.finding} draft {args.draft}.")


def cmd_pattern(args):
    if args.action == "list":
        params = {key: getattr(args, key) for key in ("status", "maturity", "facet", "tag", "view", "limit") if getattr(args, key, None) is not None}
        return emit(req("GET", f"/patterns?{urllib.parse.urlencode(params)}"), args)
    if args.action == "get":
        return emit(req("GET", f"/patterns/{args.pattern_id}?view={args.view}"), args)
    if args.action == "instances":
        params = {key: getattr(args, key) for key in ("state", "limit") if getattr(args, key, None) is not None}
        return emit(req("GET", f"/programs/{args.program_id}/pattern-instances?{urllib.parse.urlencode(params)}"), args)
    if args.action == "match":
        body = {"limit": args.limit, "explain": not args.no_explain}
        if args.signals_file:
            with open(args.signals_file, encoding="utf-8") as handle:
                body["signals"] = json.load(handle)
        return mutate(args, "POST", f"/programs/{args.program_id}/patterns/match", body, "Matched Patterns.")
    if args.action == "compose":
        body = {"pattern_ids": args.pattern_ids, "capabilities": args.capability or [],
                "operator_approved": args.operator_approved}
        return mutate(args, "POST", f"/programs/{args.program_id}/patterns/compose", body, "Composed Pattern plan.")
    body = {"source_refs": args.source_ref, "proposal": json_file(args.proposal_file), "created_by": args.actor}
    return mutate(args, "POST", f"/programs/{args.program_id}/pattern-proposals", body, "Proposed Pattern change.")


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
"""
    parser = argparse.ArgumentParser(prog="bb", description="Manage bb-huge portal records and workspace mirrors.", epilog=examples, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)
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
    work = sub.add_parser("work"); work.add_argument("action", nargs="?", default="list", choices=["list"]); work.add_argument("--program", dest="program_id", type=int, required=True); work.add_argument("--status"); output_flags(work)
    inbox = sub.add_parser("inbox"); inbox.add_argument("action", nargs="?", default="list", choices=["list", "answer"]); inbox.add_argument("message_id", nargs="?"); inbox.add_argument("--answer"); inbox.add_argument("--program", dest="program_id", type=int); inbox.add_argument("--status", default="pending"); output_flags(inbox)
    resource_parser(sub, "observation"); resource_parser(sub, "hypothesis")
    workspace = sub.add_parser("workspace", help="manage generated workspace files")
    actions = workspace.add_subparsers(dest="action", required=True)
    sync = actions.add_parser("sync", help="regenerate DB-authoritative workspace files")
    sync.add_argument("--program", dest="program_id", type=int, required=True); output_flags(sync, dry_run=True)
    evaluation = sub.add_parser("evaluation", help="run and review pre-submission evaluations")
    evaluation_actions = evaluation.add_subparsers(dest="action", required=True)
    run = evaluation_actions.add_parser("run", help="evaluate stored evidence and policy facts")
    subjects = run.add_mutually_exclusive_group(required=True)
    for name in ("observation", "hypothesis", "finding"):
        subjects.add_argument(f"--{name}", type=int)
    run.add_argument("--phase", choices=("intake", "validation", "submission"), required=True)
    run.add_argument("--draft", type=int); run.add_argument("--facts-file", required=True); run.add_argument("--reasoning-file"); run.add_argument("--actor", default="codex"); output_flags(run, dry_run=True)
    show = evaluation_actions.add_parser("show", help="show one or the latest subject evaluation")
    show_subject = show.add_mutually_exclusive_group(required=True); show_subject.add_argument("--id", type=int); show_subject.add_argument("--finding", type=int); show_subject.add_argument("--hypothesis", type=int); show_subject.add_argument("--observation", type=int); output_flags(show)
    for action in ("list", "history"):
        listing = evaluation_actions.add_parser(action, help=f"{action} evaluations")
        listing.add_argument("--program", type=int); listing.add_argument("--finding", type=int); listing.add_argument("--hypothesis", type=int); listing.add_argument("--observation", type=int); listing.add_argument("--decision"); output_flags(listing)
    review = evaluation_actions.add_parser("review", help="resolve a manual-review evaluation")
    review.add_argument("id", type=int); review.add_argument("--decision", required=True); review.add_argument("--reason-file", required=True); review.add_argument("--rejection-reason"); review.add_argument("--actor", default="manual"); output_flags(review, dry_run=True)
    submission = sub.add_parser("submission", help="prepare evaluated report drafts")
    submission_actions = submission.add_subparsers(dest="action", required=True)
    prepare = submission_actions.add_parser("prepare", help="prepare the exact ready draft without external submission")
    prepare.add_argument("--finding", type=int, required=True); prepare.add_argument("--draft", type=int, required=True); output_flags(prepare, dry_run=True)
    pattern = sub.add_parser("pattern", help="query and match reusable testing Patterns")
    pattern_actions = pattern.add_subparsers(dest="action", required=True)
    pattern_list = pattern_actions.add_parser("list"); pattern_list.add_argument("--status"); pattern_list.add_argument("--maturity"); pattern_list.add_argument("--facet"); pattern_list.add_argument("--tag"); pattern_list.add_argument("--view", choices=("recognition", "planning", "execution"), default="recognition"); pattern_list.add_argument("--limit", type=int, default=50); output_flags(pattern_list)
    pattern_get = pattern_actions.add_parser("get"); pattern_get.add_argument("pattern_id"); pattern_get.add_argument("--view", choices=("recognition", "planning", "execution"), default="recognition"); output_flags(pattern_get)
    pattern_match = pattern_actions.add_parser("match"); pattern_match.add_argument("--program", dest="program_id", type=int, required=True); pattern_match.add_argument("--signals-file"); pattern_match.add_argument("--limit", type=int, default=10); pattern_match.add_argument("--no-explain", action="store_true"); output_flags(pattern_match, dry_run=True)
    pattern_compose = pattern_actions.add_parser("compose"); pattern_compose.add_argument("--program", dest="program_id", type=int, required=True); pattern_compose.add_argument("pattern_ids", nargs="+"); pattern_compose.add_argument("--capability", action="append"); pattern_compose.add_argument("--operator-approved", action="store_true"); output_flags(pattern_compose, dry_run=True)
    pattern_instances = pattern_actions.add_parser("instances"); pattern_instances.add_argument("--program", dest="program_id", type=int, required=True); pattern_instances.add_argument("--state"); pattern_instances.add_argument("--limit", type=int, default=50); output_flags(pattern_instances)
    pattern_propose = pattern_actions.add_parser("propose"); pattern_propose.add_argument("--program", dest="program_id", type=int, required=True); pattern_propose.add_argument("--source-ref", action="append", required=True); pattern_propose.add_argument("--proposal-file", required=True); pattern_propose.add_argument("--actor", default="codex"); output_flags(pattern_propose, dry_run=True)
    return parser


def fail(args, code, message, transient, exit_code):
    fix = "Check DEV_KEY and BB_HUGE_URL, then run: bb stats --json"
    if getattr(args, "json", False):
        print(json.dumps({"status": "error", "error": {"code": code, "message": message, "fix": fix, "transient": transient}}), file=sys.stderr)
    else:
        print(f"Error: {message}\nFix: {fix}", file=sys.stderr)
    return exit_code


def main():
    args = build_parser().parse_args()
    dispatch = {"stats": cmd_stats, "list": cmd_list, "get": cmd_get, "create": cmd_create, "status": cmd_status,
                "programs": cmd_programs, "work": cmd_work, "inbox": cmd_inbox,
                "observation": cmd_resource, "hypothesis": cmd_resource, "workspace": cmd_workspace,
                "evaluation": cmd_evaluation, "submission": cmd_submission, "pattern": cmd_pattern}
    if args.cmd in RESOURCE_FIELDS:
        args.resource = args.cmd
    try:
        dispatch[args.cmd](args)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        code = 4 if exc.code in (401, 403) else 3 if exc.code == 404 else 5 if exc.code == 409 else 1
        return fail(args, "HTTP_ERROR", f"portal returned HTTP {exc.code}: {detail}", exc.code >= 500, code)
    except urllib.error.URLError as exc:
        return fail(args, "PORTAL_UNAVAILABLE", f"cannot reach {BASE_URL}: {exc.reason}", True, 75)
    except ValueError as exc:
        return fail(args, "INVALID_INPUT", str(exc), False, 2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
