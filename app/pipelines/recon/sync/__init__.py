"""At-least-once pipeline↔portal synchronization over natural-key imports."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml
from flask import current_app, has_app_context

from app import db
from app.models import Asset, Endpoint, Program, ReconEntry, PipelineJob, TargetContext
from app.pipelines.recon.tips import generate_tips
from app.workspaces import _atomic_write, _atomic_writer, ensure_program_workspace

from ...checkpoint import OUTPUT_FILES, TERMINAL_STAGE_STATES, _run_dir, _sha256_file, load_state, mutate_state
from ..graph import write_run_summary

BATCH_SIZE = 500
PUSH_STAGES = {"recon": "discovery", "assets": "liveness", "endpoints": "historical_urls"}

# Agent-facing cumulative mirror: one relative path + natural-key + optional
# js_secret_mining row-kind filter per file. Cumulative across every run for a
# program (unlike the run-scoped OUTPUT_FILES), so re-running the same target
# never produces duplicate lines.
AGENT_MIRROR_FILES = (
    "discovery/subdomains.jsonl",
    "liveness/live_hosts.jsonl",
    "historical/urls.jsonl",
    "js_miner/endpoints.jsonl",
    "js_miner/secrets.jsonl",
    "misconfigs/cloud_assets.jsonl",
)

# Graphify's .json extractor deliberately skips data-shaped JSON (arrays of
# flat rows, no dependencies/extends/$ref key) and there is no .jsonl
# extractor at all (graphify/extractors/json_config.py, graphify/detect.py
# CODE_EXTENSIONS) — so the six files above never produce graph nodes on
# their own. Group each by its natural identifier and mirror it into
# RECON_INDEX.generated.md instead: Markdown headings DO become queryable
# nodes (graphify/extractors/markdown.py), one per discovered host/URL/bundle.
_INDEX_GROUP_KEY = {
    "discovery/subdomains.jsonl": lambda row: row.get("value"),
    "liveness/live_hosts.jsonl": lambda row: row.get("identifier"),
    "historical/urls.jsonl": lambda row: row.get("identifier"),
    "js_miner/endpoints.jsonl": lambda row: row.get("bundle_url"),
    "js_miner/secrets.jsonl": lambda row: row.get("bundle_url"),
    "misconfigs/cloud_assets.jsonl": lambda row: row.get("host"),
}
_INDEX_DETAIL_CAP = 10  # bullet rows shown per heading before "+N more"
_INDEX_GROUP_CAP = 500  # headings per category


def _mirror_specs(stage: str) -> list[tuple]:
    if stage == "discovery":
        return [("discovery/subdomains.jsonl", lambda row: row.get("value"), None)]
    if stage == "liveness":
        return [("liveness/live_hosts.jsonl", lambda row: row.get("identifier"), None)]
    if stage == "historical_urls":
        return [("historical/urls.jsonl", lambda row: (row.get("identifier"), row.get("path"), row.get("protocol")), None)]
    if stage == "js_secret_mining":
        return [
            ("js_miner/endpoints.jsonl", lambda row: (row.get("bundle_url"), row.get("path")), "endpoint_candidate"),
            ("js_miner/secrets.jsonl", lambda row: (row.get("bundle_url"), row.get("pattern"), row.get("excerpt_redacted")), "secret_candidate"),
        ]
    if stage == "misconfig_scan":
        return [("misconfigs/cloud_assets.jsonl", lambda row: (row.get("template-id"), row.get("host")), None)]
    return []


def _rows(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _committed_parts(state_path: Path, kind: str):
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    for unit in sorted(state["stages"].get(PUSH_STAGES[kind], {}).get("units", []), key=lambda item: item["seq"]):
        if unit["status"] == "committed":
            yield unit["seq"], run_dir / unit["output_part"]


def _map_rows(kind: str, rows: list[dict], run_id: str) -> list[dict]:
    if kind == "recon":
        return [
            {
                "category": row["category"],
                "value": row["value"],
                "source": f"pipeline:{run_id}:{','.join(row.get('sources') or [row.get('source', '')])}",
            }
            for row in rows
        ]
    if kind == "assets":
        return [
            {
                "kind": row.get("kind", "subdomain"),
                "identifier": row["identifier"],
                "environment": "unknown",
                "live": row.get("live", True),
                "probe": {
                    **{k: v for k, v in row.items() if k not in {"identifier", "kind", "checked_at"}},
                    # stored workspace-relative so the portal can serve it without knowing the run dir
                    "screenshot": f"pipelines/{run_id}/{row['screenshot']}" if row.get("screenshot") else None,
                },
                "status_code": row.get("status_code"),
                "title": row.get("title"),
                "technologies": row.get("tech", []),
                "last_seen_at": row.get("checked_at"),
            }
            for row in rows
        ]
    return [
        {
            "identifier": row["identifier"],
            "method": row.get("method", "GET"),
            "path": row["path"],
            "protocol": row.get("protocol", "https"),
            "discovered_by": f"pipeline:{run_id}:{row.get('discovered_by', 'unknown')}",
        }
        for row in rows
    ]


def merge_tech(program: Program, state_path: Path) -> int:
    """Add WhatWeb's technologies to the portal assets (union with what httpx already stored)."""
    import json as _json

    from app import db
    from app.models import Asset

    state = load_state(state_path)
    path = _run_dir(state_path, state) / OUTPUT_FILES["tech_fingerprint"]
    if not path.is_file():
        return 0
    found = {}
    for row in _rows(path):
        found.setdefault(row["identifier"], set()).update(row.get("tech") or [])
    changed = 0
    for asset in Asset.query.filter(Asset.program_id == program.id, Asset.identifier.in_(list(found))).all():
        merged = sorted({*_json.loads(asset.technologies_json or "[]"), *found[asset.identifier]})
        if _json.dumps(merged) != asset.technologies_json:
            asset.technologies_json = _json.dumps(merged)
            changed += 1
    db.session.commit()
    return changed


def push_pipeline(program: Program, state_path: Path) -> dict:
    from app.routes.api import _import_assets, _import_endpoints, _import_recon_entries

    state = load_state(state_path)
    totals = {kind: {"created": 0, "updated": 0, "skipped": 0, "errors": 0} for kind in PUSH_STAGES}
    helpers = {
        "recon": lambda batch: (*_import_recon_entries(program.id, batch), 0),
        "assets": lambda batch: _import_assets(program.id, batch),
        "endpoints": lambda batch: (*_import_endpoints(program.id, batch)[:3], 0),
    }
    for kind in PUSH_STAGES:
        cursor = load_state(state_path)["sync"]["push"][kind]
        for seq, path in _committed_parts(state_path, kind):
            if seq < cursor["chunk_seq"] or (seq == cursor["chunk_seq"] and cursor["row_offset"] == 0):
                continue
            rows = list(_rows(path))
            start = cursor["row_offset"] if seq == cursor["chunk_seq"] else 0
            while start < len(rows):
                raw_batch = rows[start:start + BATCH_SIZE]
                batch = _map_rows(kind, raw_batch, state["run_id"])
                created, errors, skipped, updated = helpers[kind](batch)
                end = start + len(raw_batch)
                batch_hash = hashlib.sha256(
                    json.dumps(batch, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()

                def advance(current, *, sync_kind=kind, chunk=seq, offset=end, total=len(rows), digest=batch_hash):
                    current["sync"]["push"][sync_kind].update(
                        chunk_seq=chunk,
                        row_offset=0 if offset == total else offset,
                        last_batch_sha256=digest,
                    )

                mutate_state(state_path, advance)
                totals[kind]["created"] += len(created)
                totals[kind]["updated"] += updated
                totals[kind]["skipped"] += skipped
                totals[kind]["errors"] += len(errors)
                start = end
            if not rows:
                mutate_state(
                    state_path,
                    lambda current, sync_kind=kind, chunk=seq: current["sync"]["push"][sync_kind].update(chunk_seq=chunk, row_offset=0),
                )
            cursor = load_state(state_path)["sync"]["push"][kind]
    _update_job_manifest(program.id, state_path)
    return totals


def _write_jsonl(path: Path, records) -> str:
    with _atomic_writer(path) as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
    return _sha256_file(path)


def ensure_agent_mirrors(program: Program) -> None:
    """Scaffold the six agent-facing mirror files so an agent grepping right
    after `bb recon start` never hits `No such file`."""
    recon_dir = ensure_program_workspace(program) / "recon"
    for relative in AGENT_MIRROR_FILES:
        path = recon_dir / relative
        if not path.is_file():
            _atomic_write(path, "")


def write_agent_mirror(program: Program, state_path: Path, stage: str) -> None:
    """Merge one stage's freshly materialized rows into the program's
    cumulative, deduped, agent-facing mirror (natural-key merge, not append —
    re-running the same target must not duplicate lines)."""
    specs = _mirror_specs(stage)
    if not specs:
        return
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    output = run_dir / OUTPUT_FILES[stage]
    if not output.is_file():
        return
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines() if line.strip()]
    recon_dir = ensure_program_workspace(program) / "recon"
    for relative, key_fn, want_kind in specs:
        matched = rows if want_kind is None else [row for row in rows if row.get("kind") == want_kind]
        path = recon_dir / relative
        seen = {}
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    existing = json.loads(line)
                    seen[key_fn(existing)] = existing
        for row in matched:
            # liveness is a status, not a fact: the newest probe replaces the old one
            if stage == "liveness":
                seen[key_fn(row)] = row
            else:
                seen.setdefault(key_fn(row), row)
        _write_jsonl(path, [seen[key] for key in sorted(seen, key=str)])
    _write_recon_index_md(recon_dir)
    _write_next_actions_md(recon_dir, program)
    _reindex_program_graph(recon_dir)


def _write_recon_index_md(recon_dir: Path) -> Path | None:
    """Regenerate the Markdown mirror of the six agent JSONL categories, one
    heading per unique host/URL/bundle so it becomes a real Graphify node
    (see the _INDEX_GROUP_KEY comment above for why the JSONL alone cannot)."""
    lines = ["# Recon index", "", "<!-- Generated by the recon pipeline. Changes will be overwritten. -->"]
    any_rows = False
    for relative in AGENT_MIRROR_FILES:
        path = recon_dir / relative
        if not path.is_file():
            continue
        groups: dict = {}
        for row in _rows(path):
            groups.setdefault(_INDEX_GROUP_KEY[relative](row) or "(unknown)", []).append(row)
        if not groups:
            continue
        any_rows = True
        lines += ["", f"## {relative}", ""]
        for key in sorted(groups, key=str)[:_INDEX_GROUP_CAP]:
            group_rows = groups[key]
            lines.append(f"### {key}")
            lines += [f"- {json.dumps(row, sort_keys=True, ensure_ascii=False)}" for row in group_rows[:_INDEX_DETAIL_CAP]]
            if len(group_rows) > _INDEX_DETAIL_CAP:
                lines.append(f"- (+{len(group_rows) - _INDEX_DETAIL_CAP} more in `{relative}`)")
    if not any_rows:
        return None
    index_path = recon_dir / "RECON_INDEX.generated.md"
    _atomic_write(index_path, "\n".join(lines) + "\n")
    return index_path


def _write_next_actions_md(recon_dir: Path, program: Program) -> Path | None:
    """Regenerate the Smart Tips / Recommended Next Actions mirror (see
    app/pipelines/recon/tips.py) so an agent can `cat` it without an MCP round-trip
    (.opencode/agent-memory/lead-orchestrator/feedback_agent_file_interface.md)."""
    context = TargetContext.query.filter_by(program_id=program.id).first()
    policy = (context.data or {}).get("policy") if context else None
    tips = generate_tips(recon_dir, policy)
    if not tips:
        return None
    lines = ["# Recommended next actions", "", "<!-- Generated by the recon pipeline. Changes will be overwritten. -->"]
    for tip in tips:
        lines += ["", f"## {tip['category']} (`{tip['source']}`)", "", tip["tip"]]
    path = recon_dir / "NEXT_ACTIONS.generated.md"
    _atomic_write(path, "\n".join(lines) + "\n")
    return path


def _reindex_program_graph(recon_dir: Path) -> None:
    """Best-effort Graphify reindex of *just* this program's `recon/` tree so
    `bb recon query --program` sees fresh data with no manual step. Fails
    open — a missing/broken graphify install must never break the pipeline.

    Scoped to `recon/`, NOT the program workspace root: `bb-init-workspace.py`
    symlinks `programs/<slug>/graphify-out` back to the single shared
    repo-root `graphify-out/` (see .opencode/rules/memory.md), so indexing the
    workspace root would silently overwrite the shared, all-programs graph
    with a one-program view every time a stage materializes. `recon/` has no
    such symlink, so `graphify update` there writes an isolated
    `recon/graphify-out/graph.json` and cannot touch the shared graph.
    # ponytail: full `recon/` walk each call (a few seconds); switch to
    # `graphify watch` only if pipeline latency from this becomes a complaint.
    """
    graphify = shutil.which("graphify")
    if not graphify:
        return
    try:
        subprocess.run([graphify, "update", str(recon_dir), "--no-cluster"],
                        capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _pipeline_status(program: Program) -> str:
    lines = [
        "# Pipeline status",
        "",
        "<!-- Generated by bb workspace sync. Changes will be overwritten. -->",
        "",
    ]
    jobs = PipelineJob.query.filter_by(program_id=program.id).order_by(PipelineJob.started_at.desc()).limit(50).all()
    if not jobs:
        lines.append("No pipeline runs yet.")
    for job in jobs:
        run = f"`{job.run_id}`" if job.run_id else f"legacy job #{job.id}"
        lines.append(f"- {run}: **{job.status}**" + (f" · stage `{job.stage}`" if job.stage else ""))
    return "\n".join(lines) + "\n"


def pull_portal(program: Program, state_path: Path) -> dict:
    workspace = ensure_program_workspace(program)
    recon_dir = workspace / "recon"
    hashes = {}
    hashes["recon"] = _write_jsonl(
        recon_dir / "portal-recon.generated.jsonl",
        (row.to_dict() for row in ReconEntry.query.filter_by(program_id=program.id).order_by(ReconEntry.id).yield_per(BATCH_SIZE)),
    )
    hashes["assets"] = _write_jsonl(
        recon_dir / "portal-assets.generated.jsonl",
        (row.to_dict() for row in Asset.query.filter_by(program_id=program.id).order_by(Asset.id).yield_per(BATCH_SIZE)),
    )

    def endpoint_records():
        query = Endpoint.query.join(Asset).filter(Asset.program_id == program.id).order_by(Endpoint.id).yield_per(BATCH_SIZE)
        for endpoint in query:
            yield {**endpoint.to_dict(), "identifier": endpoint.asset.identifier}

    hashes["endpoints"] = _write_jsonl(recon_dir / "portal-endpoints.generated.jsonl", endpoint_records())
    status_path = workspace / "pipelines" / "status.generated.md"
    status_text = _pipeline_status(program)
    _atomic_write(status_path, status_text)
    _atomic_write(recon_dir / "pipeline-status.generated.md", status_text)
    hashes["pipeline_status"] = _sha256_file(status_path)
    scope_path = workspace / "scope.generated.yaml"
    _atomic_write(
        scope_path,
        "# Generated by bb workspace sync. Changes will be overwritten.\n" + yaml.safe_dump(
            {"program_id": program.id, "scope_in": program.scope_in, "scope_out": program.scope_out},
            sort_keys=True,
        ),
    )
    hashes["scope"] = _sha256_file(scope_path)
    try:  # derived index: a graph failure must never break portal sync
        from app.services.recon_graph import rebuild_graph
        rebuild_graph(program)
    except Exception:
        current_app.logger.exception("recon graph rebuild failed for program %s", program.id)
    revision = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()

    def advance(current):
        current["sync"]["pull"] = {
            "portal_revision": revision,
            "mirror_sha256": hashes,
            "pulled_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }

    mutate_state(state_path, advance)
    return {"portal_revision": revision, "mirror_sha256": hashes}


def _update_job_manifest(program_id: int, state_path: Path) -> None:
    state = load_state(state_path)
    run_dir = _run_dir(state_path, state)
    artifacts = {}
    for stage in ("js_secret_mining", "misconfig_scan"):
        info = state["stages"].get(stage)
        if not info:
            continue
        artifacts[stage] = {
            "path": str(run_dir / info["output_file"]),
            "sha256": info.get("output_sha256"),
            "count": info.get("count", 0),
            "status": info["status"],
            "completed_at": info.get("completed_at"),
        }
    job = PipelineJob.query.filter_by(program_id=program_id, run_id=state["run_id"]).first()
    if job:
        job.artifact_manifest_json = json.dumps(artifacts, sort_keys=True)
        job.state_seq = state["state_seq"]
        job.state_sha256 = _sha256_file(state_path)
        db.session.commit()


def detect_dual_edit(last_synced_hash: str, workspace_hash: str, portal_hash: str) -> bool:
    return workspace_hash != last_synced_hash and portal_hash != last_synced_hash and workspace_hash != portal_hash


def _maybe_write_run_summary(program: Program, state_path: Path) -> bool:
    """Write the Graphify run-summary note once a run reaches a terminal state (spec 03)."""
    state = load_state(state_path)
    if state["status"] not in TERMINAL_STAGE_STATES or not set(OUTPUT_FILES).issubset(state["stages"]):
        return False
    vault_root = current_app.config.get("MEMORY_VAULT_ROOT") if has_app_context() else None
    if not vault_root:
        return False
    write_run_summary(vault_root, program.workspace_slug, state_path)
    return True


def sync_pipeline(program: Program, state_path: str | Path, direction: str = "both") -> dict:
    if direction not in {"push", "pull", "both"}:
        raise ValueError("direction must be push, pull, or both")
    state_path = Path(state_path)
    result = {"direction": direction, "push": None, "pull": None, "vault_rebuild_needed": False}
    if direction in {"push", "both"}:
        result["push"] = push_pipeline(program, state_path)
        result["vault_rebuild_needed"] = _maybe_write_run_summary(program, state_path)
    if direction in {"pull", "both"}:
        result["pull"] = pull_portal(program, state_path)
    result["state"] = load_state(state_path)
    return result
