#!/usr/bin/env python3
"""One-time backfill: give every program an `assets.generated.txt` mirror.

Seeds a starting Asset row per scope root for any program that has zero
assets yet (via `seed_assets_from_scope`), then regenerates the DB->FS
workspace mirror for every program so `assets.generated.txt` exists and is
current. Idempotent — safe to rerun; seeding is a no-op once a program has
any asset.

Usage: uv run python scripts/seed_asset_inventory.py [--program SLUG]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Config
from app import create_app, db
from app.models import Program
from app.routes.programs import seed_assets_from_scope
from app.workspaces import program_workspace, sync_program_workspace


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--program", help="workspace_slug to limit the backfill to")
    args = parser.parse_args()

    app = create_app(Config)
    with app.app_context():
        query = Program.query
        if args.program:
            query = query.filter_by(workspace_slug=args.program)
        programs = query.order_by(Program.id).all()

        seeded_programs = 0
        seeded_assets = 0
        failed = []
        for program in programs:
            workspace = program_workspace(program)
            if not workspace.is_dir():
                print(f"skip {program.workspace_slug}: no workspace directory yet")
                continue
            try:
                created = seed_assets_from_scope(program, workspace)
                if created:
                    db.session.commit()
                    seeded_programs += 1
                    seeded_assets += created
                sync_program_workspace(program)
                print(f"{program.workspace_slug}: seeded {created}, mirror refreshed")
            except Exception as exc:  # pre-existing mirror bugs on huge programs must not abort the backfill
                db.session.rollback()
                failed.append(program.workspace_slug)
                print(f"{program.workspace_slug}: FAILED ({exc.__class__.__name__}: {exc})")

        print(f"\n{len(programs)} programs processed, {seeded_programs} seeded "
              f"({seeded_assets} assets), mirrors refreshed except: {failed or 'none'}.")


if __name__ == "__main__":
    main()
