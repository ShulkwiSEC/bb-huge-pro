"""Small webhook.site client used by the bb-huge portal."""

from urllib.parse import quote, urlencode

import httpx

WEBHOOK_SITE_API = "https://webhook.site"
class WebhookSiteError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def _request(method, path, *, api_key=None, params=None, json=None):
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Api-Key"] = api_key
    try:
        response = httpx.request(method, f"{WEBHOOK_SITE_API}{path}", headers=headers,
                                 params=params, json=json, timeout=30)
        response.raise_for_status()
        return response.json() if response.content else {}
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200].replace("\n", " ")
        raise WebhookSiteError(
            f"webhook.site returned {exc.response.status_code}: {detail}",
            exc.response.status_code,
        ) from exc
    except (httpx.RequestError, ValueError) as exc:
        raise WebhookSiteError(f"webhook.site request failed: {exc}") from exc


def create_webhook(api_key=None):
    result = _request("POST", "/token", api_key=api_key)
    token = result.get("uuid")
    if not token:
        raise WebhookSiteError("webhook.site response did not contain a token")
    return {
        "token": token,
        "url": f"{WEBHOOK_SITE_API}/{token}",
        "email": f"{token}@emailhook.site",
        "dns": f"{token}.dnshook.site",
    }


def get_requests(token, per_page=100):
    result = _request("GET", f"/token/{quote(token, safe='')}/requests",
                      params={"per_page": per_page, "sorting": "newest"})
    return result.get("data", []) if isinstance(result, dict) else []


def delete_request(token, request_uuid):
    _request("DELETE", f"/token/{quote(token, safe='')}/request/{quote(request_uuid, safe='')}")


def generate_payloads(token, kind, identifier=None):
    query = urlencode({"id": identifier}) if identifier else ""
    url = f"{WEBHOOK_SITE_API}/{token}" + (f"?{query}" if query else "")
    if kind == "ssrf":
        return {"http": url, "dns": f"{identifier + '.' if identifier else ''}{token}.dnshook.site"}
    if kind == "xss":
        escaped = url.replace("'", "%27")
        return {"img": f'<img src="{url}">', "script_fetch": f"<script>fetch('{escaped}')</script>"}
    raise ValueError("kind must be one of: ssrf, xss")
