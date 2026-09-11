#!/usr/bin/env python3
"""
bb-huge CLI helper script.
Used by the Gemini CLI skill to interact with bb-huge portal.

Usage:
    python bb.py stats
    python bb.py list [--severity critical] [--status confirmed] [--q "xss"]
    python bb.py get <id>
    python bb.py create --title "..." --target "..." --severity high
    python bb.py status <id> <new_status>
"""

import sys
import os
import json
import urllib.request
import urllib.parse
import urllib.error
import argparse

BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5000")
DEV_KEY = os.environ.get("DEV_KEY", "bb-huge-dev-key-change-me")
HEADERS = {"Content-Type": "application/json", "X-Dev-Key": DEV_KEY}


def req(method, path, body=None):
    url = f"{BASE_URL}/api/v1{path}"
    data = json.dumps(body).encode() if body else None
    r = urllib.request.Request(url, data=data, headers=HEADERS, method=method)
    with urllib.request.urlopen(r, timeout=10) as resp:
        return json.loads(resp.read())


def pretty(data):
    print(json.dumps(data, indent=2, default=str))


def cmd_stats(_):
    pretty(req("GET", "/stats"))


def cmd_list(args):
    params = {}
    if args.q:
        params["q"] = args.q
    if args.severity:
        params["severity"] = args.severity
    if args.status:
        params["status"] = args.status
    if args.agent:
        params["agent"] = args.agent
    qs = urllib.parse.urlencode(params)
    pretty(req("GET", f"/findings{'?' + qs if qs else ''}"))


def cmd_get(args):
    pretty(req("GET", f"/findings/{args.id}"))


def cmd_create(args):
    body = {k: v for k, v in vars(args).items() if v and k != "cmd"}
    pretty(req("POST", "/findings", body))


def cmd_status(args):
    pretty(req("PATCH", f"/findings/{args.id}/status", {"status": args.new_status}))


def cmd_programs(args):
    data = req("GET", "/programs")
    programs = data if isinstance(data, list) else data.get("programs", data)
    if getattr(args, "json", False):
        pretty(programs)
        return
    for p in programs:
        run = "●" if p.get("active") else "○"
        print(f"{run} {p['id']:>3}  {p['name'][:34]:<34} {p.get('field',''):<11} "
              f"{p.get('platform',''):<14} {(p.get('scope_in') or '')[:40]!r}")


def cmd_work(args):
    query = urllib.parse.urlencode({"status": args.status}) if args.status else ""
    observations = req("GET", f"/programs/{args.program_id}/observations{'?' + query if query else ''}")
    hypotheses = req("GET", f"/programs/{args.program_id}/hypotheses{'?' + query if query else ''}")
    finding_query = urllib.parse.urlencode({
        key: value for key, value in {"program_id": args.program_id, "status": args.status}.items() if value is not None
    })
    findings = req("GET", f"/findings?{finding_query}").get("findings", [])
    items = [
        *({"kind": "observation", **item} for item in observations),
        *({"kind": "hypothesis", **item} for item in hypotheses),
        *({"kind": "finding", **item} for item in findings),
    ]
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
        query = urllib.parse.urlencode({
            key: value for key, value in {"program_id": args.program_id, "status": args.status}.items()
            if value is not None
        })
        data = req("GET", f"/inbox{'?' + query if query else ''}")
    if args.json:
        pretty(data)
    elif args.action == "answer":
        print(f"answered {data['id']}")
    else:
        for item in data.get("messages", []):
            print(f"{item['id']} {item['status']:<9} {item['priority']:<8} {item['subject']}")


def main():
    p = argparse.ArgumentParser(description="bb-huge CLI helper")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("stats")

    pl = sub.add_parser("list")
    pl.add_argument("--q")
    pl.add_argument("--severity")
    pl.add_argument("--status")
    pl.add_argument("--agent")

    pg = sub.add_parser("get")
    pg.add_argument("id", type=int)

    pc = sub.add_parser("create")
    pc.add_argument("--title", required=True)
    pc.add_argument("--target", required=True)
    pc.add_argument("--severity", default="medium")
    pc.add_argument("--status", default="discovered")
    pc.add_argument("--agent", default="gemini-cli")
    pc.add_argument("--platform", default="private")
    pc.add_argument("--program_id", type=int, default=None)
    pc.add_argument("--cwe")
    pc.add_argument("--cvss", type=float)
    pc.add_argument("--description", default="")
    pc.add_argument("--poc", default="")

    ps = sub.add_parser("status", help="update a finding status")
    ps.add_argument("id", type=int)
    ps.add_argument("new_status")

    pp = sub.add_parser("programs", help="list programs")
    pp.add_argument("action", nargs="?", default="list", choices=["list"])
    pp.add_argument("--json", action="store_true")

    pw = sub.add_parser("work", help="list a program's observations, hypotheses, and findings")
    pw.add_argument("action", nargs="?", default="list", choices=["list"])
    pw.add_argument("--program", dest="program_id", type=int, required=True)
    pw.add_argument("--status")
    pw.add_argument("--json", action="store_true")

    pi = sub.add_parser("inbox", help="list or answer operator questions")
    pi.add_argument("action", nargs="?", default="list", choices=["list", "answer"])
    pi.add_argument("message_id", nargs="?")
    pi.add_argument("--answer")
    pi.add_argument("--program", dest="program_id", type=int)
    pi.add_argument("--status", default="pending")
    pi.add_argument("--json", action="store_true")

    args = p.parse_args()
    dispatch = {
        "stats": cmd_stats,
        "list": cmd_list,
        "get": cmd_get,
        "create": cmd_create,
        "status": cmd_status,
        "programs": cmd_programs,
        "work": cmd_work,
        "inbox": cmd_inbox,
    }
    fn = dispatch.get(args.cmd)
    if fn:
        try:
            fn(args)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as exc:
            if getattr(args, "json", False):
                print(json.dumps({"error": str(exc), "exit_code": 2}), file=sys.stderr)
            else:
                print(f"bb: {exc}", file=sys.stderr)
            return 2
    else:
        p.print_help()
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
