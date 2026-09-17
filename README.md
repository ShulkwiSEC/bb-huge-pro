# bb-huge

> **One command. Multi-Domain Security Expert, loaded.**

bb-huge converts your AI agent into a disciplined bug bounty hunter across **Web, Mobile, Binary, and Source Code** with a single slash command. The web UI is the visible tip — the real power is **350+ curated security skills** injected into the agent's brain.

| | |
|---|---|
| [![Demo](assets/images/bb-huge-demo-thumbnail.webp)](https://github.com/user-attachments/assets/e8f98cdb-d679-4099-be2a-0a6dd4a6acf9) | <img width="auto" height="auto" alt="bb-huge-banner" src="https://github.com/user-attachments/assets/da28ed23-946d-4ef9-821b-f1eb8e2583c6" /> |

---

## Quick Start

```bash
git clone https://github.com/ShulkwiSEC/bb-huge.git
cd bb-huge
cp .env.example .env
# Edit .env — set SECRET_KEY and DEV_KEY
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

Open [http://localhost:5500](http://localhost:5500) — enter your `DEV_KEY`.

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

---

## How It Works

```
┌─────────────────────────────────────────────────────────────┐
│                    YOUR AI AGENT                             │
│  (gemini-cli / claude-code / codex / opencode / MCP client) │
└──────────┬─────────────────────────────────────┬────────────┘
           │  "/bb-huge"                         │  "find bugs on
           │  triggers skill                     │   example.apk"
           ▼                                     ▼
┌──────────────────────────┐    ┌──────────────────────────────┐
│  SKILL.md                │    │  MCP stdio Server            │
│  • Multi-Domain Persona  │    │  • 35+ tools (CRUD + stats)  │
│  • 7 SOPs loaded         │◄──►│  • stdio transport           │
│  • Field Dispatch system │    │  • any agent, same API       │
│  • 350+ Curated Skills   │    └──────────────────────────────┘
└──────────┬───────────────┘
           │                               │
           ▼                               ▼
┌──────────────────────────┐    ┌──────────────────────────────┐
│  references/ (12+ files) │    │  PORTAL (Flask + SQLite)     │
│  • Mobile / Binary / Src │    │  • Dashboard (Field Grouping)│
│  • Field-routed Templates│    │  • Findings CRUD (4 domains) │
│  • Recon, Standards      │    │  • Programs + Auto-Summary   │
└──────────────────────────┘    │  • Observations / Hypotheses │
                                │  • Assets & Endpoints        │
                                │  • REST API + Webhooks       │
                                └──────────────────────────────┘
```

Two systems, one interface. The **skill layer** gives the agent domain-specific knowledge. The **portal layer** gives it persistent multi-field memory. They communicate through MCP.

---

## Signal Pipeline

```
Observation ──promote──► Hypothesis ──promote──► Finding
   (signal)                (candidate)            (confirmed)
```

Each step preserves provenance — a promoted finding keeps a link back to the hypothesis and observation it came from.

---

## Why This Works

| Problem | Solution |
|---------|----------|
| Agent forgets between sessions | Portal stores everything — findings, notes, attachments, evidence |
| Half-baked ideas get lost | Observations & Hypotheses capture signals before they're findings |
| Disorganized attack surface | Assets & Endpoints track domains, APKs, binaries, and repos |
| Web only | **Multi-Field** for Mobile, Binary, and Source Code Audit |
| You forget the methodology | Skill injects SOPs into every session |
| Wasted setup time | `/bb-huge` boots everything in one call |
| Limited expert knowledge | **350+ Curated Security Skills** injected into the agent |
| Painful report writing | Field-routed report templates for every domain |

---

## Curated Security Skills (350+)

- **Web Security**: XSS, SQLi, SSRF, JWT, GraphQL, Web Smuggling
- **Mobile**: Android/iOS static & dynamic analysis, Frida, Deep Links
- **Binary**: Reverse engineering, Heap exploits, ROP, Ghidra/GDB SOPs
- **Cloud/K8s**: AWS, Azure, Docker escapes, RBAC misconfigs
- **Offensive OSINT**: Recon, Shodan, Subdomain discovery
- **AI Security**: Prompt injection, RAG poisoning, Model inversion

Browse the full list: [.claude/skills/MANIFEST.md](.claude/skills/MANIFEST.md)

---

## Supported Providers

| Provider | Config |
|----------|--------|
| **Claude Code** | `.mcp.json` (project-local) |
| **OpenCode** | `.opencode/opencode.json` (project-local) |
| **Codex** | User-owned, opt-in via `scripts/harness_doctor.py --install-codex-mcp` |

---

## How to Use (Hunter)

bb-huge is an interactive tool — your AI agent performs work while the portal stores durable records. There is no background worker.

**Basic flow:**
1. Start the portal (`docker compose up -d` or `python run.py`)
2. Launch your AI agent and type `/bb-huge`
3. Tell it which program to target
4. The agent observes, hypothesizes, creates findings, and writes reports — you approve everything

**Key commands:**

| Action | Command |
|--------|---------|
| Load skill | `/bb-huge` |
| Log a finding | `bb_create_finding(title="...", target="...", severity="high")` |
| Search findings | `bb_list_findings(q="xss", severity="high")` |
| Attach evidence | `bb_upload_attachment(id=42, file_path="./evidence.txt")` |
| Get stats | `bb_get_stats()` |
| Resume previous work | Agent reads finding + attachments, summarizes status |
| Operator Q&A | Agent creates Inbox message, you answer in the web UI |

For full details — program setup, daily hunt loop, scheduled missions, REST API, and manual MCP configuration:

### **[Full Hunter Guide →](documentations/hunter-guide.md)**

---

## Project Structure

```
bb-huge/
├── app/                         # Flask portal (models, routes, templates)
├── .claude/skills/bb-huge/      # SKILL.md + references + scripts
├── .claude/skills/MANIFEST.md   # 350+ skill catalog
├── documentations/              # Guides and docs
├── memory/                      # Obsidian knowledge base
│   └── snippets/                # shared script, hunt-guide, and escalation catalog
├── programs/                    # Per-program workspaces
├── scripts/                     # harness_doctor.py, install scripts
├── mcp_server.py                # MCP stdio server (35+ tools)
├── requirements.txt             # Dependencies (use with uv)
└── tests/
```

---

## Community

Join the bb-huge Discord: **[discord.gg/M4Wd5DAZMw](https://discord.gg/M4Wd5DAZMw)**

---

## License

MIT — see [LICENSE](LICENSE).

![Repobeats](https://repobeats.axiom.co/api/embed/140af8987c6ab2e19efa5edf9fff602f8b2a1704.svg "Repobeats analytics image")
