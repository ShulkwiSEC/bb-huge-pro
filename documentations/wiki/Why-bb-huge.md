# Why bb-huge

In our own hunts the agents kept doing the same things. They scanned hosts the policy ruled out. They lost the thread when a chat ended. They wrote confident reports with nothing behind them. bb-huge is the part around the agent that deals with those.

It's for people who already use an AI coding agent (OpenCode, Claude Code, Codex), run a few programs at once, and are fine self-hosting a Python app. It isn't for you if you want a hosted click-to-hack service, reports submitted without a human, or testing without authorization.

Plenty of tools do one of these jobs well. What bb-huge adds is that they sit around an agent. It reads the program policy first and skips active tools unless scanning is explicitly allowed. It checks every result against scope. The recon engine commits each stage, so a crash resumes where it stopped, and the portal and the memory vault keep the rest. Agents claim work in the portal, so two of them don't repeat each other. A hit has to show up in the response body, and what comes out is leads, which you decide whether to promote.

The longer positioning write-up is in [documentations/launch/positioning.md](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/documentations/launch/positioning.md).
