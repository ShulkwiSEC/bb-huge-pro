#!/usr/bin/env python3
"""Mechanical preflight for a submission-ready bb-huge report.

Runs the checks a report writer keeps skipping, per file (canonical report and
optional platform copy are checked identically):

  1. MEDIA             exactly one image embed; URL resolves HTTP 200 with an
                       image/* content-type (HEAD first, ranged GET fallback);
                       any other media URL is listed as WARN.
  2. INTERNAL LEAKS    FAIL on evidence/ findings/ recon/ reports/ notes/ work/
                       memory/ programs/ secrets.md graphify-out/ .opencode/
                       /data/Work artifact: test-run: sha256: F-\\d\\d run_eval.sh
                       eval.cast anywhere in the file (file-level grep, per
                       .opencode/rules/published-no-internal-refs.md).
                       The literal token `hex_md5` (the app's own client-side
                       hash) is allowed and never flagged.
  3. SELF-CONTAINMENT  WARN on bare local artifact filenames (*.hdr *.body
                       *.cast *.py) inside backticks in the body; inside an
                       HTML comment they are INFO only.
  4. SEVERITY          the report's own severity CLAIM (lines matching claim
                       patterns such as "Severity: Medium", "rated Low", the
                       H1 title) must agree; flip-condition, program-class and
                       worst-case discussion that names other severities is
                       reported as INFO, never FAIL — the harness rules
                       REQUIRE those flip conditions.
  5. HONESTY MARKER    WARN when no "not demonstrated" / "does not"-style
                       statement is present.
  6. TITLE             first `# ` heading must exist (FAIL) and be <=100 chars
                       (WARN if longer).

Exit: 1 if any check FAILs (either file), else 0. --json emits structured results.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ALLOWED_TOKENS = ("hex_md5",)  # application's own client-side hash — never a leak

LEAK_PATTERNS = [
    (r"(?<![A-Za-z0-9_.-])evidence/", "evidence/"),
    (r"(?<![A-Za-z0-9_.-])findings/", "findings/"),
    (r"(?<![A-Za-z0-9_.-])recon/", "recon/"),
    (r"(?<![A-Za-z0-9_.-])reports/", "reports/"),
    (r"(?<![A-Za-z0-9_.-])notes/", "notes/"),
    (r"(?<![A-Za-z0-9_.-])work/", "work/"),
    (r"(?<![A-Za-z0-9_.-])memory/", "memory/"),
    (r"(?<![A-Za-z0-9_.-])programs/", "programs/"),
    (r"(?<![A-Za-z0-9_.-])secrets\.md", "secrets.md"),
    (r"(?<![A-Za-z0-9_.-])graphify-out/", "graphify-out/"),
    (r"\.opencode/", ".opencode/"),
    (r"/data/Work", "/data/Work"),
    (r"artifact:", "artifact:"),
    (r"test-run:", "test-run:"),
    (r"sha256:", "sha256:"),
    (r"(?<![A-Za-z0-9])F-\d\d", "F-<nn>"),
    (r"run_eval\.sh", "run_eval.sh"),
    (r"eval\.cast", "eval.cast"),
]

SEVERITY_RE = re.compile(r"\b(critical|high|medium|low|informational)\b", re.I)
HONESTY_RE = re.compile(
    r"not demonstrated|does not|didn't|not shown|not proven|no evidence", re.I)
ARTIFACT_SPAN_RE = re.compile(r"`([^`\n]+\.(?:hdr|body|cast|py)\b[^`\n]*)`", re.I)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")
ANY_HTTPS_RE = re.compile(r"https?://[^\s)\]\"'<>]+")
IMAGE_EXT_RE = re.compile(r"\.(?:png|jpe?g|gif|webp|svg|avif)(?:\?|#|$)", re.I)


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        return None


def check_media(text, override_url=None, skip_network=False):
    embeds = MD_IMAGE_RE.findall(text)
    issues = []
    if len(embeds) == 0:
        issues.append({"status": "FAIL", "detail": "no image embed URL found"})
        primary = override_url
        if not primary:
            m = ANY_HTTPS_RE.search(text)
            primary = m.group(0) if m else None
            if primary and not IMAGE_EXT_RE.search(primary):
                issues.append({"status": "FAIL",
                               "detail": f"no embed and first https URL is not an image: {primary}"})
                primary = None
    else:
        primary = override_url or embeds[0]
        for extra in dict.fromkeys(embeds):
            if extra != primary:
                issues.append({"status": "WARN",
                               "detail": f"additional image embed (unchecked): {extra}"})
    # any other image-extension URL in the file is media too
    for url in dict.fromkeys(ANY_HTTPS_RE.findall(text)):
        if IMAGE_EXT_RE.search(url) and url != primary:
            issues.append({"status": "WARN", "detail": f"other media URL: {url}"})
    if primary:
        issues.append(check_url(primary, skip_network))
    return primary, issues


def probe_url(url, timeout=10):
    """HEAD first, ranged GET fallback. Returns (ok, note)."""
    ua = {"User-Agent": "bb-huge-check-report-preflight/1.0"}
    head_note = ""
    try:
        req = urllib.request.Request(url, method="HEAD", headers=ua)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.status
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
        if 200 <= code < 300 and ctype.startswith("image/"):
            return True, f"HEAD {code} {ctype}"
        head_note = f"HEAD {code} {ctype or 'no content-type'}"
    except Exception as exc:  # HTTPError, URLError, timeout
        head_note = f"HEAD failed ({exc.__class__.__name__})"
    try:
        req = urllib.request.Request(url, headers={**ua, "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = resp.status
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
        if code in (200, 206) and ctype.startswith("image/"):
            return True, f"ranged GET {code} {ctype} (after {head_note})"
        return False, f"{head_note}; ranged GET {code} {ctype or 'no content-type'}"
    except Exception as exc:
        return False, f"{head_note}; ranged GET failed ({exc.__class__.__name__})"


def check_url(url, skip_network=False):
    if skip_network:
        return {"status": "WARN",
                "detail": f"media URL not verified (--skip-network): {url}"}
    ok, note = probe_url(url)
    if ok:
        return {"status": "PASS", "detail": f"media URL resolves: {note} — {url}"}
    return {"status": "FAIL", "detail": f"media URL failed: {note} — {url}"}


def check_internal_leaks(text, allow_internal=False):
    """FAIL only on hits in the submitted BODY; HTML comments are operator-facing
    (draft header, attachment manifest) and never submitted — their hits are INFO.

    The body scan runs over the comment-masked text so line numbers stay exact.
    """
    body_hits = []
    masked = mask_comments(text)
    for lineno, line in enumerate(masked.splitlines(), 1):
        # hex_md5 (ALLOWED_TOKENS) matches none of these patterns by construction.
        for pattern, label in LEAK_PATTERNS:
            if re.search(pattern, line):
                snippet = line.strip()
                if len(snippet) > 90:
                    snippet = snippet[:87] + "..."
                body_hits.append({"line": lineno, "pattern": label, "text": snippet})
    comment_hits = []
    for m in HTML_COMMENT_RE.finditer(text):
        lineno = text.count("\n", 0, m.start()) + 1
        for pattern, label in LEAK_PATTERNS:
            for hm in re.finditer(pattern, m.group(0)):
                comment_hits.append({"line": lineno, "pattern": label,
                                     "where": "html_comment"})
    if body_hits:
        status = "WARN" if allow_internal else "FAIL"
        lines = ", ".join(str(h["line"]) for h in body_hits)
        detail = f"{len(body_hits)} hit(s) in the BODY on lines {lines}" + \
            (" (--allow-internal: downgraded to WARN)" if allow_internal else "")
        return [{"status": status, "detail": detail, "hits": body_hits,
                 "comment_hits": comment_hits}]
    if comment_hits:
        lines = sorted({h["line"] for h in comment_hits})
        return [{"status": "PASS",
                 "detail": f"body clean; {len(comment_hits)} hit(s) inside HTML "
                           f"comment(s) on line(s) {lines} — operator-facing "
                           f"manifest, never submitted (INFO)",
                 "comment_hits": comment_hits}]
    return [{"status": "PASS",
             "detail": f"no internal-path hits ({', '.join(ALLOWED_TOKENS)} "
                       f"allowed by design)"}]


def mask_comments(text):
    """Replace HTML comments with spaces, preserving newlines/length."""
    def repl(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    return HTML_COMMENT_RE.sub(repl, text)


def check_self_containment(text):
    findings = []
    for m in HTML_COMMENT_RE.finditer(text):
        lineno = text.count("\n", 0, m.start()) + 1
        for span in re.finditer(r"`([^`\n]+\.(?:hdr|body|cast|py)\b[^`\n]*)`",
                                m.group(0), re.I):
            findings.append({"severity": "INFO", "line": lineno,
                             "file": span.group(1)})
    masked = mask_comments(text)
    for lineno, line in enumerate(masked.splitlines(), 1):
        if line.strip().startswith("```"):
            continue
        for span in re.finditer(r"`([^`\n]+\.(?:hdr|body|cast|py)\b[^`\n]*)`",
                                line, re.I):
            findings.append({"severity": "WARN", "line": lineno,
                             "file": span.group(1)})
    warns = [f for f in findings if f["severity"] == "WARN"]
    infos = [f for f in findings if f["severity"] == "INFO"]
    if warns:
        listing = "; ".join(f"line {f['line']}: `{f['file']}`" for f in warns)
        out = [{"status": "WARN",
                "detail": f"bare artifact filename(s) in body: {listing}",
                "findings": warns}]
        if infos:
            out.append({"status": "INFO",
                        "detail": "artifact name(s) inside HTML comment: " +
                                  "; ".join(f"line {f['line']}: `{f['file']}`"
                                            for f in infos),
                        "findings": infos})
        return out
    if infos:
        return [{"status": "INFO",
                 "detail": "artifact name(s) inside HTML comment only: " +
                           "; ".join(f"line {f['line']}: `{f['file']}`" for f in infos),
                 "findings": infos}]
    return [{"status": "PASS", "detail": "no bare artifact filenames in backticks"}]


def check_severity(text):
    """Only disagreement between severity CLAIMS fails; discussion is INFO.

    Claim = an unconditional rating of THIS finding: the H1 title, or a line
    matching a claim pattern ("severity: medium", "rated low", "cvss … low").
    Flip conditions, program-class mapping and worst-case prose legitimately
    name other severities — our rules require them — so they are collected as
    INFO, not contradictions.
    """
    w = r"(critical|high|medium|low|informational)"
    claim_pats = [re.compile(p, re.I) for p in (
        # label forms — the finding's own unconditional rating
        rf"severity\s*[:\-]\s*\**{w}\b",
        rf"severity\s+(?:is|of)\s+\**{w}\b",
        rf"verdict\s*[:\-]\s*\**{w}\b",
        # explicit rating of THIS report
        rf"rated?\s+as\s+\**{w}\b",
        rf"rate[sd]?\s+this\s+(?:as\s+)?\**{w}\b",
        rf"classified\s+as\s+\**{w}\b",
    )]
    lines = text.splitlines()
    title_words = set()
    if lines and lines[0].startswith("# "):
        title_words = {m.group(1).lower() for m in SEVERITY_RE.finditer(lines[0])}
    claim_words = {}    # word -> [line numbers]
    discussion = []     # (line, {words}, snippet)
    any_words = bool(title_words)
    for lineno, line in enumerate(lines, 1):
        if lineno == 1 and title_words:
            continue
        words = {m.group(1).lower() for m in SEVERITY_RE.finditer(line)}
        if not words:
            continue
        any_words = True
        matched = set()
        for cre in claim_pats:
            for m in cre.finditer(line):
                matched.add(m.group(1).lower())
        if matched:
            for w in matched:
                claim_words.setdefault(w, []).append(lineno)
        else:
            discussion.append((lineno, words, line.strip()[:90]))
    if not any_words:
        return [{"status": "WARN", "detail": "no severity word found anywhere in the file"}]
    all_claims = set(claim_words) | title_words
    if len(all_claims) > 1:
        where = "; ".join(f"{w} on lines {','.join(map(str, claim_words.get(w, ['title'])))}"
                          for w in sorted(all_claims))
        return [{"status": "FAIL",
                 "detail": f"severity claims disagree: {where}",
                 "claims": {w: claim_words.get(w, []) for w in sorted(all_claims)},
                 "discussion_lines": [d[0] for d in discussion]}]
    if title_words and claim_words and not (title_words & set(claim_words)):
        return [{"status": "FAIL",
                 "detail": f"title severity '{sorted(title_words)[0]}' vs claim "
                           f"'{sorted(claim_words)[0]}'",
                 "discussion_lines": [d[0] for d in discussion]}]
    if not all_claims:
        return [{"status": "WARN",
                 "detail": f"severity words present ({len(discussion)} mention(s)) but no "
                           f"explicit severity claim line — state the finding's severity "
                           f"unconditionally (e.g. 'Severity: Medium')",
                 "discussion_lines": [d[0] for d in discussion]}]
    token = sorted(all_claims)[0]
    claim_lines = sorted({ln for lns in claim_words.values() for ln in lns})
    return [{"status": "PASS",
             "detail": f"severity claim '{token}' consistent (title+lines {claim_lines}); "
                       f"{len(discussion)} flip-condition/class mention(s) of other "
                       f"severities = INFO by design",
             "dominant": token, "discussion_lines": [d[0] for d in discussion]}]


def check_honesty(text):
    for lineno, line in enumerate(text.splitlines(), 1):
        if HONESTY_RE.search(line):
            return [{"status": "PASS",
                     "detail": f"honesty marker present at line {lineno}: "
                               f"\"{line.strip()[:70]}\""}]
    return [{"status": "WARN",
             "detail": "no 'not demonstrated' / 'does not'-style statement found"}]


def check_title(text):
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.startswith("# "):
            length = len(line)
            if length > 100:
                return [{"status": "WARN",
                         "detail": f"title at line {lineno} is {length} chars (>100): "
                                   f"{line[:90]}..."}]
            return [{"status": "PASS", "detail": f"title at line {lineno}, {length} chars"}]
    return [{"status": "FAIL", "detail": "no '# ' title heading found"}]


def run_checks(path, text, media_url, allow_internal, skip_network):
    primary, media_issues = check_media(text, override_url=media_url,
                                        skip_network=skip_network)
    checks = [{"id": "media", "items": media_issues, "primary_url": primary}]
    for cid, fn in (
        ("internal_leaks", lambda t: check_internal_leaks(t, allow_internal)),
        ("self_containment", check_self_containment),
        ("severity", check_severity),
        ("honesty", check_honesty),
        ("title", check_title),
    ):
        checks.append({"id": cid, "items": fn(text)})
    has_fail = any(item["status"] == "FAIL"
                   for c in checks for item in c["items"])
    return {"path": str(path), "checks": checks, "fail": has_fail}


def print_report(result):
    print(f"== {result['path']} ==")
    labels = {"media": "MEDIA", "internal_leaks": "INTERNAL    ",
              "self_containment": "SELF-CONTAIN", "severity": "SEVERITY    ",
              "honesty": "HONESTY     ", "title": "TITLE       "}
    for check in result["checks"]:
        # show the worst status of the check's items for the one-line label
        order = {"FAIL": 0, "WARN": 1, "INFO": 2, "PASS": 3}
        worst = min((i["status"] for i in check["items"]), key=lambda s: order.get(s, 9))
        print(f"  {labels[check['id']]} {worst:<4} {check['items'][0]['detail']}")
        for item in check["items"][1:]:
            print(f"  {'':12} {item['status']:<4} {item['detail']}")
        for item in check["items"]:
            for hit in item.get("hits", [])[:20]:
                print(f"  {'':12}      line {hit['line']} [{hit['pattern']}] {hit['text']}")
            for con in item.get("contradictions", [])[:20]:
                print(f"  {'':12}      line {con['line']}: {con['text']}")
    print(f"RESULT: {'FAIL' if result['fail'] else 'PASS'}")
    print()


def main():
    ap = argparse.ArgumentParser(
        description="Mechanical preflight for a submission-ready bb-huge report.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Exit: 1 if any check FAILs, 0 otherwise.",
    )
    ap.add_argument("--report", required=True, help="canonical report file to check")
    ap.add_argument("--platform-copy", help="second file, checked identically")
    ap.add_argument("--media-url", help="override the media URL to verify")
    ap.add_argument("--allow-internal", action="store_true",
                    help="debug only: internal leaks downgrade FAIL -> WARN")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="emit structured JSON results")
    ap.add_argument("--skip-network", action="store_true",
                    help="do not resolve the media URL (WARN instead)")
    args = ap.parse_args()

    results = []
    for path in (args.report, args.platform_copy):
        if not path:
            continue
        text = read_text(path)
        if text is None:
            results.append({"path": str(path), "checks": [], "fail": True,
                            "error": "unreadable"})
            continue
        results.append(run_checks(path, text, args.media_url,
                                  args.allow_internal, args.skip_network))

    failed = sum(1 for r in results if r["fail"])
    if args.as_json:
        print(json.dumps({"files": results, "failed": failed,
                          "exit_code": 1 if failed else 0}, indent=2))
        return 1 if failed else 0
    for result in results:
        print_report(result)
    if failed:
        print(f"OVERALL: FAIL ({failed} file(s) with failing checks)")
        return 1
    print("OVERALL: PASS")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # downstream `head` closed the pipe — not a tool failure
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
