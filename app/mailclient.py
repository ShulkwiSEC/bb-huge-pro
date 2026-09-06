"""Disposable-email client for autonomous account registration.

Backs the Identity subsystem: provision a throwaway inbox, then read it to
pull OTPs / magic links during a target's signup or password-reset flow so an
agent never has to stop and ask the operator for an email account.

Providers are mail.tm and its twin mail.gw — free, no API key, plain REST,
8 QPS/IP. Same JSON shape, so one client covers both; `PROVIDERS` is the only
place a new compatible backend gets added.

ponytail: mail.tm stores mail in plaintext on their servers — fine for
throwaway TARGET accounts, never for anything sensitive. Same trust level as
the rest of the vault (see Credential/AuthSession, plaintext at rest).
"""

import re
import secrets
import string

import requests

PROVIDERS = {
    "mailtm": "https://api.mail.tm",
    "mailgw": "https://api.mail.gw",
}
DEFAULT_PROVIDER = "mailtm"
TIMEOUT = 20


def _base(provider):
    base = PROVIDERS.get(provider)
    if not base:
        raise ValueError(f"unknown email provider '{provider}', expected one of {list(PROVIDERS)}")
    return base


def _members(payload):
    """mail.tm speaks Hydra ({'hydra:member': [...]}) but has returned a bare
    list across versions — accept either."""
    if isinstance(payload, dict):
        return payload.get("hydra:member", [])
    if isinstance(payload, list):
        return payload
    return []


def _rand(n):
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _token(base, address, password):
    resp = requests.post(f"{base}/token", json={"address": address, "password": password}, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.json()["token"]


def provision(provider=DEFAULT_PROVIDER, address=None, password=None):
    """Create a fresh disposable mailbox. Returns the credentials needed to
    read it later. Raises on network/API failure — callers wrap in try/except."""
    base = _base(provider)

    domains = _members(requests.get(f"{base}/domains", timeout=TIMEOUT).json())
    active = [d["domain"] for d in domains if d.get("isActive", True) and not d.get("isPrivate")]
    if not active:
        raise RuntimeError(f"{provider}: no active public domains available")

    address = address or f"{_rand(12)}@{active[0]}"
    password = password or _rand(20)

    resp = requests.post(f"{base}/accounts", json={"address": address, "password": password}, timeout=TIMEOUT)
    if resp.status_code == 422:
        raise RuntimeError(f"{provider}: address rejected ({address}); retry with a different local part")
    resp.raise_for_status()
    account = resp.json()

    return {
        "provider": provider,
        "address": address,
        "password": password,
        "account_id": account.get("id"),
        "token": _token(base, address, password),
    }


def list_messages(provider, address, password, token=None, match=None, extract=False):
    """List an inbox. `match` filters by subject/from/intro substring (case-
    insensitive). `extract=True` adds pulled codes/links per message and reads
    the full body so magic links in the body are seen, not just the intro."""
    base = _base(provider)
    token = token or _token(base, address, password)
    headers = {"Authorization": f"Bearer {token}"}

    resp = requests.get(f"{base}/messages", headers=headers, timeout=TIMEOUT)
    resp.raise_for_status()
    messages = _members(resp.json())

    out = []
    for msg in messages:
        frm = (msg.get("from") or {}).get("address", "")
        subject = msg.get("subject", "")
        intro = msg.get("intro", "")
        if match and match.lower() not in f"{subject} {frm} {intro}".lower():
            continue
        item = {
            "id": msg.get("id"),
            "from": frm,
            "subject": subject,
            "intro": intro,
            "seen": msg.get("seen"),
            "created_at": msg.get("createdAt"),
        }
        if extract:
            body = get_message(provider, msg.get("id"), token=token)
            text = "\n".join(filter(None, [subject, intro, body.get("text", ""), " ".join(body.get("html", []))]))
            item.update(extract_secrets(text))
        out.append(item)
    return {"provider": provider, "address": address, "count": len(out), "messages": out}


def get_message(provider, message_id, address=None, password=None, token=None):
    base = _base(provider)
    token = token or _token(base, address, password)
    resp = requests.get(f"{base}/messages/{message_id}", headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    resp.raise_for_status()
    msg = resp.json()
    return {
        "id": msg.get("id"),
        "from": (msg.get("from") or {}).get("address", ""),
        "subject": msg.get("subject", ""),
        "text": msg.get("text", ""),
        "html": msg.get("html", []) or [],
    }


# OTPs: 4-8 digit runs, optionally hyphen-grouped (e.g. "123-456"). Magic/verify
# links: any http(s) URL. Verification emails carry one or the other.
_CODE_RE = re.compile(r"(?<![\w-])(\d[\d\- ]{2,9}\d)(?![\w-])")
_LINK_RE = re.compile(r"https?://[^\s\"'<>)\]]+")


def extract_secrets(text):
    text = text or ""
    codes = []
    for raw in _CODE_RE.findall(text):
        digits = re.sub(r"[^\d]", "", raw)
        if 4 <= len(digits) <= 8:
            codes.append(digits)
    links = _LINK_RE.findall(text)
    # dedup, keep order
    return {"codes": list(dict.fromkeys(codes)), "links": list(dict.fromkeys(links))}


if __name__ == "__main__":
    # ponytail: parser self-check, no framework needed. Runs offline.
    s = extract_secrets("Your code is 483920. Or click https://ex.com/verify?t=abc to confirm.")
    assert s["codes"] == ["483920"], s
    assert s["links"] == ["https://ex.com/verify?t=abc"], s
    assert extract_secrets("OTP: 12-34-56")["codes"] == ["123456"]
    assert extract_secrets("order #99 shipped")["codes"] == []  # 2 digits, not a code
    assert extract_secrets("PIN 4821 expires soon")["codes"] == ["4821"]
    print("mailclient self-check OK")
