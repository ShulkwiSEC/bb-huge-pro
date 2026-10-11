from flask import current_app
import json
import threading
import urllib.request
import urllib.error
from types import SimpleNamespace
from datetime import datetime, timezone


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in current_app.config["ALLOWED_EXTENSIONS"]
    )


# ── Webhook helpers ───────────────────────────────────────────────────────────

def send_webhook(webhook, event: str, payload: dict) -> tuple[bool, str]:
    """
    Send a notification to a single WebhookConfig.
    Returns (success: bool, message: str).
    """
    try:
        if webhook.wtype == "discord":
            return _send_discord(webhook.url_or_token, event, payload)
        elif webhook.wtype == "telegram":
            return _send_telegram(webhook.url_or_token, webhook.chat_id, event, payload)
        else:
            return False, f"Unknown webhook type: {webhook.wtype}"
    except Exception as e:
        return False, str(e)


def notify_event(event: str, payload: dict):
    """
    Fire all active webhooks that subscribe to this event.
    Called from routes after significant state changes.
    """
    # Import here to avoid circular imports
    from .models import WebhookConfig
    webhooks = WebhookConfig.query.filter_by(active=True).all()
    for w in webhooks:
        if event in w.events or "test" == event:
            send_webhook(w, event, payload)


def notify_event_async(event: str, payload: dict):
    """Best-effort delivery without holding up the request that created an event."""
    from .models import WebhookConfig
    webhooks = [
        SimpleNamespace(wtype=w.wtype, url_or_token=w.url_or_token, chat_id=w.chat_id)
        for w in WebhookConfig.query.filter_by(active=True).all()
        if event in w.events
    ]
    if not webhooks:
        return

    def deliver():
        for webhook in webhooks:
            send_webhook(webhook, event, payload)

    threading.Thread(target=deliver, daemon=True).start()


def notify_finding_created(finding):
    program = finding.program
    victory_message = finding.victory_message.strip() or _finding_summary(finding)

    payload = {
        "title": finding.title,
        "message": victory_message,
        "program": program.name if program else finding.target,
        "platform": finding.platform,
        "severity": finding.severity,
        "status": finding.status,
        "category": finding.field.replace("_", " ").title(),
        "target": finding.target,
        "agent": finding.agent,
        "cwe": finding.cwe,
        "cvss": finding.cvss,
        "finding_id": finding.id,
        "created_at": finding.created_at.isoformat() if finding.created_at else None,
    }
    notify_event_async("finding.created", payload)

    # ── Milestone celebrations ──
    from .models import Finding
    count = Finding.query.filter_by(program_id=finding.program_id).count() if finding.program_id else 0
    if count in (5, 10, 25, 50, 100, 250, 500):
        _send_milestone(finding.program, count, finding)


def notify_finding_confirmed(finding):
    program = finding.program
    notify_event_async("finding.confirmed", {
        "title": finding.title,
        "message": f"Confirmed: {finding.title}",
        "program": program.name if program else finding.target,
        "platform": finding.platform,
        "severity": finding.severity,
        "status": finding.status,
        "category": finding.field.replace("_", " ").title(),
        "target": finding.target,
        "agent": finding.agent,
        "cwe": finding.cwe,
        "cvss": finding.cvss,
        "finding_id": finding.id,
    })


def notify_finding_status_changed(finding, old_status: str):
    program = finding.program
    notify_event_async("finding.status_changed", {
        "title": finding.title,
        "message": f"Status changed: {old_status} → {finding.status}",
        "program": program.name if program else finding.target,
        "platform": finding.platform,
        "severity": finding.severity,
        "status": finding.status,
        "old_status": old_status,
        "category": finding.field.replace("_", " ").title(),
        "target": finding.target,
        "agent": finding.agent,
        "cwe": finding.cwe,
        "cvss": finding.cvss,
        "finding_id": finding.id,
    })


def notify_finding_updated(finding, changes: list[str]):
    program = finding.program
    notify_event_async("finding.updated", {
        "title": finding.title,
        "message": f"Report rewritten — fields updated: {', '.join(changes)}",
        "program": program.name if program else finding.target,
        "platform": finding.platform,
        "severity": finding.severity,
        "status": finding.status,
        "category": finding.field.replace("_", " ").title(),
        "target": finding.target,
        "agent": finding.agent,
        "cwe": finding.cwe,
        "cvss": finding.cvss,
        "finding_id": finding.id,
        "updated_fields": ", ".join(changes),
    })


def _finding_summary(finding):
    if finding.report_path:
        from .workspaces import read_report_content
        content, _error = read_report_content(finding.program, finding.report_path)
        if content:
            text = " ".join(line.strip("# -*\t") for line in content.splitlines() if line.strip())
            if text:
                return text[:700]
    for source in (finding.description, finding.poc):
        text = " ".join(line.strip("# -*\t") for line in source.splitlines() if line.strip())
        if text:
            return text[:700]
    return f"Captured a reproducible {finding.field.replace('_', ' ')} finding against {finding.target}."


def _send_discord(webhook_url: str, event: str, payload: dict) -> tuple[bool, str]:
    # Milestone embeds are pre-built — skip _discord_body
    if "_embed" in payload:
        body = {
            "username": payload.get("_username", "bb-huge"),
            "avatar_url": payload.get("_avatar", "https://cdn-icons-png.flaticon.com/512/2917/2917995.png"),
            "embeds": [payload["_embed"]],
        }
        return _post_json(webhook_url, body)
    return _post_json(webhook_url, _discord_body(event, payload))


def _discord_body(event: str, payload: dict) -> dict:
    """Build a creative, visually rich Discord embed for bb-huge events."""
    if event in ("finding.created", "finding.confirmed", "finding.updated", "finding.status_changed"):
        return _finding_embed(event, payload)
    if event == "inbox.created":
        return _inbox_embed(payload)
    return _generic_embed(event, payload)


# ── Finding embeds ────────────────────────────────────────────────────────────

_SEVERITY_META = {
    "critical": {
        "emoji": "🚨", "label": "CRITICAL", "color": 0xED4245,
        "desc": "Immediate review warranted",
        "author_name": "bb-huge — CRITICAL",
        "avatar": "https://cdn-icons-png.flaticon.com/512/2797/2797387.png",
    },
    "high": {
        "emoji": "🏆", "label": "HIGH", "color": 0xE67E22,
        "desc": "High-impact vulnerability",
        "author_name": "bb-huge — HIGH",
        "avatar": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
    },
    "medium": {
        "emoji": "✅", "label": "MEDIUM", "color": 0xF1C40F,
        "desc": "Solid finding",
        "author_name": "bb-huge — MEDIUM",
        "avatar": "https://cdn-icons-png.flaticon.com/512/7518/7518748.png",
    },
    "low": {
        "emoji": "🛠️", "label": "LOW", "color": 0x3498DB,
        "desc": "Hardening insight",
        "author_name": "bb-huge — LOW",
        "avatar": "https://cdn-icons-png.flaticon.com/512/190/190411.png",
    },
    "informational": {
        "emoji": "🧭", "label": "INFO", "color": 0x57F287,
        "desc": "Recon intelligence",
        "author_name": "bb-huge — INFO",
        "avatar": "https://cdn-icons-png.flaticon.com/512/2658/2658067.png",
    },
}

_STATUS_META = {
    "discovered": {"emoji": "🔍", "label": "DISCOVERED", "color": 0x7C6AFF},
    "debugging":  {"emoji": "🔬", "label": "DEBUGGING", "color": 0xA78BFA},
    "confirmed":  {"emoji": "✅", "label": "CONFIRMED", "color": 0x06D6A0},
    "reported":   {"emoji": "📤", "label": "REPORTED", "color": 0xA78BFA},
    "rewarded":   {"emoji": "💰", "label": "REWARDED", "color": 0x00FFB3},
    "denied":     {"emoji": "❌", "label": "DENIED", "color": 0xFF4D6D},
    "duplicate":  {"emoji": "📋", "label": "DUPLICATE", "color": 0x888888},
    "n/a":        {"emoji": "🚫", "label": "N/A", "color": 0x888888},
}


def _cvss_bar(score):
    """Visual CVSS score bar."""
    if score is None:
        return ""
    try:
        s = float(score)
    except (ValueError, TypeError):
        return ""
    filled = round(s)
    empty = 10 - filled
    bar = "█" * filled + "░" * empty
    return f"`{bar}` **{s:.1f}**/10"


def _severity_inline(sev):
    meta = _SEVERITY_META.get(sev, _SEVERITY_META["medium"])
    return f"{meta['emoji']} **{meta['label']}**"


def _finding_embed(event: str, payload: dict) -> dict:
    severity = payload.get("severity", "medium").lower()
    sev = _SEVERITY_META.get(severity, _SEVERITY_META["medium"])
    status = payload.get("status", "discovered").lower()
    st = _STATUS_META.get(status, _STATUS_META["discovered"])
    message = payload.get("message", "")
    program = payload.get("program", payload.get("target", "Unknown"))
    finding_id = payload.get("finding_id")
    cwe = payload.get("cwe", "")
    cvss = payload.get("cvss")
    category = payload.get("category", "")
    agent = payload.get("agent", "")
    platform = payload.get("platform", "private")
    target = payload.get("target", "")

    # ── Event headline ──
    created_headline = {
        "critical": f"{sev['emoji']} **CRITICAL VICTORY** — {sev['label']}",
        "low": f"{sev['emoji']} **Small win** — {sev['label']}",
        "informational": f"{sev['emoji']} **Signal logged** — {sev['label']}",
    }.get(severity, f"{sev['emoji']} **NEW FINDING** — {sev['label']}")
    event_headlines = {
        "finding.created":      created_headline,
        "finding.confirmed":    f"✅ **CONFIRMED** — {sev['emoji']} {sev['label']}",
        "finding.updated":      "📝 **REPORT REWRITTEN**",
        "finding.status_changed": f"🔄 **STATUS CHANGE** — {st['emoji']} {st['label']}",
    }
    headline = event_headlines.get(event, f"{sev['emoji']} **FINDING**")

    # ── Status badge line ──
    status_line = f"{st['emoji']} `{status.upper()}`"
    if event == "finding.status_changed":
        old = payload.get("old_status", "?")
        status_line = f"~~`{old.upper()}`~~ → {st['emoji']} `{status.upper()}`"

    # ── Description ──
    desc_parts = [headline, ""]
    if message:
        desc_parts.append(message[:800])
    desc = "\n".join(desc_parts)[:4096]

    # ── Fields grid (3 per row) ──
    fields = []

    # Row 1: Severity · Status · Target
    fields.append({"name": "Severity", "value": f"{sev['emoji']} **{severity.upper()}**", "inline": True})
    fields.append({"name": "Status", "value": status_line, "inline": True})
    if target:
        fields.append({"name": "Target", "value": f"`{target}`", "inline": True})

    # Row 2: Category · Agent · finding ID
    if category:
        fields.append({"name": "Category", "value": category, "inline": True})
    if agent:
        fields.append({"name": "Agent", "value": f"`{agent}`", "inline": True})

    # Row 3: CWE · CVSS · ID
    if cwe:
        fields.append({"name": "CWE", "value": f"`{cwe}`", "inline": True})
    if cvss is not None:
        fields.append({"name": "CVSS", "value": _cvss_bar(cvss), "inline": True})
    if finding_id:
        fields.append({"name": "Finding Id", "value": f"`#{finding_id}`", "inline": True})

    # ── Updated fields detail ──
    if event == "finding.updated" and payload.get("updated_fields"):
        fields.append({"name": "📝 Updated", "value": payload["updated_fields"], "inline": False})

    # ── Timestamp ──
    ts = payload.get("created_at") or datetime.now(timezone.utc).isoformat()

    embed = {
        "author": {
            "name": sev["author_name"],
            "icon_url": sev["avatar"],
        },
        "title": f"bb-huge · {program}",
        "description": desc,
        "color": sev["color"],
        "fields": fields,
        "footer": {
            "text": f"{platform} · autonomous security operations",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/2917/2917995.png",
        },
        "timestamp": ts,
    }

    return {"username": sev["author_name"], "avatar_url": sev["avatar"], "embeds": [embed]}


# ── Inbox embeds ──────────────────────────────────────────────────────────────

def _inbox_embed(payload: dict) -> dict:
    title = payload.get("title", "Operator Input Needed")
    message = payload.get("message", "")
    agent = payload.get("agent", "")
    priority = payload.get("priority", "normal")
    kind = payload.get("kind", "question")

    priority_meta = {
        "urgent": {"emoji": "🔥", "color": 0xED4245},
        "high":   {"emoji": "⚡", "color": 0xE67E22},
        "normal": {"emoji": "📩", "color": 0x58A6FF},
    }
    pm = priority_meta.get(priority, priority_meta["normal"])

    kind_emoji = {"question": "❓", "blocker": "🚧", "review": "👁️", "notice": "📋"}.get(kind, "📩")

    fields = []
    if agent:
        fields.append({"name": "From", "value": f"`{agent}`", "inline": True})
    fields.append({"name": "Priority", "value": f"{pm['emoji']} **{priority.upper()}**", "inline": True})
    fields.append({"name": "Type", "value": f"{kind_emoji} `{kind.upper()}`", "inline": True})

    if message:
        fields.append({"name": "━━━━━━━━━━━━━━━━━━━━━━", "value": "\u200b", "inline": False})
        fields.append({"name": "Message", "value": message[:1024], "inline": False})

    embed = {
        "author": {
            "name": "bb-huge — Operator",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
        },
        "title": f"{kind_emoji} {title}",
        "color": pm["color"],
        "fields": fields,
        "footer": {
            "text": "bb-huge · autonomous security operations",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/2917/2917995.png",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "username": "bb-huge — Operator",
        "avatar_url": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
        "embeds": [embed],
    }


# ── Generic/fallback embeds ───────────────────────────────────────────────────

def _generic_embed(event: str, payload: dict) -> dict:
    title = payload.get("title", event)
    message = payload.get("message", "")
    color = _event_color(event)

    embed = {
        "author": {
            "name": f"bb-huge · {event}",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/2917/2917995.png",
        },
        "description": f"**{title}**\n\n{message}"[:4096] if message else f"**{title}**",
        "color": color,
        "fields": [
            {"name": k.replace("_", " ").title(), "value": str(v)[:1024], "inline": True}
            for k, v in payload.items()
            if k not in ("title", "message") and v
        ],
        "footer": {
            "text": "bb-huge · autonomous security operations",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/2917/2917995.png",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    return {"username": "bb-huge", "avatar_url": embed["author"]["icon_url"], "embeds": [embed]}


def _send_telegram(token: str, chat_id: str, event: str, payload: dict) -> tuple[bool, str]:
    if not chat_id:
        return False, "chat_id is required for Telegram"

    title   = payload.get("title", event)
    message = payload.get("message", "")
    lines   = [f"🔔 *bb-huge · {event}*", f"*{title}*"]
    if message:
        lines.append(message)
    for k, v in payload.items():
        if k not in ("title", "message") and v:
            lines.append(f"• *{k}*: {v}")

    body = {
        "chat_id":    chat_id,
        "text":       "\n".join(lines),
        "parse_mode": "Markdown",
    }
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    return _post_json(url, body)


def _post_json(url: str, body: dict) -> tuple[bool, str]:
    data = json.dumps(body).encode()
    req  = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (compatible; bb-huge/2.0)"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return True, r.read().decode()
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.read().decode()}"
    except Exception as e:
        return False, str(e)


def _event_color(event: str) -> int:
    colors = {
        "finding.created":       0x7c6aff,
        "finding.confirmed":     0x06d6a0,
        "finding.reported":      0xa78bfa,
        "finding.rewarded":      0x00ffb3,
        "finding.denied":        0xff4d6d,
        "finding.status_changed":0xff9a3c,
        "finding.updated":       0x58a6ff,
        "recon.added":           0x6bbcff,
        "inbox.created":         0xffc942,
        "test":                  0x888888,
    }
    return colors.get(event, 0x7c6aff)


# ── Milestone celebrations ────────────────────────────────────────────────────

_MILESTONES = {
    5:    ("🥇", "5 Findings", "First five — you're rolling"),
    10:   ("🥈", "10 Findings", "Double digits — targets beware"),
    25:   ("🏅", "25 Findings", "Quarter century — serious momentum"),
    50:   ("🏆", "50 Findings", "Half a hundred — elite territory"),
    100:  ("💎", "100 Findings", "Centurion — program killer"),
    250:  ("🔥", "250 Findings", "Quarter kilo — unstoppable"),
    500:  ("👑", "500 Findings", "Half thousand — hunting royalty"),
    1000: ("🌟", "1,000 Findings", "THOUSAND — you are a legend"),
}


def _send_milestone(program, count: int, latest_finding):
    """Fire a celebration embed when a program hits a milestone."""
    if count not in _MILESTONES:
        return
    emoji, label, tagline = _MILESTONES[count]
    prog_name = program.name if program else latest_finding.target

    embed = {
        "author": {
            "name": f"bb-huge · MILESTONE",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
        },
        "title": f"{emoji} {label} — {prog_name}",
        "description": f"**{tagline}**\n\nYou just landed finding **#{latest_finding.id}** on **{prog_name}**.\nThat makes **{count} findings** total on this program.",
        "color": 0xFFD700,
        "fields": [
            {"name": "Program", "value": f"**{prog_name}**", "inline": True},
            {"name": "Total", "value": f"**{count}** findings", "inline": True},
            {"name": "Latest", "value": f"`#{latest_finding.id}` — {latest_finding.title[:60]}", "inline": False},
        ],
        "footer": {
            "text": "bb-huge · autonomous security operations",
            "icon_url": "https://cdn-icons-png.flaticon.com/512/2917/2917995.png",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    notify_event_async("milestone", {
        "_embed": embed,
        "_username": "bb-huge — MILESTONE",
        "_avatar": "https://cdn-icons-png.flaticon.com/512/3135/3135715.png",
    })

