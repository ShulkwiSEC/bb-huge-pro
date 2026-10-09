#!/usr/bin/env python3
"""
Inspectiv Bug Bounty Platform MCP Server

A Model Context Protocol server for the Inspectiv researcher API
(https://api.bounty.inspectiv.com/api). Endpoints were mapped from the
app.inspectiv.com SPA bundles and verified live with a researcher token.

All listing tools are read-only. Auth: `Authorization: Token <INSPECTIV_API_TOKEN>`.
Report submission (`submit_report`) is write-capable but dry-run by default.
"""

import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urljoin

import httpx
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from pydantic import AnyUrl

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("inspectiv-mcp-server")

PROGRAM_URL_TEMPLATE = "https://app.inspectiv.com/programs/{uuid}"
SUBMISSION_CREATE_ENDPOINT = "submissions/new/"
# Sequential fetches sleep this long to stay under ~7 req/s.
REQUEST_DELAY_SECONDS = 0.15

# Field schema discovered via OPTIONS /api/submissions/new/ (DRF "Submission Create").
# program_uuid + title are required; the rest are optional markdown fields.
SUBMISSION_FIELDS = {
    "description": "short summary of the vulnerability",
    "details": "full technical details (markdown)",
    "remediation": "how to fix it",
    "references": "references, e.g. CWE id",
    "vulnerable_location": "URL/path where the vulnerability was found",
    "domain": "affected in-scope domain",
    "steps_to_reproduce": "numbered reproduction steps",
    "vulnerability_types": "list of vulnerability type names (free-form; platform triages severity)",
}


class InspectivAPIError(Exception):
    """Custom exception for Inspectiv API errors"""
    pass


class InspectivAPI:
    """Client for the Inspectiv researcher API"""

    def __init__(self, base_url: str = None, api_token: str = None):
        self.base_url = (base_url or os.getenv("INSPECTIV_API_BASE") or
                         "https://api.bounty.inspectiv.com/api").rstrip('/')
        self.api_token = api_token or os.getenv("INSPECTIV_API_TOKEN")

        if not self.api_token:
            raise ValueError(
                "Inspectiv API token is required. Set INSPECTIV_API_TOKEN "
                "environment variable or pass api_token parameter. Get yours "
                "from the Inspectiv researcher dashboard settings."
            )

        self.headers = {
            "Authorization": f"Token {self.api_token}",
            "Content-Type": "application/json",
            "User-Agent": "InspectivMCPServer/1.0",
        }

        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )

    async def close(self):
        await self.client.aclose()

    async def _make_request(self, method: str, endpoint: str, **kwargs) -> Any:
        url = urljoin(f"{self.base_url}/", endpoint.lstrip('/'))
        try:
            response = await self.client.request(
                method=method, url=url, headers=self.headers, **kwargs
            )
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "60")
                raise InspectivAPIError(f"Rate limited. Retry after {retry_after} seconds.")
            if response.status_code == 401:
                raise InspectivAPIError(
                    "Authentication failed. Check your INSPECTIV_API_TOKEN "
                    "(Token auth against api.bounty.inspectiv.com)."
                )
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return {}
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error {e.response.status_code}: {e.response.text[:300]}")
            raise InspectivAPIError(
                f"API request failed: {e.response.status_code} - {e.response.text[:300]}"
            )
        except httpx.RequestError as e:
            logger.error(f"Request error: {e}")
            raise InspectivAPIError(f"Network error: {e}")

    # ---- Accounts -------------------------------------------------------

    async def get_profile(self) -> Dict[str, Any]:
        """GET /api/accounts/profile/ — full researcher profile"""
        return await self._make_request("GET", "accounts/profile/")

    async def get_user(self) -> Dict[str, Any]:
        """GET /api/accounts/user — session/token validity check"""
        return await self._make_request("GET", "accounts/user")

    # ---- Programs -------------------------------------------------------

    async def get_programs_page(
        self, page: int = 1, search: str = "", all_programs: bool = True,
        private: bool = False, favorites: bool = False,
    ) -> Dict[str, Any]:
        """GET /api/programs/short-list/ — one page (25/page) of the program list"""
        params = {
            "page": page, "search": search, "all": str(all_programs).lower(),
            "private": str(private).lower(), "favorites": str(favorites).lower(),
        }
        return await self._make_request("GET", "programs/short-list/", params=params)

    async def get_all_programs(
        self, search: str = "", private: bool = False, favorites: bool = False,
        max_pages: int = 50,
    ) -> List[Dict[str, Any]]:
        """Walk every page of the short-list and return all program summaries."""
        results: List[Dict[str, Any]] = []
        page = 1
        while page <= max_pages:
            data = await self.get_programs_page(
                page=page, search=search, private=private, favorites=favorites
            )
            results.extend(data.get("results", []))
            if not data.get("next"):
                break
            page += 1
            await asyncio.sleep(REQUEST_DELAY_SECONDS)
        return results

    async def get_program(self, program_uuid: str) -> Dict[str, Any]:
        """GET /api/programs/{uuid}/ — details incl. domains[] and bounty table"""
        return await self._make_request("GET", f"programs/{program_uuid}/")

    # ---- Submissions ------------------------------------------------------

    async def get_submissions(self, page: int = 1, endpoint: str = "submissions/list/") -> Dict[str, Any]:
        """GET /api/submissions/list/ (or /, /kanban-list/) — your submissions"""
        return await self._make_request("GET", endpoint, params={"page": page})

    async def get_submission_template(self, program_uuid: str) -> Dict[str, Any]:
        """Return the program's report template plus the submission payload schema."""
        detail = await self.get_program(program_uuid)
        return {
            "program_uuid": program_uuid,
            "program": detail.get("company_name"),
            "submission_template": detail.get("submission_template"),
            "payload_schema": {
                "program_uuid": "REQUIRED — program uuid",
                "title": "REQUIRED — report title",
                **SUBMISSION_FIELDS,
            },
            "endpoint": f"POST {self.base_url}/{SUBMISSION_CREATE_ENDPOINT}",
        }

    async def submit_report(
        self, program_uuid: str, title: str, dry_run: bool = True, **fields: Any
    ) -> Dict[str, Any]:
        """POST /api/submissions/new/ — submit a report to a program.

        Dry-run (default) returns the exact payload without sending anything.
        """
        payload: Dict[str, Any] = {"program_uuid": program_uuid, "title": title}
        for name in SUBMISSION_FIELDS:
            value = fields.get(name)
            if value not in (None, "", []):
                payload[name] = value

        if dry_run:
            return {
                "dry_run": True,
                "note": "Set dry_run=false to actually submit this report to Inspectiv.",
                "endpoint": f"POST {self.base_url}/{SUBMISSION_CREATE_ENDPOINT}",
                "payload": payload,
            }

        return await self._make_request("POST", SUBMISSION_CREATE_ENDPOINT, json=payload)

    # ---- Bank -------------------------------------------------------------

    async def get_payout_summary(self) -> Dict[str, Any]:
        """GET /api/bank/user/{user_uuid}/ — balance + pending transactions"""
        profile = await self.get_profile()
        user_uuid = profile.get("uuid")
        if not user_uuid:
            raise InspectivAPIError("Profile response did not contain a uuid.")
        return await self._make_request("GET", f"bank/user/{user_uuid}/")

    # ---- bbscope-style export ---------------------------------------------

    @staticmethod
    def is_bbp_program(detail: Dict[str, Any]) -> bool:
        """A program pays bounties if any tier above informational is non-zero."""
        return any(float(detail.get(k) or 0) > 0 for k in ("critical", "high", "medium", "low"))

    async def export_scope(
        self, private: bool = False, bbp_only: bool = False,
        output_flags: str = "tu", delimiter: str = " ", search: str = "",
    ) -> str:
        """Fetch every program detail and emit bbscope-style lines.

        output_flags: 't' target/domain, 'd' short description, 'u' program URL
        (mirrors bbscope -o tdu; default 'tu').
        """
        summaries = await self.get_all_programs(search=search, private=private)
        lines: List[str] = []
        skipped = 0
        for summary in summaries:
            if not summary.get("active"):
                continue
            try:
                detail = await self.get_program(summary["uuid"])
            except InspectivAPIError as e:
                logger.warning(f"Skipping {summary.get('company_name')}: {e}")
                continue
            if bbp_only and not self.is_bbp_program(detail):
                skipped += 1
                continue
            domains = detail.get("domains") or []
            for domain in domains:
                parts = []
                for flag in output_flags:
                    if flag == "t":
                        parts.append(domain)
                    elif flag == "d":
                        parts.append(detail.get("short_description") or "")
                    elif flag == "u":
                        parts.append(PROGRAM_URL_TEMPLATE.format(uuid=detail["uuid"]))
                lines.append(delimiter.join(parts))
            await asyncio.sleep(REQUEST_DELAY_SECONDS)
        header = f"# {len(lines)} scope lines from {len(summaries)} programs"
        if bbp_only:
            header += f" ({skipped} VDP/no-bounty programs skipped)"
        return header + "\n" + "\n".join(lines)

    async def call_endpoint(self, method: str, endpoint: str, **kwargs) -> Any:
        """Generic pass-through for endpoints not wrapped above (GET only recommended)."""
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            raise InspectivAPIError(
                "This MCP server is read-only; only GET/HEAD/OPTIONS are allowed."
            )
        return await self._make_request(method, endpoint, **kwargs)


app = Server("inspectiv-researcher")
api_client: Optional[InspectivAPI] = None


@app.list_tools()
async def list_tools() -> List[types.Tool]:
    return [
        types.Tool(
            name="whoami",
            description="Check the Inspectiv API token and return the researcher profile "
                        "(username, uuid, user_type, stats) plus session status.",
            inputSchema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="list_programs",
            description="Get one page (25/page) of the Inspectiv program short-list with "
                        "pagination metadata (count, total_pages, next/previous).",
            inputSchema={
                "type": "object",
                "properties": {
                    "page": {"type": "integer", "default": 1, "minimum": 1},
                    "search": {"type": "string", "default": "",
                               "description": "Filter by company/program name"},
                    "private": {"type": "boolean", "default": False,
                                "description": "Only programs you were invited to (private)"},
                    "favorites": {"type": "boolean", "default": False,
                                  "description": "Only favorited programs"},
                },
            },
        ),
        types.Tool(
            name="list_all_programs",
            description="Auto-paginate the full Inspectiv program list and return compact "
                        "summaries (uuid, company, status, payout_range, private).",
            inputSchema={
                "type": "object",
                "properties": {
                    "search": {"type": "string", "default": ""},
                    "private": {"type": "boolean", "default": False},
                    "favorites": {"type": "boolean", "default": False},
                },
            },
        ),
        types.Tool(
            name="get_program_details",
            description="Get full details for one Inspectiv program: in-scope domains[], "
                        "bounty table (critical/high/medium/low/informational), policy "
                        "markdown, submission template, hall of fame.",
            inputSchema={
                "type": "object",
                "properties": {
                    "program_uuid": {
                        "type": "string",
                        "description": "Program UUID from list_programs (e.g. BCEgKtLs2Df5LpbazHzKVs)",
                    }
                },
                "required": ["program_uuid"],
            },
        ),
        types.Tool(
            name="get_program_scope",
            description="Get just the scope of a program: in-scope domains, bounty table, "
                        "status and program URL — a concise view of get_program_details.",
            inputSchema={
                "type": "object",
                "properties": {
                    "program_uuid": {"type": "string"},
                },
                "required": ["program_uuid"],
            },
        ),
        types.Tool(
            name="get_scope_bbscope_format",
            description="bbscope-style export: walk all programs, fetch each scope and emit "
                        "one line per in-scope target, ready to pipe into recon tools "
                        "(same spirit as `bbscope poll <platform> -o tu`).",
            inputSchema={
                "type": "object",
                "properties": {
                    "private": {"type": "boolean", "default": False,
                                "description": "Export invited/private programs instead of public"},
                    "bbp_only": {"type": "boolean", "default": False,
                                 "description": "Skip programs that pay no bounties (VDP)"},
                    "output_flags": {
                        "type": "string", "default": "tu",
                        "description": "Columns to emit: t=target, d=description, u=program URL",
                    },
                    "delimiter": {"type": "string", "default": " "},
                    "search": {"type": "string", "default": ""},
                },
            },
        ),
        types.Tool(
            name="list_submissions",
            description="List your Inspectiv report submissions (paginated).",
            inputSchema={
                "type": "object",
                "properties": {
                    "page": {"type": "integer", "default": 1},
                    "view": {
                        "type": "string", "default": "list", "enum": ["list", "default", "kanban"],
                        "description": "list=/submissions/list/, default=/submissions/, kanban=/submissions/kanban-list/",
                    },
                },
            },
        ),
        types.Tool(
            name="get_submission_template",
            description="Get a program's report submission template (markdown) plus the exact "
                        "payload schema for submitting a report to that program.",
            inputSchema={
                "type": "object",
                "properties": {
                    "program_uuid": {"type": "string"},
                },
                "required": ["program_uuid"],
            },
        ),
        types.Tool(
            name="submit_report",
            description="Submit a report to an Inspectiv program via POST /api/submissions/new/. "
                        "DRY-RUN BY DEFAULT: returns the exact payload without sending. Set "
                        "dry_run=false to actually submit — this files a real report under your "
                        "account. Fill the fields following the program's submission_template "
                        "(see get_submission_template).",
            inputSchema={
                "type": "object",
                "properties": {
                    "program_uuid": {"type": "string"},
                    "title": {"type": "string", "description": "Report title (REQUIRED)"},
                    "description": {"type": "string", "description": SUBMISSION_FIELDS["description"]},
                    "details": {"type": "string", "description": SUBMISSION_FIELDS["details"]},
                    "steps_to_reproduce": {"type": "string", "description": SUBMISSION_FIELDS["steps_to_reproduce"]},
                    "remediation": {"type": "string", "description": SUBMISSION_FIELDS["remediation"]},
                    "references": {"type": "string", "description": SUBMISSION_FIELDS["references"]},
                    "vulnerable_location": {"type": "string", "description": SUBMISSION_FIELDS["vulnerable_location"]},
                    "domain": {"type": "string", "description": SUBMISSION_FIELDS["domain"]},
                    "vulnerability_types": {
                        "type": "array", "items": {"type": "string"},
                        "description": SUBMISSION_FIELDS["vulnerability_types"],
                    },
                    "dry_run": {
                        "type": "boolean", "default": True,
                        "description": "When true (default) build and show the payload without submitting.",
                    },
                },
                "required": ["program_uuid", "title"],
            },
        ),
        types.Tool(
            name="get_payout_summary",
            description="Get your Inspectiv Bank payout summary (balance, pending "
                        "transactions). Resolves your user uuid automatically.",
            inputSchema={"type": "object", "properties": {}},
        ),
        types.Tool(
            name="call_custom_endpoint",
            description="Call any GET endpoint on api.bounty.inspectiv.com/api not wrapped "
                        "above (read-only; e.g. 'programs/<uuid>/published-findings/all/').",
            inputSchema={
                "type": "object",
                "properties": {
                    "method": {"type": "string", "enum": ["GET", "HEAD", "OPTIONS"], "default": "GET"},
                    "endpoint": {
                        "type": "string",
                        "description": "Endpoint path relative to /api (e.g. 'accounts/profile/')",
                    },
                    "params": {"type": "object", "description": "Query parameters"},
                },
                "required": ["endpoint"],
            },
        ),
    ]


def _fmt(result: Any) -> str:
    return json.dumps(result, indent=2, ensure_ascii=False)


def _program_url(uuid: str) -> str:
    return PROGRAM_URL_TEMPLATE.format(uuid=uuid)


def _scope_view(detail: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "uuid": detail.get("uuid"),
        "company_name": detail.get("company_name"),
        "title": detail.get("title"),
        "status": detail.get("status"),
        "active": detail.get("active"),
        "private": detail.get("private"),
        "domains": detail.get("domains", []),
        "bounties": {
            k: detail.get(k) for k in ("critical", "high", "medium", "low", "informational")
        },
        "payout_range": detail.get("payout_range"),
        "program_url": _program_url(detail.get("uuid", "")),
        "policy_excerpt": (detail.get("details") or "")[:400],
    }


@app.call_tool()
async def call_tool(name: str, arguments: Dict[str, Any]) -> Sequence[types.TextContent]:
    global api_client

    if not api_client:
        try:
            api_client = InspectivAPI()
        except ValueError as e:
            return [types.TextContent(type="text", text=f"Configuration error: {e}")]

    try:
        if name == "whoami":
            profile, user = await api_client.get_profile(), await api_client.get_user()
            # /accounts/user echoes the token and /profile may carry signed S3 URLs —
            # never pass credentials back through the model context
            user.pop("token", None)
            profile.pop("token", None)
            result = {"session": user, "profile": profile}

        elif name == "list_programs":
            data = await api_client.get_programs_page(
                page=arguments.get("page", 1),
                search=arguments.get("search", ""),
                private=arguments.get("private", False),
                favorites=arguments.get("favorites", False),
            )
            result = {
                "count": data.get("count"),
                "total_pages": data.get("total_pages"),
                "next": data.get("next"),
                "previous": data.get("previous"),
                "results": [
                    {
                        "uuid": r.get("uuid"),
                        "company_name": r.get("company_name"),
                        "title": r.get("title"),
                        "status": r.get("status"),
                        "active": r.get("active"),
                        "private": r.get("private"),
                        "payout_range": r.get("payout_range"),
                    }
                    for r in data.get("results", [])
                ],
            }

        elif name == "list_all_programs":
            programs = await api_client.get_all_programs(
                search=arguments.get("search", ""),
                private=arguments.get("private", False),
                favorites=arguments.get("favorites", False),
            )
            result = {"count": len(programs), "programs": [
                {
                    "uuid": p.get("uuid"),
                    "company_name": p.get("company_name"),
                    "status": p.get("status"),
                    "payout_range": p.get("payout_range"),
                    "private": p.get("private"),
                }
                for p in programs
            ]}

        elif name == "get_program_details":
            result = await api_client.get_program(arguments["program_uuid"])
            result["program_url"] = _program_url(result.get("uuid", ""))

        elif name == "get_program_scope":
            detail = await api_client.get_program(arguments["program_uuid"])
            result = _scope_view(detail)

        elif name == "get_scope_bbscope_format":
            result = await api_client.export_scope(
                private=arguments.get("private", False),
                bbp_only=arguments.get("bbp_only", False),
                output_flags=arguments.get("output_flags", "tu"),
                delimiter=arguments.get("delimiter", " "),
                search=arguments.get("search", ""),
            )
            return [types.TextContent(type="text", text=result)]

        elif name == "list_submissions":
            view = arguments.get("view", "list")
            endpoint = {
                "list": "submissions/list/",
                "default": "submissions/",
                "kanban": "submissions/kanban-list/",
            }[view]
            result = await api_client.get_submissions(arguments.get("page", 1), endpoint)

        elif name == "get_submission_template":
            result = await api_client.get_submission_template(arguments["program_uuid"])

        elif name == "submit_report":
            known = set(SUBMISSION_FIELDS)
            fields = {k: v for k, v in arguments.items() if k in known}
            result = await api_client.submit_report(
                program_uuid=arguments["program_uuid"],
                title=arguments["title"],
                dry_run=arguments.get("dry_run", True),
                **fields,
            )

        elif name == "get_payout_summary":
            result = await api_client.get_payout_summary()

        elif name == "call_custom_endpoint":
            kwargs = {}
            if "params" in arguments:
                kwargs["params"] = arguments["params"]
            result = await api_client.call_endpoint(
                method=arguments.get("method", "GET"),
                endpoint=arguments["endpoint"],
                **kwargs,
            )
            if isinstance(result, dict):
                result.pop("token", None)  # e.g. /accounts/user echoes it

        else:
            return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

        return [types.TextContent(type="text", text=_fmt(result))]

    except InspectivAPIError as e:
        return [types.TextContent(type="text", text=f"API error: {e}")]
    except KeyError as e:
        return [types.TextContent(type="text", text=f"Missing required argument: {e}")]
    except Exception as e:
        logger.error(f"Tool call error: {e}")
        return [types.TextContent(type="text", text=f"Error: {e}")]


@app.list_resources()
async def list_resources() -> List[types.Resource]:
    return [
        types.Resource(
            uri=AnyUrl("inspectiv://api/status"),
            name="API Status",
            description="Check Inspectiv API connectivity and token validity",
            mimeType="text/plain",
        ),
        types.Resource(
            uri=AnyUrl("inspectiv://api/endpoints"),
            name="Mapped Endpoints",
            description="All Inspectiv researcher API endpoints mapped from the SPA",
            mimeType="application/json",
        ),
    ]


@app.read_resource()
async def read_resource(uri: AnyUrl) -> str:
    global api_client
    if not api_client:
        api_client = InspectivAPI()

    if str(uri) == "inspectiv://api/status":
        try:
            user = await api_client.get_user()
            profile = await api_client.get_profile()
            return (f"✅ Inspectiv API connected as {profile.get('user_name')} "
                    f"(user_type={user.get('user_type')}, active={user.get('active')})")
        except Exception as e:
            return f"❌ Inspectiv API connection failed\nError: {e}"

    elif str(uri) == "inspectiv://api/endpoints":
        endpoints = {
            "profile": "GET /api/accounts/profile/",
            "session_check": "GET /api/accounts/user",
            "programs_page": "GET /api/programs/short-list/?page=&search=&all=&private=&favorites=",
            "program_details": "GET /api/programs/{uuid}/  (domains[], bounty table, policy)",
            "published_findings": "GET /api/programs/{uuid}/published-findings/all/",
            "submissions": "GET /api/submissions/ | /api/submissions/list/ | /api/submissions/kanban-list/",
            "payout_summary": "GET /api/bank/user/{user_uuid}/",
            "spa_only_company_side": "findings/*, payments/*, reporting/*, threads/*, jira/*, "
                                     "client-integrations/* (require company account)",
        }
        return json.dumps(endpoints, indent=2)

    raise ValueError(f"Unknown resource: {uri}")


async def main():
    try:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())
    finally:
        if api_client:
            await api_client.close()


if __name__ == "__main__":
    asyncio.run(main())
