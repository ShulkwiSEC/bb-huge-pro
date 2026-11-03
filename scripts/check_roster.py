#!/usr/bin/env python3
"""Validate the bb-huge agent roster.

Cross-checks .opencode/oh-my-opencode-slim.json (registry) against the models
snapshot, the coordinator roster, the agent prompt directory, and the native
project agent map in .opencode/opencode.json.

Checks:
  1. MODELS        every registry model entry resolves against the snapshot
                   (exact match, then opencode/ opencode-go/ nvidia/ openai/
                   prefixes); advisory allow_unresolved_models downgrades
                   ERROR -> WARN.
  2. COORDINATORS  every name in coordinators.json is a registry agent or an
                   advisory-only agent with a non-empty reason.
  3. PROMPT FILES  every .md in oh-my-opencode-slim/ is a registry agent or
                   advisory-listed; otherwise WARN (orphan prompt).
  4. PROJECT AGENTS  names in opencode.json's "agent" map (INFO only).

Exit codes: 0 = warnings only, 1 = errors found, 2 = --refresh-models failed.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

PREFIXES = ("opencode/", "opencode-go/", "nvidia/", "openai/")


def load_json(path):
    """Return parsed JSON, or None when the file is missing/unreadable."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError) as exc:
        print(f"WARNING: cannot read {path}: {exc}", file=sys.stderr)
        return None


def parse_model_ids(text):
    """Pull model ids out of `opencode models` output (JSON or plain lines)."""
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
    if isinstance(data, list):
        ids = []
        for item in data:
            if isinstance(item, str):
                ids.append(item)
            elif isinstance(item, dict) and item.get("id"):
                ids.append(str(item["id"]))
        return sorted(set(ids))
    # Plain-text/table output: first token per line, skip a header row.
    ids = set()
    for i, line in enumerate(text.splitlines()):
        tok = line.split()[0] if line.split() else ""
        if not tok or (i == 0 and tok.upper() in {"MODEL", "ID", "NAME"}):
            continue
        if re.fullmatch(r"[A-Za-z0-9][\w./-]*", tok):
            ids.add(tok)
    return sorted(ids)


def refresh_models(snapshot_path):
    """Regenerate the snapshot by running `opencode models`."""
    try:
        proc = subprocess.run(
            ["opencode", "models"], capture_output=True, text=True, timeout=120
        )
    except FileNotFoundError:
        return False, "`opencode` CLI not found on PATH"
    except subprocess.TimeoutExpired:
        return False, "`opencode models` timed out after 120s"
    ids = parse_model_ids(proc.stdout)
    if not ids:
        err = (proc.stderr or "").strip().splitlines()
        hint = f": {err[-1]}" if err and proc.returncode != 0 else " (empty output)"
        return False, f"`opencode models` produced no model ids{hint}"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated": date.today().isoformat(),
        "source": "opencode models (CLI refresh by scripts/check_roster.py)",
        "count": len(ids),
        "models": ids,
    }
    with open(snapshot_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    return True, f"snapshot rewritten: {len(ids)} model ids -> {snapshot_path}"


def resolves(model, ids):
    if model in ids:
        return True
    return any((prefix + model) in ids for prefix in PREFIXES)


def main():
    ap = argparse.ArgumentParser(
        description="Validate the bb-huge agent roster (models, coordinators, prompts, project agents).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit: 0 = warnings only, 1 = errors, 2 = --refresh-models failed.",
    )
    ap.add_argument("--registry", default=".opencode/oh-my-opencode-slim.json",
                    help="registry JSON (default: %(default)s)")
    ap.add_argument("--coordinators", default=".opencode/coordinators.json",
                    help="coordinator roster JSON (default: %(default)s)")
    ap.add_argument("--advisory", default=".opencode/roster-advisory.json",
                    help="advisory exceptions JSON (default: %(default)s)")
    ap.add_argument("--models-snapshot", default=".opencode/roster-models.snapshot.json",
                    help="models snapshot JSON (default: %(default)s)")
    ap.add_argument("--refresh-models", action="store_true",
                    help="regenerate the snapshot via `opencode models` first (exit 2 if that fails)")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="emit machine-readable JSON instead of the text report")
    args = ap.parse_args()

    if args.refresh_models:
        ok, msg = refresh_models(Path(args.models_snapshot))
        if not ok:
            print(f"ERROR: --refresh-models failed: {msg}", file=sys.stderr)
            return 2
        print(f"--refresh-models: {msg}", file=sys.stderr)

    errors = []    # list[str]
    warnings = []  # list[str]

    registry = load_json(args.registry)
    advisory = load_json(args.advisory) or {}
    if advisory == {} and not Path(args.advisory).exists():
        warnings.append(f"advisory file missing: {args.advisory} (no exceptions apply)")
    coordinators_doc = load_json(args.coordinators)

    agents = (registry or {}).get("agents", {})
    adv_agents = {e.get("name"): e.get("reason", "")
                  for e in advisory.get("advisory_only_agents", [])}
    adv_prompts = {e.get("name") for e in advisory.get("advisory_only_prompts", [])}
    allow_models = {e.get("model"): e.get("reason", "")
                    for e in advisory.get("allow_unresolved_models", [])}

    # ---- MODELS -----------------------------------------------------------
    models_out = {"snapshot": args.models_snapshot, "ids": 0, "agents": len(agents),
                  "entries": 0, "resolved": 0, "unresolved": [], "notes": []}
    ids = set()
    if not registry:
        errors.append(f"registry missing or unreadable: {args.registry}")
    snapshot_doc = load_json(args.models_snapshot)
    if snapshot_doc is None:
        # Auto-refresh once; if that also fails, ONE warn and no model ERRORs.
        ok, msg = refresh_models(Path(args.models_snapshot))
        if ok:
            snapshot_doc = load_json(args.models_snapshot)
            models_out["notes"].append(f"auto-refreshed: {msg}")
        else:
            warnings.append(f"models snapshot missing: {args.models_snapshot} ({msg})")
            models_out["notes"].append(f"snapshot missing, checks skipped: {msg}")
    if snapshot_doc is not None:
        ids = set(snapshot_doc.get("models", []))
        models_out["ids"] = len(ids)
        models_out["generated"] = snapshot_doc.get("generated")
        for name in sorted(agents):
            model = agents[name].get("model", "")
            entries = model if isinstance(model, list) else [model]
            for m in entries:
                if not isinstance(m, str) or not m:
                    errors.append(f"{name}: empty/invalid model field")
                    continue
                models_out["entries"] += 1
                if resolves(m, ids):
                    models_out["resolved"] += 1
                elif m in allow_models:
                    reason = str(allow_models[m]).strip() or "no reason given"
                    warnings.append(f"{name}: unresolved model '{m}' (advisory allowlist: {reason})")
                    models_out["unresolved"].append(
                        {"agent": name, "model": m, "severity": "WARN",
                         "allowlisted": True, "reason": reason})
                else:
                    errors.append(f"{name}: unresolved model '{m}'")
                    models_out["unresolved"].append(
                        {"agent": name, "model": m, "severity": "ERROR",
                         "allowlisted": False, "reason": None})

    # ---- COORDINATORS -----------------------------------------------------
    coord_names = (coordinators_doc or {}).get("coordinators", [])
    if coordinators_doc is None:
        errors.append(f"coordinators file missing or unreadable: {args.coordinators}")
    coord_unlisted = []
    coord_registry = coord_advisory = 0
    for name in coord_names:
        if name in agents:
            coord_registry += 1
        elif name in adv_agents and str(adv_agents[name]).strip():
            coord_advisory += 1
        else:
            why = "advisory reason empty" if name in adv_agents else "not in registry/advisory"
            coord_unlisted.append(f"{name} ({why})")
            errors.append(f"coordinator not dispatchable: {name} ({why})")
    coord_out = {"total": len(coord_names), "in_registry": coord_registry,
                 "advisory_only": coord_advisory, "unlisted": coord_unlisted}

    # ---- PROMPT FILES -----------------------------------------------------
    # registry is <dir>/<name>.json; prompt files live in the sibling <dir>/<name>/.
    prompt_dir = Path(args.registry).with_suffix("")
    prompt_files = sorted(p.stem for p in prompt_dir.glob("*.md")) if prompt_dir.is_dir() else []
    prompts_registry = prompts_advisory = 0
    prompts_unlisted = []
    for stem in prompt_files:
        if stem in agents:
            prompts_registry += 1
        elif stem in adv_prompts:
            prompts_advisory += 1
        else:
            prompts_unlisted.append(stem)
            warnings.append(f"orphan prompt file (no registry/advisory entry): {stem}.md")
    prompt_out = {"dir": str(prompt_dir), "total": len(prompt_files),
                  "registry_backed": prompts_registry, "advisory_only": prompts_advisory,
                  "unlisted": prompts_unlisted}

    # ---- PROJECT AGENTS (INFO) -------------------------------------------
    project_out = []
    opencode_doc = load_json(Path(args.registry).parent / "opencode.json")
    native = (opencode_doc or {}).get("agent", {})
    for name in sorted(native):
        project_out.append({"name": name, "in_registry": name in agents})

    result = {
        "models": models_out,
        "coordinators": coord_out,
        "prompt_files": prompt_out,
        "project_agents": project_out,
        "errors": len(errors),
        "warnings": len(warnings),
        "error_list": errors,
        "warning_list": warnings,
    }

    if args.as_json:
        print(json.dumps(result, indent=2))
        return 1 if errors else 0

    # ---- text report ------------------------------------------------------
    if snapshot_doc is not None:
        gen = models_out.get("generated", "?")
        print(f"MODELS  ({args.models_snapshot}: {models_out['ids']} ids, generated {gen})")
        print(f"  agents={models_out['agents']} entries={models_out['entries']} "
              f"resolved={models_out['resolved']} unresolved={len(models_out['unresolved'])}")
    else:
        print(f"MODELS  ({args.models_snapshot}: unavailable — checks skipped)")
    for note in models_out["notes"]:
        print(f"  NOTE  {note}")
    for u in models_out["unresolved"]:
        if u["severity"] == "ERROR":
            print(f"  ERROR {u['agent']}: unresolved model '{u['model']}'")
        else:
            reason = str(u["reason"])
            if len(reason) > 70:
                reason = reason[:67] + "..."
            print(f"  WARN  {u['agent']}: unresolved model '{u['model']}' (advisory: {reason})")
    if not models_out["unresolved"] and snapshot_doc is not None:
        print("  all model entries resolved")

    print(f"COORDINATORS  ({args.coordinators})")
    print(f"  names={coord_out['total']} registry={coord_out['in_registry']} "
          f"advisory-only={coord_out['advisory_only']} unlisted={len(coord_out['unlisted'])}")
    for item in coord_out["unlisted"]:
        print(f"  ERROR {item}")

    print(f"PROMPT FILES  ({prompt_dir}/*.md)")
    print(f"  files={prompt_out['total']} registry={prompt_out['registry_backed']} "
          f"advisory-only={prompt_out['advisory_only']} unlisted={len(prompt_out['unlisted'])}")
    for stem in prompt_out["unlisted"]:
        print(f"  WARN  orphan prompt: {stem}.md")

    print(f"PROJECT AGENTS  ({Path(args.registry).parent / 'opencode.json'} agent map)")
    for entry in project_out:
        state = "in registry" if entry["in_registry"] else "not in registry"
        print(f"  INFO  {entry['name']}: {state}")

    print(f"ERRORS: {len(errors)}  WARNINGS: {len(warnings)}")
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # downstream `head` closed the pipe — not a tool failure
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
