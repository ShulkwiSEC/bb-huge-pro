#!/usr/bin/env python3
"""Compute hunt outcome metrics from durable portal SQLite records."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime


def scalar(db, sql, values=()):
    return db.execute(sql, values).fetchone()[0]


def metrics(db, program_id: int) -> dict:
    pid = (program_id,)
    terminal = "('passed','failed','not_applicable')"
    completed = scalar(db, f"SELECT count(*) FROM coverage_checks c JOIN endpoints e ON e.id=c.endpoint_id JOIN assets a ON a.id=e.asset_id WHERE a.program_id=? AND c.status IN {terminal}", pid)
    required = scalar(db, "SELECT count(*) FROM coverage_checks c JOIN endpoints e ON e.id=c.endpoint_id JOIN assets a ON a.id=e.asset_id WHERE a.program_id=? AND c.required=1", pid)
    bounds = db.execute(f"SELECT min(c.created_at),max(c.updated_at) FROM coverage_checks c JOIN endpoints e ON e.id=c.endpoint_id JOIN assets a ON a.id=e.asset_id WHERE a.program_id=? AND c.status IN {terminal}", pid).fetchone()
    hours = max(((datetime.fromisoformat(bounds[1]) - datetime.fromisoformat(bounds[0])).total_seconds() / 3600), 1 / 3600) if all(bounds) else 0
    observations = scalar(db, "SELECT count(*) FROM observations WHERE program_id=?", pid)
    hypotheses = scalar(db, "SELECT count(*) FROM hypotheses WHERE program_id=?", pid)
    confirmed = scalar(db, "SELECT count(*) FROM findings WHERE program_id=? AND status IN ('confirmed','reported','rewarded')", pid)
    hot_confirmed = scalar(db, "SELECT count(*) FROM findings f JOIN hypotheses h ON h.id=f.hypothesis_id JOIN observations o ON o.id=h.observation_id WHERE f.program_id=? AND f.status IN ('confirmed','reported','rewarded') AND o.priority='hot'", pid)
    duplicate_attempts = scalar(db, "SELECT coalesce(sum(c.duplicate_attempts),0) FROM coverage_checks c JOIN endpoints e ON e.id=c.endpoint_id JOIN assets a ON a.id=e.asset_id WHERE a.program_id=?", pid)
    rejected_handoffs = scalar(db, "SELECT count(*) FROM runtime_events WHERE program_id=? AND subtype='handoff_rejected'", pid)
    blockers = scalar(db, "SELECT count(*) FROM coverage_checks c JOIN endpoints e ON e.id=c.endpoint_id JOIN assets a ON a.id=e.asset_id WHERE a.program_id=? AND c.status='blocked' AND length(trim(c.rationale))>0", pid)
    usage = db.execute("SELECT total_cost_usd,total_tokens FROM agent_sessions WHERE program_id=?", pid).fetchone() or (0, 0)
    signal_seconds = db.execute("SELECT avg((julianday(rd.created_at)-julianday(o.created_at))*86400) FROM report_drafts rd JOIN findings f ON f.id=rd.finding_id JOIN hypotheses h ON h.id=f.hypothesis_id JOIN observations o ON o.id=h.observation_id WHERE f.program_id=?", pid).fetchone()[0]
    return {
        "program_id": program_id,
        "useful_tests_per_hour": round(completed / hours, 2) if hours else None,
        "coverage": {"completed": completed, "required": required},
        "pipeline": {"observations": observations, "hypotheses": hypotheses, "confirmed_findings": confirmed},
        "hot_observation_hit_rate": round(hot_confirmed / confirmed, 4) if confirmed else None,
        "repeated_attempts_prevented": duplicate_attempts,
        "rejected_specialist_handoffs": rejected_handoffs,
        "durable_classified_blockers": blockers,
        "cost_per_confirmed_finding": round((usage[0] or 0) / confirmed, 6) if confirmed else None,
        "tokens_per_confirmed_finding": round((usage[1] or 0) / confirmed) if confirmed else None,
        "mean_signal_to_report_seconds": round(signal_seconds, 2) if signal_seconds is not None else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("program_id", type=int)
    args = parser.parse_args()
    with sqlite3.connect(args.database) as db:
        print(json.dumps(metrics(db, args.program_id), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
