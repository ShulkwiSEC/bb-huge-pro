from datetime import datetime, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import db
from ..models import (
    INBOX_KINDS,
    INBOX_PRIORITIES,
    INBOX_STATUSES,
    InboxMessage,
    Program,
    WebhookConfig,
)
from .auth import login_required
from ..ui_fragments import requested_fragment, fragment_response

inbox_bp = Blueprint("inbox", __name__)


@inbox_bp.get("/inbox")
@login_required
def index():
    fragment = requested_fragment({"inbox"})
    filters = {
        "program_id": request.args.get("program_id", type=int),
        "agent": request.args.get("agent", "").strip(),
        "status": request.args.get("status", "pending").strip(),
        "kind": request.args.get("kind", "").strip(),
        "priority": request.args.get("priority", "").strip(),
    }
    query = InboxMessage.query
    for field, value in filters.items():
        if value not in (None, ""):
            query = query.filter(getattr(InboxMessage, field) == value)
    messages = query.order_by(InboxMessage.created_at.desc()).all()
    if fragment:
        return fragment_response("inbox/_messages.html", messages=messages, filters=filters,
            metadata={"pending_inbox": InboxMessage.query.filter_by(status="pending").count()})
    agents = [row[0] for row in db.session.query(InboxMessage.agent).distinct().order_by(InboxMessage.agent)]
    return render_template(
        "inbox/index.html",
        messages=messages,
        programs=Program.query.order_by(Program.name).all(),
        agents=agents,
        filters=filters,
        kinds=INBOX_KINDS,
        statuses=INBOX_STATUSES,
        priorities=INBOX_PRIORITIES,
    )


@inbox_bp.post("/inbox/<message_id>/answer")
@login_required
def answer(message_id):
    item = InboxMessage.query.get_or_404(message_id)
    answer_text = request.form.get("answer", "").strip()
    if item.status != "pending" or not answer_text:
        flash("That message cannot be answered.", "error")
    else:
        item.status = "answered"
        item.answer = answer_text
        item.answered_at = datetime.now(timezone.utc)
        db.session.commit()
        flash("Reply saved for the agent.", "success")
    return redirect(request.form.get("next") or url_for("inbox.index"))


@inbox_bp.post("/inbox/<message_id>/dismiss")
@login_required
def dismiss(message_id):
    item = InboxMessage.query.get_or_404(message_id)
    if item.status == "pending":
        item.status = "dismissed"
        item.answered_at = datetime.now(timezone.utc)
        db.session.commit()
        flash("Message dismissed.", "info")
    return redirect(request.form.get("next") or url_for("inbox.index"))


@inbox_bp.route("/inbox/settings", methods=["GET", "POST"])
@login_required
def settings():
    webhooks = WebhookConfig.query.filter_by(wtype="discord").order_by(WebhookConfig.name).all()
    if request.method == "POST":
        enabled_ids = {int(value) for value in request.form.getlist("webhook_ids") if value.isdigit()}
        for webhook in webhooks:
            events = set(webhook.events)
            if webhook.id in enabled_ids:
                events.add("inbox.created")
            else:
                events.discard("inbox.created")
            webhook.events = sorted(events)
        db.session.commit()
        flash("Inbox Discord routing updated.", "success")
        return redirect(url_for("inbox.settings"))
    return render_template("inbox/settings.html", webhooks=webhooks)
