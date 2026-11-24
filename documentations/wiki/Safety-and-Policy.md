# Safety and Policy

bb-huge is built for **authorized testing only**.

| Safeguard | What it does |
|---|---|
| Rules before requests | Program policy is read first. No explicit permission to scan means active tools are skipped. |
| Scope on every row | A result about a host outside scope is dropped, whichever tool found it. |
| Rate limits | A stated ceiling (for example "2 requests per second") caps every tool that talks to the target. |
| Evidence or it didn't happen | Agents attach real requests and responses before they claim anything. |
| Humans decide | Pipelines produce leads; you promote them and you submit. |
| Local by default | Self-hosted; keys live in your `.env`. |

## When the rules are unclear

The gate fails closed: if the policy cannot be read, the active stage is skipped. Once **you** have confirmed real
authorization (on the live program page, or with the program owner), you can say so explicitly in
`programs/<slug>/scope.yaml`, so the pipeline never depends on parsing how a program happens to phrase its policy:

```yaml
scan_policy_override:
  verdict: allow      # or: deny
  rate: 3             # requests per second ceiling (optional)
  note: "Confirmed with the program owner on 2026-11-22"
```

## If you find a way around it

That is a security bug in bb-huge. Please report it privately: [SECURITY.md](https://github.com/ShulkwiSEC/bb-huge-pro/blob/main/SECURITY.md).
