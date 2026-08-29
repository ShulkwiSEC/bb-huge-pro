# Recon agent memory

- [katana scope-lock](feedback_katana_scope_lock.md) — default crawl scope is root-domain, not exact host; lock with `-fs fqdn` on single-host no-wildcard programs.
- [Cloudflare default-UA 403](feedback_cloudflare_ua.md) — Cloudflare-fronted 403 block page on default tool UA is a false alarm; retry with a browser UA.
- [CoderHub recon](project_coderhub_recon.md) — coderhub.tuwaiq.edu.sa is a static SPA shell; real API/auth logic is on out-of-scope api.coderhub.sa/core-api.tuwaiq.edu.sa/sso.tuwaiq.edu.sa.
