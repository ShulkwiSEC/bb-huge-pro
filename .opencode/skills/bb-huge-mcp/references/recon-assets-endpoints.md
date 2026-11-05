# Recon, Assets & Endpoints

Mapping the target: raw recon signals → structured Assets (hosts) → Endpoints (routes) →
Coverage (what's been tested). Always prefer the batch tools when importing real tool output.

## Recon entries

### bb_add_recon

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `value` | string | yes | the actual data (domain, URL, tech name...) |
| `category` | enum | no, default `subdomain` | `subdomain\|endpoint\|technology\|parameter\|credential\|ip\|other` |
| `source` | string | no | tool or agent that found this |
| `notes` | string | no | |

```json
{"tool": "bb_add_recon", "args": {"program_id": 1, "category": "technology", "value": "nginx/1.18.0", "source": "httpx"}}
```

### bb_batch_add_recon

**Use instead of many `bb_add_recon` calls.** Skips entries that duplicate an existing
`(program_id, category, value)` row instead of erroring.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `entries` | array of `{value (required), category, source, notes}` | yes |

```json
{"tool": "bb_batch_add_recon", "args": {"program_id": 1, "entries": [
  {"category": "subdomain", "value": "api.acme.com", "source": "subfinder"},
  {"category": "subdomain", "value": "staging.acme.com", "source": "subfinder"},
  {"category": "parameter", "value": "redirect_url", "source": "manual"}
]}}
```

### bb_delete_recon

```json
{"tool": "bb_delete_recon", "args": {"id": 55}}
```

### bb_get_recon_summary

Counts only (recon by category, assets by kind, endpoints by method) — call this **before**
running your own recon or listing everything, to see the shape of the haystack.

```json
{"tool": "bb_get_recon_summary", "args": {"program_id": 1}}
```

### bb_recon_cve_lookup

On-demand NVD CVE lookup for a fingerprinted technology + version. Manual, per-hit — not an
automatic scanner. Either supply `tech`/`version` directly, or point at an existing recon
entry with `recon_entry_id`.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `tech` | string | no, e.g. `nginx` |
| `version` | string | no, e.g. `1.18.0` |
| `recon_entry_id` | integer | no — use instead of `tech` |

```json
{"tool": "bb_recon_cve_lookup", "args": {"program_id": 1, "tech": "nginx", "version": "1.18.0"}}
```

## Assets

### bb_list_assets

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `kind` | enum | no — `domain\|subdomain\|api_host\|mobile_app\|repo\|other` |

```json
{"tool": "bb_list_assets", "args": {"program_id": 1, "kind": "api_host"}}
```

### bb_add_asset

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `kind` | enum | yes | `domain\|subdomain\|api_host\|mobile_app\|repo\|other` |
| `identifier` | string | yes | domain, URL, or identifier |
| `environment` | enum | no, default `unknown` | `prod\|staging\|dev\|test\|unknown` |
| `active` | boolean | no, default `true` | |
| `notes` | string | no | |

```json
{"tool": "bb_add_asset", "args": {"program_id": 1, "kind": "api_host", "identifier": "api.acme.com", "environment": "prod"}}
```

### bb_batch_add_assets

**Use instead of multiple `bb_add_asset` calls** when initializing scope or bulk-importing.

```json
{"tool": "bb_batch_add_assets", "args": {"program_id": 1, "assets": [
  {"kind": "domain", "identifier": "acme.com", "environment": "prod"},
  {"kind": "api_host", "identifier": "api.acme.com", "environment": "prod"},
  {"kind": "subdomain", "identifier": "staging.acme.com", "environment": "staging"}
]}}
```

### bb_update_asset

All fields optional besides `id`: `kind`, `identifier`, `environment`, `active`, `notes`.

```json
{"tool": "bb_update_asset", "args": {"id": 10, "active": false, "notes": "Decommissioned 2026-10-20"}}
```

### bb_delete_asset

Cascades to the asset's endpoints.

```json
{"tool": "bb_delete_asset", "args": {"id": 10}}
```

### bb_bump_asset_version

Use when scope changes — increments the version counter for all active assets, optionally
deprecating specific ones.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `deprecate_ids` | integer[] | no |
| `new_version` | integer | no — sets all assets to this value instead of auto-increment |

```json
{"tool": "bb_bump_asset_version", "args": {"program_id": 1, "deprecate_ids": [10]}}
```

## Endpoints

### bb_list_endpoints

| Param | Type | Required |
|---|---|---|
| `asset_id` | integer | yes |
| `method` | string | no — filter by HTTP method, e.g. `GET` |

```json
{"tool": "bb_list_endpoints", "args": {"asset_id": 10, "method": "POST"}}
```

### bb_add_endpoint

| Param | Type | Required | Notes |
|---|---|---|---|
| `asset_id` | integer | yes | |
| `method` | string | yes | default `GET` |
| `path` | string | yes | e.g. `/api/users` |
| `protocol` | enum | no, default `https` | `http\|https\|graphql\|ws\|wss\|other` |
| `content_type` | string | no | e.g. `application/json` |
| `auth_required` | boolean | no | |
| `discovered_by` | string | no | tool or agent that found this |
| `notes` | string | no | |

```json
{"tool": "bb_add_endpoint", "args": {"asset_id": 10, "method": "POST", "path": "/api/invoices/{id}/export", "protocol": "https", "auth_required": true, "discovered_by": "katana"}}
```

### bb_batch_add_endpoints

**Use instead of many `bb_add_endpoint` calls** for katana/gau/waybackurls-style URL lists.
Auto-creates the parent Asset by `identifier` (hostname) if it doesn't exist yet. Skips
entries duplicating an existing `(asset, method, path)` row.

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `endpoints` | array of `{identifier (required, hostname), path (required), method, protocol, content_type, auth_required, discovered_by, notes}` | yes |
| `default_asset_kind` | enum | no, default `subdomain` — kind for any auto-created Asset |

```json
{"tool": "bb_batch_add_endpoints", "args": {"program_id": 1, "default_asset_kind": "api_host", "endpoints": [
  {"identifier": "api.acme.com", "method": "GET", "path": "/api/users", "discovered_by": "katana"},
  {"identifier": "api.acme.com", "method": "POST", "path": "/api/users/{id}/role", "discovered_by": "katana"}
]}}
```

### bb_update_endpoint

All fields optional besides `id`.

```json
{"tool": "bb_update_endpoint", "args": {"id": 77, "auth_required": true, "notes": "Requires admin-scoped bearer token"}}
```

### bb_delete_endpoint

```json
{"tool": "bb_delete_endpoint", "args": {"id": 77}}
```

### bb_search_endpoints

Cross-asset path search, bounded by `limit`/`offset`. **Use this instead of dumping the full
endpoint table** on large recon datasets.

| Param | Type | Required | Notes |
|---|---|---|---|
| `program_id` | integer | yes | |
| `q` | string | no | substring to match against endpoint path |
| `method` | string | no | |
| `limit` | integer | no | default 50, max 200 |
| `offset` | integer | no | |

```json
{"tool": "bb_search_endpoints", "args": {"program_id": 1, "q": "/export", "limit": 50, "offset": 0}}
```

## Coverage (what's been tested)

Coverage tracks one `(endpoint, vulnerability_class, identity, request_variant)` test plan —
plan it, run it, record the outcome. Exact repeats for the same tuple + asset version are
rejected, which is what makes `bb_list_coverage`'s exhaustion summary trustworthy.

### bb_add_coverage

| Param | Type | Required | Notes |
|---|---|---|---|
| `endpoint_id` | integer | yes | |
| `vulnerability_class` | string | yes | e.g. `idor`, `ssrf` |
| `identity_label` | string | no, default `unauthenticated` | |
| `request_variant` | string | no, default `default` | |
| `required` | boolean | no, default `true` | |
| `status` | enum | no | `planned\|testing\|passed\|failed\|blocked\|not_applicable` |
| `rationale` | string | no | |
| `evidence` | string | no | artifact path or portal record IDs + observed result |
| `agent` | string | no | |

```json
{"tool": "bb_add_coverage", "args": {"endpoint_id": 77, "vulnerability_class": "idor", "identity_label": "attacker", "status": "planned", "rationale": "Object id in path is sequential and unauthenticated-reachable"}}
```

### bb_update_coverage

```json
{"tool": "bb_update_coverage", "args": {"id": 5, "status": "passed", "evidence": "finding #42 — unauthenticated GET returns another tenant's invoice"}}
```

### bb_list_coverage

| Param | Type | Required |
|---|---|---|
| `program_id` | integer | yes |
| `status` | enum | no |

```json
{"tool": "bb_list_coverage", "args": {"program_id": 1, "status": "not_applicable"}}
```
