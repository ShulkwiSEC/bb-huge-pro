#!/usr/bin/env python3
"""Read-only hygiene checks for bb-huge observation and hypothesis signals.

The portal accumulates signals faster than they are triaged, so some go stale.
This script measures that drift deterministically: no model, no network, no writes.

ERROR (exit 1) — blocking:
  CONFIRMED_NO_FINDING     confirmed hypothesis with no findings row
  CONFIRMED_NO_EVALUATION  confirmed hypothesis with no vulnerability_evaluations row
  CONFIRMED_NO_REPORT      confirmed hypothesis with empty report_path (blocks promote_hypothesis)
  HYPOTHESIS_INCOMPLETE    open/testing hypothesis missing attack_path or impact_hypothesis

WARN (exit 0):
  STALE_OPEN_OBSERVATION   open/testing observation older than --stale-days
  STALE_HOT_OBSERVATION    the same, priority='hot' (reported in addition)
  NO_ARTIFACT_OBSERVATION  open/testing observation with no artifact referencing it
  MISSING_PROVENANCE       observation missing source_tool or rationale
  DUPLICATE_OBSERVATION    two or more observations in a program sharing a title
  DUPLICATE_HYPOTHESIS     the same for hypotheses
  STALE_OPEN_HYPOTHESIS    open/testing hypothesis older than --stale-days

The database is opened READ-ONLY (``mode=ro``): nothing is written, migrated or
vacuumed, and no write lock is taken, so the portal can keep running.

Exit: 0 = no ERROR findings, 1 = at least one ERROR, 2 = usage/database error.
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "instance" / "bb_huge.db"

OPEN_STATUSES = ("open", "testing")
ERROR_CODES = (
    "CONFIRMED_NO_FINDING",
    "CONFIRMED_NO_EVALUATION",
    "CONFIRMED_NO_REPORT",
    "HYPOTHESIS_INCOMPLETE",
)


def parse_dt(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def staleness(value, now, threshold):
    """Return (is_stale, days_old). Malformed values fall back to string compare."""
    parsed = parse_dt(value)
    if parsed is not None:
        days = (now - parsed).days
        return days >= threshold, max(days, 0)
    if not value:
        return True, None  # no freshness evidence at all
    cutoff = (now - timedelta(days=threshold)).replace(tzinfo=None).isoformat(sep=" ")
    return str(value) < cutoff, None


def blank(value):
    return value is None or not str(value).strip()


def connect_readonly(path):
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def finding(code, severity, program, title, detail, **ids):
    item = {
        "code": code, "severity": severity, "program_id": program["id"],
        "program_slug": program["workspace_slug"], "title": title,
        "detail": detail, "observation_id": ids.get("observation_id"),
        "hypothesis_id": ids.get("hypothesis_id"), "days_old": ids.get("days_old"),
    }
    for group_key in ("observation_ids", "hypothesis_ids"):
        if group_key in ids:
            item[group_key] = ids[group_key]
    return item


def check_hypothesis(hyp, program, finding_ids, evaluation_ids, now, threshold):
    out = []
    hid = hyp["id"]
    hint = hyp["severity_hint"] or "unknown"
    if hyp["status"] == "confirmed":
        if hid not in finding_ids:
            out.append(finding("CONFIRMED_NO_FINDING", "ERROR", program, hyp["title"],
                               f"confirmed {hint} hypothesis has no linked finding",
                               hypothesis_id=hid))
        if hid not in evaluation_ids:
            out.append(finding("CONFIRMED_NO_EVALUATION", "ERROR", program, hyp["title"],
                               "confirmed but has no vulnerability_evaluations row",
                               hypothesis_id=hid))
        if blank(hyp["report_path"]):
            out.append(finding("CONFIRMED_NO_REPORT", "ERROR", program, hyp["title"],
                               "confirmed with empty report_path; promotion cannot succeed",
                               hypothesis_id=hid))
    if hyp["status"] in OPEN_STATUSES:
        missing = [name for name in ("attack_path", "impact_hypothesis") if blank(hyp[name])]
        if missing:
            out.append(finding("HYPOTHESIS_INCOMPLETE", "ERROR", program, hyp["title"],
                               "missing " + " and ".join(missing), hypothesis_id=hid))
        stale, days = staleness(hyp["updated_at"], now, threshold)
        if stale:
            out.append(finding("STALE_OPEN_HYPOTHESIS", "WARN", program, hyp["title"],
                               f"status={hyp['status']}, updated {days if days is not None else '?'}d ago",
                               hypothesis_id=hid, days_old=days))
    return out


def check_observation(obs, program, artifact_ids, now, threshold):
    out = []
    oid = obs["id"]
    if obs["status"] in OPEN_STATUSES:
        stale, days = staleness(obs["updated_at"], now, threshold)
        age = f"{days}d old" if days is not None else "updated_at unparseable/missing"
        if stale:
            out.append(finding("STALE_OPEN_OBSERVATION", "WARN", program, obs["title"],
                               f"status={obs['status']}, {age}",
                               observation_id=oid, days_old=days))
            if obs["priority"] == "hot":
                out.append(finding("STALE_HOT_OBSERVATION", "WARN", program, obs["title"],
                                   f"hot, status={obs['status']}, {age}",
                                   observation_id=oid, days_old=days))
        if oid not in artifact_ids:
            out.append(finding("NO_ARTIFACT_OBSERVATION", "WARN", program, obs["title"],
                               f"status={obs['status']} with no artifact referencing it",
                               observation_id=oid))
    missing = [name for name in ("source_tool", "rationale") if blank(obs[name])]
    if missing:
        out.append(finding("MISSING_PROVENANCE", "WARN", program, obs["title"],
                           "missing " + " and ".join(missing), observation_id=oid))
    return out


def duplicate_findings(rows, program, code, id_field):
    groups = {}
    for row in rows:
        groups.setdefault(row["title"], []).append(row["id"])
    out = []
    for title, ids in groups.items():
        if len(ids) < 2:
            continue
        ids.sort()
        label = "observations" if code == "DUPLICATE_OBSERVATION" else "hypotheses"
        out.append(finding(code, "WARN", program, title,
                           f"{len(ids)} {label} share this title: "
                           + ", ".join(f"#{i}" for i in ids),
                           **{id_field: ids}))
    return out


def collect(conn, program_slug, stale_days):
    now = datetime.now(timezone.utc)
    programs = conn.execute("SELECT id, workspace_slug FROM programs ORDER BY workspace_slug").fetchall()
    if program_slug:
        programs = [p for p in programs if p["workspace_slug"] == program_slug]
        if not programs:
            return None, [], "no program with workspace_slug=%r" % program_slug
    observations = conn.execute(
        "SELECT id, program_id, title, status, priority, source_tool, rationale, updated_at "
        "FROM observations ORDER BY id"
    ).fetchall()
    hypotheses = conn.execute(
        "SELECT id, program_id, title, status, severity_hint, report_path, attack_path, "
        "impact_hypothesis, updated_at FROM hypotheses ORDER BY id"
    ).fetchall()
    finding_ids = {r[0] for r in conn.execute(
        "SELECT DISTINCT hypothesis_id FROM findings WHERE hypothesis_id IS NOT NULL")}
    evaluation_ids = {r[0] for r in conn.execute(
        "SELECT DISTINCT hypothesis_id FROM vulnerability_evaluations "
        "WHERE hypothesis_id IS NOT NULL")}
    artifact_ids = {r[0] for r in conn.execute(
        "SELECT DISTINCT observation_id FROM artifacts WHERE observation_id IS NOT NULL")}

    results = []
    for program in programs:
        pid = program["id"]
        progs_obs = [o for o in observations if o["program_id"] == pid]
        progs_hyp = [h for h in hypotheses if h["program_id"] == pid]
        results.extend(
            f for o in progs_obs for f in check_observation(o, program, artifact_ids, now, stale_days)
        )
        results.extend(
            f for h in progs_hyp for f in check_hypothesis(h, program, finding_ids, evaluation_ids, now, stale_days)
        )
        results.extend(duplicate_findings(progs_obs, program, "DUPLICATE_OBSERVATION",
                                          "observation_ids"))
        results.extend(duplicate_findings(progs_hyp, program, "DUPLICATE_HYPOTHESIS",
                                          "hypothesis_ids"))
    return [dict(p) for p in programs], results, None


def summarize(programs, findings):
    by_code = {}
    for item in findings:
        by_code[item["code"]] = by_code.get(item["code"], 0) + 1
    return {
        "programs": len(programs),
        "errors": sum(item["severity"] == "ERROR" for item in findings),
        "warnings": sum(item["severity"] == "WARN" for item in findings),
        "by_code": by_code,
    }


def render_human(findings, summary):
    for item in findings:
        groups = item.get("observation_ids") or item.get("hypothesis_ids")
        if groups:
            label = "observation" if "observation_ids" in item else "hypothesis"
            subject = f"{label} " + ",".join(f"#{i}" for i in groups)
        elif item["observation_id"] is not None:
            subject = f"observation #{item['observation_id']}"
        else:
            subject = f"hypothesis #{item['hypothesis_id']}"
        meta = (["hot"] if item["code"] == "STALE_HOT_OBSERVATION" else []) + (
            [f"{item['days_old']}d"] if item["days_old"] is not None else [])
        title = item["title"][:77] + "..." if len(item["title"]) > 80 else item["title"]
        print(f"{item['program_slug']}  {item['severity']:<5}  {item['code']:<24}  "
              f"{subject}  " + "  ".join(meta + [title]))
    print()
    print(f"{summary['programs']} program{'s' if summary['programs'] != 1 else ''} checked, "
          f"{summary['errors']} errors, {summary['warnings']} warnings")
    for code, count in sorted(summary["by_code"].items(),
                              key=lambda kv: (kv[0] not in ERROR_CODES, kv[0])):
        print(f"  {code:<24} {count}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Read-only hygiene checks for bb-huge observations and hypotheses.",
        epilog="Exit: 0 = no errors, 1 = errors, 2 = usage or database error.",
    )
    ap.add_argument("--program", help="only this program (programs.workspace_slug)")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="machine-readable output")
    ap.add_argument("--stale-days", type=int, default=30, metavar="N",
                    help="staleness threshold in days (default 30)")
    ap.add_argument("--db", default=str(DEFAULT_DB), help="database path (read-only)")
    args = ap.parse_args(argv)
    if args.stale_days < 0:
        ap.error("--stale-days must be >= 0")

    db_path = Path(args.db).expanduser()
    if not db_path.is_file():
        print(f"error: database not found: {db_path}", file=sys.stderr)
        return 2
    try:
        conn = connect_readonly(db_path)
        try:
            programs, findings, error = collect(conn, args.program, args.stale_days)
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(f"error: cannot read database {db_path}: {exc}", file=sys.stderr)
        return 2
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    findings.sort(key=lambda i: (i["program_slug"], i["severity"] != "ERROR", i["code"],
                                 i.get("observation_id") or i.get("hypothesis_id") or 0))
    summary = summarize(programs, findings)
    exit_code = 1 if summary["errors"] else 0
    if args.as_json:
        payload = {
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stale_days": args.stale_days, "programs": programs, "findings": findings,
            "summary": {k: summary[k] for k in ("errors", "warnings", "by_code")},
        }
        print(json.dumps(payload, indent=2))
    else:
        render_human(findings, summary)
    return exit_code


if __name__ == "__main__":
    try:
        code = main()
        sys.stdout.flush()
        sys.exit(code)
    except BrokenPipeError:
        # downstream `head` closed the pipe — not a tool failure
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
