---
name: lesson_migrations_immutable_and_untested
description: Never mutate an already-applied migration; API tests use db.create_all so they never exercise migrations
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 3c285627-66b8-4e82-8141-3cf5f1fa5faf
  modified: 2026-09-14T17:30:15.885Z
---

Prod hit `OperationalError: no such column: findings.asset_id` even though the column was in the
model and `20260914_vulnerability_evaluations` was recorded in `schema_migrations`. Root cause: that
migration's body was edited to add the `findings/hypotheses.asset_id/endpoint_id` +
`artifacts.sha256/metadata_json` columns *after* its version was already recorded, and migration
versions are immutable — a recorded version never re-runs. See [[project_vulnerability_evaluation]].

**Why:** `run_migrations()` skips any version already in `schema_migrations`. Editing an applied
migration's handler is a silent no-op on every DB that already recorded it (dev DBs hid it because
`db.create_all()` creates new model columns directly).

**How to apply:**
1. Never edit an already-shipped migration. To add columns, write a NEW migration with a NEW version.
2. Make schema migrations idempotent with `_add_column_if_missing`; a self-healing backfill migration
   (`20260914_evaluation_columns_backfill`) can re-assert columns and is a no-op where present.
3. `tests/test_api.py` etc. use `create_app()` → `db.create_all()`, so they NEVER catch migration
   bugs. Test the migration path directly against a raw SQLite schema (see `tests/test_migrations.py`).
4. Fix a live SQLite DB by backing up (`sqlite3 db ".backup db.bak"`) then running `create_app()`
   (it calls `run_migrations()` on init); additive `ADD COLUMN` is safe on the running server and the
   ORM sees new columns without a restart.
