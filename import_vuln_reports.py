#!/usr/bin/env python3 -I
"""Import disclosed vuln reports into the bb-huge memory vault raw/ folder."""

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SRC = Path("/tmp/vuln-reports-src/reports")
DST = Path("/data/Work/bb-huge/memory/raw")
FETCHED = datetime.now(timezone.utc).strftime("%Y-%m-%d")


def slugify(text: str, max_len: int = 60) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:max_len].rstrip("-")


def extract_field(content: str, field: str) -> str:
    m = re.search(rf"\*\*{re.escape(field)}\*\*:\s*(.+)", content)
    if not m:
        return ""
    val = m.group(1).strip()
    return "" if val in ("N/A", "null", "None") else val


def parse_date(iso: str) -> str:
    if not iso:
        return ""
    try:
        return iso[:10]  # YYYY-MM-DD
    except Exception:
        return ""


def build_frontmatter(title: str, fields: dict) -> str:
    lines = ["---"]
    lines.append(f'title: "{title.replace(chr(34), chr(39))}"')
    lines.append("type: raw-vuln-report")
    lines.append("source: hackerone")
    if fields.get("program"):
        lines.append(f"program: {fields['program']}")
    if fields.get("report_id"):
        lines.append(f"platform_id: \"{fields['report_id']}\"")
    if fields.get("url"):
        lines.append(f"url: {fields['url']}")
    if fields.get("severity"):
        lines.append(f"severity: {fields['severity']}")
    if fields.get("state"):
        lines.append(f"state: {fields['state'].lower()}")
    if fields.get("disclosed"):
        lines.append(f"published: {fields['disclosed']}")
    if fields.get("submitted"):
        lines.append(f"submitted: {fields['submitted']}")
    lines.append(f"fetched_at: {FETCHED}")
    lines.append("immutable: true")
    lines.append("---")
    return "\n".join(lines)


def process_file(src_path: Path) -> tuple[str, bool]:
    try:
        content = src_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return str(e), False

    # Extract title from first heading
    title_m = re.match(r"^#\s+(.+)", content, re.MULTILINE)
    title = title_m.group(1).strip() if title_m else src_path.stem

    fields = {
        "report_id": extract_field(content, "Report ID"),
        "url":       extract_field(content, "URL"),
        "state":     extract_field(content, "State"),
        "severity":  extract_field(content, "Severity"),
        "submitted": parse_date(extract_field(content, "Submitted")),
        "disclosed": parse_date(extract_field(content, "Disclosed")),
        "program":   extract_field(content, "Handle"),
    }

    fm = build_frontmatter(title, fields)

    # Strip any existing frontmatter from source
    body = re.sub(r"^---\n.*?\n---\n", "", content, flags=re.DOTALL).lstrip()

    report_id = fields["report_id"] or re.match(r"(\d+)", src_path.stem).group(1) if re.match(r"\d+", src_path.stem) else ""
    slug = slugify(title)
    fname = f"{report_id}-{slug}.md" if report_id else f"{slug}.md"

    dst_path = DST / fname
    dst_path.write_text(f"{fm}\n\n{body}", encoding="utf-8")
    return fname, True


def main():
    DST.mkdir(parents=True, exist_ok=True)

    files = sorted(SRC.glob("*.md"))
    total = len(files)
    ok = failed = 0

    for i, f in enumerate(files, 1):
        fname, success = process_file(f)
        if success:
            ok += 1
        else:
            failed += 1
            print(f"FAIL {f.name}: {fname}", file=sys.stderr)
        if i % 500 == 0:
            print(f"  {i}/{total} processed...")

    print(f"\nDone: {ok} imported, {failed} failed → {DST}")


if __name__ == "__main__":
    main()
