# Third-party notices

bb-huge's own code is released under the [MIT License](LICENSE). This repository also contains third-party material.
It keeps its own license and copyright. This page lists what is included and where each item stands.

## Included and licensed for redistribution

| Material | Location | Source | License |
|---|---|---|---|
| PayloadsAllTheThings (knowledge-base copy) | `memory/kb/payloadsallthethings/` | https://github.com/swisskyrepo/PayloadsAllTheThings | MIT (license file kept) |
| oh-my-opencode-slim (agent role definitions) | `.opencode/oh-my-opencode-slim/`, `vendor/` | https://github.com/alvinunreal/oh-my-opencode-slim | MIT (see `documentations/system/21-opencode-persona-roster.md`) |
| Third-party skills and agent packs | `.opencode/skills/*/`, `.opencode/skills/bb-huge/references/community-agents/` | Each skill's own source | Each directory carries its own `LICENSE` file; keep it when copying |

## Open items for the maintainer to resolve before the repository is made public

These were ingested into the memory vault for private use. Redistributing them in a public repository needs a decision.
The recorded source and commit for each are in `memory/kb/manifest.json`.

| Material | Location | Source | License | Issue |
|---|---|---|---|---|
| HowToHunt | `memory/kb/howtohunt/` | https://github.com/KathanP19/HowToHunt | **GPL-3.0** | Copyleft content inside an MIT repository. Remove it, or fetch it at setup time instead of redistributing it. |
| AllAboutBugBounty | `memory/kb/allaboutbugbounty/` | https://github.com/daffainfo/AllAboutBugBounty | None found | No license means all rights reserved. Get permission, or fetch at setup time. |
| Sec-88 | `memory/kb/sec-88/` | https://github.com/h0tak88r/Sec-88 | None found | Same as above. |
| Disclosed bug bounty reports | `memory/raw/` (about 10,000 files) | Public disclosures on bug bounty platforms | Copyright stays with the reporters and programs | Check each platform's terms before redistributing. Consider keeping an index with links instead of full copies. |

A simple fix for all four: keep only a fetch script (the manifest already records the source URL and commit of each),
so users download the material themselves and the repository redistributes none of it.

## Removing a notice

If you remove material from the repository, remove its row here in the same commit.
