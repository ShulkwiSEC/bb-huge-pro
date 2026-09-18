# Dev-lifecycle-architect memory

- [Recon pipeline modular split](project_recon_pipeline_modular_split.md) — app/recon_pipeline/ package layout, import-cycle boundary; +2026-09-18 zero-touch auto-sync callback + cumulative agent mirror tree; +2026-09-19 Smart Tips engine (mirror rows = raw stage execute() schema, not _map_rows()).
- [Graphify ignores git-ignored memory/](reference_graphify_ignores_gitignored_memory.md) — memory/programs/<slug>/ notes never surface in graphify query/explain on this box; pre-existing, not feature-specific.
- [Graphify .json extractor skips data JSON](reference_graphify_json_extractor_skips_data_json.md) — no .jsonl extractor at all; config/manifest .json only; Markdown headings do become real nodes, use that for generated data.
- [graphify-out symlink hazard](reference_graphify_out_symlink_hazard.md) — every programs/<slug>/graphify-out symlinks to the ONE shared root graph; `graphify update` on a workspace root silently overwrites it — index a non-symlinked subdir (e.g. recon/) instead.
- [systemd PATH excludes user tool dirs](reference_systemd_path_excludes_user_tool_dirs.md) — bb-huge.service PATH is .venv/bin+base /usr dirs only, no ~/.go/bin|~/.local/bin|~/.cargo/bin; plus a Kali /usr/bin/httpx name collision and an amass sudo/libpostal first-run gotcha.
