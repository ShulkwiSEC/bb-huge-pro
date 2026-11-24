# Getting Started

## You need

- Python 3.12 or newer, and Git
- An AI agent that speaks MCP (OpenCode has the deepest integration today)
- Optional: Node (for the OpenCode harness) and `uv` (faster installs)

## Install

```bash
git clone https://github.com/ShulkwiSEC/bb-huge-pro.git bb-huge
cd bb-huge
./setup.sh      # checks prerequisites, installs dependencies, writes .env, links the CLI, runs the doctor
python run.py   # starts the portal on http://127.0.0.1:5000
```

`setup.sh` asks for a `DEV_KEY` (your portal password) and, if you like, tokens for the bounty platforms you use.
Run `bb doctor` any time to check the install.

## Connect your agent

Copy `.mcp.example.json` to `.mcp.json` and point it at `mcp_server.py`. Your agent now has the `bb_*` tools.

## Add your first program

Either use **ADD PROGRAM** in the portal, or run your agent inside `programs/` and give it the exact program URL.
Paste the program's policy and scope; bb-huge reads them before it scans.

## Run recon

Start a pipeline from the program's **Pipeline** tab. Watch stages commit. Open the **Target** tab: hosts are ranked
by what is worth testing, and each lead shows its evidence and the usual next step.

## Next

- [[How It Works]]
- [[Safety and Policy]]
- The full guide: [Hunter Guide](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/hunter-guide.md)
