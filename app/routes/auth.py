import uuid
from urllib.parse import urlparse

from flask import jsonify, Blueprint, render_template, request, redirect, url_for, session, current_app

auth_bp = Blueprint("auth", __name__)


def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("authenticated"):
            if request.headers.get("X-BB-Fragment") or request.headers.get("X-BB-Action"):
                return jsonify({"error": "Your session expired. Sign in to continue."}), 401
            return redirect(url_for("auth.login", next=request.url))
        return f(*args, **kwargs)
    return decorated


def human_actor():
    """Return a server-owned identifier for this authenticated browser session."""
    actor = session.get("hunt_actor")
    if not actor:
        actor = f"human-session-{uuid.uuid4().hex[:16]}"
        session["hunt_actor"] = actor
    return actor


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        return redirect(url_for("findings.dashboard"))

    error = None
    if request.method == "POST":
        key = request.form.get("dev_key", "").strip()
        if key == current_app.config["DEV_KEY"]:
            session.permanent = True
            session["authenticated"] = True
            human_actor()
            next_url = _safe_next_url(request.args.get("next")) or url_for("findings.dashboard")
            return redirect(next_url)
        error = "Invalid key. Try again."

    return render_template("auth/login.html", error=error)


@auth_bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


def _safe_next_url(next_url):
    if not next_url:
        return None
    parsed = urlparse(next_url)
    if parsed.scheme or parsed.netloc:
        return None
    if not next_url.startswith("/"):
        return None
    return next_url
