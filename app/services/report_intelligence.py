import os
import re
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .. import db
from ..models import Finding, ReportRating
from ..workspaces import read_report_content


def analyze_report_feedback(bug_class: Optional[str] = None, platform: Optional[str] = None) -> Dict[str, Any]:
    """Analyze ratings and qualitative feedback to provide data-driven
    recommendations, winning patterns, and common pitfalls for report-writer."""
    query = (
        db.session.query(ReportRating, Finding)
        .join(Finding, ReportRating.finding_id == Finding.id)
    )
    if bug_class:
        # Match case-insensitively or substring in finding title / field
        query = query.filter(
            (Finding.field.ilike(f"%{bug_class}%")) |
            (Finding.title.ilike(f"%{bug_class}%"))
        )
    if platform and platform != "all":
        query = query.filter(Finding.platform.ilike(f"%{platform}%"))

    results = query.all()

    total_ratings = len(results)
    if total_ratings == 0:
        return {
            "bug_class": bug_class,
            "platform": platform,
            "total_ratings": 0,
            "average_stars": None,
            "star_distribution": {},
            "common_positive_tags": [],
            "common_negative_tags": [],
            "top_exemplars": [],
            "bottom_pitfalls": [],
            "guidance_summary": "No historical ratings recorded yet for this category.",
        }

    stars = [r.ReportRating.stars for r in results]
    avg_stars = round(sum(stars) / total_ratings, 2)
    distribution = Counter(stars)

    positive_tags = []
    negative_tags = []
    high_rated_reasons = []
    low_rated_reasons = []

    top_exemplars = []
    bottom_pitfalls = []

    # Sort results by stars descending
    sorted_results = sorted(results, key=lambda x: (x.ReportRating.stars, x.ReportRating.created_at), reverse=True)

    for rating, finding in sorted_results:
        tags = rating.tags if isinstance(rating.tags, list) else []
        if rating.stars >= 4:
            # High praise — exemplar qualities
            positive_tags.extend(tags)
            if rating.reason:
                high_rated_reasons.append(rating.reason)
            if len(top_exemplars) < 3:
                top_exemplars.append({
                    "finding_id": finding.id,
                    "title": finding.title,
                    "platform": finding.platform,
                    "stars": rating.stars,
                    "reason": rating.reason,
                    "tags": tags,
                    "is_published_exemplar": rating.is_published_exemplar,
                })
        elif rating.stars <= 2:
            # Clearly poor — actionable pitfalls
            negative_tags.extend(tags)
            if rating.reason:
                low_rated_reasons.append(rating.reason)
            if len(bottom_pitfalls) < 3:
                bottom_pitfalls.append({
                    "finding_id": finding.id,
                    "title": finding.title,
                    "platform": finding.platform,
                    "stars": rating.stars,
                    "reason": rating.reason,
                    "tags": tags,
                })
        # 3★ = neutral/average — informational only, not a pitfall

    top_pos_tags = [tag for tag, _ in Counter(positive_tags).most_common(5)]
    top_neg_tags = [tag for tag, _ in Counter(negative_tags).most_common(5)]

    # Synthesize guidance summary
    summary_parts = [
        f"Analyzed {total_ratings} rating(s) with an average score of {avg_stars}/5.0."
    ]
    if top_pos_tags:
        summary_parts.append(f"Qualities users love (4-5★): {', '.join(top_pos_tags)}.")
    if top_neg_tags:
        summary_parts.append(f"Patterns to avoid (1-2★ feedback): {', '.join(top_neg_tags)}.")

    return {
        "bug_class": bug_class,
        "platform": platform,
        "total_ratings": total_ratings,
        "average_stars": avg_stars,
        "star_distribution": dict(distribution),
        "common_positive_tags": top_pos_tags,
        "common_negative_tags": top_neg_tags,
        "high_rated_feedback_samples": high_rated_reasons[:3],
        "low_rated_feedback_samples": low_rated_reasons[:3],
        "top_exemplars": top_exemplars,
        "bottom_pitfalls": bottom_pitfalls,
        "guidance_summary": " ".join(summary_parts),
    }


def sanitize_report_to_blueprint(raw_markdown: str, finding: Finding) -> str:
    """Sanitize and anonymize raw report text into a generic structural style blueprint
    suitable for sharing across public/remote git repositories without NDA/target leakage."""
    sanitized = raw_markdown

    # Redact obvious program and domain URLs
    if finding.target:
        # Extract target domain/hostname if present
        host_match = re.search(r"https?://([^/:\s]+)", finding.target)
        target_host = host_match.group(1) if host_match else finding.target.strip()
        if len(target_host) > 3:
            sanitized = re.sub(re.escape(target_host), "target-system.example.com", sanitized, flags=re.IGNORECASE)

    # Redact Authorization tokens, API keys, cookies, Bearer strings
    sanitized = re.sub(r"(Bearer\s+)[A-Za-z0-9\-\._~+/]+=*", r"\1<REDACTED_BEARER_TOKEN>", sanitized, flags=re.IGNORECASE)
    sanitized = re.sub(r"(Cookie:\s*).*?(\r?\n)", r"\1<REDACTED_SESSION_COOKIES>\2", sanitized, flags=re.IGNORECASE)
    sanitized = re.sub(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", "<redacted-user@example.com>", sanitized)
    sanitized = re.sub(r"(https?://[a-zA-Z0-9.-]+\.postimg\.cc/[^\s)]+)", "<REDACTED_IMAGE_PROOF_URL>", sanitized)

    # Build blueprint structure
    blueprint = [
        f"# Style Blueprint: Exemplar Finding ({finding.field.upper() if finding.field else 'VULNERABILITY'})",
        f"**Platform:** {finding.platform}",
        f"**Rating:** 5/5 Stars",
        "",
        "## Why This Structure Was Rated 5 Stars",
        "- Clear role separation and prerequisites.",
        "- Impact stated in opening paragraph without hypothetical wording.",
        "- Verifiable, step-by-step reproduction commands.",
        "",
        "---",
        "## Structural Blueprint Template",
        "",
        sanitized.strip(),
        "",
    ]
    return "\n".join(blueprint)


def publish_finding_as_memory_exemplar(
    finding_id: int,
    base_dir: Optional[str] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Publish a 5-star finding as a sanitized structural blueprint into
    .claude/agent-memory/report-writer/ so it syncs across git repos."""
    finding = Finding.query.get(finding_id)
    if not finding:
        return False, f"Finding {finding_id} not found", {}

    if not finding.report_path:
        return False, f"Finding {finding_id} has no report_path", {}

    content, error = read_report_content(finding.program, finding.report_path)
    if error or not content:
        return False, f"Failed to read report content: {error or 'Empty report'}", {}

    five_star_ratings = [rating for rating in finding.ratings if rating.stars == 5]
    if not five_star_ratings:
        return False, f"Finding {finding_id} has no 5-star rating", {}

    blueprint_content = sanitize_report_to_blueprint(content, finding)

    if not base_dir:
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

    memory_dir = os.path.join(base_dir, ".claude", "agent-memory", "report-writer")
    os.makedirs(memory_dir, exist_ok=True)

    slug_title = re.sub(r"[^a-z0-9]+", "_", (finding.title or f"finding_{finding.id}").lower()).strip("_")
    filename = f"exemplar_{finding.id}_{slug_title[:40]}.md"
    file_path = os.path.join(memory_dir, filename)

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(blueprint_content)

    # Update or add to MEMORY.md index
    index_file = os.path.join(memory_dir, "MEMORY.md")
    index_entry = f"- [Exemplar: {finding.title}]({filename}) — 5-star report blueprint for {finding.platform} ({finding.field}).\n"
    existing_index = ""
    if os.path.exists(index_file):
        with open(index_file, "r", encoding="utf-8") as f:
            existing_index = f.read()

    if filename not in existing_index:
        with open(index_file, "a", encoding="utf-8") as f:
            f.write(index_entry)

    # Mark rating records as published
    rel_path = os.path.relpath(file_path, base_dir)
    for r in five_star_ratings:
        r.is_published_exemplar = True
        r.published_at = datetime.utcnow()
        r.published_memory_path = rel_path
    db.session.commit()

    return True, "", {
        "finding_id": finding.id,
        "file_path": rel_path,
        "filename": filename,
        "blueprint_preview": blueprint_content[:400] + "...",
    }
