---
name: project_recon_engine_tool_gotchas
description: "Non-obvious environment/tool facts about the recon engine's subprocess and graphify pipeline, found fixing the 2026-09-18/19 PATH + graphify bugs"
metadata: 
  node_type: memory
  type: project
  originSessionId: 21a9bd35-466e-48fb-9acf-90d6db45b53e
  modified: 2026-09-18T21:04:58.581Z
---

Two concurrent `dev-lifecycle-architect` runs (commits `6817986`, `a180800`) fixed the recon
engine's tool-resolution and graphify-indexing pipeline. The following facts are host/tool-specific
and not derivable just by reading bb-huge's own code — worth checking before assuming they've
changed:

- The Flask app's systemd PATH is `.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin` —
  no go/cargo/local dirs. `app/recon_pipeline/checkpoint/state.py::_binary()` now searches an
  explicit extra list rather than relying on inherited PATH.
- Go-installed recon tools (subfinder, dnsx, katana, gau, waybackurls, assetfinder) live at
  `~/.go/bin` on this host, **not** `~/go/bin` (no trailing dot difference is easy to typo).
  `trufflehog3` is at `~/.local/bin/trufflehog3`, not a go/cargo dir.
- `/usr/bin/httpx` on this Kali box is an **unrelated Python HTTP client CLI**, not
  ProjectDiscovery's httpx — a naive PATH-widening fix that dropped the existing
  `~/.go/bin/httpx`-specific special case would have silently made the pipeline invoke the wrong
  binary. Keep that special case.
- Kali's `amass` needs an interactive `sudo libpostal_data download` on first run; under systemd
  (no TTY) it fails outright. This is a real, currently-unresolved operational gap — amass will
  show "Failed" (correctly, post-fix) until that's provisioned non-interactively.
- The installed `graphify` package's `CODE_EXTENSIONS` (`~/.local/lib/python3.14/site-packages/graphify/detect.py`)
  does **not** include `.jsonl` — only `.json`, and only when it looks like a recognized
  config/manifest (has a `dependencies`/`extends`/`$ref`/`$schema`/`compilerOptions` key). Every
  recon output/mirror file in this pipeline is `.jsonl`, so graphify was never going to produce
  nodes from them directly, regardless of directory layout. Fix: `app/recon_pipeline/sync/__init__.py`
  now generates `programs/<slug>/recon/RECON_INDEX.generated.md` (markdown headings do extract as
  real nodes) and runs `graphify update` against that.
- **Hazard, already hit once:** `app/workspaces.py::ensure_program_workspace()` symlinks
  `programs/<slug>/graphify-out` back to the single shared root `graphify-out/`. Running
  `graphify update programs/<slug>` directly writes through that symlink and clobbers the shared,
  all-programs graph. Always target `programs/<slug>/recon/` (unsymlinked) or another dir outside
  the symlink, never the program root, when building a per-program graph. If this ever happens
  again, graphify keeps same-day backups under `graphify-out/<date>/` — that's how it was restored
  last time.
- `bb recon query` now takes `--program <id>` to resolve `programs/<slug>/recon/graphify-out/graph.json`
  instead of only the shared root graph.

See also [[reference_harness_integrity]] for the unrelated but similarly-shaped "don't assume a
directory/symlink means what its name implies" class of bug.
