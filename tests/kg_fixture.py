"""Shared acme-demo seed for the hunt-graph tests (one place, so every slice builds on the same data)."""

import json
from types import SimpleNamespace

from app import db
from app.models import Artifact, Asset, Endpoint, Identity

API_HOST = "api.acme-demo.test"
ACCOUNT_HOST = "account.acme-demo.test"


def seed_acme_demo(program) -> SimpleNamespace:
    """Insert the base acme-demo rows for `program` and return handles to them.

    Rows: assets `api.acme-demo.test` and `account.acme-demo.test`; endpoint `GET /v2/profile/lookup`
    on the api asset and `POST /api/account/recover/confirm` on the account asset; identity `attacker`
    (no login_url, no session, so it starts unlinked). Commits. Later slices add pairs/hypotheses on top.
    """
    api = Asset(program_id=program.id, kind="subdomain", identifier=API_HOST)
    account = Asset(program_id=program.id, kind="subdomain", identifier=ACCOUNT_HOST)
    db.session.add_all([api, account])
    db.session.flush()
    lookup = Endpoint(asset_id=api.id, method="GET", path="/v2/profile/lookup")
    confirm = Endpoint(asset_id=account.id, method="POST", path="/api/account/recover/confirm")
    attacker = Identity(program_id=program.id, label="attacker")
    db.session.add_all([lookup, confirm, attacker])
    db.session.commit()
    return SimpleNamespace(api=api, account=account, lookup=lookup, confirm=confirm, attacker=attacker)


# ── HTTP-pair artifacts (S4) ─────────────────────────────────────────────────
ACME_UUID = "3f2b8c1e-9d4a-4e6b-8f10-2a7c5d9e0b14"
OTP_CODE = "000000"
BEARER = "Bearer eyJhbGciOi.PAYLOADxyz123.SIGNATURExyz987"


def pair_text(**args) -> str:
    """The exact text `bb_attach_http_pair` would store for `args`.

    Calls the real MCP dispatcher with `api_post` swapped for an echo, then decodes the base64 `content`
    it would upload. Why not re-implement the layout here: the parser is written against that code, so a
    fixture that copied it could drift and make the parser tests pass against a layout nobody produces.
    """
    import base64
    from unittest import mock

    import mcp_server

    with mock.patch.object(mcp_server, "api_post", lambda path, payload: payload):
        payload = mcp_server.dispatch("bb_attach_http_pair", {"program_id": 1, **args})
    return base64.b64decode(payload["content"]).decode()


def add_pair_artifact(program, text: str, name: str = "pair") -> Artifact:
    """Write `text` under the app's UPLOAD_FOLDER and register it as a `message/http` Artifact; commits.

    Mirrors `POST /artifacts`: random stored filename, absolute `path`, sha256 of the bytes.
    """
    import hashlib
    import os
    import uuid

    from flask import current_app

    stored = f"{uuid.uuid4().hex}.http"
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    with open(path, "wb") as handle:
        handle.write(text.encode())
    artifact = Artifact(program_id=program.id, filename=stored, original_name=f"{name}.http", path=path,
                        media_type="message/http", sha256=hashlib.sha256(text.encode()).hexdigest())
    db.session.add(artifact)
    db.session.commit()
    return artifact


def lookup_pair(**over) -> str:
    """Pair text for the acme lookup call: anonymous GET ?username=alice -> 200 {username, uuid, display_name}."""
    args = {"request_method": "GET", "request_url": f"https://{API_HOST}/v2/profile/lookup?username=alice",
            "request_headers": {"Accept": "application/json"}, "response_status": 200,
            "response_headers": {"Content-Type": "application/json"},
            "response_body_text": json.dumps({"username": "alice", "uuid": ACME_UUID, "display_name": "Alice"}),
            "account_label": "attacker", "occurred_at": "2026-11-01T10:00:00Z"}
    args.update(over)
    return pair_text(**args)


def confirm_pair(**over) -> str:
    """Pair text for the acme confirm call: POST JSON {uuid, code, new_password} -> 400 that echoes the uuid."""
    args = {"request_method": "POST", "request_url": f"https://{ACCOUNT_HOST}/api/account/recover/confirm",
            "request_headers": {"Content-Type": "application/json"},
            "request_body_text": json.dumps({"uuid": ACME_UUID, "code": OTP_CODE, "new_password": "Hunter2!Hunter2"}),
            "response_status": 400, "response_headers": {"Content-Type": "application/json"},
            "response_body_text": json.dumps({"error": "invalid_code", "uuid": ACME_UUID}),
            "occurred_at": "2026-11-01T10:05:00Z"}
    args.update(over)
    return pair_text(**args)


def seed_acme_pairs(program) -> SimpleNamespace:
    """Attach the two acme-demo pair artifacts (A1 lookup, A2 confirm); call after `seed_acme_demo`."""
    return SimpleNamespace(a1=add_pair_artifact(program, lookup_pair(), "lookup"),
                           a2=add_pair_artifact(program, confirm_pair(), "confirm"))
