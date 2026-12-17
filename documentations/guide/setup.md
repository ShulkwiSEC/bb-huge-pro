---
title: Install & Setup
description: Install BB-Huge Pro locally with setup.sh, launch the web portal and MCP server, wire your agent CLI runtime, and initialize your first program workspace.
tags:
  - Guide
  - Setup
  - Operations
---

# Install & Setup

Get **BB-Huge Pro** running locally with its web portal, 24-stage recon engine, Knowledge Graph stack, and agent **Harness** in about 10 minutes.

---

## Step 1: Clone & run `./setup.sh`

```bash
git clone https://github.com/ShulkwiSEC/bb-huge-pro.git
cd bb-huge-pro
./setup.sh
```

`./setup.sh` sets up everything interactively:

- Installs Python dependencies (`uv` or `.venv`) and local harness dependencies
- Installs/verifies the current CLI runtime (`opencode`, `oh-my-opencode-slim`, `magic-context`, `opencode-goal-plugin`)
- Links the `bb-huge` CLI into `~/.local/bin`
- Creates `.env` with a generated `SECRET_KEY` and prompts for your local `DEV_KEY`
- Optionally saves bug bounty platform tokens and installs the local **FalkorDB** Knowledge Graph stack
- Runs the `doctor` diagnostic check

Start the local web portal:

```bash
python run.py
```

Open **http://127.0.0.1:5500** to verify the portal is live.

---

## Step 2: Verify the Harness & MCP Tool Server

Confirm the local runtime sees BB-Huge Pro's **121 MCP portal tools** (`mcp_server.py`):

```bash
python scripts/harness_doctor.py --install-opencode-mcp
opencode mcp list
```

!!! note "About the Harness runtime"
    The **BB-Huge Pro Harness** (roles, skills, rules, hooks, and `/bb-huge` workflows) is engineered around the `opencode` runtime today — no other provider harness is bundled yet. The portal's `mcp_server.py` also speaks standard stdio MCP (`DEV_KEY` + `BB_HUGE_URL` from `.env`) for direct tool access.

---

## Step 3: Initialize your first program workspace

Launch your agent session at the repo root and run `/bb-huge init`:

```text
/bb-huge init

Create a new program named <NAME>. Platform: <PLATFORM>. Program URL: <URL>.
Authorized in-scope assets: <SCOPE>. Out-of-scope rules: <EXCLUSIONS>.
```

This creates `programs/<workspace-slug>/` with `Scope.txt`, `Policy.txt`, `scope.generated.yaml`, and `assets.generated.txt`.

---

## Video walkthroughs

| Step | Link |
|---|---|
| Setup & installation (`./setup.sh`, keys, `doctor`) | [Watch video](https://github.com/user-attachments/assets/b12b576f-8bdc-4f8f-91f5-009eb2bd1743) |
| Adding a program (`/bb-huge init`) | [Watch video](https://github.com/user-attachments/assets/4e2ede57-f93d-4175-b569-31fbfdb6280b) |
| Portal overview demo | [Watch video](https://github.com/user-attachments/assets/9a091824-f30e-41ad-8db4-56454d36d880) |

[Next: Daily Hunt Loop :material-arrow-right:](daily-hunt.md){ .md-button .md-button--primary }
