"""Shared Markdown rendering for finding writeups and the standalone HTML export.

Ported from oh-my-ctf's writeup renderer. Findings routinely carry raw XSS
payloads, so the rendered HTML is sanitized before it reaches any browser.
"""

import re
from datetime import datetime, timezone
from html import escape

import markdown
import nh3

from .cwe_mapping import map_cwe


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
        "guess_lang": False,
        "linenums_style": "pymdownx-inline",
        "pygments_lang_class": True,
        # Language label above each block, e.g. "HTTP" / "SQL"; the browser adds copy/wrap controls.
        "auto_title": True,
        "auto_title_map": {
            "Http": "HTTP", "Sql": "SQL", "Xml": "XML", "Json": "JSON", "Html": "HTML", "Yaml": "YAML",
            "Php": "PHP", "Graphql": "GraphQL", "Javascript": "JavaScript", "Typescript": "TypeScript",
            "Text Only": "Text", "Python 3": "Python", "Shell Session": "Shell", "Bash Session": "Shell",
        },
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

_ALERT_TITLES = {"note": "Note", "tip": "Tip", "important": "Important", "warning": "Warning", "caution": "Caution"}
_ALERT_CLASS = {"note": "note", "tip": "success", "important": "important", "warning": "warning", "caution": "danger"}
# GitHub alerts (`> [!NOTE]`) and portable bold-label quotes (`> **Note:** ...`) become callouts;
# platforms without alert support still show them as ordinary quotes.
_ALERT_RE = re.compile(
    r"<blockquote>\s*<p>(?:\[!(?P<gh>NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]|<strong>(?P<bold>Note|Tip|Important|Warning|Caution):?</strong>:?)"
    r"(?P<rest>.*?)</blockquote>",
    re.S | re.I,
)


def _alert(match):
    kind = (match["gh"] or match["bold"]).lower()
    rest = match["rest"].lstrip()
    rest = rest[4:] if rest.startswith("</p>") else "<p>" + rest
    return (f'<div class="admonition {_ALERT_CLASS[kind]}"><p class="admonition-title">{_ALERT_TITLES[kind]}</p>'
            f'{rest}</div>')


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


def finding_markdown(finding, generated_at=None) -> str:
    """Assemble a portable, paste-ready Markdown report from a finding.

    Returns raw Markdown source (not HTML): description and poc are already
    Markdown, so they pass through verbatim for HackerOne/Intigriti/etc.
    """
    def _fact(label, value):
        return (label, value) if value not in (None, "") else None

    cvss = f"{finding.cvss:.1f}" if finding.cvss is not None else None
    cwe_enrichment = map_cwe(finding.cwe)
    facts = [
        _fact("Severity", finding.severity),
        _fact("Status", finding.status),
        _fact("CWE", finding.cwe),
        _fact("OWASP Top 10", cwe_enrichment["owasp"] if cwe_enrichment else None),
        _fact("MITRE ATT&CK", cwe_enrichment["mitre"] if cwe_enrichment else None),
        _fact("Kill Chain Stage", cwe_enrichment["kill_chain_stage"] if cwe_enrichment else None),
        _fact("CVSS", cvss),
        _fact("Target", finding.target),
        _fact("Program", finding.program.name if finding.program else None),
        _fact("Platform", finding.platform),
        _fact("Researcher", finding.agent),
        _fact("Confidence", finding.confidence),
        _fact("Discovered", finding.created_at.strftime("%Y-%m-%d") if finding.created_at else None),
        _fact("Updated", finding.updated_at.strftime("%Y-%m-%d") if finding.updated_at else None),
        _fact("Tags", ", ".join(finding.tags) if finding.tags else None),
    ]
    lines = [f"# {finding.title}", ""]
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    for label, value in (f for f in facts if f):
        lines.append(f"| {label} | {str(value).replace('|', '\\|')} |")
    lines.append("")
    report_text = None
    if finding.report_path:
        from .workspaces import read_report_content
        report_text, _error = read_report_content(finding.program, finding.report_path)
    if report_text:
        lines += [report_text.rstrip(), ""]
    elif finding.description or finding.poc:
        if finding.description:
            lines += ["## Description", "", finding.description.rstrip(), ""]
        if finding.poc:
            lines += ["## Proof of Concept", "", finding.poc.rstrip(), ""]
    else:
        lines += ["_No description or proof of concept has been recorded for this finding._", ""]
    stamp = (generated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    lines += ["---", "", f"Finding #{finding.id} · Generated {stamp} by bb-huge · "
              "Confidential — share only with the program's triage team."]
    return "\n".join(lines) + "\n"


def render_report(source: str) -> str:
    """Render once so the Writeup tab and the HTML export share exact markup."""
    html = markdown.markdown(source or "", extensions=_EXTENSIONS, extension_configs=_CONFIG)
    # ponytail: non-greedy match stops at the first </blockquote>; nested quotes inside an alert are not supported.
    html = _ALERT_RE.sub(_alert, html)
    return nh3.clean(
        html,
        tags=_TAGS,
        attributes=_ATTRIBUTES,
        filter_style_properties={"text-align"},
    )
