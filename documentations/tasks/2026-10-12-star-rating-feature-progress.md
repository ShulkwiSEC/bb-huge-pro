# Star-Rating & Exemplar Blueprints Feature - Execution Progress

## Goal
Implement a star-rating and qualitative feedback system for reports/findings with:
1. Ratings (1-5 stars, reason, tags) stored and associated with findings.
2. Data analysis aggregation across bug classes and platforms.
3. Exemplar retrieval tools (`bb_list_rated_reports`, `bb_get_report_exemplar`) so the `report-writer` agent learns user preferences.
4. Operator-governed publication of 5-star reports as sanitized structural style blueprints into shared agent memory (`.opencode/agent-memory/report-writer/exemplar_*.md`).

## Current State & Milestones

- [x] **Milestone 0: Requirements, Architecture & Safety Analysis**
  - Designed two-tier retrieval to prevent LLM context bloating.
  - Added common-secret and target redaction for local structural blueprints; generated
    blueprints still require human review before they are shared through Git.
  - Checked repository constraints: immutable migrations, `.opencode/` harness synchronization, test execution via `.venv/bin/pytest`.

- [x] **Milestone 1: Database Migration & Models**
  - Added `ReportRating` model in `app/models.py`.
  - Added idempotent migration `20261012_report_ratings` in `app/migrations.py`.
  - Added migration regression tests in `tests/test_migrations.py`.

- [x] **Milestone 2: Backend Routes & Data Analysis Service**
  - Implemented feedback submission (`POST /api/v1/findings/<id>/ratings`).
  - Implemented rating query & list (`GET /api/v1/findings/<id>/ratings`, `GET /api/v1/reports/ratings`).
  - Implemented analytics & exemplar retrieval (`GET /api/v1/reports/guidance`, `GET /api/v1/reports/exemplars/<id>`).
  - Implemented sanitized blueprint generator & memory publisher (`POST /api/v1/findings/<id>/publish-exemplar`).

- [x] **Milestone 3: MCP Server Tools**
  - Exposed `bb_rate_report`.
  - Exposed `bb_get_report_feedback_guidance`.
  - Exposed `bb_list_rated_reports`.
  - Exposed `bb_get_report_exemplar`.
  - Exposed `bb_publish_exemplar_blueprint`.

- [x] **Milestone 4: Agent Prompt & Memory Integration**
  - Updated `.opencode/agents/report-writer.md` to use the guidance and exemplar tools.
  - Ran `scripts/sync_harness.py` to regenerate provider adapters.

- [x] **Milestone 5: Verification & End-to-End Tests**
  - Unit & API tests verified in `tests/test_report_ratings.py` and `tests/test_migrations.py` (17 tests passed).
