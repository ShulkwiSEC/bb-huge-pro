#!/usr/bin/env python3
"""Unit tests for the pure parsing/formatting logic in server.py.

No live network calls in this file (CI-safe). The DOM shapes asserted here
(gallery-list cards, upload JSON fields) were confirmed against the real,
live postimg.cc site during development — see README.md's "Verified live"
note before assuming the site hasn't changed shape again.
Run: python3 test_server.py  (or via uv, see README.md)
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from server import (  # noqa: E402
    parse_galleries,
    extract_fast_path,
    extract_imgur_result,
    extract_yourimageshare_result,
    extract_share_links,
    pick_direct_and_page,
    format_markdown,
)


class GalleryListParsingTests(unittest.TestCase):
    """DOM shape confirmed live against postimg.cc/files: each gallery is a
    `div[data-gallery=<hex>][data-name=<name>]` inside `#gallery-list`,
    containing an `<a href>` to the gallery page."""

    def test_parses_multiple_galleries(self):
        html = """
        <div id="gallery-list">
        <div class="col" data-gallery="aBcDeF12" data-name="pocs">
            <a href="https://postimg.cc/gallery/aBcDeF12">open</a>
        </div>
        <div class="col" data-gallery="99ZzYy00" data-name="screenshots">
            <a href="https://postimg.cc/gallery/99ZzYy00">open</a>
        </div>
        </div>
        """
        galleries = parse_galleries(html)
        self.assertEqual(len(galleries), 2)
        self.assertEqual(galleries[0], {
            "name": "pocs", "hex": "aBcDeF12",
            "gallery_url": "https://postimg.cc/gallery/aBcDeF12",
        })
        self.assertEqual(galleries[1]["name"], "screenshots")

    def test_no_galleries_returns_empty_list(self):
        self.assertEqual(parse_galleries('<div id="gallery-list"></div>'), [])

    def test_skips_card_missing_name(self):
        html = '<div id="gallery-list"><div data-gallery="x"></div></div>'
        self.assertEqual(parse_galleries(html), [])


class UploadResponseExtractionTests(unittest.TestCase):
    def test_fast_path_present(self):
        data = {
            "status": "OK",
            "url": "https://postimg.cc/XXXXXXX",
            "image": "https://i.postimg.cc/XXXXXXX/poc.gif",
            "gallery": "aBcDeF12",
        }
        self.assertEqual(
            extract_fast_path(data),
            ("https://i.postimg.cc/XXXXXXX/poc.gif", "https://postimg.cc/XXXXXXX"),
        )

    def test_fast_path_missing_image_returns_none(self):
        data = {"status": "OK", "url": "https://postimg.cc/XXXXXXX"}
        self.assertIsNone(extract_fast_path(data))

    def test_fast_path_not_ok_returns_none(self):
        data = {"status": "ERROR"}
        self.assertIsNone(extract_fast_path(data))


class ImgurResultExtractionTests(unittest.TestCase):
    def test_extracts_link_and_builds_page_url(self):
        data = {"success": True, "data": {"id": "aBcD123", "link": "https://i.imgur.com/aBcD123.gif"}}
        self.assertEqual(
            extract_imgur_result(data),
            ("https://i.imgur.com/aBcD123.gif", "https://imgur.com/aBcD123"),
        )

    def test_unsuccessful_response_returns_none(self):
        self.assertIsNone(extract_imgur_result({"success": False, "data": {"error": "nope"}}))

    def test_missing_link_returns_none(self):
        self.assertIsNone(extract_imgur_result({"success": True, "data": {"id": "x"}}))


class YourimageshareResultExtractionTests(unittest.TestCase):
    def test_extracts_src_as_direct_and_direct_as_page(self):
        data = {
            "type": "success",
            "data": {
                "id": "aB3xY9qRz1",
                "src": "https://yourimageshare.com/ib/aB3xY9qRz1.png",
                "direct": "https://yourimageshare.com/ib/aB3xY9qRz1",
            },
        }
        self.assertEqual(
            extract_yourimageshare_result(data),
            ("https://yourimageshare.com/ib/aB3xY9qRz1.png", "https://yourimageshare.com/ib/aB3xY9qRz1"),
        )

    def test_error_response_returns_none(self):
        self.assertIsNone(extract_yourimageshare_result({"type": "error", "errors": "nope"}))

    def test_missing_src_returns_none(self):
        self.assertIsNone(extract_yourimageshare_result({"type": "success", "data": {"direct": "x"}}))

    def test_fallback_share_link_scrape(self):
        # Real field ids confirmed live against postimg.cc's result page.
        html = """
        <div class="input-group">
            <input id="direct" value="https://i.postimg.cc/pTL9Xth1/poc.gif">
        </div>
        <div class="input-group">
            <input id="html" value="https://postimg.cc/yJ26vtTF">
        </div>
        <div class="input-group">
            <input id="code_direct" value="">
        </div>
        """
        links = extract_share_links(html)
        self.assertEqual(links, {
            "direct": "https://i.postimg.cc/pTL9Xth1/poc.gif",
            "html": "https://postimg.cc/yJ26vtTF",
        })
        direct, page = pick_direct_and_page(links)
        self.assertEqual(direct, "https://i.postimg.cc/pTL9Xth1/poc.gif")
        self.assertEqual(page, "https://postimg.cc/yJ26vtTF")

    def test_fallback_skips_inputs_without_value(self):
        html = '<div class="input-group"><input id="direct" value=""></div>'
        self.assertEqual(extract_share_links(html), {})

    def test_pick_direct_and_page_missing_keys_returns_none(self):
        self.assertEqual(pick_direct_and_page({"other": "x"}), (None, None))


class MarkdownFormattingTests(unittest.TestCase):
    def test_formats_embed_link(self):
        md = format_markdown(
            "poc-28-stencil-cli-path-traversal.gif",
            "https://i.postimg.cc/pTL9Xth1/poc-28-stencil-cli-path-traversal.gif",
            "https://postimg.cc/yJ26vtTF",
        )
        self.assertEqual(
            md,
            "[![poc-28-stencil-cli-path-traversal.gif]"
            "(https://i.postimg.cc/pTL9Xth1/poc-28-stencil-cli-path-traversal.gif)]"
            "(https://postimg.cc/yJ26vtTF)",
        )


if __name__ == "__main__":
    unittest.main()
