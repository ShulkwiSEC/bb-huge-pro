---
title: Daily Hunt Playbook
description: Operational hunter guide for bb-huge — daily hunt loop, systemd service, MCP quick reference, REST API endpoints, scheduled missions, and Docker setup.
tags:
  - Reference
  - Playbook
  - CLI
---

# Daily Hunt Playbook

How to run bb-huge day to day as a bug bounty hunter — from starting the portal and initializing scoped programs to promoting observations, attaching HTTP evidence, and exporting submission-ready reports.

!!! tip "First time installing BB-Huge Pro?"
    Start with **[Install & Setup (via Claude)](guide/setup.md)** — paste one prompt into Claude Code to install and configure everything interactively.

---

## Run the Portal

Start the local workbench on `http://127.0.0.1:5500`:

```bash
cd /path/to/bb-huge-pro
./setup.sh            # first run: deps, .opencode harness, CLI link, .env & DEV_KEY wizard
python run.py
```

=== "Run with systemd (always-on)"

    ```ini
    # ~/.config/systemd/user/bb-huge.service
    [Unit]
    Description=bb-huge Portal
    After=network.target

    [Service]
    Type=simple
    WorkingDirectory=/path/to/bb-huge-pro
    ExecStart=/path/to/bb-huge-pro/.venv/bin/python run.py
    EnvironmentFile=/path/to/bb-huge-pro/.env
    Restart=on-failure

    [Install]
    WantedBy=default.target
    ```

    ```bash
    systemctl --user daemon-reload
    systemctl --user enable --now bb-huge
    systemctl --user status bb-huge
    ```

=== "Shell environment & alias"

    Store optional platform tokens in `~/.zshrc` or `~/.bashrc`:

    ```bash
    export DEV_KEY="your-dev-key"
    export BB_HUGE_URL="http://127.0.0.1:5500"
    export H1_API_TOKEN="your-hackerone-token"
    export BUGCROWD_TOKEN="your-bugcrowd-token"
    export YWH_TOKEN="your-yeswehack-token"

    alias bbh='cd /path/to/bb-huge-pro && uv run python run.py'
    ```

=== "Verify OpenCode MCP"

    ```bash
    python scripts/harness_doctor.py --install-opencode-mcp
    opencode mcp list
    # rollback: python scripts/harness_doctor.py --remove-opencode-mcp
    ```

    No secrets are copied into provider configs — the launcher reads `DEV_KEY` and `BB_HUGE_URL` from `.env`.

---

## Initialize a New Program

Prefer the agent-driven `/bb-huge init` flow so real scope and policy rules are written immediately:

```text
/bb-huge init

Create a new program named <NAME>. Platform: <PLATFORM>. Program URL: <URL>.
Authorized in-scope assets: <SCOPE>. Out-of-scope rules: <EXCLUSIONS>.
```

Or add it via the Web UI at `http://127.0.0.1:5500/programs/add`. Once generated, edit `programs/<workspace-slug>/assets.generated.txt` anytime to manage your asset inventory cleanly alongside `scope.generated.yaml`.

---

## Daily Hunt Loop

Start a fresh agent session inside the program workspace:

```bash
cd programs/<workspace-slug>
opencode
```

Load `/bb-huge` and state the authorized program explicitly:

```text
/bb-huge

Start an authorized bug bounty hunt for <PROGRAM_NAME>. Read PROGRESS.md,
scope.generated.yaml, Scope.txt, and Policy.txt. Query bb_get_program_brief
for this program, work only inside explicitly authorized scope, and record
observations, evidence, hypotheses, and findings in bb-huge as you go.
```

### The 8-step cadence

1. **Orient first**: Read `PROGRESS.md`, `scope.generated.yaml`, `Policy.txt`, and call `bb_get_program_brief(program_id=...)`.
2. **Check Operator Inbox**: Apply any answered requests from `http://127.0.0.1:5500/inbox` before re-probing.
3. **Run policy-gated recon**: Let the 24-stage deterministic engine populate ranked Target Leads (zero AI tokens).
4. **Capture weak signals as Observations**: Never jump straight to a finding draft from an unverified hunch.
5. **Promote testable leads to Hypotheses**: Use `bb_attach_http_pair` immediately after meaningful request/response captures.
6. **Verify with dual-session proof**: Confirm access-control / auth findings using isolated accounts via the [Identity Subsystem](identity-subsystem/README.md).
7. **Evaluate & write**: Run pre-submission evaluation and invoke `report-writer` for platform-compliant reports.
8. **Checkpoint continuity**: Update `PROGRESS.md` with goal, completed work, decisions, blockers, and next action; use `bb-context assemble` for clean delegated packets.

!!! warning "Hard operational boundaries"
    **Never expand a wildcard scope by assumption. Report submission always requires explicit human approval.**

---

## MCP Quick Reference

Browse all **121 live tools** with instant search in the **[MCP Tools Catalog](reference/mcp-tools.md)**. Common daily calls:

```python
# Program briefing & stats
bb_get_program_brief(program_id=1)
bb_get_stats()

# Track recon & observations
bb_add_recon(program_id=1, category="subdomain", value="admin.example.test", source="subfinder")
bb_list_findings(q="idor", severity="high")
bb_get_finding(id=42)

# Attach evidence & notify operator
bb_upload_attachment(id=42, file_path="./burp_request.txt")
bb_ask_operator(program_id=1, title="Need OTP for test account B", body="...")
bb_notify(event="finding.confirmed", payload={"title": "IDOR on /api/v2/profile", "message": "Ready for review"})
```

---

## REST API

All endpoints require the `X-Dev-Key` header (`http://127.0.0.1:5500`).

| Resource | Endpoints |
|---|---|
| **Findings** | `GET/POST /api/v1/findings`, `GET/PATCH/DELETE /api/v1/findings/<id>`, `PATCH /api/v1/findings/<id>/status`, `POST /api/v1/findings/<id>/notes`, `POST /api/v1/findings/<id>/attachments` |
| **Programs** | `GET/POST /api/v1/programs`, `GET/PATCH/DELETE /api/v1/programs/<id>`, `GET /api/v1/programs/<id>/brief` |
| **Recon** | `GET/POST /api/v1/programs/<id>/recon`, `DELETE /api/v1/recon/<id>` |
| **Observations** | `GET/POST /api/v1/programs/<id>/observations`, `POST /api/v1/observations/<id>/promote` |
| **Hypotheses** | `GET/POST /api/v1/programs/<id>/hypotheses`, `POST /api/v1/hypotheses/<id>/promote` |
| **Evidence** | `GET/POST /api/v1/programs/<id>/evidence`, `POST /api/v1/evidence` |
| **Assets & Endpoints** | `GET/POST /api/v1/programs/<id>/assets`, `PATCH/DELETE /api/v1/assets/<id>`, `GET/POST /api/v1/assets/<id>/endpoints` |
| **Stats** | `GET /api/v1/stats` |

```bash
curl -X POST http://127.0.0.1:5500/api/v1/findings \
  -H "X-Dev-Key: your-dev-key" \
  -H "Content-Type: application/json" \
  -d '{"title":"Reflected XSS in search","target":"app.example.test","severity":"high","cwe":"CWE-79","cvss":7.2}'
```

---

## Scheduled Missions & Docker

=== "Scheduled Missions"

    bb-huge does not run background agents automatically — an operator-owned scheduler starts the interactive CLI:

    ```bash
    # Linux / macOS cron
    0 * * * * echo "/bb-huge This is a scheduled mission. Follow SOP-0 and execute." | opencode >> ~/.opencode/logs/bb-huge-hourly.log 2>&1
    ```

    ```powershell
    # Windows Task Scheduler + PowerShell
    "/bb-huge This is a scheduled mission. Follow SOP-0 and execute." | opencode | Out-File -FilePath "$HOME\bb-huge-hourly.log" -Append
    ```

=== "Docker (alternative)"

    ```bash
    docker compose up -d
    ```

    Verify the MCP stdio bridge responds cleanly:

    ```bash
    echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' | \
      DEV_KEY=your-dev-key python mcp_server.py
    ```
