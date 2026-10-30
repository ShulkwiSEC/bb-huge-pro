# Hunter Guide

How to use bb-huge as a bug bounty hunter — connect your AI agent, load the skill, and start finding bugs.

---

## Connect an Agent

Start the portal and verify the MCP connection:

```bash
cd /data/Work/bb-huge
cp .env.example .env                 # first run only; set SECRET_KEY and DEV_KEY
```

### Run with uv (recommended)

[uv](https://docs.astral.sh/uv/) is a fast Python package manager. Install it once:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then run bb-huge:

```bash
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt
uv run python run.py
```

> **Pro tip:** Use systemd to keep bb-huge running in the background:
>
> ```ini
> # ~/.config/systemd/user/bb-huge.service
> [Unit]
> Description=bb-huge Portal
> After=network.target
>
> [Service]
> Type=simple
> WorkingDirectory=/data/Work/bb-huge
> ExecStart=/data/Work/bb-huge/.venv/bin/python run.py
> EnvironmentFile=/data/Work/bb-huge/.env
> Restart=on-failure
>
> [Install]
> WantedBy=default.target
> ```
>
> ```bash
> systemctl --user daemon-reload
> systemctl --user enable --now bb-huge
> systemctl --user status bb-huge
> ```

> **Pro tip:** Store secrets and tokens in `~/.zshrc` — MCP launchers already source it:
>
> ```bash
> # ~/.zshrc
> export DEV_KEY="your-dev-key"
> export BB_HUGE_URL="http://127.0.0.1:5000"
> export BB_HUGE_TOKEN="your-api-token"
> export H1_API_TOKEN="your-hackerone-token"
> export BUGCROWD_TOKEN="your-bugcrowd-token"
> export YWH_TOKEN="your-yeswehack-token"
> ```
>
> Then just add an alias for quick access:
> ```bash
> alias bbh='cd /data/Work/bb-huge && uv run python run.py'
> ```

**opencode** uses `.mcp.json`. **OpenCode** uses `.opencode/opencode.json`. For **opencode**:

```bash
python scripts/harness_doctor.py --install-opencode-mcp
opencode mcp list
# rollback: python scripts/harness_doctor.py --remove-opencode-mcp
```

No secrets are copied into provider config — the launcher reads `DEV_KEY` and `BB_HUGE_URL` from the repository `.env`.

---

## Load the Skill

Start your agent from the root or a program workspace, then type:

```text
/bb-huge

Start an authorized bug bounty hunt for <PROGRAM_NAME>. Read
PROGRESS.md, opencode.md, opencode.local.md, scope.yaml, Scope.txt, and
Policy.txt. Query the bb-huge brief for program ID 1.
Work only on the explicitly authorized scope, and record observations,
recon, evidence, hypotheses, and findings in bb-huge as you work.
```

`/bb-huge` loads the persona, SOPs, rules, references, skills, and MCP tool guidance. State the program and objective in the same prompt so scope is unambiguous.

**Verify it loaded** — the agent should acknowledge the skill and show program stats. If it doesn't, run the [Theory Quiz](../THEORY_QUIZ.md).

---

## Initialize a New Program

**Web UI:** [localhost:5500/programs/add](http://localhost:5500/programs/add) — fill in platform, URL, scope, and exclusions.

**Or via agent:**

```text
/bb-huge init

Create a new program named <NAME>. Platform: <PLATFORM>. Program URL: <URL>.
Authorized in-scope assets: <SCOPE>. Out-of-scope rules: <EXCLUSIONS>.
```

Then start a fresh session in the generated workspace:

```bash
cd programs/<workspace-slug>
opencode  # or: opencode / opencode
```

---

## Daily Hunt Loop

1. Start in the program workspace, load `/bb-huge`.
2. Read managed/local instructions, scope, policy, and `PROGRESS.md`.
3. Query `bb_get_program_brief(program_id=...)` before investigating.
4. Check answered Inbox messages for saved request IDs, then apply the operator reply.
5. Capture weak signals as **observations**, promote testable leads to **hypotheses**, create a **finding** only after reproducible evidence.
6. Use `bb_attach_http_pair` immediately after a meaningful request/response.
7. Run the `report-writer` agent for submission-ready reports.
8. Update `PROGRESS.md` before ending the session with only the goal, completed work, decisions,
   open questions, blockers, next action, and critical references. Use `bb-context assemble` to
   prepare bounded packets for delegated work.

**Never expand a wildcard scope by assumption. Report submission requires your explicit approval.**

---

## Quick Reference

### Log a finding

```
bb_create_finding(title="IDOR on /api/users", target="api.example.com", severity="high", victory_message="I swapped the authenticated user ID and recovered another account's profile.")
```

### Search findings

```
bb_list_findings(q="xss", severity="high")
bb_get_finding(id=42)
```

### Attach evidence

```
bb_upload_attachment(id=42, file_path="./burp_request.txt")
```

### Resume previous work

The agent calls `bb_get_finding(42)`, pulls attachments, reads everything, and summarizes where things stand. Zero context loss.

### Stats

```
bb_get_stats()
```

### Track programs

```
bb_create_program(name="Acme Corp", platform="HackerOne")
bb_add_recon(program_id=1, category="subdomain", value="admin.acme.com", source="subfinder")
bb_list_programs()
```

### Notifications

Configure Discord/Telegram webhooks in Settings. Then:

```
bb_notify(event="finding.confirmed", payload={"title": "RCE on admin panel", "message": "Go write the report!"})
```

### Operator Inbox

Open [localhost:5500/inbox](http://localhost:5500/inbox) to review agent questions, blockers, and review requests. Agents create messages with `bb_ask_operator`; answers are always entered in the portal.

---

## Connect an AI Agent (Manual MCP Setup)

The MCP server uses stdio transport. Any MCP-compatible agent connects in seconds.

**gemini-cli** — add to `.gemini/settings.json`:

```json
{
  "mcpServers": {
    "bb-huge": {
      "command": "python",
      "args": ["/absolute/path/to/bb-huge/mcp_server.py"],
      "env": {
        "DEV_KEY": "your-dev-key",
        "BB_HUGE_URL": "http://127.0.0.1:5500"
      }
    }
  }
}
```

**opencode** — add to `opencode_desktop_config.json` (same JSON structure).

For **opencode** and **OpenCode**, use the checked project workflows above rather than embedding a key in a copied JSON example.

---

## REST API

All endpoints require `X-Dev-Key` header.

| Resource | Endpoints |
|----------|-----------|
| Findings | `GET/POST /api/v1/findings`, `GET/PATCH/DELETE /api/v1/findings/<id>`, `PATCH /api/v1/findings/<id>/status`, `POST /api/v1/findings/<id>/notes`, `POST /api/v1/findings/<id>/attachments` |
| Programs | `GET/POST /api/v1/programs`, `GET/PATCH/DELETE /api/v1/programs/<id>`, `GET /api/v1/programs/<id>/brief` |
| Recon | `GET/POST /api/v1/programs/<id>/recon`, `DELETE /api/v1/recon/<id>` |
| Observations | `GET/POST /api/v1/programs/<id>/observations`, `POST /api/v1/observations/<id>/promote` |
| Hypotheses | `GET/POST /api/v1/programs/<id>/hypotheses`, `POST /api/v1/hypotheses/<id>/promote` |
| Evidence | `GET /api/v1/programs/<id>/evidence`, `POST /api/v1/evidence` |
| Assets | `GET/POST /api/v1/programs/<id>/assets`, `PATCH/DELETE /api/v1/assets/<id>` |
| Endpoints | `GET/POST /api/v1/assets/<id>/endpoints`, `PATCH/DELETE /api/v1/endpoints/<id>` |
| Stats | `GET /api/v1/stats` |

Example:

```bash
curl -X POST http://localhost:5500/api/v1/findings \
  -H "X-Dev-Key: your-dev-key" \
  -H "Content-Type: application/json" \
  -d '{"title":"Reflected XSS in search","target":"app.example.com","severity":"high","cwe":"CWE-79","cvss":7.2}'
```

---

## Scheduled Missions

bb-huge does not launch providers or run a background agent. An operator-owned scheduler must start the interactive CLI.

**Native agent scheduler (OpenCode, opencode):** configure your interval and paste:

> /bb-huge This is a scheduled mission. Follow SOP-0 and execute.

**Linux/macOS (cron):**

```
0 * * * * echo "/bb-huge This is a scheduled mission. Follow SOP-0 and execute." | opencode >> ~/.opencode/logs/bb-huge-hourly.log 2>&1
```

**Windows (Task Scheduler + PowerShell):**

```powershell
" /bb-huge This is a scheduled mission. Follow SOP-0 and execute." | opencode | Out-File -FilePath "$HOME\bb-huge-hourly.log" -Append
```

---

## Docker (alternative)

```bash
docker compose up -d
```

```bash
echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' | \
  DEV_KEY=your-dev-key python mcp_server.py
```

Expect a JSON-RPC response with server capabilities.

---

## Theory Quiz

After loading `/bb-huge`, run the [Theory Quiz](../THEORY_QUIZ.md) to verify your agent fully understands the skill. 10 questions covering architecture, SOPs, tools, and workflow.

**Pass:** 9/10 correct = production-ready. **Fail:** [Open an issue](https://github.com/ShulkwiSEC/bb-huge/issues/new) with the agent's output and question number.
