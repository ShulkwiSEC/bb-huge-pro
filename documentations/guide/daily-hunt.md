---
title: Daily Hunt Loop
description: The daily hunting workflow in BB-Huge Pro — orienting from PROGRESS.md, querying the Hunt Graph, running recon, promoting observations, and saving proof.
tags:
  - Guide
  - Playbook
  - Harness
---

# Daily Hunt Loop

Once **BB-Huge Pro** is installed and your program workspace is ready, every hunting session follows a clean, repeatable rhythm inside the **Harness**.

---

## Launch a session in your program workspace

```bash
cd programs/<workspace-slug>
opencode
```

Load the **BB-Huge Pro** skill and state the authorized program explicitly:

```text
/bb-huge

Start an authorized bug bounty hunt for <PROGRAM_NAME>. Read PROGRESS.md,
scope.generated.yaml, and Policy.txt. Query bb_get_program_brief first
and work strictly inside the authorized scope.
```

---

## The 6-step daily workflow

1. **Orient from saved state:** The Harness reads `PROGRESS.md`, `Policy.txt`, and calls `bb_get_program_brief` + `bb_graph_query` so nothing from previous sessions is repeated.
2. **Clear Operator Inbox:** Visit `http://127.0.0.1:5500/inbox` to answer any blocker, login, or OTP request an agent left waiting.
3. **Run policy-gated recon:** Let the 24-stage recon runner discover hosts, live endpoints, JS routes, and ranked leads (zero AI tokens).
4. **Promote clues carefully:** Weak clues start as **Observations**. Promising ones are promoted to testable **Hypotheses**.
5. **Attach real proof immediately:** Save exact HTTP request/response pairs (`bb_attach_http_pair`) and verify access-control bugs with separate test accounts.
6. **Save clean handoff:** Update `PROGRESS.md` with goal, completed work, blockers, and next action before ending the session.

!!! warning "Hard operational boundaries"
    - Never expand wildcard scope by assumption.
    - No report is ever submitted without your explicit review and approval.

---

## Running the portal cleanly

=== "Keep running with `systemd`"

    ```ini
    # ~/.config/systemd/user/bb-huge.service
    [Unit]
    Description=BB-Huge Pro Portal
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
    ```

=== "Run with Docker"

    ```bash
    docker compose up -d
    ```

=== "Frequent MCP calls"

    ```python
    bb_get_program_brief(program_id=1)        # scope, top leads, open notes & next steps
    bb_list_findings(severity="high")         # search saved findings
    bb_upload_attachment(id=42, file_path="./req.txt")
    bb_ask_operator(program_id=1, title="Need OTP for test account B", body="...")
    ```

*Need the REST API reference or cron/scheduled runs? See [Full Playbook & REST API](../hunter-guide.md) and [CLI Commands](../bb-cli-manual.md).*

[Next: 4. Rules & Scope Safety :material-arrow-right:](rules-and-scope.md){ .md-button .md-button--primary }
