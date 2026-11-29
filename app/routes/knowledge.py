"""Opt-in knowledge endpoints for operator sessions and scoped bearer clients."""

import json
from pathlib import Path

from flask import Blueprint, abort, current_app, jsonify, render_template, request, session
from sqlalchemy import select

from .. import db
from ..models import Program

from ..services import knowledge

bp = Blueprint("knowledge", __name__)


@bp.before_request
def enabled():
    if not current_app.config.get("KNOWLEDGE_ENABLED"):
        abort(404)


@bp.after_request
def prohibit_caching(response):
    response.cache_control.no_store = True
    response.vary.add("Authorization")
    return response


def scope_for_request(requested):
    auth = request.headers.get("Authorization")
    if auth is not None:
        if not auth.startswith("Bearer "):
            raise PermissionError
        allowed = knowledge.grants(auth[7:])
        if requested and requested != str(allowed):
            raise PermissionError
        if allowed != "shared" and db.session.scalar(
            select(Program.id).where(Program.id == allowed)
        ) is None:
            raise PermissionError
        return allowed
    if not session.get("authenticated"):
        raise PermissionError
    if not requested or requested == "shared":
        return "shared"
    scope = int(requested)
    if scope < 1:
        raise ValueError("Invalid program scope")
    return scope


def search(query, requested, limit, as_of):
    scope = scope_for_request(requested)
    result = knowledge.search(scope, query, int(limit), as_of)
    if scope_for_request(requested) != scope:
        raise PermissionError
    return result


@bp.post("/api/v1/knowledge/search")
def api_search():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Provide a JSON request"), 400
    query = payload.get("query")
    if not isinstance(query, str):
        return jsonify(error="Provide a query"), 400
    try:
        scope = payload.get("scope")
        result = search(query, str(scope) if scope is not None else None,
                        payload.get("limit", 10), payload.get("as_of"))
        if payload.get("format") == "graphify":
            result = knowledge.graphify_view(result)
        return jsonify(result)
    except PermissionError:
        return jsonify(error="Scope unavailable"), 403
    except (ValueError, OverflowError, TypeError, AttributeError):
        return jsonify(error="Invalid search parameters"), 400


@bp.get("/api/v1/knowledge/shared/<document>/<revision>")
def citation(document, revision):
    try:
        scope = scope_for_request(None)
        row = knowledge.shared_citation(document, revision, request.args.get("locator", "L1"))
        if scope_for_request(None) != scope:
            raise PermissionError
    except PermissionError:
        abort(403)
    if not row:
        abort(404)
    return jsonify(row)


@bp.get("/api/v1/knowledge/evidence/<edge_id>")
def private_citation(edge_id):
    try:
        scope = scope_for_request(request.args.get("scope"))
        locator = request.args.get("locator", "")
        revision = request.args.get("revision")
        row = knowledge.private_citation(scope, edge_id, locator, revision)
        if scope_for_request(request.args.get("scope")) != scope:
            raise PermissionError
    except PermissionError:
        abort(403)
    except ValueError:
        abort(400)
    if not row:
        abort(404)
    return jsonify(row)


def sync_status():
    """Cached freshness written by scripts/knowledge-sync; absent or unreadable simply hides the card."""
    path = current_app.config.get("KNOWLEDGE_SYNC_STATUS")
    try:
        data = json.loads(Path(path).read_text()) if path else None
        d = data["discovery"]
        maps = []
        for slug, m in sorted((data.get("programs") or {}).get("semantic", {}).items())[:10]:
            order = ("Subdomain", "Domain", "Endpoint", "Parameter", "Technology", "Service", "IP", "Vulnerability",
                     "Observation", "Finding", "EvidenceSource")
            life = ((data.get("programs") or {}).get("lifecycle") or {}).get(slug, {})
            maps.append({"slug": slug, "lifecycle": life, "quality": m.get("quality", {}), "layers": m.get("layers", {}), "generation": str(m.get("generation", ""))[:12],
                         "classes": [(c, m["classes"][c]) for c in order if c in m.get("classes", {})],
                         "tops": [(k, v[:3]) for k, v in m.get("tops", {}).items() if v][:6]})
        return {"checked_at": data["checked_at"], "state": d["state"], "reasons": d["reasons"][:5],
                "pending_review": d["pending_review"], "generation": (d.get("generation") or "")[:12], "maps": maps,
                "isolation": data.get("isolation"),
                "awaiting": (data.get("programs") or {}).get("awaiting_artifact") or []}
    except (OSError, ValueError, KeyError, TypeError):
        return None


@bp.route("/knowledge", methods=["GET", "POST"])
def portal():
    if not session.get("authenticated"):
        abort(403)
    result, error = None, None
    query = request.form.get("query", "")
    scope = request.form.get("scope", "shared")
    if request.method == "POST":
        try:
            result = search(query, scope, 10, request.form.get("as_of"))
        except (PermissionError, ValueError):
            error = "Search parameters or scope unavailable."
    return render_template("knowledge.html", result=result, error=error, query=query, scope=scope,
                           sync=sync_status(), browser_url=current_app.config.get("KNOWLEDGE_BROWSER_URL"))
