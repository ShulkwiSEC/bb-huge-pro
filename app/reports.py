"""Shared Markdown rendering for finding writeups and the standalone HTML export.

Ported from oh-my-ctf's writeup renderer. Findings routinely carry raw XSS
payloads, so the rendered HTML is sanitized before it reaches any browser.
"""

from html import escape

import markdown
import nh3
from bbsa.richtext import MAX_LEN, to_html
from bbsa.submit import parse_report_markdown


def _mermaid_fence(source, language, class_name, options, md, **kwargs):
    """Keep Mermaid source as text until the shared browser renderer runs."""
    return f'<pre class="mermaid">{escape(source)}</pre>'


_EXTENSIONS = [
    "tables",
    "footnotes",
    "attr_list",
    "toc",
    "pymdownx.superfences",
    "pymdownx.highlight",
    "pymdownx.inlinehilite",
    "pymdownx.blocks.admonition",
    "pymdownx.blocks.details",
    "pymdownx.blocks.tab",
    "pymdownx.blocks.caption",
    "pymdownx.tasklist",
    "pymdownx.arithmatex",
]

_CONFIG = {
    "toc": {"marker": "", "permalink": False},
    "pymdownx.highlight": {
        "anchor_linenums": True,
        "guess_lang": False,
        "linenums_style": "pymdownx-inline",
    },
    "pymdownx.superfences": {
        "custom_fences": [
            {"name": "mermaid", "class": "mermaid", "format": _mermaid_fence}
        ]
    },
    "pymdownx.tasklist": {"custom_checkbox": True},
    "pymdownx.blocks.tab": {"alternate_style": True},
    "pymdownx.arithmatex": {"generic": True},
}

_TAGS = {
    "a", "abbr", "b", "blockquote", "br", "caption", "code", "dd", "del", "details", "div",
    "dl", "dt", "em", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i",
    "img", "input", "ins", "kbd", "label", "li", "mark", "ol", "p", "pre", "s", "samp",
    "small", "span", "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot",
    "th", "thead", "tr", "u", "ul",
}

_ATTRIBUTES = {
    "*": {"class", "id", "title"},
    "a": {"href", "name"},
    "img": {"src", "alt", "width", "height"},
    "input": {"type", "checked", "disabled", "name"},
    "label": {"for"},
    "span": {"data-linenos"},
    "div": {"data-tabs"},
    "ol": {"start"},
    "td": {"colspan", "rowspan", "style"},
    "th": {"colspan", "rowspan", "style"},
}


_BBSA_FIELDS = (
    ("summary", "Summary"),
    ("poc", "Proof of Concept"),
    ("impact", "Impact"),
    ("remediation", "Remediation"),
)


def bugbounty_sa_fields(source: str) -> list[dict]:
    """Split and convert a report exactly as `bbsa reports push` would send it.

    Length is measured on bbsa's HTML (what the platform caps); the markup shown
    is sanitized again because bbsa does not filter link schemes.
    """
    _, sections = parse_report_markdown(source or "")
    fields = []
    for key, label in _BBSA_FIELDS:
        html = to_html(sections.get(key, ""))
        fields.append({
            "label": label,
            "length": len(html),
            "limit": MAX_LEN,
            "html": nh3.clean(
                html,
                tags={"a", "blockquote", "br", "code", "em", "h3", "h4", "li", "ol", "p", "pre", "s", "strong", "u", "ul"},
                attributes={"a": {"href", "target"}, "pre": {"spellcheck"}},
                allowed_classes={"pre": {"ql-syntax"}},
            ),
        })
    return fields


def render_report(source: str) -> str:
    """Render once so the Writeup tab and the HTML export share exact markup."""
    html = markdown.markdown(source or "", extensions=_EXTENSIONS, extension_configs=_CONFIG)
    return nh3.clean(
        html,
        tags=_TAGS,
        attributes=_ATTRIBUTES,
        filter_style_properties={"text-align"},
    )
