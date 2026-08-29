---
type: tool-playbook
tool: wpscan
status: current
tags: [bug-bounty, tools, wordpress]
last_validated: 2026-08-29
validated_version: 3.8.28
---

# WPScan

Use when WordPress is confirmed or strongly indicated. WPScan handles core,
plugin, theme, backup, and optional user enumeration; manual work validates what
is genuinely exposed and exploitable.

## Preflight

1. Confirm the URL is in scope and enumeration/rate limits permit the scan.
2. Run `wpscan --version` and `wpscan --help`; use current local flags.
3. Prefer a passive baseline. Add aggressive modes only for a specific hypothesis.

## Safe baseline

```bash
wpscan --url https://TARGET --detection-mode passive \
  --enumerate vp,vt,cb,dbe --format json --output wpscan.json \
  --throttle 500
```

An API token adds vulnerability metadata but must come from the credential store
or environment; never place it in continuity or shared memory. Do not add user
enumeration or password attacks unless scope and a concrete hypothesis require it.

## Focused follow-up

- Plugin uncertainty: use `--plugins-detection mixed` before considering
  `aggressive`; keep enumeration narrowed to `vp` or a known component.
- Custom content/plugin paths: confirm them manually, then use
  `--wp-content-dir` or `--wp-plugins-dir`.
- A 403 is not permission to use `--force`; first confirm scope, target identity,
  and program policy, then document why the override is appropriate.

## Verification

For every candidate, manually request the exposed file/route, confirm the detected
version by a second signal, map it to an applicable vulnerability, and demonstrate
in-scope impact safely. Attach the HTTP evidence; raw WPScan output alone is not a
finding. Common false positives include stale readme metadata, hidden but inactive
plugins, and version inference from cached assets.

See [[tool-playbooks]], [[validation]], and [[evidence-discipline]].
