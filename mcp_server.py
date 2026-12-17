#!/usr/bin/env python3
"""
bb-huge MCP Server (stdio transport)
Exposes Finding CRUD tools so any MCP-compatible agent (gemini-cli, opencode, etc.)
can create, read, update, and search findings directly.

Usage:
    python mcp_server.py

Configure in your agent:
    gemini-cli:   add to .gemini/settings.json -> mcpServers
    opencode:  add to opencode_desktop_config.json -> mcpServers
"""

import argparse
import json
import stat
import sys
import os
import urllib.parse
import urllib.request
import urllib.error
import logging
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

# ── Silence ALL stderr output immediately ─────────────────────────────────────
# gemini-cli (and most MCP clients) treat ANY non-JSON on stdout as a protocol
# error and close the connection.  Route everything to a log file instead.
"""_LOG_FILE = os.environ.get(
    "BB_MCP_LOG",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp_server.log"),
)"""
_LOG_FILE = '/tmp/mcp_server.log'

logging.basicConfig(
    filename=_LOG_FILE,
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s %(message)s",
)
# stderr is redirected to the log file inside main() (not at import), so importing
# this module -- e.g. from the test suite -- never hijacks the caller's stderr.

# ── Config ───────────────────────────────────────────────────────────────────
BASE_URL = os.environ.get("BB_HUGE_URL", "http://127.0.0.1:5500")
DEV_KEY = os.environ.get("DEV_KEY", "bb-huge-dev-key-change-me")
KNOWLEDGE_TOKEN = os.environ.get("BB_KNOWLEDGE_TOKEN")
HEADERS = {"Content-Type": "application/json", "X-Dev-Key": DEV_KEY}

# ── HTTP helpers ──────────────────────────────────────────────────────────────


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _req(method: str, path: str, body: dict = None, *, headers=None) -> Any:
    url = f"{BASE_URL}/api/v1{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=HEADERS if headers is None else headers, method=method)
    started = time.monotonic()
    try:
        open_request = urllib.request.urlopen if headers is None else urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        ).open
        with open_request(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            result = json.loads(raw)
        except ValueError:
            result = {"error": raw}
        if not isinstance(result, dict):
            result = {"error": result}
        result.setdefault("error", e.reason)
        result["status_code"] = e.code
        return result
    except (TimeoutError, urllib.error.URLError) as e:
        return {"error": str(e), "error_code": "transport_error",
                "outcome_unknown": method in {"POST", "PUT", "PATCH", "DELETE"}}
    except Exception as e:
        return {"error": str(e)}
    finally:
        # No payload, credentials, or query strings in transport telemetry.
        logging.info("portal method=%s path=%s duration_ms=%.1f", method,
                     path.split("?", 1)[0], (time.monotonic() - started) * 1000)


def api_get(path):
    return _req("GET", path)


def api_post(path, b):
    return _req("POST", path, b)


def api_patch(path, b):
    return _req("PATCH", path, b)


def api_put(path, b):
    return _req("PUT", path, b)


def api_delete(path):
    return _req("DELETE", path)


def _qs(params: dict) -> str:
    clean = {}
    for key, value in params.items():
        if value is None or value == "":
            continue
        clean[key] = value
    return urllib.parse.urlencode(clean, doseq=True)


# ── Tool definitions ──────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "bb_knowledge_status",
        "description": "Read-only summary of knowledge graph freshness, pending reviews, and program sync totals. The portal shows program details.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bb_knowledge_search",
        "description": "Search approved knowledge using a scoped credential. Use scope=builder for a GraphRAG Builder source grant.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "scope": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
                "as_of": {"type": "string"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "bb_knowledge",
        "description": "Shared reviewed knowledge. search: approved facts, each with a source (skill:NAME points to a skill; use read with name and line for that section). locate-neutral resolves a reviewed neutral citation. Also submit, remember, job, context.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "submit", "remember", "job", "context", "read", "locate-neutral"]},
                "query": {"type": "string"}, "limit": {"type": "integer"},
                "name": {"type": "string"}, "content": {"type": "string"}, "kind": {"type": "string"},
                "facts": {"type": "array", "items": {"type": "object"}}, "job_id": {"type": "integer"}, "program_id": {"type": "integer"}, "line": {"type": "integer"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "bb_create_finding_path",
        "description": (
            "Create an unconfirmed draft from a currently approved hypothesis; never retry a rejected promotion here. "
            "Write the full report to a .md file in the program workspace FIRST (see the Filesystem mirror rule), then "
            "pass its path as report_path — that file becomes the single source of truth for the report body. Passing "
            "hypothesis_id with no report_path inherits the hypothesis's own report_path (set via bb_update_hypothesis), "
            "which is how promotion now works — there is no separate promote tool. Programmatic discoveries must first "
            "use bb_log_observation, promotion, and evaluation; confirmed status requires exact-draft readiness."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["title", "target", "severity", "hypothesis_id"],
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Short descriptive title of the finding",
                },
                "target": {
                    "type": "string",
                    "description": "Target domain or program name",
                },
                "program_id": {
                    "type": "integer",
                    "description": "Program ID to link this finding to",
                },
                "platform": {
                    "type": "string",
                    "description": "Bug bounty platform (HackerOne, Bugcrowd, private…)",
                },
                "severity": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational"],
                },
                "status": {
                    "type": "string",
                    "enum": [
                        "discovered",
                        "debugging",
                        "confirmed",
                        "reported",
                        "rewarded",
                        "denied",
                        "duplicate",
                        "n/a",
                    ],
                    "default": "discovered",
                },
                "agent": {
                    "type": "string",
                    "enum": [
                        "gemini-cli",
                        "opencode",
                        "emmu",
                        "manual",
                        "other",
                    ],
                    "default": "gemini-cli",
                },
                "cwe": {"type": "string", "description": "CWE identifier e.g. CWE-79"},
                "cvss": {"type": "number", "description": "CVSS score 0-10"},
                "report_path": {
                    "type": "string",
                    "description": (
                        "Path to the already-written .md report file, relative to this program's workspace, "
                        "e.g. findings/28-stencil-cli-path-traversal.md. Required unless hypothesis_id already "
                        "carries one (set earlier via bb_update_hypothesis)."
                    ),
                },
                "hypothesis_id": {"type": "integer", "description": "Approved source hypothesis ID"},
                "victory_message": {
                    "type": "string",
                    "description": (
                        "A short first-person technical victory account written by the agent: "
                        "name the exploit path, decisive tools or techniques, and proven impact. "
                        "Keep it detailed but under 700 characters."
                    ),
                },
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code"],
                    "default": "web",
                    "description": "Field of the finding (web, mobile, binary, source_code)",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Freeform labels that can coexist independently of `status`, "
                        "e.g. a finding can be status=duplicate while tagged "
                        "'confirmed-valid' if the platform triaged it as a duplicate "
                        "of a real bug you had already confirmed."
                    ),
                },
            },
        },
    },
    {
        "name": "bb_list_findings",
        "description": (
            "List findings with optional filters. Returns id, title, severity, status, agent, target, "
            "report_path, and the live report_content read from that workspace file (if set)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "q": {"type": "string", "description": "Search query"},
                "severity": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational", ""],
                },
                "status": {
                    "type": "string",
                    "enum": [
                        "discovered",
                        "debugging",
                        "confirmed",
                        "reported",
                        "rewarded",
                        "denied",
                        "duplicate",
                        "n/a",
                        "",
                    ],
                },
                "agent": {"type": "string", "description": "Filter by agent"},
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code", ""],
                    "description": "Filter by field",
                },
                "tag": {"type": "string", "description": "Filter by a single tag"},
                "limit": {"type": "integer", "default": 20},
                "offset": {"type": "integer", "default": 0},
            },
        },
    },
    {
        "name": "bb_get_finding",
        "description": (
            "Get full details of a finding by id, including report_path and the live report_content "
            "read from that workspace file (if set)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer", "description": "Finding id"},
            },
        },
    },
    {
        "name": "bb_update_finding_path",
        "description": (
            "Update any fields of an existing finding. report_path replaces description/poc as the "
            "report body source of truth — pass it to point (or re-point) the finding at an updated "
            "workspace .md file; the previous file is left untouched."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "title": {"type": "string"},
                "target": {"type": "string"},
                "platform": {"type": "string"},
                "severity": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational"],
                },
                "status": {
                    "type": "string",
                    "enum": [
                        "discovered",
                        "debugging",
                        "confirmed",
                        "reported",
                        "rewarded",
                        "denied",
                        "duplicate",
                        "n/a",
                    ],
                },
                "agent": {"type": "string"},
                "cwe": {"type": "string"},
                "cvss": {"type": "number"},
                "canonical": {"type": "object", "description": "Complete immutable vuln-eval-2 report contract."},
                "manifest_version": {"type": "string"},
                "schema_version": {"type": "string"},
                "ruleset_version": {"type": "string"},
                "lifecycle_version": {"type": "string"},
                "evidence_profile_version": {"type": "string"},
                "report_path": {
                    "type": "string",
                    "description": "Path to the already-written .md report file, relative to this program's workspace.",
                },
                "victory_message": {
                    "type": "string",
                    "description": "Short first-person technical account of how the agent proved the finding and its impact.",
                },
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code"],
                    "description": "Field of the finding (web, mobile, binary, source_code)",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Replaces the ENTIRE tag list. Use add_tags/remove_tags instead "
                        "to change one tag without needing to know the current set."
                    ),
                },
                "add_tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Tags to add, keeping existing ones — e.g. 'confirmed-valid' "
                        "even as status moves to 'duplicate' after platform triage."
                    ),
                },
                "remove_tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Tags to remove, keeping the rest.",
                },
            },
        },
    },
    {
        "name": "bb_update_status",
        "description": "Quickly update just the status of a finding. When rejecting (denied/duplicate/n/a), record resolution_code so future similar findings are warned.",
        "inputSchema": {
            "type": "object",
            "required": ["id", "status"],
            "properties": {
                "id": {"type": "integer"},
                "status": {
                    "type": "string",
                    "enum": [
                        "discovered",
                        "debugging",
                        "confirmed",
                        "reported",
                        "rewarded",
                        "denied",
                        "duplicate",
                        "n/a",
                    ],
                },
                "resolution_code": {
                    "type": "string",
                    "description": "Why it was rejected (denied/duplicate/n/a only).",
                    "enum": [
                        "duplicate",
                        "no_impact",
                        "out_of_scope",
                        "informational",
                        "not_reproducible",
                        "known_issue",
                        "other",
                    ],
                },
                "resolution_note": {"type": "string", "description": "Optional free-text detail on the rejection."},
                "report_draft_id": {"type": "integer", "description": "Exact draft to evaluate when confirming."},
            },
        },
    },
    {
        "name": "bb_delete_finding",
        "description": "Permanently delete a finding by id.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_get_stats",
        "description": "Get overall statistics: totals by severity, status, agent, and field.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "field": {
                    "type": "string",
                    "enum": ["binary", "mobile", "source_code", "web"],
                    "description": "Filter stats by field",
                }
            },
        },
    },
    {
        "name": "bb_upload_attachment",
        "description": "Upload a file as an attachment to an existing finding.",
        "inputSchema": {
            "type": "object",
            "required": ["id", "file_path"],
            "properties": {
                "id": {"type": "integer", "description": "Finding ID"},
                "file_path": {
                    "type": "string",
                    "description": "Absolute or relative path to the file on disk",
                },
                "metadata": {
                    "type": "object",
                    "description": "Structured artifact metadata, e.g. {kind: executable_poc, executed: true}",
                },
                "description": {"type": "string"},
                "media_type": {"type": "string"},
                "source_tool": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_dump_attachments",
        "description": (
            "Download a finding's uploaded artifact files (media, attachments) "
            "to the program workspace filesystem mirror. The report body itself "
            "is report-writer's hand-authored report_path file, not generated "
            "here — this tool only recovers already-uploaded binary artifacts."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["finding_id"],
            "properties": {
                "finding_id": {
                    "type": "integer",
                    "description": "Finding ID whose artifacts to download",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Override output directory (default: programs/<workspace_slug>/findings/)",
                },
            },
        },
    },
    {
        "name": "bb_search_similar",
        "description": (
            "Search for existing findings similar to what you're about to log. "
            "Call this before bb_create_finding_path to avoid duplicates."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Target domain or program name",
                },
                "cwe": {"type": "string", "description": "CWE identifier e.g. CWE-79"},
                "title": {
                    "type": "string",
                    "description": "Keywords from the finding title",
                },
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code", ""],
                    "description": "Filter by field",
                },
            },
        },
    },
    {
        "name": "bb_add_note",
        "description": "Add a note/comment to an existing finding without overwriting any field. Use this to log progress, dead ends, or partial findings.",
        "inputSchema": {
            "type": "object",
            "required": ["id", "content"],
            "properties": {
                "id": {"type": "integer", "description": "Finding ID"},
                "content": {"type": "string", "description": "Markdown note content"},
                "agent": {
                    "type": "string",
                    "description": "Agent name (defaults to 'manual')",
                },
            },
        },
    },
    {
        "name": "bb_bulk_update_status",
        "description": "Update the status of multiple findings at once.",
        "inputSchema": {
            "type": "object",
            "required": ["ids", "status"],
            "properties": {
                "ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "List of finding IDs",
                },
                "status": {
                    "type": "string",
                    "enum": [
                        "discovered",
                        "debugging",
                        "confirmed",
                        "reported",
                        "rewarded",
                        "denied",
                        "duplicate",
                        "n/a",
                    ],
                },
            },
        },
    },
    {
        "name": "bb_notify",
        "description": "Send a notification to all configured webhooks (Discord/Telegram). Use to alert the user about important discoveries.",
        "inputSchema": {
            "type": "object",
            "required": ["payload"],
            "properties": {
                "event": {
                    "type": "string",
                    "description": "Event name e.g. finding.confirmed",
                    "default": "finding.created",
                },
                "payload": {
                    "type": "object",
                    "description": "Notification content",
                    "properties": {
                        "title": {"type": "string"},
                        "message": {"type": "string"},
                    },
                },
            },
        },
    },
    {
        "name": "bb_create_program",
        "description": "Create a new bug bounty program entry with scope and platform info. If scope_in has bare root hosts, one Asset per root is auto-seeded once (empty inventory only) — add precise assets after with bb_add_asset/bb_batch_add_assets rather than re-pasting scope text.",
        "inputSchema": {
            "type": "object",
            "required": ["name"],
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Program name e.g. Acme Corp",
                },
                "workspace_slug": {
                    "type": "string",
                    "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$",
                    "description": "Optional immutable local workspace slug; generated from name when omitted",
                },
                "platform": {
                    "type": "string",
                    "description": "HackerOne, Bugcrowd, Intigriti, private…",
                },
                "program_url": {
                    "type": "string",
                    "description": "URL to the program page",
                },
                "scope_in": {
                    "type": "string",
                    "description": "In-scope rules (Markdown)",
                },
                "scope_out": {
                    "type": "string",
                    "description": "Out-of-scope rules (Markdown)",
                },
                "notes": {
                    "type": "string",
                    "description": "General notes about this program",
                },
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code"],
                    "description": "Program category",
                },
                "summary": {
                    "type": "string",
                    "description": "Short summary of the program",
                },
                "tech_stack": {
                    "type": "string",
                    "description": "JSON array of tech stack items e.g. [\"Python\",\"Flask\"]",
                },
            },
        },
    },
    {
        "name": "bb_list_programs",
        "description": "List all bug bounty programs with their stats.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bb_add_recon",
        "description": "Add a recon entry (subdomain, endpoint, technology, parameter, etc.) to a program.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "value"],
            "properties": {
                "program_id": {"type": "integer"},
                "category": {
                    "type": "string",
                    "enum": [
                        "subdomain",
                        "endpoint",
                        "technology",
                        "parameter",
                        "credential",
                        "ip",
                        "other",
                    ],
                    "default": "subdomain",
                },
                "value": {
                    "type": "string",
                    "description": "The actual data (domain, URL, tech name…)",
                },
                "notes": {"type": "string"},
                "source": {
                    "type": "string",
                    "description": "Tool or agent that found this",
                },
            },
        },
    },
    {
        "name": "bb_get_context",
        "description": "Retrieve pre-hunt context / Q&A data for a program. Call this at the start of a session to see if the user has already answered the pre-hunt questionnaire.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {
                    "type": "integer",
                    "description": "Program ID",
                },
            },
        },
    },
    {
        "name": "bb_save_context",
        "description": "Save pre-hunt context / Q&A answers for a program. Use this after the questioning phase to persist the user's responses so they are never asked again.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "data"],
            "properties": {
                "program_id": {
                    "type": "integer",
                    "description": "Program ID",
                },
                "data": {
                    "type": "object",
                    "description": "Key-value pairs of context data collected from the user",
                },
            },
        },
    },
    {
        "name": "bb_ask_operator",
        "description": (
            "Create a durable bb-huge Inbox message for operator input. This is non-blocking: "
            "record the returned inbox ID, stop only the blocked branch, and check it later with bb_get_inbox_message."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["subject", "message", "agent"],
            "properties": {
                "subject": {"type": "string", "description": "Short action-oriented subject"},
                "message": {"type": "string", "description": "Exact context, decision needed, and consequence"},
                "agent": {"type": "string", "description": "Originating agent identity"},
                "program_id": {"type": "integer", "description": "Related program when applicable"},
                "finding_id": {"type": "integer", "description": "Related finding when applicable"},
                "kind": {"type": "string", "enum": ["question", "blocker", "review", "notice"], "default": "question"},
                "priority": {"type": "string", "enum": ["normal", "high", "urgent"], "default": "normal"},
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["label"],
                        "properties": {"label": {"type": "string"}, "description": {"type": "string"}},
                    },
                    "description": "Two or three mutually exclusive quick replies",
                },
                "recommended": {"type": "string", "description": "Recommended option label"},
            },
        },
    },
    {
        "name": "bb_list_inbox",
        "description": "List Inbox messages, classified by program, agent, status, type, and priority.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program_id": {"type": "integer"},
                "agent": {"type": "string"},
                "status": {"type": "string", "enum": ["pending", "answered", "dismissed", ""]},
                "kind": {"type": "string", "enum": ["question", "blocker", "review", "notice", ""]},
                "priority": {"type": "string", "enum": ["normal", "high", "urgent", ""]},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "bb_get_inbox_message",
        "description": "Read one Inbox message and its operator answer. Use the ID returned by bb_ask_operator.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "string"}},
        },
    },
    {
        "name": "bb_wait_for_operator",
        "description": (
            "Wait briefly for one saved Inbox request and return immediately when it is answered or dismissed. "
            "Use only when no independent work remains and the current turn should stay attached; on timeout, "
            "checkpoint awaiting_input and recover later with bb_get_inbox_message."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "timeout_seconds": {"type": "integer", "minimum": 0, "maximum": 55, "default": 45},
                "poll_interval_seconds": {"type": "number", "minimum": 1, "maximum": 10, "default": 2},
            },
        },
    },
    {
        "name": "bb_get_program_brief",
        "description": "Get a compact briefing for a program: scope, saved context, recent findings, recent recon, open observations, open hypotheses, and recommended_next_actions (policy-gated Smart Tips derived from the recon mirror files).",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {
                    "type": "integer",
                    "description": "Program ID",
                }
            },
        },
    },
    {
        "name": "bb_sync_workspace",
        "description": "Regenerate the DB-authoritative, agent-readable workspace mirror for a program (observations/, hypotheses/, findings/ as *.generated.md and surface/*.json). Read these files instead of re-fetching; they are overwritten on each sync. Returns a `report_drift` list of hand-written findings/<id>-<slug>.md or reports/<id>-<slug>.md copies whose title no longer matches the portal finding (`stale`) or confirmed/reported/rewarded findings with no hand report yet (`missing`); reconcile each listed path to the portal record.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer", "description": "Program ID"}
            },
        },
    },
    {
        "name": "bb_log_observation",
        "description": "Log a low-confidence signal or odd behavior under a program without creating a full finding yet.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "title"],
            "properties": {
                "program_id": {"type": "integer"},
                "title": {"type": "string"},
                "idempotency_key": {"type": "string", "maxLength": 128,
                    "description": "Reuse this unique key with the same payload after an uncertain write outcome."},
                "summary": {"type": "string"},
                "category": {
                    "type": "string",
                    "enum": [
                        "behavior",
                        "auth",
                        "access_control",
                        "input_handling",
                        "business_logic",
                        "rate_limit",
                        "recon",
                        "other",
                    ],
                    "default": "other",
                },
                "status": {
                    "type": "string",
                    "enum": ["open", "testing", "closed", "promoted"],
                    "default": "open",
                },
                "agent": {"type": "string"},
                "source_tool": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                    "default": "medium",
                },
                "priority": {
                    "type": "string",
                    "enum": ["hot", "warm", "cold"],
                    "default": "warm",
                    "description": "How worth-my-time this signal is — orders the triage work queue (hot first). A different axis from confidence (is it real?).",
                },
                "rationale": {
                    "type": "string",
                    "description": "One line: why this priority. This is what must survive between sessions (e.g. 'admin API, no rate limit, reflects user input').",
                },
            },
        },
    },
    {
        "name": "bb_log_hypothesis",
        "description": "Log a stronger candidate vulnerability under a program before promoting it to a full finding.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "title"],
            "properties": {
                "program_id": {"type": "integer"},
                "observation_id": {"type": "integer"},
                "title": {"type": "string"},
                "weakness_hint": {"type": "string"},
                "cwe": {"type": "string"},
                "severity_hint": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational"],
                },
                "attack_path": {"type": "string"},
                "impact_hypothesis": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": [
                        "open",
                        "testing",
                        "confirmed",
                        "rejected",
                        "duplicate",
                        "promoted",
                    ],
                    "default": "open",
                },
                "agent": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                    "default": "medium",
                },
            },
        },
    },
    {
        "name": "bb_attach_http_pair",
        "description": "Attach a structured HTTP request/response evidence record to a program and optionally link it to a finding, hypothesis, or observation.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "finding_id": {"type": "integer"},
                "hypothesis_id": {"type": "integer"},
                "observation_id": {"type": "integer"},
                "title": {"type": "string"},
                "summary": {"type": "string"},
                "request_method": {"type": "string"},
                "request_url": {"type": "string"},
                "request_headers": {"type": "object"},
                "request_body_text": {"type": "string"},
                "response_status": {"type": "integer"},
                "response_headers": {"type": "object"},
                "response_body_text": {"type": "string"},
                "account_label": {"type": "string"},
                "auth_type": {"type": "string"},
                "source_tool": {"type": "string"},
                "occurred_at": {
                    "type": "string",
                    "description": "ISO-8601 timestamp when the exchange occurred",
                },
            },
        },
    },
    {
        "name": "bb_check_existing_work",
        "description": "Check for likely duplicate or related work across findings, observations, and hypotheses before creating a new record.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program_id": {"type": "integer"},
                "target": {"type": "string"},
                "title": {"type": "string"},
                "cwe": {"type": "string"},
                "description": {"type": "string"},
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code", ""],
                    "description": "Filter by field",
                },
            },
        },
    },
    {
        "name": "bb_promote_observation",
        "description": "Promote an observation into a linked hypothesis when the signal becomes a serious candidate bug.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "title": {"type": "string"},
                "weakness_hint": {"type": "string"},
                "cwe": {"type": "string"},
                "severity_hint": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational"],
                },
                "attack_path": {"type": "string"},
                "impact_hypothesis": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": [
                        "open",
                        "testing",
                        "confirmed",
                        "rejected",
                        "duplicate",
                        "promoted",
                    ],
                },
                "agent": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                },
            },
        },
    },
    {
        "name": "bb_list_assets",
        "description": "List assets (domains, subdomains, API hosts, etc.) for a program — the asset inventory (what has actually been found/added), not the bounty scope text (scope_in/scope_out on the program). Also mirrored read-only to programs/<slug>/assets.generated.txt.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "kind": {
                    "type": "string",
                    "enum": ["domain", "subdomain", "api_host", "mobile_app", "repo", "other"],
                    "description": "Filter by asset kind",
                },
            },
        },
    },
    {
        "name": "bb_add_asset",
        "description": "Add an asset (domain, subdomain, API host, etc.) to a program's asset inventory — a validated hostname/identifier, not raw scope text. Mirrored shortly after into programs/<slug>/assets.generated.txt.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "kind", "identifier"],
            "properties": {
                "program_id": {"type": "integer"},
                "kind": {
                    "type": "string",
                    "enum": ["domain", "subdomain", "api_host", "mobile_app", "repo", "other"],
                },
                "identifier": {"type": "string", "description": "Domain, URL, or identifier"},
                "environment": {
                    "type": "string",
                    "enum": ["prod", "staging", "dev", "test", "unknown"],
                    "default": "unknown",
                },
                "notes": {"type": "string"},
                "active": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "bb_update_asset",
        "description": "Update an existing asset's fields.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "kind": {
                    "type": "string",
                    "enum": ["domain", "subdomain", "api_host", "mobile_app", "repo", "other"],
                },
                "identifier": {"type": "string"},
                "environment": {
                    "type": "string",
                    "enum": ["prod", "staging", "dev", "test", "unknown"],
                },
                "notes": {"type": "string"},
                "active": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_delete_asset",
        "description": "Delete an asset and all its associated endpoints.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_list_endpoints",
        "description": "List endpoints under an asset (API routes, web paths, etc.).",
        "inputSchema": {
            "type": "object",
            "required": ["asset_id"],
            "properties": {
                "asset_id": {"type": "integer"},
                "method": {"type": "string", "description": "Filter by HTTP method e.g. GET"},
            },
        },
    },
    {
        "name": "bb_add_endpoint",
        "description": "Add an endpoint (URL path, API route) under an asset.",
        "inputSchema": {
            "type": "object",
            "required": ["asset_id", "method", "path"],
            "properties": {
                "asset_id": {"type": "integer"},
                "method": {"type": "string", "default": "GET"},
                "path": {"type": "string", "description": "URL path e.g. /api/users"},
                "protocol": {
                    "type": "string",
                    "enum": ["http", "https", "graphql", "ws", "wss", "other"],
                    "default": "https",
                },
                "content_type": {"type": "string", "description": "e.g. application/json"},
                "auth_required": {"type": "boolean"},
                "discovered_by": {"type": "string", "description": "Tool or agent that found this"},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_update_endpoint",
        "description": "Update an existing endpoint's fields.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "method": {"type": "string"},
                "path": {"type": "string"},
                "protocol": {
                    "type": "string",
                    "enum": ["http", "https", "graphql", "ws", "wss", "other"],
                },
                "content_type": {"type": "string"},
                "auth_required": {"type": "boolean"},
                "discovered_by": {"type": "string"},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_delete_endpoint",
        "description": "Delete an endpoint.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_list_coverage",
        "description": "List endpoint-by-vulnerability-class coverage and the precise program exhaustion summary.",
        "inputSchema": {
            "type": "object", "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "status": {"type": "string", "enum": ["planned", "testing", "passed", "failed", "blocked", "not_applicable"]},
            },
        },
    },
    {
        "name": "bb_add_coverage",
        "description": "Plan one endpoint/vulnerability-class test. Exact repeats for the same identity, request variant, and asset version are rejected.",
        "inputSchema": {
            "type": "object", "required": ["endpoint_id", "vulnerability_class"],
            "properties": {
                "endpoint_id": {"type": "integer"},
                "vulnerability_class": {"type": "string"},
                "identity_label": {"type": "string", "default": "unauthenticated"},
                "request_variant": {"type": "string", "default": "default"},
                "required": {"type": "boolean", "default": True},
                "status": {"type": "string", "enum": ["planned", "testing", "passed", "failed", "blocked", "not_applicable"]},
                "evidence": {"type": "string", "description": "Artifact path or portal record IDs plus observed result."},
                "rationale": {"type": "string"},
                "agent": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_update_coverage",
        "description": "Update a planned coverage check with status and durable evidence.",
        "inputSchema": {
            "type": "object", "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "required": {"type": "boolean"},
                "status": {"type": "string", "enum": ["planned", "testing", "passed", "failed", "blocked", "not_applicable"]},
                "evidence": {"type": "string"},
                "rationale": {"type": "string"},
                "agent": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_update_program",
        "description": "Update an existing program's fields (name, platform, scope, etc.).",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "name": {"type": "string"},
                "platform": {"type": "string"},
                "program_url": {"type": "string"},
                "logo_url": {"type": "string"},
                "scope_in": {"type": "string"},
                "scope_out": {"type": "string"},
                "notes": {"type": "string"},
                "active": {"type": "boolean"},
                "field": {
                    "type": "string",
                    "enum": ["web", "mobile", "binary", "source_code"],
                    "description": "Program category",
                },
                "summary": {"type": "string", "description": "Short summary of the program"},
                "tech_stack": {
                    "type": "string",
                    "description": "JSON array of tech stack items e.g. [\"Python\",\"Flask\"]",
                },
            },
        },
    },
    {
        "name": "bb_delete_program",
        "description": "Delete a program and all its associated records (cascade).",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_update_observation",
        "description": "Update an existing observation's fields.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "title": {"type": "string"},
                "summary": {"type": "string"},
                "category": {
                    "type": "string",
                    "enum": [
                        "behavior",
                        "auth",
                        "access_control",
                        "input_handling",
                        "business_logic",
                        "rate_limit",
                        "recon",
                        "other",
                    ],
                },
                "status": {
                    "type": "string",
                    "enum": ["open", "testing", "closed", "promoted"],
                },
                "agent": {"type": "string"},
                "source_tool": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                },
                "priority": {
                    "type": "string",
                    "enum": ["hot", "warm", "cold"],
                    "description": "Re-rank how worth-my-time this signal is (orders the triage queue).",
                },
                "rationale": {
                    "type": "string",
                    "description": "One line explaining the priority; also record the dead-end reason when setting status=closed.",
                },
            },
        },
    },
    {
        "name": "bb_delete_observation",
        "description": "Delete an observation.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_update_hypothesis",
        "description": (
            "Update an existing hypothesis's fields. Set report_path once the full report has been "
            "written to a .md file in the program workspace — bb_create_finding_path(hypothesis_id=...) "
            "inherits it automatically at promotion time, with no separate promote step."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "title": {"type": "string"},
                "weakness_hint": {"type": "string"},
                "cwe": {"type": "string"},
                "severity_hint": {
                    "type": "string",
                    "enum": ["critical", "high", "medium", "low", "informational"],
                },
                "attack_path": {"type": "string"},
                "impact_hypothesis": {"type": "string"},
                "status": {
                    "type": "string",
                    "enum": [
                        "open",
                        "testing",
                        "confirmed",
                        "rejected",
                        "duplicate",
                        "promoted",
                    ],
                },
                "agent": {"type": "string"},
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                },
                "report_path": {
                    "type": "string",
                    "description": "Path to the already-written .md report file, relative to this program's workspace.",
                },
            },
        },
    },
    {
        "name": "bb_delete_hypothesis",
        "description": "Delete a hypothesis.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_delete_recon",
        "description": "Delete a recon entry.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_delete_note",
        "description": "Delete a note from a finding.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
            },
        },
    },

    # ── Advanced / Game-changer tools ─────────────────────────────────────────
    {
        "name": "bb_get_config",
        "description": "Get bb-huge runtime configuration (default agent, features, version). Call at session start to discover available features.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bb_batch_add_assets",
        "description": "Batch-create multiple assets under a program's asset inventory in one call. Use instead of multiple bb_add_asset calls when bulk-importing recon results or seeding the initial inventory — this is the asset table, not the program's scope_in/scope_out text. Give either `assets` (typed objects) or `text` (a plain host-per-line block, '#' comments allowed, same shape as assets.generated.txt — for pasting a scope-like list straight in); kind is inferred (subdomain if it has >1 dot, else domain).",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "assets": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["kind", "identifier"],
                        "properties": {
                            "kind": {
                                "type": "string",
                                "enum": ["domain", "subdomain", "api_host", "mobile_app", "repo", "other"],
                            },
                            "identifier": {"type": "string"},
                            "environment": {
                                "type": "string",
                                "enum": ["prod", "staging", "dev", "test", "unknown"],
                                "default": "unknown",
                            },
                            "notes": {"type": "string"},
                            "active": {"type": "boolean", "default": True},
                        },
                    },
                },
                "text": {
                    "type": "string",
                    "description": "Plain host-per-line block (one identifier per line, '#' comments allowed) as an alternative to `assets`.",
                },
            },
        },
    },
    {
        "name": "bb_list_credentials",
        "description": "List stored credentials for a program (labels + metadata only — secrets never exposed).",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_add_credential",
        "description": "Store a credential for a program. Stored as plain text (personal single-operator portal, no vault). Use for login credentials, API keys, and tokens.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "label", "secret_encrypted"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string"},
                "credential_type": {
                    "type": "string",
                    "enum": ["password", "api_key", "token", "ssh_key", "other"],
                    "default": "password",
                },
                "username_encrypted": {"type": "string"},
                "secret_encrypted": {"type": "string"},
                "url": {"type": "string"},
                "notes": {"type": "string"},
                "active": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "bb_delete_credential",
        "description": "Delete a stored credential by ID.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_provision_identity",
        "description": (
            "Self-register: mint a disposable email inbox and open a new account IDENTITY for a "
            "program so you DON'T stop and ask the operator for an account. Returns the email "
            "address to type into the target's signup form. Then drive signup (browser/curl), call "
            "bb_read_inbox to pull the OTP/verification link, confirm it, store the login secret "
            "with bb_update_identity, capture the session with bb_save_session (same label), and set "
            "status=active. Use distinct labels (attacker/victim/admin/low-priv) for multiple "
            "accounts on one program (IDOR/BOLA/priv-esc). Requires the program's "
            "self-registration gate to be enabled; keep within the program's scope/ToS."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string", "description": "Identity label, e.g. attacker, victim, admin. Defaults to 'default'."},
                "email_provider": {"type": "string", "enum": ["mailtm", "mailgw"], "default": "mailtm"},
                "login_url": {"type": "string", "description": "The target's signup/login URL, for your own reference."},
                "created_by": {"type": "string", "description": "Your agent identity."},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_add_identity",
        "description": (
            "Record an account you already have (operator-supplied credentials, or one you "
            "registered by hand) as an identity — instead of provisioning a fresh disposable inbox. "
            "Upserts by (program_id, label). Not gated. Set email_provider='manual' when there is no "
            "readable disposable inbox."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string", "description": "Defaults to 'default'."},
                "email_address": {"type": "string"},
                "email_provider": {"type": "string", "enum": ["mailtm", "mailgw", "manual"], "default": "manual"},
                "email_password": {"type": "string"},
                "login_username": {"type": "string"},
                "login_secret": {"type": "string", "description": "The target-account password/token."},
                "login_url": {"type": "string"},
                "phone": {"type": "string"},
                "status": {"type": "string", "enum": ["email_ready", "registered", "verified", "active", "expired", "burned"]},
                "created_by": {"type": "string"},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_list_identities",
        "description": "List self-managed accounts (identities) for a program — labels, emails, and lifecycle status. Secrets omitted unless include_secret=true.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "include_secret": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_get_identity",
        "description": "Get one identity by ID with its secrets (email password, login secret) so you can log in as it.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_read_inbox",
        "description": (
            "Read an identity's disposable inbox to pull a verification code or magic link during "
            "signup / password-reset — no polling loop, call it when you expect the mail to have "
            "arrived. `match` filters messages by subject/sender substring; `extract=true` also "
            "returns the OTP codes and links found in each message body."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer", "description": "Identity ID."},
                "match": {"type": "string", "description": "Substring filter on subject/from/intro, e.g. the target's name."},
                "extract": {"type": "boolean", "description": "Also pull OTP codes + links out of message bodies."},
            },
        },
    },
    {
        "name": "bb_update_identity",
        "description": "Update an identity — store the login secret after registering, advance the lifecycle status (registered→verified→active, or mark expired/burned), set phone or notes.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "login_username": {"type": "string"},
                "login_secret": {"type": "string"},
                "login_url": {"type": "string"},
                "phone": {"type": "string"},
                "status": {"type": "string", "enum": ["email_ready", "registered", "verified", "active", "expired", "burned"]},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_delete_identity",
        "description": "Delete an identity by ID (e.g. a burned/duplicate account). Does not touch the linked AuthSession — delete that separately if needed.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_list_alerts",
        "description": "List alert rules for a program (including global rules). Shows trigger events and destinations.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_add_alert",
        "description": "Create a new alert rule. Fires when trigger_event matches and optional filter_expression is satisfied.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "name", "trigger_event"],
            "properties": {
                "program_id": {"type": "integer"},
                "name": {"type": "string"},
                "trigger_event": {"type": "string", "description": "finding.created, finding.confirmed, finding.reported, finding.rewarded, finding.denied, recon.added"},
                "filter_expression": {"type": "string", "description": "Optional JSON substring to filter payloads"},
                "webhook_url": {"type": "string"},
                "discord_channel": {"type": "string"},
                "telegram_chat_id": {"type": "string"},
                "slack_webhook_url": {"type": "string"},
                "active": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "bb_update_alert",
        "description": "Update an alert rule's fields.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "name": {"type": "string"},
                "trigger_event": {"type": "string"},
                "filter_expression": {"type": "string"},
                "webhook_url": {"type": "string"},
                "discord_channel": {"type": "string"},
                "telegram_chat_id": {"type": "string"},
                "slack_webhook_url": {"type": "string"},
                "active": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_delete_alert",
        "description": "Delete an alert rule by ID.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_list_drafts",
        "description": "List report draft versions for a finding, newest first.",
        "inputSchema": {
            "type": "object",
            "required": ["finding_id"],
            "properties": {"finding_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_create_draft",
        "description": "Create a new report draft version for a finding (auto-increments version). Use when iterating on a report before submission.",
        "inputSchema": {
            "type": "object",
            "required": ["finding_id"],
            "properties": {
                "finding_id": {"type": "integer"},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "poc": {"type": "string"},
                "summary": {"type": "string"},
                "impact": {"type": "string"},
                "cwe": {"type": "string"},
                "cvss": {"type": "number"},
            },
        },
    },
    {
        "name": "bb_get_draft",
        "description": "Get a specific report draft version by finding_id and version number.",
        "inputSchema": {
            "type": "object",
            "required": ["finding_id", "version"],
            "properties": {
                "finding_id": {"type": "integer"},
                "version": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_run_evaluation",
        "description": "Run the server-authoritative deterministic vulnerability evaluation. Decisions and N/A risk are internal evidence indicators, not platform outcome predictions.",
        "inputSchema": {
            "type": "object",
            "required": ["phase", "facts"],
            "properties": {
                "observation_id": {"type": "integer"},
                "hypothesis_id": {"type": "integer"},
                "finding_id": {"type": "integer"},
                "report_draft_id": {"type": "integer"},
                "phase": {"type": "string", "enum": ["intake", "validation", "submission"]},
                "facts": {"type": "object", "description": "Explicit evidence, reproducibility, policy, impact, severity, and bounded-chain facts."},
                "reasoning": {"type": "object", "description": "Optional advisory claims; every claim must cite evidence_refs."},
                "actor": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_get_evaluation_manifest",
        "description": "Get the authoritative vuln-eval-2 versions, states, decision codes, evidence profiles, and bounded limits.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "bb_record_test_run",
        "description": "Record one immutable field-aware test run. Assertions are not proof; the evaluator derives facts from these records.",
        "inputSchema": {"type": "object", "required": ["finding_id", "run_kind", "outcome", "record"],
            "properties": {"finding_id": {"type": "integer"}, "profile": {"type": "string"},
                "run_kind": {"type": "string"}, "outcome": {"type": "string", "enum": ["PASS", "FAIL", "BLOCKED"]},
                "principal_label": {"type": "string"}, "record": {"type": "object"}, "actor": {"type": "string"},
                "manifest_version": {"type": "string"},
                "schema_version": {"type": "string"}, "ruleset_version": {"type": "string"},
                "lifecycle_version": {"type": "string"}, "evidence_profile_version": {"type": "string"}}},
    },
    {
        "name": "bb_evaluate_vulnerability",
        "description": "Run the shared vuln-eval-2 core and atomically apply its lifecycle decision.",
        "inputSchema": {"type": "object", "required": ["finding_id", "report_draft_id", "severity", "root_cause"],
            "properties": {"finding_id": {"type": "integer"}, "report_draft_id": {"type": "integer"},
                "profile": {"type": "string"}, "severity": {"type": "object"}, "root_cause": {"type": "object"},
                "assertions": {"type": "object"}, "defense": {"type": "object"},
                "chain_candidates": {"type": "array"}, "testing_method": {"type": "string"},
                "manifest_version": {"type": "string"},
                "schema_version": {"type": "string"}, "ruleset_version": {"type": "string"},
                "lifecycle_version": {"type": "string"}, "evidence_profile_version": {"type": "string"},
                "actor": {"type": "string"}}},
    },
    {
        "name": "bb_transition_vulnerability",
        "description": "Request a protected lifecycle transition; invalid edges and unevaluated decision states fail closed.",
        "inputSchema": {"type": "object", "required": ["finding_id", "to_state", "reason_code"],
            "properties": {"finding_id": {"type": "integer"}, "to_state": {"type": "string"},
                "reason_code": {"type": "string"}, "evaluation_id": {"type": "integer"}, "actor": {"type": "string"}}},
    },
    {
        "name": "bb_record_remediation",
        "description": "Record remediation and enter REMEDIATION through the protected lifecycle.",
        "inputSchema": {"type": "object", "required": ["finding_id", "summary", "fix_reference", "fixed_version_or_commit"],
            "properties": {"finding_id": {"type": "integer"}, "summary": {"type": "string"},
                "owner": {"type": "string"}, "fix_reference": {"type": "string"},
                "fixed_version_or_commit": {"type": "string"},
                "artifact_refs": {"type": "array"}, "actor": {"type": "string"},
                "manifest_version": {"type": "string"}, "schema_version": {"type": "string"},
                "ruleset_version": {"type": "string"}, "lifecycle_version": {"type": "string"},
                "evidence_profile_version": {"type": "string"}}},
    },
    {
        "name": "bb_record_retest",
        "description": "Record an evidence-linked retest; pass resolves and failure reopens the finding.",
        "inputSchema": {"type": "object", "required": ["finding_id", "remediation_id", "test_run_ids"],
            "properties": {"finding_id": {"type": "integer"}, "remediation_id": {"type": "integer"},
                "successful": {"type": "boolean"}, "test_run_ids": {"type": "array", "items": {"type": "integer"}},
                "notes": {"type": "string"}, "actor": {"type": "string"},
                "manifest_version": {"type": "string"}, "schema_version": {"type": "string"},
                "ruleset_version": {"type": "string"}, "lifecycle_version": {"type": "string"},
                "evidence_profile_version": {"type": "string"}}},
    },
    {
        "name": "bb_get_executive_report",
        "description": "Get a deterministic program-level aggregation of lifecycle, severity, class, assets, and remediation.",
        "inputSchema": {"type": "object", "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}}},
    },
    {
        "name": "bb_record_platform_outcome",
        "description": "Record external platform/report/bounty outcomes separately from technical lifecycle validity.",
        "inputSchema": {"type": "object", "required": ["finding_id"],
            "properties": {"finding_id": {"type": "integer"}, "external_report_id": {"type": "string"},
                "platform_url": {"type": "string"}, "platform_status": {"type": "string"},
                "submitted_at": {"type": "string"}, "bounty_amount": {"type": "number"},
                "bounty_currency": {"type": "string"}, "awarded_at": {"type": "string"},
                "actor": {"type": "string"}}},
    },
    {
        "name": "bb_get_evaluation",
        "description": "Get one immutable evaluation and its current/stale state.",
        "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}},
    },
    {
        "name": "bb_list_evaluations",
        "description": "List evaluation history or filter the current triage queue.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program_id": {"type": "integer"}, "observation_id": {"type": "integer"},
                "hypothesis_id": {"type": "integer"}, "finding_id": {"type": "integer"},
                "report_draft_id": {"type": "integer"}, "phase": {"type": "string"},
                "decision": {"type": "string"}, "latest": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_session_resume",
        "description": "Get all new/updated work since a timestamp. Use at session start to pick up where you left off.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "since"],
            "properties": {
                "program_id": {"type": "integer"},
                "since": {"type": "string", "description": "ISO-8601 datetime e.g. 2026-06-18T00:00:00"},
            },
        },
    },
    {
        "name": "bb_get_scope_history",
        "description": "Get all assets with version numbers and deprecation info. Shows scope change history.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_bump_asset_version",
        "description": "Increment version counter for all active assets in a program. Use when scope changes.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "deprecate_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Asset IDs to deprecate",
                },
                "new_version": {"type": "integer", "description": "If set, all assets get this version instead of auto-increment"},
            },
        },
    },
    {
        "name": "bb_get_next_work_item",
        "description": (
            "Get the oldest unclaimed, ready work item for multi-agent orchestration. "
            "kind='triage' -> Observation ready to enrich/promote; "
            "kind='validate' -> Hypothesis ready for a validator subagent; "
            "kind='report' -> confirmed Finding ready for a report-writer subagent. "
            "See bb-multiagent-orchestration.md for the full coordinator loop."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["kind"],
            "properties": {
                "kind": {"type": "string", "enum": ["triage", "validate", "report"]},
                "program_id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_claim_work_item",
        "description": "Atomically claim a work item before dispatching a subagent. Calling it again with the same claimed_by renews the lease; another owner receives a 409-style error.",
        "inputSchema": {
            "type": "object",
            "required": ["kind", "id", "claimed_by"],
            "properties": {
                "kind": {"type": "string", "enum": ["triage", "validate", "report"]},
                "id": {"type": "integer"},
                "claimed_by": {"type": "string", "description": "Identifier for the coordinator/subagent claiming this item"},
            },
        },
    },
    {
        "name": "bb_release_work_item",
        "description": "Release your claimed work item after failure or timeout. The claimed_by value must match the current owner.",
        "inputSchema": {
            "type": "object",
            "required": ["kind", "id", "claimed_by"],
            "properties": {
                "kind": {"type": "string", "enum": ["triage", "validate", "report"]},
                "id": {"type": "integer"},
                "claimed_by": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_save_session",
        "description": "Save/refresh a captured authenticated session for a program + identity label. Call after session-capturer extracts cookies from browser_network_requests or a JSON login response. Upserts by (program_id, label). Prefer source='browser_capture' for browser flows, 'api_capture' for JSON API flows.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string", "description": "Identity label, e.g. attacker, victim, admin. Defaults to 'default'."},
                "base_url": {"type": "string"},
                "auth_type": {"type": "string", "enum": ["cookie", "bearer", "custom_header", "mixed"]},
                "cookies": {"type": "object", "description": "Cookie name/value map, extracted from browser_network_requests Cookie header or Set-Cookie response headers"},
                "headers": {"type": "object", "description": "Auth-relevant headers, e.g. Authorization, CSRF token header"},
                "browser_profile": {"type": "object", "description": "Playwright storageState JSON (cookies incl. HttpOnly + localStorage). Enables full browser context restore without re-login."},
                "captured_by": {"type": "string"},
                "source": {"type": "string", "description": "browser_capture | api_capture | har_import"},
                "notes": {"type": "string"},
                "expires_at": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_get_session",
        "description": "Get a ready-to-use captured session (real cookies/headers) for a program + identity label, instead of handling login/MFA/CSRF yourself. This is what any dispatched subagent or curl-based test should call before making authenticated requests.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string", "description": "Identity label. Defaults to 'default'."},
            },
        },
    },
    {
        "name": "bb_list_sessions",
        "description": "List captured sessions for a program (labels + metadata only — cookies/headers not exposed unless include_secret=true).",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "include_secret": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_update_session",
        "description": "Update a captured session — e.g. mark status=invalid after a 401/redirect-to-login, then dispatch session-capturer to re-login and call bb_save_session under the same label.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "status": {"type": "string", "enum": ["active", "expired", "invalid"]},
                "base_url": {"type": "string"},
                "cookies": {"type": "object"},
                "headers": {"type": "object"},
                "browser_profile": {"type": "object"},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "bb_delete_session",
        "description": "Delete a captured session.",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_batch_add_recon",
        "description": "Bulk-import recon entries (subdomains, params, tech, etc.) from external tool output in one call. Skips entries that duplicate an existing (program_id, category, value) row instead of erroring. Use instead of many bb_add_recon calls.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "entries"],
            "properties": {
                "program_id": {"type": "integer"},
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["value"],
                        "properties": {
                            "category": {
                                "type": "string",
                                "enum": ["subdomain", "endpoint", "technology", "parameter", "credential", "ip", "other"],
                            },
                            "value": {"type": "string"},
                            "notes": {"type": "string"},
                            "source": {"type": "string"},
                        },
                    },
                },
            },
        },
    },
    {
        "name": "bb_start_pipeline",
        "description": "Start or attach to deterministic resumable recon runs for every domain and URL in the program scope.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "workflow": {"type": "array", "items": {"type": "object"}}},
        },
    },
    {
        "name": "bb_get_recon_dossier",
        "description": "Compact per-host recon dossier (live/status/server/tech/IP/CDN/open ports/flags/screenshot). Read this before probing hosts yourself.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "live": {"type": "boolean"}, "flag": {"type": "string", "description": "flag prefix, e.g. takeover-candidate"}},
        },
    },
    {
        "name": "bb_resume_pipeline",
        "description": "Resume an interrupted pipeline from its last committed work unit.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "run_id"],
            "properties": {"program_id": {"type": "integer"}, "run_id": {"type": "string"}},
        },
    },
    {
        "name": "bb_get_pipeline",
        "description": "Get the authoritative filesystem state manifest for a pipeline run.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "run_id"],
            "properties": {"program_id": {"type": "integer"}, "run_id": {"type": "string"}},
        },
    },
    {
        "name": "bb_sync_pipeline",
        "description": "Synchronize committed pipeline artifacts with portal records and generated workspace mirrors.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "run_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "run_id": {"type": "string"},
                "direction": {"type": "string", "enum": ["push", "pull", "both"], "default": "both"},
            },
        },
    },
    {
        "name": "bb_control_pipeline",
        "description": "Run or skip the next checkpoint, pause (alias stop) safely, resume a parked run, or kill a pipeline run. Queued runs can be paused or killed too.",
        "inputSchema": {"type": "object", "required": ["program_id", "run_id", "action"], "properties": {"program_id": {"type": "integer"}, "run_id": {"type": "string"}, "action": {"type": "string", "enum": ["run", "skip", "stop", "pause", "resume", "kill"]}, "stage": {"type": "string"}}},
    },
    {
        "name": "bb_batch_add_endpoints",
        "description": "Bulk-import endpoints from external tool output (katana/gau/waybackurls-style URL lists) in one call. Auto-creates the parent Asset by identifier (hostname) if it does not already exist. Skips entries that duplicate an existing (asset, method, path) row. Use instead of many bb_add_endpoint calls.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "endpoints"],
            "properties": {
                "program_id": {"type": "integer"},
                "default_asset_kind": {
                    "type": "string",
                    "enum": ["domain", "subdomain", "api_host", "mobile_app", "binary", "source_repo", "repo", "other"],
                    "description": "Kind to use for any auto-created Asset (default: subdomain)",
                },
                "endpoints": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["identifier", "path"],
                        "properties": {
                            "identifier": {"type": "string", "description": "Hostname this endpoint belongs to"},
                            "path": {"type": "string"},
                            "method": {"type": "string"},
                            "protocol": {"type": "string", "enum": ["http", "https", "graphql", "ws", "wss", "other"]},
                            "content_type": {"type": "string"},
                            "auth_required": {"type": "boolean"},
                            "discovered_by": {"type": "string"},
                            "notes": {"type": "string"},
                        },
                    },
                },
            },
        },
    },
    {
        "name": "bb_search_endpoints",
        "description": "Search endpoints across every asset in a program (path substring + optional method filter), bounded by limit/offset. Use this instead of dumping the full endpoint table — always filter/paginate on large recon datasets.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "q": {"type": "string", "description": "Substring to match against endpoint path"},
                "method": {"type": "string"},
                "limit": {"type": "integer", "description": "Default 50, max 200"},
                "offset": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_get_recon_summary",
        "description": "Counts only (recon by category, assets by kind, endpoints by method) for a program — the shape of the haystack. Call this before deciding what to search for, instead of listing everything.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_graph_query",
        "description": "Query the program hunt graph, a typed knowledge graph. Nodes are hosts, endpoints, data fields (uuid, username...), identities, techniques, outcomes, hypotheses, findings, webhooks and evidence. Edges are typed directional facts with props, confidence and derivation (observed, inferred, human, structural); inferred facts are drawn dashed amber in the UI. FOR ATTACK PATHS START WITH mode=chains: it returns cross-endpoint and cross-host data-flow chains (what one endpoint leaks that the next one requires), best first, as compact text ending in an outcome. Inferred hops are guesses: replay the cited HTTP pair before reporting, then record the verdict with bb_graph_record_learning relation_review on the hop's relationship id. mode=ontology lists every predicate with its domain, range and props. Default mode=neighbors: give ref (e.g. 'host:api.example.com' or a unique substring) with direction out|in|both for neighbours, or 'lineage' for the path back to the root; narrow with predicate (any case, comma list), derivation, min_confidence, typed_only (drop wiki links), as_of (ISO time) and include_invalid (retired facts). Typed predicates: `ACCEPTS_PARAM`, `RETURNS_FIELD`, `REQUIRES_PARAM`, `LEAKS_FIELD_FROM_INPUT`, `SATISFIES_REQUIRED_PARAM`, `ENABLES_CROSS_HOST_CHAIN`, `ENABLES_CHAIN_STEP`, `COMPLETES_ATTACK_CHAIN`, `USES_TECHNIQUE`, `HAS_IMPACT`, `BACKS`, `SHARES_MECHANISM_WITH`, `EVIDENCES`, `EXERCISED`, `AUTHENTICATES_TO`. Ambiguous substring queries return candidates without choosing one; select a candidate explicitly. Set rebuild=true to regenerate from workspace files + portal first. Prefer this over grepping recon/*.jsonl to correlate entities.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "mode": {"type": "string", "enum": ["neighbors", "chains", "ontology"], "description": "chains = attack paths (start here); neighbors = traverse around ref (default); ontology = the predicate registry."},
                "ref": {"type": "string"},
                "direction": {"type": "string", "enum": ["out", "in", "both", "lineage"]},
                "depth": {"type": "integer"},
                "limit": {"type": "integer", "description": "neighbors: max nodes (default 200); chains: max chains (default 5, max 50)."},
                "relation": {"type": "string"},
                "predicate": {"type": "string", "description": "Registered predicate name(s), any case, comma separated (alias of relation)."},
                "derivation": {"type": "string", "description": "Comma list of observed, inferred, structural, human."},
                "min_confidence": {"type": "number", "description": "0..1. neighbors: edge confidence floor; chains: chain score floor."},
                "typed_only": {"type": "boolean", "description": "Drop structural and provenance (wiki) edges."},
                "as_of": {"type": "string", "description": "ISO-8601 time: show the graph as it was then."},
                "include_invalid": {"type": "boolean", "description": "Also show retired (invalidated) facts."},
                "kind": {"type": "string"},
                "from_ref": {"type": "string", "description": "chains: start from this endpoint ref."},
                "outcome": {"type": "string", "description": "chains: outcome label substring, e.g. ato, rce."},
                "host": {"type": "string", "description": "chains: only chains touching this host."},
                "include_inferred": {"type": "boolean", "description": "chains: false keeps only fully proven chains."},
                "max_depth": {"type": "integer", "description": "chains: max ENABLES hops (default 6)."},
                "fmt": {"type": "string", "enum": ["compact", "full"], "description": "chains: compact (default here) returns only count, truncated, text, hint; full adds per-hop props and premises."},
                "budget_chars": {"type": "integer", "description": "chains compact: text size budget (default 3000, max 8000)."},
                "rebuild": {"type": "boolean"},
            },
        },
    },
    {
        "name": "bb_graph_source_records",
        "description": "Read a bounded page of redacted rows/lines from one recon artifact in the specified program. Use this when bb_graph_query points to a source artifact or recon_record, especially for large historical URL exports. A record ref is returned only when that row is persisted in the graph; otherwise cite its source location. Raw HTTP bodies, JavaScript bundle files, and binary captures are not previewed. Offsets are zero-based source lines/records; limit is capped at 100.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "path"],
            "properties": {"program_id": {"type": "integer"}, "path": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"}},
        },
    },
    {
        "name": "bb_graph_review_queue",
        "description": "List a bounded page of program-scoped inferred graph relationships that still have review_status=needs_review (this includes quarantined edges that violate the predicate registry; details.schema_violation says why). Each edge carries its typed predicate, props, confidence and a one-sentence fact. Inspect the reason/evidence, compare both endpoint nodes with bb_graph_query or bb_graph_source_records, then record correct/incorrect/corrected feedback with bb_graph_record_learning. Human review never rewrites the original source claim.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "Default 100, maximum 200."}},
        },
    },
    {
        "name": "bb_graph_unlinked_nodes",
        "description": "List program-scoped graph nodes without any live semantic (typed) relationship; structural and provenance links such as contains, supports and mentions_host do not count. Each node lists `expected` predicates that would connect it. Treat these as possible linkage gaps, not errors or proof that two records are related. Inspect the source with bb_graph_query/bb_graph_source_records and add a link only when its evidence supports it. Pagination defaults to 100 and caps at 200.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "Default 100, maximum 200."}},
        },
    },
    {
        "name": "bb_graph_contradictions",
        "description": "List program-scoped relationships whose explicit review history contains opposing verdicts or multiple different corrections. This is historical disagreement, not proof of which side is right; inspect every cited source and preserve the full review history when adding a new decision. Pagination defaults to 100 and caps at 200.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "offset": {"type": "integer"}, "limit": {"type": "integer", "description": "Default 100, maximum 200."}},
        },
    },
    {
        "name": "bb_graph_learning_context",
        "description": "Before a hunt session or related next action, retrieve program-scoped human/agent/tool feedback, accepted or rejected links, skill/knowledge usefulness, and action outcomes. Results are sampled across event types, prioritizing action and review outcomes so frequent recalls cannot crowd them out. Apply relevant lessons and preserve disagreement; inconclusive knowledge-recall records remain in the graph but are omitted here. This is a feedback ledger, not automatic model training. Limit defaults to 30 and caps at 100.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}, "limit": {"type": "integer"}},
        },
    },
    {
        "name": "bb_graph_record_learning",
        "description": "Record why a skill/knowledge source was recalled, whether a relation is correct, or how a next action/hypothesis turned out. For event_type=next_action, provide a concrete `action` description, set outcome=recommended, and link its subject when known; the response returns details.action_ref. For action_outcome, set subject_ref to that next_action ref or one from bb_graph_query. For relation_review, subject_ref must be relationship:<id> from bb_graph_query or bb_graph_review_queue. Use this after meaningful human/agent review so later hunt decisions can learn from attributed feedback. Trust boundary: an agent/tool verdict (correct/incorrect) is stored as review_status=agent_reviewed and never raises confidence, proves a chain or hides an edge; only a human review does. outcome=corrected (a durable human edge) is refused for agents/tools: record `incorrect` or `inconclusive` with your evidence and let a human correct it in the portal. Never include credentials, tokens, session material, or raw callback contents.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "event_type", "actor", "outcome", "rationale"],
            "properties": {
                "program_id": {"type": "integer"},
                "event_type": {"type": "string", "enum": ["skill_recall", "knowledge_recall", "relation_review", "next_action", "action_outcome", "observation_review", "hypothesis_outcome", "learning_feedback"]},
                "actor": {"type": "string"},
                "subject_ref": {"type": "string", "description": "A program graph node ref or relationship:<id> obtained from bb_graph_query/bb_graph_review_queue."},
                "subject_label": {"type": "string"},
                "evidence_ref": {"type": "string", "description": "A graph node ref, recon/path:line, or program-scoped portal:<record-kind>:<id> source."},
                "skill_ref": {"type": "string"},
                "action": {"type": "string", "description": "Required for event_type=next_action; a concrete bounded action to perform."},
                "consumer": {"type": "string", "description": "Agent or human lane that received recalled knowledge."},
                "owner": {"type": "string", "enum": ["human", "agent", "tool"]},
                "next_action_status": {"type": "string", "enum": ["recommended", "queued", "started", "completed", "blocked", "skipped"]},
                "run_ref": {"type": "string"},
                "corrected_source_ref": {"type": "string", "description": "Required with outcome=corrected; a graph node ref."},
                "corrected_relation": {"type": "string", "description": "Human-only (refused for agents/tools). Required with outcome=corrected; a REGISTERED predicate name (any case; see bb_graph_query mode=ontology). Both nodes must already exist and fit the predicate's domain/range; unregistered or vague names are refused."},
                "corrected_target_ref": {"type": "string", "description": "Required with outcome=corrected; a graph node ref."},
                "corrected_props": {"type": "object", "description": "With outcome=corrected: flat scalar properties declared by the predicate (e.g. target, target_param, impact for SATISFIES_REQUIRED_PARAM); required ones must be present."},
                "outcome": {"type": "string", "enum": ["used", "recommended", "not_used", "helpful", "not_helpful", "correct", "incorrect", "corrected", "confirmed", "inconclusive", "completed", "blocked", "false_positive"]},
                "rationale": {"type": "string"}
            }
        }
    },
    {
        "name": "bb_recon_cve_lookup",
        "description": "On-demand NVD CVE lookup for a fingerprinted technology + version (or an existing recon entry). A manual tool for the agent to run per hit, not an automatic scanner.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "tech": {"type": "string", "description": "e.g. 'nginx'"},
                "version": {"type": "string", "description": "e.g. '1.18.0'"},
                "recon_entry_id": {"type": "integer", "description": "Use an existing technology recon entry's value instead of tech"},
            },
        },
    },
    # ── Webhook.site OOB tools ──────────────────────────────────────────────
    {
        "name": "bb_create_webhook",
        "description": (
            "Create a durable, program-scoped webhook.site endpoint before testing blind, delayed, "
            "stored/admin-view, or asynchronous behavior such as XSS, SSRF, XXE, cmdi, or SSTI. "
            "Returns URL, email, and DNS endpoints; follow with bb_generate_oob_payloads."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "created_by"],
            "properties": {
                "program_id": {"type": "integer"},
                "label": {"type": "string", "description": "Short label, e.g. 'SSRF /api/fetch'"},
                "purpose": {"type": "string", "enum": ["ssrf", "xss", "canary", "email", "general"], "default": "general"},
                "finding_id": {"type": "integer"},
                "created_by": {"type": "string", "enum": ["opencode", "manual"]},
            },
        },
    },
    {
        "name": "bb_list_webhooks",
        "description": "List all webhooks for a program.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id"],
            "properties": {"program_id": {"type": "integer"}},
        },
    },
    {
        "name": "bb_refresh_webhook",
        "description": "Pull new callbacks from webhook.site and store them in the portal.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "webhook_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "webhook_id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_list_webhook_callbacks",
        "description": "List captured callbacks for a webhook.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "webhook_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "webhook_id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_get_webhook_callback",
        "description": "Get full metadata, headers, body content, and raw data for one callback.",
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "webhook_id", "callback_id"],
            "properties": {
                "program_id": {"type": "integer"},
                "webhook_id": {"type": "integer"},
                "callback_id": {"type": "integer"},
            },
        },
    },
    {
        "name": "bb_generate_oob_payloads",
        "description": (
            "Generate SSRF or XSS callback payloads for a bb-huge webhook. Use a unique opaque "
            "identifier per parameter and attempt so later callbacks are attributable."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["program_id", "webhook_token", "kind"],
            "properties": {
                "program_id": {"type": "integer"},
                "webhook_token": {"type": "string"},
                "kind": {"type": "string", "enum": ["ssrf", "xss"]},
                "identifier": {"type": "string", "description": "Tracking ID for the callback"},
            },
        },
    },
    {
        "name": "bb_rate_report",
        "description": (
            "Submit a 1-5 star rating with qualitative reasons, feedback tags, and optional section scores "
            "for a finding's report. If rated 5 stars, prompts for reference exemplar publication."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["finding_id", "stars", "reason"],
            "properties": {
                "finding_id": {"type": "integer", "description": "ID of the finding to rate"},
                "stars": {"type": "integer", "minimum": 1, "maximum": 5, "description": "Star score 1 to 5"},
                "reason": {"type": "string", "description": "Qualitative reason explaining the rating"},
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Feedback tags (e.g. sharp_impact, clean_poc, concise, too_verbose, vague_impact)",
                },
                "section_ratings": {
                    "type": "object",
                    "description": "Optional 1-5 ratings for individual sections (summary, poc, impact, remediation)",
                },
                "author": {"type": "string", "description": "Operator or evaluator identity submitting rating"},
            },
        },
    },
    {
        "name": "bb_get_report_feedback_guidance",
        "description": (
            "Analyze aggregated rating data across findings to retrieve statistical summaries, "
            "most common winning patterns, frequent complaints to avoid, and top exemplar findings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "bug_class": {"type": "string", "description": "Optional vulnerability class (IDOR, SSRF, XSS...)"},
                "platform": {"type": "string", "description": "Optional platform (Bugbounty.sa, HackerOne, Bugcrowd...)"},
            },
        },
    },
    {
        "name": "bb_list_rated_reports",
        "description": (
            "List reports ordered by rating ('top' for 4-5 stars or 'bottom' for 1-2 stars) "
            "to inspect user-preferred vs disapproved report patterns."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ranking": {"type": "string", "enum": ["top", "bottom", "all"], "default": "top"},
                "bug_class": {"type": "string", "description": "Optional bug class filter"},
                "platform": {"type": "string", "description": "Optional platform filter"},
                "limit": {"type": "integer", "default": 10},
            },
        },
    },
    {
        "name": "bb_get_report_exemplar",
        "description": (
            "Inspect the full markdown report content, ratings, and feedback of a specific finding "
            "so report-writer can learn exactly how the user prefers reports to be written."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["finding_id"],
            "properties": {
                "finding_id": {"type": "integer", "description": "Finding ID of the exemplar"},
            },
        },
    },
    {
        "name": "bb_publish_exemplar_blueprint",
        "description": (
            "Operator action: sanitizes a 5-star report into an anonymized reference exemplar "
            "and saves it to .opencode/agent-memory/report-writer/ so it syncs across git repos safely."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["finding_id"],
            "properties": {
                "finding_id": {"type": "integer", "description": "Finding ID of the 5-star report to publish"},
            },
        },
    },
]


# ── MCP message handlers ──────────────────────────────────────────────────────


def handle_initialize(msg_id, params):
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "bb-huge", "version": "1.0.0"},
        },
    }


def handle_tools_list(msg_id):
    tools = [t for t in TOOLS if (t["name"] == "bb_knowledge_search") == (KNOWLEDGE_TOKEN is not None)
             and (t["name"] != "bb_knowledge_status" or KNOWLEDGE_TOKEN is None)]
    logging.info("mcp capability_advertisement mode=%s total=%d",
                 "scoped" if KNOWLEDGE_TOKEN is not None else "operator", len(tools))
    return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tools}}


KNOWLEDGE_TOOLS = frozenset({"bb_knowledge", "bb_knowledge_search", "bb_knowledge_status"})


def handle_tool_call(msg_id, params):
    name = params.get("name", "")
    args = params.get("arguments", {})
    started = time.monotonic()
    knowledge_call = isinstance(name, str) and name in KNOWLEDGE_TOOLS

    try:
        result = dispatch(name, args)
    except Exception as error:
        result = {"error": "Knowledge request failed"} if knowledge_call else {"error": str(error)}

    response = {"content": [{"type": "text", "text": json.dumps(result, indent=2)}]}
    if knowledge_call:
        failed = isinstance(result, dict) and "error" in result
        if failed:
            code = result.get("status_code")
            if code is not None or result.get("error_code") == "transport_error":
                message = {400: "Invalid knowledge request", 401: "Knowledge authentication required",
                           403: "Knowledge scope unavailable", 404: "Approved knowledge is unavailable"}.get(
                               code if type(code) is int else None, "Knowledge service unavailable")
                method_outcome_unknown = result.get("outcome_unknown") is True
                result = {"error": message, **({"status_code": code} if type(code) is int else {})}
                if method_outcome_unknown:
                    result["outcome_unknown"] = True
            elif result["error"] not in (
                "Tool unavailable to scoped clients", "Configure a scoped knowledge credential",
                "Neutral reference lookup requires a local portal origin", "Scoped knowledge requires a local portal origin",
                "Provide a question of up to 240 characters", "Unknown action",
                "No sync status yet; run scripts/knowledge-sync", "Invalid sync status cache",
            ):
                result = {"error": "Knowledge request failed"}
            response["content"][0]["text"] = json.dumps(result)
            response["isError"] = True
        logging.info("knowledge tool=%s outcome=%s duration_ms=%.1f", name,
                     "failed" if failed else "ok", (time.monotonic() - started) * 1000)
    return {"jsonrpc": "2.0", "id": msg_id, "result": response}


def local_knowledge_origin():
    origin = urllib.parse.urlsplit(BASE_URL)
    return (origin.scheme in ("http", "https") and origin.hostname in ("127.0.0.1", "::1", "localhost")
            and not (origin.username or origin.password or origin.query or origin.fragment))


def dispatch(name: str, args: dict) -> Any:
    if KNOWLEDGE_TOKEN is not None and name != "bb_knowledge_search":
        return {"error": "Tool unavailable to scoped clients"}
    if name == "bb_knowledge":
        action, base = args.get("action"), "/knowledge/builder"
        if action == "locate-neutral":
            if not local_knowledge_origin():
                return {"error": "Neutral reference lookup requires a local portal origin"}
            query = args.get("query")
            if not isinstance(query, str) or not 1 <= len(query.strip()) <= 240:
                return {"error": "Provide a question of up to 240 characters"}
            return _req("GET", base + "/neutral-reference?" + urllib.parse.urlencode({"query": query}), headers=HEADERS)
        if action == "search":
            return _req("POST", base + "/search", {k: args[k] for k in ("query", "limit") if k in args})
        if action == "submit":
            return _req("POST", base + "/sources", {"name": args.get("name"), "kind": args.get("kind", "text"),
                                                    "content": args.get("content"), "origin": "mcp", "generate": True})
        if action == "remember":
            return _req("POST", base + "/memory", {"title": args.get("name") or "agent memory", "facts": args.get("facts"), "origin": "mcp"})
        if action == "job":
            return _req("GET", f"{base}/jobs/{int(args.get('job_id', 0))}") if args.get("job_id") else _req("GET", base + "/jobs")
        if action == "context":
            return _req("GET", f"{base}/context/{int(args.get('program_id', 0))}")
        if action == "read":
            return _req("GET", f"{base}/skills/{urllib.parse.quote(str(args.get('name', '')), safe='')}?line={int(args.get('line', 1))}")
        return {"error": "Unknown action"}
    if name == "bb_knowledge_status":
        path = os.environ.get("BB_KNOWLEDGE_SYNC_STATUS") or os.path.expanduser(
            "~/.local/share/bb-huge-knowledge-browser/sync-status.json")
        try:
            with open(path) as handle:
                report = json.load(handle)
            discovery = report["discovery"]
            programs = report.get("programs") or {}
            isolation = report.get("isolation") or {}
            return {
                "checked_at": report["checked_at"],
                "discovery": {
                    "state": discovery["state"],
                    "pending_review": discovery.get("pending_review"),
                    "generation": discovery.get("generation"),
                    "reasons": [reason[:200] for reason in discovery.get("reasons", [])[:5]],
                },
                "programs": {
                    "enabled": programs.get("enabled"),
                    "reported": len(programs.get("programs", {})),
                    "semantic": len(programs.get("semantic", {})),
                    "awaiting_artifact": len(programs.get("awaiting_artifact", [])),
                },
                "isolation": {
                    "ok": isolation.get("ok"),
                    "probes": isolation.get("probes"),
                    "reported_violations": len(isolation.get("violations", [])),
                } if isolation else None,
                "builder": {
                    key: report[key].get("state")
                    for key in ("builder_projection", "builder_retention", "builder_publication")
                    if key in report
                },
            }
        except (OSError, ValueError):
            return {"error": "No sync status yet; run scripts/knowledge-sync"}
        except (AttributeError, KeyError, TypeError):
            return {"error": "Invalid sync status cache"}
    if name == "bb_knowledge_search":
        if not KNOWLEDGE_TOKEN:
            return {"error": "Configure a scoped knowledge credential"}
        if not local_knowledge_origin():
            return {"error": "Scoped knowledge requires a local portal origin"}
        path = "/knowledge/builder-search" if args.get("scope") == "builder" else "/knowledge/search"
        return _req("POST", path, args, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {KNOWLEDGE_TOKEN}",
        })

    if name == "bb_create_finding_path":
        return api_post("/findings", args)

    elif name == "bb_list_findings":
        qs = _qs(args)
        return api_get(f"/findings{'?' + qs if qs else ''}")

    elif name == "bb_get_finding":
        return api_get(f"/findings/{args['id']}")

    elif name == "bb_update_finding_path":
        fid = args.pop("id")
        return api_patch(f"/findings/{fid}", args)

    elif name == "bb_update_status":
        payload = {"status": args["status"]}
        for key in ("resolution_code", "resolution_note", "report_draft_id"):
            if args.get(key) is not None:
                payload[key] = args[key]
        return api_patch(f"/findings/{args['id']}/status", payload)

    elif name == "bb_delete_finding":
        return api_delete(f"/findings/{args['id']}")

    elif name == "bb_get_stats":
        qs = _qs(args)
        return api_get(f"/stats{'?' + qs if qs else ''}")

    elif name == "bb_upload_attachment":
        import base64

        fid = args["id"]
        path = args["file_path"]
        try:
            with open(path, "rb") as f:
                content = base64.b64encode(f.read()).decode()
            return api_post(
                "/artifacts",
                {
                    "finding_id": fid,
                    "filename": os.path.basename(path),
                    "content": content,
                    "metadata": args.get("metadata") or {},
                    "description": args.get("description", ""),
                    "media_type": args.get("media_type"),
                    "source_tool": args.get("source_tool"),
                },
            )
        except Exception as e:
            return {"error": str(e)}

    elif name == "bb_dump_attachments":
        from pathlib import Path

        fid = args["finding_id"]
        finding = api_get(f"/findings/{fid}")
        if "error" in finding:
            return finding

        program_id = finding.get("program_id")
        program = api_get(f"/programs/{program_id}")
        workspace_slug = program.get("workspace_slug", f"program-{program_id}")

        base_dir = Path(args.get("output_dir") or f"programs/{workspace_slug}/findings")
        base_dir.mkdir(parents=True, exist_ok=True)

        written_files = []
        for artifact in finding.get("artifacts", []):
            fname = artifact.get("filename", "")
            content = artifact.get("content", "")
            if not fname or not content:
                continue
            import base64 as b64
            try:
                media_path = base_dir / fname
                media_path.write_bytes(b64.b64decode(content))
                written_files.append(str(media_path))
            except Exception as e:
                written_files.append(f"{fname}: download-error: {e}")

        return {
            "finding_id": fid,
            "workspace": str(base_dir),
            "files_written": written_files,
        }

    elif name == "bb_search_similar":
        qs = _qs(args)
        return api_get(f"/findings/similar{'?' + qs if qs else ''}")

    elif name == "bb_add_note":
        fid = args.pop("id")
        return api_post(f"/findings/{fid}/notes", args)

    elif name == "bb_bulk_update_status":
        return api_patch("/findings/bulk/status", args)

    elif name == "bb_notify":
        return api_post("/notify", args)

    elif name == "bb_ask_operator":
        return api_post("/inbox", args)

    elif name == "bb_list_inbox":
        qs = _qs(args)
        return api_get(f"/inbox{'?' + qs if qs else ''}")

    elif name == "bb_get_inbox_message":
        return api_get(f"/inbox/{args['id']}")

    elif name == "bb_wait_for_operator":
        timeout = max(0, min(int(args.get("timeout_seconds", 45)), 55))
        interval = max(1.0, min(float(args.get("poll_interval_seconds", 2)), 10.0))
        deadline = time.monotonic() + timeout
        while True:
            message = api_get(f"/inbox/{args['id']}")
            if not isinstance(message, dict) or message.get("error"):
                return message
            if message.get("status") in {"answered", "dismissed"}:
                return message
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {**message, "wait_timed_out": True, "waited_seconds": timeout}
            time.sleep(min(interval, remaining))

    elif name == "bb_get_config":
        return api_get("/config")

    elif name == "bb_batch_add_assets":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/assets/batch", args)

    elif name == "bb_list_credentials":
        return api_get(f"/programs/{args['program_id']}/credentials")

    elif name == "bb_add_credential":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/credentials", args)

    elif name == "bb_delete_credential":
        return api_delete(f"/credentials/{args['id']}")

    elif name == "bb_provision_identity":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/identities/provision", args)

    elif name == "bb_add_identity":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/identities", args)

    elif name == "bb_list_identities":
        qs = _qs({"include_secret": "1" if args.get("include_secret") else None})
        return api_get(f"/programs/{args['program_id']}/identities{'?' + qs if qs else ''}")

    elif name == "bb_get_identity":
        return api_get(f"/identities/{args['id']}")

    elif name == "bb_read_inbox":
        qs = _qs({"match": args.get("match"), "extract": "1" if args.get("extract") else None})
        return api_get(f"/identities/{args['id']}/inbox{'?' + qs if qs else ''}")

    elif name == "bb_update_identity":
        iid = args.pop("id")
        return api_patch(f"/identities/{iid}", args)

    elif name == "bb_delete_identity":
        return api_delete(f"/identities/{args['id']}")

    elif name == "bb_list_alerts":
        return api_get(f"/programs/{args['program_id']}/alerts")

    elif name == "bb_add_alert":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/alerts", args)

    elif name == "bb_update_alert":
        rid = args.pop("id")
        return api_patch(f"/alerts/{rid}", args)

    elif name == "bb_delete_alert":
        return api_delete(f"/alerts/{args['id']}")

    elif name == "bb_list_drafts":
        return api_get(f"/findings/{args['finding_id']}/drafts")

    elif name == "bb_create_draft":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/drafts", args)

    elif name == "bb_get_draft":
        return api_get(f"/findings/{args['finding_id']}/drafts/{args['version']}")

    elif name == "bb_session_resume":
        return api_get(f"/programs/{args['program_id']}/diff?since={args['since']}")

    elif name == "bb_get_scope_history":
        return api_get(f"/programs/{args['program_id']}/assets/history")

    elif name == "bb_bump_asset_version":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/assets/version-bump", args)

    elif name == "bb_create_program":
        return api_post("/programs", args)

    elif name == "bb_list_programs":
        return api_get("/programs")

    elif name == "bb_add_recon":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/recon", args)

    elif name == "bb_get_context":
        return api_get(f"/programs/{args['program_id']}/context")

    elif name == "bb_save_context":
        pid = args.pop("program_id")
        return api_put(f"/programs/{pid}/context", {"data": args["data"]})

    elif name == "bb_get_program_brief":
        return api_get(f"/programs/{args['program_id']}/brief")

    elif name == "bb_sync_workspace":
        return api_post(f"/programs/{args['program_id']}/workspace/sync", {})

    elif name == "bb_log_observation":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/observations", args)

    elif name == "bb_log_hypothesis":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/hypotheses", args)

    elif name == "bb_attach_http_pair":
        import base64

        lines = [f"{args.get('request_method') or 'GET'} {args.get('request_url') or '/'} HTTP/1.1"]
        for key, value in (args.get("request_headers") or {}).items():
            lines.append(f"{key}: {value}")
        if args.get("request_body_text"):
            lines += ["", args["request_body_text"]]
        if args.get("response_status") or args.get("response_headers") or args.get("response_body_text"):
            lines += ["", "### Response", f"HTTP/1.1 {args.get('response_status') or ''}".rstrip()]
            for key, value in (args.get("response_headers") or {}).items():
                lines.append(f"{key}: {value}")
            if args.get("response_body_text"):
                lines += ["", args["response_body_text"]]
        for label, key in (("Account", "account_label"), ("Auth", "auth_type"), ("Occurred at", "occurred_at")):
            if args.get(key):
                lines += ["", f"{label}: {args[key]}"]
        content = "\n".join(lines) + "\n"

        payload = {
            "filename": f"{(args.get('title') or 'http-pair').strip() or 'http-pair'}.http",
            "content": base64.b64encode(content.encode()).decode(),
            "media_type": "message/http",
            "description": args.get("summary") or args.get("title") or "",
            "source_tool": args.get("source_tool"),
        }
        for key in ("program_id", "finding_id", "hypothesis_id", "observation_id"):
            if args.get(key):
                payload[key] = args[key]
        return api_post("/artifacts", payload)

    elif name == "bb_check_existing_work":
        return api_post("/similarity/check", args)

    elif name == "bb_promote_observation":
        oid = args.pop("id")
        return api_post(f"/observations/{oid}/promote", args)

    elif name == "bb_run_evaluation":
        return api_post("/evaluations/run", args)

    elif name == "bb_record_test_run":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/test-runs", args)

    elif name == "bb_get_evaluation_manifest":
        return api_get("/evaluation/manifest")

    elif name == "bb_evaluate_vulnerability":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/evaluate", args)

    elif name == "bb_transition_vulnerability":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/transition", args)

    elif name == "bb_record_remediation":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/remediations", args)

    elif name == "bb_record_retest":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/retests", args)

    elif name == "bb_get_executive_report":
        return api_get(f"/programs/{args['program_id']}/executive-report")

    elif name == "bb_record_platform_outcome":
        fid = args.pop("finding_id")
        return api_post(f"/findings/{fid}/platform-outcome", args)

    elif name == "bb_get_evaluation":
        return api_get(f"/evaluations/{args['id']}")

    elif name == "bb_list_evaluations":
        return api_get(f"/evaluations?{_qs(args)}")

    elif name == "bb_list_assets":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/assets{'?' + qs if qs else ''}")

    elif name == "bb_add_asset":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/assets", args)

    elif name == "bb_update_asset":
        aid = args.pop("id")
        return api_patch(f"/assets/{aid}", args)

    elif name == "bb_delete_asset":
        return api_delete(f"/assets/{args['id']}")

    elif name == "bb_list_endpoints":
        aid = args.pop("asset_id")
        qs = _qs(args)
        return api_get(f"/assets/{aid}/endpoints{'?' + qs if qs else ''}")

    elif name == "bb_add_endpoint":
        aid = args.pop("asset_id")
        return api_post(f"/assets/{aid}/endpoints", args)

    elif name == "bb_update_endpoint":
        eid = args.pop("id")
        return api_patch(f"/endpoints/{eid}", args)

    elif name == "bb_delete_endpoint":
        return api_delete(f"/endpoints/{args['id']}")

    elif name == "bb_list_coverage":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/coverage{'?' + qs if qs else ''}")

    elif name == "bb_add_coverage":
        eid = args.pop("endpoint_id")
        return api_post(f"/endpoints/{eid}/coverage", args)

    elif name == "bb_update_coverage":
        cid = args.pop("id")
        return api_patch(f"/coverage/{cid}", args)

    elif name == "bb_update_program":
        pid = args.pop("id")
        return api_patch(f"/programs/{pid}", args)

    elif name == "bb_delete_program":
        return api_delete(f"/programs/{args['id']}")

    elif name == "bb_update_observation":
        oid = args.pop("id")
        return api_patch(f"/observations/{oid}", args)

    elif name == "bb_delete_observation":
        return api_delete(f"/observations/{args['id']}")

    elif name == "bb_update_hypothesis":
        hid = args.pop("id")
        return api_patch(f"/hypotheses/{hid}", args)

    elif name == "bb_delete_hypothesis":
        return api_delete(f"/hypotheses/{args['id']}")

    elif name == "bb_delete_recon":
        return api_delete(f"/recon/{args['id']}")

    elif name == "bb_delete_note":
        return api_delete(f"/notes/{args['id']}")

    elif name == "bb_get_next_work_item":
        qs = _qs(args)
        return api_get(f"/work-queue/next{'?' + qs if qs else ''}")

    elif name == "bb_claim_work_item":
        return api_post("/work-queue/claim", args)

    elif name == "bb_release_work_item":
        return api_post("/work-queue/release", args)

    elif name == "bb_save_session":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/sessions", args)

    elif name == "bb_get_session":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/sessions/active{'?' + qs if qs else ''}")

    elif name == "bb_list_sessions":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/sessions{'?' + qs if qs else ''}")

    elif name == "bb_update_session":
        sid = args.pop("id")
        return api_patch(f"/sessions/{sid}", args)

    elif name == "bb_delete_session":
        return api_delete(f"/sessions/{args['id']}")

    elif name == "bb_batch_add_recon":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/recon/batch", args)

    elif name == "bb_start_pipeline":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/pipelines/start", args)

    elif name == "bb_get_recon_dossier":
        params = {"live": "1"} if args.get("live") else {}
        if args.get("flag"):
            params["flag"] = args["flag"]
        from urllib.parse import urlencode
        return api_get(f"/programs/{args['program_id']}/recon/dossier" + (f"?{urlencode(params)}" if params else ""))

    elif name == "bb_resume_pipeline":
        pid = args.pop("program_id")
        run_id = args.pop("run_id")
        return api_post(f"/programs/{pid}/pipelines/{run_id}/resume", args)

    elif name == "bb_get_pipeline":
        return api_get(f"/programs/{args['program_id']}/pipelines/{args['run_id']}")

    elif name == "bb_sync_pipeline":
        pid = args.pop("program_id")
        run_id = args.pop("run_id")
        return api_post(f"/programs/{pid}/pipelines/{run_id}/sync", args)

    elif name == "bb_control_pipeline":
        pid = args.pop("program_id")
        run_id = args.pop("run_id")
        action = args.pop("action")
        return api_post(f"/programs/{pid}/pipelines/{run_id}/{action}", args)

    elif name == "bb_batch_add_endpoints":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/endpoints/batch", args)

    elif name == "bb_search_endpoints":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/endpoints/search{'?' + qs if qs else ''}")

    elif name == "bb_get_recon_summary":
        return api_get(f"/programs/{args['program_id']}/recon/summary")

    elif name == "bb_graph_query":
        pid = args.pop("program_id")
        if args.pop("rebuild", False):
            api_post(f"/programs/{pid}/graph/rebuild", {})
        if args.get("mode") == "chains":
            args.setdefault("fmt", "compact")  # token-lean text by default for agents; fmt=full opts into the JSON
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph{'?' + qs if qs else ''}")

    elif name == "bb_graph_record_learning":
        pid = args.pop("program_id")
        args["actor_type"] = "agent"
        return api_post(f"/programs/{pid}/graph/events", args)

    elif name == "bb_graph_learning_context":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph/learning{'?' + qs if qs else ''}")

    elif name == "bb_graph_source_records":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph/source-records?{qs}")

    elif name == "bb_graph_review_queue":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph/review-queue{'?' + qs if qs else ''}")

    elif name == "bb_graph_unlinked_nodes":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph/unlinked-nodes{'?' + qs if qs else ''}")

    elif name == "bb_graph_contradictions":
        pid = args.pop("program_id")
        qs = _qs(args)
        return api_get(f"/programs/{pid}/graph/contradictions{'?' + qs if qs else ''}")

    elif name == "bb_recon_cve_lookup":
        pid = args.pop("program_id")
        return api_post(f"/programs/{pid}/recon/cve-lookup", args)

    elif name == "bb_create_webhook":
        pid = args["program_id"]
        return api_post(f"/programs/{pid}/webhooks", {
            "label": args.get("label", ""),
            "purpose": args.get("purpose", "general"),
            "finding_id": args.get("finding_id"),
            "created_by": args["created_by"],
        })

    elif name == "bb_list_webhooks":
        return api_get(f"/programs/{args['program_id']}/webhooks")

    elif name == "bb_refresh_webhook":
        pid = args["program_id"]
        wid = args["webhook_id"]
        return api_post(f"/programs/{pid}/webhooks/{wid}/refresh", {})

    elif name == "bb_list_webhook_callbacks":
        pid = args["program_id"]
        wid = args["webhook_id"]
        return api_get(f"/programs/{pid}/webhooks/{wid}/callbacks")

    elif name == "bb_get_webhook_callback":
        pid = args["program_id"]
        wid = args["webhook_id"]
        cid = args["callback_id"]
        return api_get(f"/programs/{pid}/webhooks/{wid}/callbacks/{cid}")

    elif name == "bb_generate_oob_payloads":
        pid = args["program_id"]
        return api_post(f"/programs/{pid}/webhooks/generate", {
            "webhook_token": args["webhook_token"],
            "kind": args["kind"],
            "identifier": args.get("identifier"),
        })

    elif name == "bb_rate_report":
        fid = args["finding_id"]
        return api_post(f"/findings/{fid}/ratings", {
            "stars": args["stars"],
            "reason": args["reason"],
            "tags": args.get("tags", []),
            "section_ratings": args.get("section_ratings", {}),
            "author": args.get("author", "operator"),
        })

    elif name == "bb_get_report_feedback_guidance":
        qs = urllib.parse.urlencode({k: v for k, v in [
            ("bug_class", args.get("bug_class")),
            ("platform", args.get("platform")),
        ] if v})
        return api_get(f"/reports/guidance{('?' + qs) if qs else ''}")

    elif name == "bb_list_rated_reports":
        qs = urllib.parse.urlencode({k: v for k, v in [
            ("ranking", args.get("ranking", "top")),
            ("bug_class", args.get("bug_class")),
            ("platform", args.get("platform")),
            ("limit", args.get("limit", 10)),
        ] if v is not None})
        return api_get(f"/reports/ratings{('?' + qs) if qs else ''}")

    elif name == "bb_get_report_exemplar":
        fid = args["finding_id"]
        return api_get(f"/reports/exemplars/{fid}")

    elif name == "bb_publish_exemplar_blueprint":
        fid = args["finding_id"]
        return api_post(f"/findings/{fid}/publish-exemplar", {})

    else:
        return {"error": f"Unknown tool: {name}"}


# ── stdio loop ────────────────────────────────────────────────────────────────


_STDOUT_LOCK = threading.Lock()


def _send(obj: dict) -> None:
    """Write a single JSON-RPC response to stdout, always line-buffered."""
    with _STDOUT_LOCK:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()



def configure_knowledge_client():
    global KNOWLEDGE_TOKEN, BASE_URL
    parser = argparse.ArgumentParser(description="BB-HUGE MCP server")
    parser.add_argument("--knowledge-token-file", help="Read a scoped token from a private file")
    parser.add_argument("--portal-url", help="Local portal origin for a scoped client")
    args = parser.parse_args()
    if args.knowledge_token_file:
        try:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(args.knowledge_token_file, flags), "rb") as handle:
                metadata = os.fstat(handle.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                    raise ValueError
                raw = handle.read(258)
            token = raw.decode("ascii").strip()
            if len(raw) > 257 or not 1 <= len(token) <= 256 or any(not 33 <= ord(char) <= 126 for char in token):
                raise ValueError
            KNOWLEDGE_TOKEN = token
        except (OSError, ValueError):
            parser.error("provide a readable private file containing one scoped knowledge token")
    if args.portal_url:
        if not KNOWLEDGE_TOKEN:
            parser.error("--portal-url requires a scoped knowledge credential")
        BASE_URL = args.portal_url.rstrip("/")


def main():
    configure_knowledge_client()
    # Route stderr to the log file so Flask/urllib noise never hits the JSON-RPC pipe.
    sys.stderr = open(_LOG_FILE, "a", buffering=1)
    # Use binary stdin so we never hit codec/buffering issues on Windows either
    stdin = sys.stdin.buffer
    # Bound both in-flight calls and queued work; a wait tool must not monopolize stdio.
    executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="mcp-tool")
    slots = threading.BoundedSemaphore(12)

    def call_tool(mid, params):
        try:
            _send(handle_tool_call(mid, params))
        except Exception:
            logging.exception("tool dispatch failed id=%s", mid)
            _send({"jsonrpc": "2.0", "id": mid,
                   "error": {"code": -32603, "message": "Tool dispatch failed"}})
        finally:
            slots.release()

    while True:
        try:
            raw = stdin.readline()
        except Exception as e:
            logging.error("stdin read error: %s", e)
            break

        if not raw:  # EOF — client closed the pipe
            break

        line = raw.strip()
        if not line:
            continue

        try:
            msg = json.loads(line)
            method = msg.get("method", "")
            mid = msg.get("id")
            logging.debug("→ %s id=%s", method, mid)

            if method == "initialize":
                _send(handle_initialize(mid, msg.get("params", {})))
            elif method == "tools/list":
                _send(handle_tools_list(mid))
            elif method == "tools/call":
                if slots.acquire(blocking=False):
                    executor.submit(call_tool, mid, msg.get("params", {}))
                else:
                    _send({"jsonrpc": "2.0", "id": mid,
                           "error": {"code": -32000, "message": "MCP busy; retry after an active call completes"}})
            elif method == "ping":
                _send({"jsonrpc": "2.0", "id": mid, "result": {}})
            elif method in ("notifications/initialized", "notifications/cancelled"):
                pass  # fire-and-forget, no response needed
            elif mid is not None:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": mid,
                        "error": {
                            "code": -32601,
                            "message": f"Method not found: {method}",
                        },
                    }
                )

        except json.JSONDecodeError as e:
            logging.warning("bad JSON: %s | raw: %s", e, raw[:120])
        except Exception as e:
            logging.exception("unhandled error")
            try:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32603, "message": str(e)},
                    }
                )
            except Exception:
                pass

    executor.shutdown(wait=True)


if __name__ == "__main__":
    main()
