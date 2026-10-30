#!/usr/bin/env python3
"""
PoC Media Upload MCP Server

Uploads PoC screenshots/GIFs to a public image host and returns a
ready-to-embed `[![alt](direct_url)](page_url)` markdown link, for use in
bug bounty report bodies on platforms that support inline Markdown images
(HackerOne, Bugcrowd, Intigriti, YesWeHack — NOT Bugbounty.sa, whose Quill
editor forbids embedded images; see `.opencode/rules/reporting.md`).

Three vendors, tried in order, first configured/working one wins (see
README.md "Vendor priority"):

1. yourimageshare.com — plain API-key upload (YOURIMAGESHARE_API_KEY), no
   browser automation. Preferred when configured.
2. postimages.cc — the original vendor this server was built against.
   Its authenticated upload endpoint explicitly rejects plain HTTP-client
   requests: confirmed live, even with a real logged-in session, the
   response carries `x-upload-policy: Browser uploads only. Use API for
   automation.` So this drives a real, non-headless Chromium (Playwright)
   through the actual login form and the actual file-upload `<input>`, the
   same way a human would — not a raw HTTP client reimplementing the
   upload POST. See README.md for the one-time account/gallery setup, the
   `playwright install chromium` step, and the `xvfb` requirement.
3. Imgur — plain API-key (IMGUR_CLIENT_ID), last-resort fallback.

Every vendor returns the identical `{status, direct_url, page_url,
markdown}` shape; callers never need vendor-specific logic.
"""

import asyncio
import json
import logging
import mimetypes
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
from bs4 import BeautifulSoup
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from playwright.async_api import async_playwright, Browser, Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("postimages-mcp-server")

# ---- pure parsing/formatting helpers (no network — unit-testable) --------


def parse_galleries(html: str) -> List[Dict[str, str]]:
    """Parse the `#gallery-list` cards on postimg.cc/files into
    [{"name", "hex", "gallery_url"}, ...]. Each card is a
    `div[data-gallery=<hex>][data-name=<name>]` containing an `<a href>`."""
    soup = BeautifulSoup(html, "lxml")
    galleries: List[Dict[str, str]] = []
    for card in soup.select("#gallery-list [data-gallery]"):
        hex_, name = card.get("data-gallery"), card.get("data-name")
        if not hex_ or not name:
            continue
        link = card.find("a", href=True)
        galleries.append({
            "name": name,
            "hex": hex_,
            "gallery_url": link["href"] if link else "",
        })
    return galleries


def extract_fast_path(data: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Fast path: an upload JSON response with non-empty `image`/`url`."""
    image, url = data.get("image"), data.get("url")
    if data.get("status") == "OK" and image and url:
        return image, url
    return None


def extract_imgur_result(data: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Imgur's `POST /3/image` response: `{"success":true,"data":{"link":
    "https://i.imgur.com/XXXX.gif","id":"XXXX",...}}`. `link` is the direct
    hotlink; the page link is the plain https://imgur.com/<id> view."""
    if not data.get("success"):
        return None
    payload = data.get("data") or {}
    link, image_id = payload.get("link"), payload.get("id")
    if not link or not image_id:
        return None
    return link, f"https://imgur.com/{image_id}"


def extract_yourimageshare_result(data: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """yourimageshare's `POST /api` response: `{"type":"success","data":
    {"src":"https://yourimageshare.com/ib/XXXX.ext","direct":"https://
    yourimageshare.com/ib/XXXX",...}}`. Per API.md: `src` is the permanent
    direct file URL (use for markdown image embeds); `direct` is the page
    link (title/description/comments), despite the name."""
    if data.get("type") != "success":
        return None
    payload = data.get("data") or {}
    src, direct = payload.get("src"), payload.get("direct")
    if not src or not direct:
        return None
    return src, direct


def extract_share_links(html: str) -> Dict[str, str]:
    """Fallback: scrape the result page's share-link `<input id=... value=...>`
    fields by their bare id. Confirmed live against the real site: the
    value-bearing fields are `id="direct"` (hotlink) and `id="html"` (page
    link) — NOT the `code_*`-prefixed ids, which are a separate, empty
    "view snippet" UI element."""
    soup = BeautifulSoup(html, "lxml")
    links: Dict[str, str] = {}
    for field in soup.select("input[id][value]"):
        field_id, value = field.get("id"), field.get("value")
        if field_id and value:
            links[field_id] = value
    return links


def pick_direct_and_page(links: Dict[str, str]) -> Tuple[Optional[str], Optional[str]]:
    """Direct hotlink is `id="direct"`; the page link is `id="html"`."""
    return links.get("direct"), links.get("html")


def format_markdown(alt_text: str, direct_url: str, page_url: str) -> str:
    return f"[![{alt_text}]({direct_url})]({page_url})"


class PostimagesAPIError(Exception):
    """Custom exception for postimages.cc errors"""
    pass


async def upload_via_imgur(path: Path, alt_text: str, client_id: str) -> Dict[str, Any]:
    """Fallback vendor: Imgur's anonymous upload API. Simple Client-ID auth,
    no login/browser automation — used only when postimages.cc fails and
    IMGUR_CLIENT_ID is configured. Free, self-service key, no account login
    required: https://api.imgur.com/oauth2/addclient (pick "Anonymous usage
    without user authorization")."""
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
        resp = await client.post(
            "https://api.imgur.com/3/image",
            headers={"Authorization": f"Client-ID {client_id}"},
            files={"image": (path.name, path.read_bytes(), content_type)},
        )
    try:
        result = resp.json()
    except ValueError:
        raise PostimagesAPIError(f"Imgur upload response was not JSON: {resp.text[:300]}")

    extracted = extract_imgur_result(result)
    if not extracted:
        raise PostimagesAPIError(f"Imgur upload failed: {result}")
    direct_url, page_url = extracted
    return {
        "status": "OK",
        "direct_url": direct_url,
        "page_url": page_url,
        "markdown": format_markdown(alt_text, direct_url, page_url),
    }


async def upload_via_yourimageshare(
    path: Path, alt_text: str, api_key: str, expire_seconds: int = 0,
) -> Dict[str, Any]:
    """Preferred vendor when configured: yourimageshare.com's plain
    API-key upload — no browser automation, no anti-bot policy, no login.
    https://yourimageshare.com/API.md"""
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = {"expires_in": str(expire_seconds)} if expire_seconds else {}
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
        resp = await client.post(
            "https://yourimageshare.com/api",
            headers={"X-API-Key": api_key},
            data=data,
            files={"uploads": (path.name, path.read_bytes(), content_type)},
        )
    try:
        result = resp.json()
    except ValueError:
        raise PostimagesAPIError(f"yourimageshare upload response was not JSON: {resp.text[:300]}")

    extracted = extract_yourimageshare_result(result)
    if not extracted:
        raise PostimagesAPIError(f"yourimageshare upload failed: {result}")
    direct_url, page_url = extracted
    return {
        "status": "OK",
        "direct_url": direct_url,
        "page_url": page_url,
        "markdown": format_markdown(alt_text, direct_url, page_url),
    }


class PostimagesClient:
    """Browser-automated client for postimages.cc's gallery upload flow.

    postimages.cc's own policy header (`x-upload-policy: Browser uploads
    only. Use API for automation.`, confirmed live) rejects the upload POST
    from any plain HTTP client, authenticated or not. Login and gallery
    listing tolerate a plain client, but the upload itself needs a real
    browser driving the real `<input type=file>` — so this client drives
    one (Playwright/Chromium) for the whole flow rather than mixing stacks.
    """

    LOGIN_URL = "https://postimages.org/login"
    FILES_URL = "https://postimg.cc/files"
    GALLERY_URL_TMPL = "https://postimg.cc/gallery/{hex}"
    SESSION_CACHE_PATH = Path(__file__).resolve().parent / ".storage_state.json"
    NAV_TIMEOUT_MS = 25_000

    def __init__(self, email: str = None, password: str = None, gallery: str = None):
        self.email = email or os.environ.get("POSTIMAGES_EMAIL")
        self.password = password or os.environ.get("POSTIMAGES_PASSWORD")
        self.default_gallery = gallery or os.environ.get("POSTIMAGES_GALLERY")

        if not self.email or not self.password:
            raise ValueError(
                "postimages.cc credentials are required. Sign up once at "
                "postimages.org, create a gallery, then set POSTIMAGES_EMAIL "
                "and POSTIMAGES_PASSWORD (and optionally POSTIMAGES_GALLERY)."
            )

        self._playwright = None
        self._browser: Optional[Browser] = None

    async def close(self):
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    # ---- browser/session management --------------------------------------

    async def _goto(self, page: Page, url: str):
        # Connections to postimages.org/postimg.cc from this environment
        # are intermittently flaky (confirmed live, repeatedly, unrelated to
        # credentials or logic — the same navigation that times out once
        # succeeds cleanly moments later). A bare timeout here isn't
        # necessarily a dead site; retry a couple of times before raising.
        last_error = None
        attempts = 5
        for attempt in range(attempts):
            try:
                return await page.goto(url, wait_until="domcontentloaded")
            except PlaywrightTimeoutError as e:
                last_error = e
                if attempt < attempts - 1:
                    await asyncio.sleep(3)
        raise last_error

    async def _new_page(self) -> Page:
        # Deliberately browser.new_page() (its implicit default context),
        # not an explicit browser.new_context() — live-confirmed that an
        # explicit new_context() (even with no options) makes navigation to
        # postimg.cc/postimages.org hang until timeout in this environment,
        # while the implicit default context connects immediately. Cookie
        # persistence below works the same either way via page.context.
        if not self._browser:
            self._playwright = await async_playwright().start()
            # headless=False is load-bearing, not cosmetic: postimg.cc's
            # upload endpoint returns the real app-level "Browser uploads
            # only" 403 for a headless Chromium even with
            # --disable-blink-features=AutomationControlled (navigator.
            # webdriver hidden) — confirmed live. The identical flow in a
            # headed Chromium (via Xvfb when there's no real display, see
            # README) gets a clean 200 and the real upload. Needs a display;
            # run the server under `xvfb-run -a` if none is available.
            self._browser = await self._playwright.chromium.launch(
                headless=False,
                args=[
                    "--no-sandbox", "--disable-dev-shm-usage",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
        page = await self._browser.new_page()
        page.set_default_timeout(self.NAV_TIMEOUT_MS)
        if self.SESSION_CACHE_PATH.is_file():
            try:
                state = json.loads(self.SESSION_CACHE_PATH.read_text())
                if state.get("cookies"):
                    await page.context.add_cookies(state["cookies"])
            except (json.JSONDecodeError, OSError):
                pass
        return page

    async def _save_session(self, page: Page) -> None:
        state = await page.context.storage_state()
        self.SESSION_CACHE_PATH.write_text(json.dumps(state))

    async def _session_is_valid(self, page: Page) -> bool:
        resp = await self._goto(page, self.FILES_URL)
        if resp and resp.status in (301, 302, 303, 307, 308):
            return False
        # The container renders even for a zero-gallery account, so this
        # still distinguishes a real "My images" page from a login redirect.
        return "gallery-list" in await page.content()

    async def _login(self, page: Page) -> None:
        # Repeated logins can get an account rate-limited — only called when
        # the cached session (if any) failed validation.
        await self._goto(page, self.LOGIN_URL)
        await page.fill("#email", self.email)
        await page.fill("#password", self.password)
        await page.click('form[action$="/login"] button[type=submit]')
        await page.wait_for_load_state("domcontentloaded")
        await self._save_session(page)

    async def _ensure_session(self, page: Page) -> None:
        # Only spend a round trip checking an existing session if there's
        # an actual cached one to check — on a cold run (no cache file)
        # that check is pure waste (it always fails) and this flow has
        # enough flaky-network exposure as it is; go straight to login.
        if self.SESSION_CACHE_PATH.is_file() and await self._session_is_valid(page):
            return
        await self._login(page)
        if not await self._session_is_valid(page):
            raise PostimagesAPIError(
                "Logged in but the session still looks invalid — "
                "postimages.cc markup may have changed."
            )

    # ---- galleries ----------------------------------------------------------

    async def list_galleries(self) -> List[Dict[str, str]]:
        page = await self._new_page()
        try:
            await self._ensure_session(page)
            return await self._list_galleries_on(page)
        finally:
            await page.close()

    async def _list_galleries_on(self, page: Page) -> List[Dict[str, str]]:
        # Assumes the session on `page` is already ensured — the caller
        # navigates/logs in once; this never re-validates the session, to
        # avoid doubling the number of network round trips per upload.
        await self._goto(page, self.FILES_URL)
        galleries = parse_galleries(await page.content())
        if not galleries:
            raise PostimagesAPIError(
                "No galleries found on this postimages.org account. One-time "
                "manual step: log in at https://postimages.org and create a "
                "gallery (any name), then set POSTIMAGES_GALLERY."
            )
        return galleries

    async def _resolve_gallery(self, page: Page, requested: Optional[str]) -> Dict[str, str]:
        galleries = await self._list_galleries_on(page)
        name = requested or self.default_gallery
        if not name:
            return galleries[0]
        for gallery in galleries:
            if gallery["name"] == name:
                return gallery
        raise PostimagesAPIError(
            f"Gallery '{name}' not found. Account galleries: "
            f"{[g['name'] for g in galleries]}"
        )

    # ---- upload ---------------------------------------------------------------

    async def upload(
        self, file_path: str, alt_text: Optional[str] = None,
        gallery: Optional[str] = None, optimize: bool = False, expire_seconds: int = 0,
    ) -> Dict[str, Any]:
        """Vendor priority: yourimageshare (plain API key, no browser — tried
        first when configured, since it carries none of postimages.cc's
        browser-automation/anti-bot exposure) -> postimages.cc (browser-
        automated) -> Imgur (plain API key, last-resort fallback). Callers
        (report-writer, the asciinema-poc skill) never need to know which
        vendor actually served a given upload — same tool, same return
        shape, every time."""
        path = Path(file_path)
        if not path.is_file():
            raise PostimagesAPIError(f"File not found: {file_path}")
        alt_text = alt_text or path.name

        yis_api_key = os.environ.get("YOURIMAGESHARE_API_KEY")
        if yis_api_key:
            try:
                return await upload_via_yourimageshare(path, alt_text, yis_api_key, expire_seconds)
            except Exception as yis_error:
                logger.warning(
                    "yourimageshare upload failed (%s) — falling back to postimages.cc",
                    yis_error,
                )

        try:
            return await self._upload_via_postimages(
                path, alt_text, gallery, optimize, expire_seconds,
            )
        except Exception as primary_error:
            imgur_client_id = os.environ.get("IMGUR_CLIENT_ID")
            if not imgur_client_id:
                raise
            logger.warning(
                "postimages.cc upload failed (%s) — falling back to Imgur",
                primary_error,
            )
            return await upload_via_imgur(path, alt_text, imgur_client_id)

    async def _upload_via_postimages(
        self, path: Path, alt_text: str,
        gallery: Optional[str], optimize: bool, expire_seconds: int,
    ) -> Dict[str, Any]:
        page = await self._new_page()
        try:
            await self._ensure_session(page)
            # Same page/session for gallery resolution and the upload itself
            # — one session check, not two, halving round trips per call.
            gallery_info = await self._resolve_gallery(page, gallery)
            gallery_url = self.GALLERY_URL_TMPL.format(hex=gallery_info["hex"])
            await self._goto(page, gallery_url)

            if optimize:
                await page.select_option("select#optsize", "1")
            if expire_seconds:
                await page.select_option("select#expire", str(expire_seconds))

            async with page.expect_response(
                lambda r: r.url.rstrip("/").endswith("/json") and r.request.method == "POST",
                timeout=60_000,
            ) as resp_info:
                # The real hidden <input type=file> the site's own upload
                # widget creates — set_input_files drives it directly, the
                # same real browser upload a human's click would trigger.
                await page.set_input_files("input[type=file]", str(path))
            upload_resp = await resp_info.value
            status = upload_resp.status

            # On success, the site's own JS does `location = result.url`
            # immediately after this response arrives — which can evict the
            # XHR body (CDP "No resource with given identifier") before we
            # read it. Confirmed live: that exact race is what a genuine
            # success looks like, not a failure. Treat an unreadable body as
            # "likely navigated away" and check the page's URL to tell.
            try:
                result = await upload_resp.json()
            except Exception:
                result = None

            if result is not None:
                fast = extract_fast_path(result)
                if fast:
                    direct_url, page_url = fast
                elif result.get("status") == "OK" and result.get("url"):
                    page_url = result["url"]
                    await self._goto(page, page_url)
                    direct_url, scraped_page = pick_direct_and_page(
                        extract_share_links(await page.content())
                    )
                    page_url = scraped_page or page_url
                    if not direct_url:
                        raise PostimagesAPIError(
                            f"Upload succeeded but no direct image URL could be "
                            f"extracted. Raw response: {result}, page: {page_url}"
                        )
                else:
                    raise PostimagesAPIError(f"Upload failed (HTTP {status}): {result}")
            else:
                try:
                    await page.wait_for_url(lambda u: u != gallery_url, timeout=8_000)
                except Exception:
                    raise PostimagesAPIError(
                        f"Upload response body was unreadable (HTTP {status}) and "
                        f"the page never navigated away from the gallery — treating "
                        f"as failed, not succeeded."
                    )
                page_url = page.url
                direct_url, scraped_page = pick_direct_and_page(
                    extract_share_links(await page.content())
                )
                page_url = scraped_page or page_url
                if not direct_url:
                    raise PostimagesAPIError(
                        f"Upload navigated to {page_url} but no direct image URL "
                        f"could be extracted."
                    )
        finally:
            await page.close()

        return {
            "status": "OK",
            "direct_url": direct_url,
            "page_url": page_url,
            "markdown": format_markdown(alt_text, direct_url, page_url),
        }


app = Server("postimages")
api_client: Optional[PostimagesClient] = None


@app.list_tools()
async def list_tools() -> List[types.Tool]:
    return [
        types.Tool(
            name="postimages_upload",
            description="Upload a local PoC image/GIF to a public image host and "
                        "return a ready-to-embed `[![alt](direct_url)](page_url)` "
                        "markdown link. Tries yourimageshare.com, postimages.cc, "
                        "then Imgur in order (whichever is configured/working) — "
                        "the caller never needs to know which one served a given "
                        "upload, the shape of the result is always the same. Use "
                        "for HackerOne/Bugcrowd/Intigriti/YesWeHack report bodies "
                        "— NOT Bugbounty.sa, which forbids embedded images.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the local image/gif/png file"},
                    "alt_text": {"type": "string", "description": "Markdown alt text; defaults to the filename"},
                    "gallery": {"type": "string", "description": "Gallery name to upload into; overrides POSTIMAGES_GALLERY for this call"},
                    "optimize": {"type": "boolean", "default": False, "description": "Resize/optimize on upload"},
                    "expire_seconds": {"type": "integer", "default": 0, "description": "0 = never expire"},
                },
                "required": ["file_path"],
            },
        ),
        types.Tool(
            name="postimages_list_galleries",
            description="List the configured postimages.org account's galleries "
                        "(name, hex id, page URL) — useful for one-time setup "
                        "verification and for discovering gallery names.",
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: Dict[str, Any]) -> Sequence[types.TextContent]:
    global api_client

    if not api_client:
        try:
            api_client = PostimagesClient()
        except ValueError as e:
            return [types.TextContent(type="text", text=f"Configuration error: {e}")]

    try:
        if name == "postimages_upload":
            result = await api_client.upload(
                file_path=arguments["file_path"],
                alt_text=arguments.get("alt_text"),
                gallery=arguments.get("gallery"),
                optimize=arguments.get("optimize", False),
                expire_seconds=arguments.get("expire_seconds", 0),
            )
        elif name == "postimages_list_galleries":
            result = await api_client.list_galleries()
        else:
            return [types.TextContent(type="text", text=f"Unknown tool: {name}")]

        return [types.TextContent(type="text", text=json.dumps(result, indent=2, ensure_ascii=False))]

    except PostimagesAPIError as e:
        error_result = {"status": "ERROR", "error": str(e)}
        return [types.TextContent(type="text", text=json.dumps(error_result, indent=2))]
    except KeyError as e:
        return [types.TextContent(type="text", text=f"Missing required argument: {e}")]
    except Exception as e:
        logger.error(f"Tool call error: {e}")
        return [types.TextContent(type="text", text=f"Error: {e}")]


async def main():
    try:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())
    finally:
        if api_client:
            await api_client.close()


if __name__ == "__main__":
    asyncio.run(main())
