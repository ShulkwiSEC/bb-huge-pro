import base64
import os
import uuid
from datetime import datetime, timezone
from flask import (
    Blueprint,
    Response,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    current_app,
    send_from_directory,
    abort,
    jsonify,
)
from werkzeug.utils import secure_filename
from .. import db
from ..models import (
    Finding,
    Artifact,
    Program,
    Hypothesis,
    Observation,
    ReportDraft,
    VulnerabilityEvaluation,
    SEVERITIES,
    STATUSES,
    AGENTS,
    FIELDS,
)
from ..reports import bugbounty_sa_fields, finding_markdown, render_report
from .auth import login_required
from ..ui_fragments import requested_fragment, fragment_response

findings_bp = Blueprint("findings", __name__)
findings_bp.add_app_template_filter(render_report, "report_md")
findings_bp.add_app_template_filter(bugbounty_sa_fields, "bugbounty_sa_fields")


def _current_finding_evaluations(findings=None):
    from sqlalchemy import func
    from sqlalchemy.orm import selectinload
    from ..services.evaluation import evaluation_is_stale

    query = db.session.query(
        VulnerabilityEvaluation.id,
        func.row_number().over(partition_by=VulnerabilityEvaluation.finding_id,
            order_by=(VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc())).label("rank"),
    ).filter(VulnerabilityEvaluation.finding_id.isnot(None))
    if findings is not None:
        wanted = {finding.id for finding in findings}
        if not wanted:
            return {}
        query = query.filter(VulnerabilityEvaluation.finding_id.in_(wanted))
    ranked = query.subquery()
    rows = VulnerabilityEvaluation.query.join(ranked, ranked.c.id == VulnerabilityEvaluation.id).filter(
        ranked.c.rank == 1
    ).options(selectinload(VulnerabilityEvaluation.finding)).all()
    return {row.finding_id: row.to_summary(evaluation_is_stale(row)) for row in rows}


# ── Dashboard ────────────────────────────────────────────────────────────────


@findings_bp.route("/")
@login_required
def dashboard():
    from sqlalchemy import case, func

    def grouped(column, choices):
        counts = dict(db.session.query(column, func.count(Finding.id)).group_by(column).all())
        return {choice: counts.get(choice, 0) for choice in choices}

    sev_counts = grouped(Finding.severity, SEVERITIES)
    sta_counts = grouped(Finding.status, STATUSES)
    field_counts = grouped(Finding.field, FIELDS)
    agent_counts = grouped(Finding.agent, AGENTS)
    total = Finding.query.count()
    critical, high = sev_counts["critical"], sev_counts["high"]
    rewarded, confirmed = sta_counts["rewarded"], sta_counts["confirmed"]

    recent = Finding.query.order_by(Finding.created_at.desc()).limit(10).all()
    evaluation_rows = _current_finding_evaluations()
    evaluation_counts = {decision: 0 for decision in (
        "NEEDS_VALIDATION", "NEEDS_IMPROVEMENT",
        "POSSIBLE_CHAIN", "READY_FOR_SUBMISSION", "STALE",
    )}
    for row in evaluation_rows.values():
        evaluation_counts["STALE" if row["stale"] else row["decision"]] = evaluation_counts.get(
            "STALE" if row["stale"] else row["decision"], 0
        ) + 1

    # Timeline series (monthly/weekly counts)
    from sqlalchemy import func
    timeline_rows = db.session.query(
        func.strftime('%Y-%m-%d', Finding.created_at).label('date_str'),
        func.count(Finding.id).label('cnt')
    ).group_by('date_str').order_by('date_str').all()
    timeline_data = [{'date': r.date_str, 'count': r.cnt} for r in timeline_rows if r.date_str]

    # Quick 7-day trends for KPI cards
    from datetime import timedelta
    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    trend = db.session.query(
        func.count(Finding.id),
        func.sum(case((Finding.severity == "critical", 1), else_=0)),
        func.sum(case((Finding.severity == "high", 1), else_=0)),
        func.sum(case((Finding.status == "confirmed", 1), else_=0)),
        func.sum(case((Finding.status == "rewarded", 1), else_=0)),
    ).filter(Finding.created_at >= seven_days_ago).one()
    recent_total, recent_critical, recent_high, recent_confirmed, recent_rewarded = [n or 0 for n in trend]

    programs = Program.query.order_by(Program.active.desc(), Program.name).all()
    program_stats = Program.stats_for_programs([p.id for p in programs])
    program_counts = {pid: stats["total"] for pid, stats in program_stats.items()}

    return render_template(
        "dashboard.html",
        total=total,
        critical=critical,
        high=high,
        rewarded=rewarded,
        confirmed=confirmed,
        sev_counts=sev_counts,
        sta_counts=sta_counts,
        field_counts=field_counts,
        agent_counts=agent_counts,
        recent=recent,
        programs=programs,
        program_counts=program_counts,
        program_stats=program_stats,
        evaluation_counts=evaluation_counts,
        timeline_data=timeline_data,
        recent_trends={
            'total': recent_total,
            'critical': recent_critical,
            'high': recent_high,
            'confirmed': recent_confirmed,
            'rewarded': recent_rewarded,
        }
    )



# ── List ─────────────────────────────────────────────────────────────────────


@findings_bp.route("/findings")
@login_required
def list_findings():
    fragment = requested_fragment({"findings-list"})
    q = request.args.get("q", "").strip()
    severity = request.args.get("severity", "")
    status = request.args.get("status", "")
    agent = request.args.get("agent", "")
    field = request.args.get("field", "")
    platform = request.args.get("platform", "")
    program_id = request.args.get("program_id", type=int) or ""
    sort = request.args.get("sort", "newest")
    decision = request.args.get("decision", "")
    stale = request.args.get("stale", "")

    view = request.args.get("view", "all")
    if view not in {"all", "active", "critical-high", "needs-evaluation"}:
        view = "all"
    from sqlalchemy import func, and_, or_, case
    ranked = db.session.query(
        VulnerabilityEvaluation.finding_id.label("finding_id"),
        VulnerabilityEvaluation.decision.label("decision"),
        func.row_number().over(partition_by=VulnerabilityEvaluation.finding_id,
            order_by=(VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc())).label("rank"),
    ).filter(VulnerabilityEvaluation.finding_id.isnot(None)).subquery()
    active = Finding.status.in_(["open", "discovered", "debugging", "confirmed", "reported"])
    urgent = Finding.severity.in_(["critical", "high"])
    needs_evaluation = or_(ranked.c.finding_id.is_(None),
        ranked.c.decision.in_(["NEEDS_VALIDATION", "NEEDS_IMPROVEMENT"]))
    counts = db.session.query(func.count(Finding.id),
        func.sum(case((active, 1), else_=0)),
        func.sum(case((urgent, 1), else_=0)),
        func.sum(case((needs_evaluation, 1), else_=0)),
    ).outerjoin(ranked, and_(ranked.c.finding_id == Finding.id, ranked.c.rank == 1)).one()
    view_counts = dict(zip(["all", "active", "critical-high", "needs-evaluation"], [n or 0 for n in counts]))
    query = Finding.query
    if view == "active":
        query = query.filter(active)
    elif view == "critical-high":
        query = query.filter(urgent)
    elif view == "needs-evaluation":
        query = query.outerjoin(ranked, and_(ranked.c.finding_id == Finding.id, ranked.c.rank == 1)).filter(needs_evaluation)

    if q:
        like = f"%{q}%"
        query = query.filter(
            db.or_(
                Finding.title.ilike(like),
                Finding.target.ilike(like),
                Finding.description.ilike(like),
                Finding.cwe.ilike(like),
            )
        )
    if severity:
        query = query.filter_by(severity=severity)
    if status:
        query = query.filter_by(status=status)
    if agent:
        query = query.filter_by(agent=agent)
    if field:
        query = query.filter_by(field=field)
    if platform:
        query = query.filter(Finding.platform.ilike(f"%{platform}%"))
    if program_id:
        query = query.filter_by(program_id=program_id)

    if sort == "newest":
        query = query.order_by(Finding.created_at.desc())
    elif sort == "oldest":
        query = query.order_by(Finding.created_at.asc())
    elif sort == "severity":
        order = db.case(
            {s: i for i, s in enumerate(SEVERITIES)}, value=Finding.severity
        )
        query = query.order_by(order)
    elif sort == "cvss":
        query = query.order_by(Finding.cvss.desc().nullslast())

    # Filter selected exports in SQL before loading rows or evaluation fingerprints.
    selected_ids = request.args.getlist("finding_ids")
    if request.args.get("export") == "csv" and selected_ids:
        wanted = {int(value) for value in selected_ids if value.isdecimal()}
        query = query.filter(Finding.id.in_(wanted))

    findings = query.all()
    evaluations_by_finding = _current_finding_evaluations(findings)
    if decision:
        findings = [row for row in findings if evaluations_by_finding.get(row.id, {}).get("decision") == decision]
    if stale:
        expected = stale.lower() in {"1", "true", "yes"}
        findings = [row for row in findings if evaluations_by_finding.get(row.id, {}).get("stale") is expected]

    # CSV export
    if request.args.get("export") == "csv":
        import csv, io
        from flask import Response

        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=[
                "id",
                "title",
                "target",
                "platform",
                "severity",
                "status",
                "agent",
                "cwe",
                "cvss",
                "created_at",
            ],
        )
        writer.writeheader()
        for f in findings:
            writer.writerow(
                {
                    "id": f.id,
                    "title": f.title,
                    "target": f.target,
                    "platform": f.platform,
                    "severity": f.severity,
                    "status": f.status,
                    "agent": f.agent,
                    "cwe": f.cwe or "",
                    "cvss": f.cvss or "",
                    "created_at": f.created_at.strftime("%Y-%m-%d")
                    if f.created_at
                    else "",
                }
            )
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=bb-huge-export.csv"},
        )

    if fragment:
        return fragment_response("findings/_results.html", findings=findings, severities=SEVERITIES,
            statuses=STATUSES, evaluations_by_finding=evaluations_by_finding,
            q=q, severity=severity, status=status, agent=agent, program_id=program_id,
            field=field, platform=platform, decision=decision, stale=stale, view=view, agents=AGENTS,
            metadata={"counts": {"finding-list-count": len(findings),
                **{f"finding-view-{name}-count": count for name, count in view_counts.items()}}})

    platforms = [r[0] for r in db.session.query(Finding.platform).distinct().all()]

    return render_template(
        "findings/list.html",
        findings=findings,
        severities=SEVERITIES,
        statuses=STATUSES,
        agents=AGENTS,
        fields=FIELDS,
        platforms=platforms,
        programs=Program.query.order_by(Program.name).all(),
        q=q,
        severity=severity,
        status=status,
        agent=agent,
        field=field,
        platform=platform,
        sort=sort,
        program_id=program_id,
        decision=decision,
        stale=stale,
        evaluations_by_finding=evaluations_by_finding,
        view=view, view_counts=view_counts,
    )


# ── Detail ────────────────────────────────────────────────────────────────────
@findings_bp.route("/findings/<int:fid>")
@login_required
def detail(fid):
    from ..services.evaluation import evaluation_is_stale
    from ..services.vuln_eval import activity_feed, canonical_report_sections

    finding = Finding.query.get_or_404(fid)
    programs = Program.query.order_by(Program.name).all()
    artifacts = list(finding.artifacts)
    if finding.hypothesis:
        artifacts.extend(
            artifact for artifact in finding.hypothesis.artifacts
            if artifact.finding_id is None
        )
    fragment = requested_fragment({"finding-header", "finding-notes", "finding-artifacts"})
    if fragment:
        template = {"finding-header": "findings/_detail_header.html",
                    "finding-notes": "findings/_tab_notes.html",
                    "finding-artifacts": "findings/_tab_artifacts.html"}[fragment]
        latest = VulnerabilityEvaluation.query.filter_by(finding_id=fid).order_by(
            VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc()
        ).limit(1).all() if fragment == "finding-header" else []
        return fragment_response(template, finding=finding, statuses=STATUSES, programs=programs,
            artifacts=artifacts, evaluations=latest,
            metadata={"counts": {"finding-artifact-count": len(artifacts), "finding-note-count": len(finding.notes)}})
    related_work = _related_work(finding)
    evaluations = VulnerabilityEvaluation.query.filter_by(finding_id=fid).order_by(
        VulnerabilityEvaluation.created_at.desc(), VulnerabilityEvaluation.id.desc()
    ).all()
    return render_template(
        "findings/detail.html",
        finding=finding,
        statuses=STATUSES,
        programs=programs,
        artifacts=artifacts,
        related_work=related_work,
        evaluations=[row.to_dict(evaluation_is_stale(row)) for row in evaluations],
        evaluation_activity=activity_feed(finding),
        report_drafts=finding.report_drafts,
        report_content=canonical_report_sections(finding),
    )


@findings_bp.route("/findings/<int:fid>/report.html")
@login_required
def download_report(fid):
    from ..services.vuln_eval import canonical_report_sections
    finding = Finding.query.get_or_404(fid)
    with open(os.path.join(current_app.static_folder, "brand", "bb-huge-mark.webp"), "rb") as logo:
        logo_data = base64.b64encode(logo.read()).decode()
    rendered = render_template(
        "findings/report/report.html",
        finding=finding,
        report_content=canonical_report_sections(finding),
        logo_data=logo_data,
        generated_at=datetime.now(timezone.utc),
    )
    slug = secure_filename(finding.title.lower())[:60] or "report"
    return Response(
        rendered,
        mimetype="text/html",
        headers={"Content-Disposition": f'attachment; filename="bb-huge-finding-{finding.id}-{slug}.html"'},
    )


@findings_bp.route("/findings/<int:fid>/report.md")
@login_required
def download_report_md(fid):
    finding = Finding.query.get_or_404(fid)
    markdown_report = finding_markdown(finding, generated_at=datetime.now(timezone.utc))
    slug = secure_filename(finding.title.lower())[:60] or "report"
    return Response(
        markdown_report,
        mimetype="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="bb-huge-finding-{finding.id}-{slug}.md"'},
    )

@findings_bp.route("/findings/<int:fid>/share", methods=["POST"])
@login_required
def share_finding(fid):
    from ..services.vuln_eval import canonical_report_sections
    finding = Finding.query.get_or_404(fid)

    passphrase = request.form.get("passphrase", "").strip() or None
    expiration = request.form.get("expiration", "1week")
    burn_after_reading = request.form.get("burn_after_reading") == "true"

    report_content = canonical_report_sections(finding)
    raw_content = f"# Security Research Report — {report_content['title']}\n\n{report_content['description']}"
    if report_content["poc"]:
        raw_content += f"\n\n{report_content['poc']}"
    if not report_content["canonical"]:
        notice = "**DRAFT — NOT VALIDATED**\n\nMissing requirements: " + ", ".join(report_content["missing_requirements"]) + "."
        raw_content = f"{notice}\n\n{raw_content}"

    markdown_content = raw_content + "\n\n> **→ [bb-huge GitHub](https://github.com/ShulkwiSEC/bb-huge)** · Built by [@ShulkwiSEC](https://github.com/ShulkwiSEC)"

    import privatebinapi
    try:
        res = privatebinapi.send(
            "https://privatebin.net/",
            text=markdown_content,
            password=passphrase,
            expiration=expiration,
            formatting="markdown",
            burn_after_reading=burn_after_reading
        )
        if res and "full_url" in res:
            return jsonify({
                "success": True,
                "url": res["full_url"],
                "passphrase": passphrase
            })
        else:
            return jsonify({
                "success": False,
                "error": "Failed to retrieve URL from PrivateBin response"
            }), 400
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ── Add ───────────────────────────────────────────────────────────────────────


@findings_bp.route("/findings/add", methods=["GET", "POST"])
@login_required
def add_finding():
    if request.method == "POST":
        pid = request.form.get("program_id", type=int) or None
        program = db.session.get(Program, pid) if pid else None
        requested_status = request.form.get("status", "discovered")
        report_markdown = request.form.get("report_markdown", "").strip()
        if program and not report_markdown:
            flash("A program-linked finding requires a report before it can be saved.", "error")
            return redirect(url_for("findings.add_finding", program_id=pid))

        finding = Finding(
            title=request.form["title"].strip(),
            target=request.form["target"].strip(),
            platform=request.form.get("platform", "private").strip(),
            severity=request.form["severity"],
            status="discovered",
            lifecycle_state="DRAFT",
            agent=request.form.get("agent", "manual"),
            field=request.form.get("field", "web"),
            cwe=request.form.get("cwe", "").strip() or None,
            cvss=_parse_float(request.form.get("cvss")),
            description=request.form.get("description", "") if not program else "",
            poc=request.form.get("poc", "") if not program else "",
            victory_message=request.form.get("victory_message", ""),
            program_id=pid,
            tags=request.form.get("tags", ""),
        )
        db.session.add(finding)
        db.session.flush()

        if program and report_markdown:
            error = _materialize_report(finding, report_markdown)
            if error:
                db.session.rollback()
                flash(f"Could not save report: {error}", "error")
                return redirect(url_for("findings.add_finding", program_id=pid))

        if requested_status == "debugging":
            from ..services.vuln_eval import apply_legacy_status
            apply_legacy_status(finding, "debugging", "manual", "web", commit=False)

        _handle_artifacts(finding)

        db.session.commit()
        from ..utils import notify_finding_created
        notify_finding_created(finding)
        flash("Finding added ✓", "success")
        return redirect(url_for("findings.detail", fid=finding.id))

    program = None
    pid = request.args.get("program_id", type=int)
    if pid:
        program = db.session.get(Program, pid)
    return render_template(
        "findings/form.html",
        finding=None,
        program=program,
        severities=SEVERITIES,
        statuses=STATUSES,
        agents=AGENTS,
        fields=FIELDS,
        report_markdown_value="",
        report_path_error=None,
    )


@findings_bp.route("/findings/check-existing")
@login_required
def check_existing():
    title = request.args.get("title", "").strip()
    target = request.args.get("target", "").strip()
    cwe = request.args.get("cwe", "").strip()
    description = request.args.get("description", "").strip()
    program_id = request.args.get("program_id", type=int)

    if not any([title, target, cwe, description]):
        return jsonify({"error": "Provide title, target, cwe, or description"}), 400

    query = {"title": title, "target": target, "cwe": cwe, "description": description}
    results = []

    finding_query = Finding.query
    hypothesis_query = Hypothesis.query
    observation_query = Observation.query
    if program_id:
        finding_query = finding_query.filter_by(program_id=program_id)
        hypothesis_query = hypothesis_query.filter_by(program_id=program_id)
        observation_query = observation_query.filter_by(program_id=program_id)

    for finding in finding_query.order_by(Finding.updated_at.desc()).limit(80).all():
        score, reasons = _similarity_score(
            {
                "title": finding.title,
                "target": finding.target,
                "cwe": finding.cwe,
                "description": finding.description,
            },
            query,
        )
        if score >= 20:
            results.append(
                {
                    "kind": "finding",
                    "id": finding.id,
                    "title": finding.title,
                    "target": finding.target,
                    "status": finding.status,
                    "score": score,
                    "reasons": reasons,
                }
            )

    for hypothesis in hypothesis_query.order_by(Hypothesis.updated_at.desc()).limit(80).all():
        score, reasons = _similarity_score(
            {
                "title": hypothesis.title,
                "target": hypothesis.program.name if hypothesis.program else "",
                "cwe": hypothesis.cwe,
                "description": hypothesis.attack_path or hypothesis.impact_hypothesis,
            },
            query,
        )
        if score >= 20:
            results.append(
                {
                    "kind": "hypothesis",
                    "id": hypothesis.id,
                    "title": hypothesis.title,
                    "target": hypothesis.program.name if hypothesis.program else "",
                    "status": hypothesis.status,
                    "score": score,
                    "reasons": reasons,
                }
            )

    for observation in observation_query.order_by(Observation.updated_at.desc()).limit(80).all():
        score, reasons = _similarity_score(
            {
                "title": observation.title,
                "target": observation.program.name if observation.program else "",
                "cwe": "",
                "description": observation.summary,
            },
            query,
        )
        if score >= 20:
            results.append(
                {
                    "kind": "observation",
                    "id": observation.id,
                    "title": observation.title,
                    "target": observation.program.name if observation.program else "",
                    "status": observation.status,
                    "score": score,
                    "reasons": reasons,
                }
            )

    results.sort(key=lambda item: item["score"], reverse=True)
    return jsonify({"matches": results[:12]})


# ── Edit ──────────────────────────────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/edit", methods=["GET", "POST"])
@login_required
def edit_finding(fid):
    finding = Finding.query.get_or_404(fid)

    if request.method == "POST":
        from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status

        new_status = request.form.get("status", finding.status)
        try:
            apply_legacy_status(finding, new_status, "manual", "web", commit=False)
        except EvaluationV2Error as exc:
            flash(str(exc), "error")
            return redirect(url_for("findings.detail", fid=fid) + "#evaluation")
        finding.title = request.form["title"].strip()
        finding.target = request.form["target"].strip()
        finding.platform = request.form.get("platform", "private").strip()
        if finding.lifecycle_state == "DRAFT":
            finding.severity = request.form["severity"]
        finding.agent = request.form.get("agent", finding.agent)
        finding.field = request.form.get("field", finding.field)
        finding.cwe = request.form.get("cwe", "").strip() or None
        finding.cvss = _parse_float(request.form.get("cvss"))
        finding.victory_message = request.form.get("victory_message", "")
        finding.tags = request.form.get("tags", "")
        finding.updated_at = datetime.now(timezone.utc)

        if finding.program:
            report_markdown = request.form.get("report_markdown", "").strip()
            if not report_markdown:
                flash("A program-linked finding requires a report before it can be saved.", "error")
                return redirect(url_for("findings.edit_finding", fid=fid))
            error = _materialize_report(finding, report_markdown)
            if error:
                flash(f"Could not save report: {error}", "error")
                return redirect(url_for("findings.edit_finding", fid=fid))
        else:
            finding.description = request.form.get("description", "")
            finding.poc = request.form.get("poc", "")

        _handle_artifacts(finding)

        db.session.commit()
        flash("Finding updated ✓", "success")
        return redirect(url_for("findings.detail", fid=finding.id))

    program = finding.program
    report_markdown_value = ""
    report_path_error = None
    if program:
        if finding.report_path:
            from ..workspaces import read_report_content
            report_markdown_value, report_path_error = read_report_content(program, finding.report_path)
            report_markdown_value = report_markdown_value or ""
        elif finding.description or finding.poc:
            report_markdown_value = finding.description or ""
            if finding.poc:
                report_markdown_value += ("\n\n" if report_markdown_value else "") + finding.poc
    return render_template(
        "findings/form.html",
        finding=finding,
        program=program,
        severities=SEVERITIES,
        statuses=STATUSES,
        agents=AGENTS,
        fields=FIELDS,
        report_markdown_value=report_markdown_value,
        report_path_error=report_path_error,
    )


# ── Quick program link update ────────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/program", methods=["POST"])
@login_required
def update_program(fid):
    finding = Finding.query.get_or_404(fid)
    pid = request.form.get("program_id", type=int) or None
    finding.program_id = pid
    finding.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    flash("Program updated ✓", "success")
    return redirect(url_for("findings.detail", fid=fid))


# ── Quick status update ───────────────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/status", methods=["POST"])
@login_required
def update_status(fid):
    from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status

    finding = Finding.query.get_or_404(fid)
    new_status = request.form.get("status")
    if new_status in STATUSES:
        try:
            apply_legacy_status(finding, new_status, "manual", "web", commit=False)
        except EvaluationV2Error as exc:
            flash(str(exc), "error")
            return redirect(url_for("findings.detail", fid=fid) + "#evaluation")
        finding.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        flash(f"Status updated to '{new_status}' ✓", "success")
    return redirect(url_for("findings.detail", fid=fid))


# ── Quick tags update ────────────────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/tags/add", methods=["POST"])
@login_required
def add_tag(fid):
    finding = Finding.query.get_or_404(fid)
    new_tags = [t.strip() for t in request.form.get("tags", "").split(",") if t.strip()]
    current = finding.tags
    for t in new_tags:
        if t not in current:
            current.append(t)
    finding.tags = current
    finding.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return redirect(url_for("findings.detail", fid=fid))


@findings_bp.route("/findings/<int:fid>/tags/remove", methods=["POST"])
@login_required
def remove_tag(fid):
    finding = Finding.query.get_or_404(fid)
    tag = request.form.get("tag", "")
    finding.tags = [t for t in finding.tags if t != tag]
    finding.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return redirect(url_for("findings.detail", fid=fid))


# ── Bulk Action ───────────────────────────────────────────────────────────────

@findings_bp.route("/findings/bulk", methods=["POST"])
@login_required
def bulk_action():
    action = request.form.get("action")
    finding_ids = request.form.getlist("finding_ids")

    if not action:
        flash("No bulk action selected.", "warning")
        return redirect(request.referrer or url_for("findings.list_findings"))
    
    if not finding_ids:
        flash("No findings selected.", "warning")
        return redirect(request.referrer or url_for("findings.list_findings"))

    findings = Finding.query.filter(Finding.id.in_(finding_ids)).all()
    count = 0

    if action == "delete":
        for finding in findings:
            db.session.delete(finding)
            count += 1
        flash(f"Deleted {count} findings.", "info")
    elif action.startswith("status_"):
        new_status = action.replace("status_", "")
        if new_status in STATUSES:
            from ..services.vuln_eval import EvaluationV2Error, apply_legacy_status
            blocked = []
            for finding in findings:
                try:
                    apply_legacy_status(finding, new_status, "manual", "web_bulk", commit=False)
                except EvaluationV2Error:
                    blocked.append(finding.id)
            if blocked:
                db.session.rollback()
                flash(f"No findings changed. Evaluation blocks finding IDs: {', '.join(map(str, blocked))}.", "error")
                return redirect(request.referrer or url_for("findings.list_findings"))
            for finding in findings:
                finding.updated_at = datetime.now(timezone.utc)
                count += 1
            flash(f"Updated status to '{new_status}' for {count} findings.", "success")
        else:
            flash("Invalid status.", "error")
    elif action.startswith("agent_"):
        new_agent = action.removeprefix("agent_")
        if new_agent not in AGENTS:
            flash("Invalid agent.", "error")
        else:
            for finding in findings:
                finding.agent = new_agent
                finding.updated_at = datetime.now(timezone.utc)
                count += 1
            flash(f"Assigned {count} findings to '{new_agent}'.", "success")
    elif action.startswith("severity_"):
        new_severity = action.replace("severity_", "")
        if new_severity in SEVERITIES:
            if any(finding.lifecycle_state != "DRAFT" for finding in findings):
                flash("Severity changes after submission require a vuln-eval-2 evaluation.", "error")
                return redirect(request.referrer or url_for("findings.list_findings"))
            for finding in findings:
                finding.severity = new_severity
                finding.updated_at = datetime.now(timezone.utc)
                count += 1
            flash(f"Updated severity to '{new_severity}' for {count} findings.", "success")
        else:
            flash("Invalid severity.", "error")
    else:
        flash("Invalid action.", "error")

    db.session.commit()
    return redirect(request.referrer or url_for("findings.list_findings"))


# ── Delete ────────────────────────────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/delete", methods=["POST"])
@login_required
def delete_finding(fid):
    finding = Finding.query.get_or_404(fid)
    db.session.delete(finding)
    db.session.commit()
    flash("Finding deleted.", "info")
    return redirect(url_for("findings.list_findings"))


# ── Delete artifact ───────────────────────────────────────────────────────────


@findings_bp.route("/artifacts/<int:artifact_id>/delete", methods=["POST"])
@login_required
def delete_artifact(artifact_id):
    artifact = Artifact.query.get_or_404(artifact_id)
    fid = artifact.finding_id
    try:
        os.remove(artifact.path)
    except OSError:
        pass
    db.session.delete(artifact)
    db.session.commit()
    flash("Artifact deleted.", "info")
    return redirect(url_for("findings.detail", fid=fid))


# ── Serve uploads ─────────────────────────────────────────────────────────────


@findings_bp.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _parse_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _materialize_report(finding, content):
    """Write report markdown to the finding's workspace file; returns an error message or None."""
    from ..workspaces import write_report_file

    rel_path, error = write_report_file(
        finding.program, content,
        existing_path=finding.report_path, prefix="", record_id=finding.id, title=finding.title,
    )
    if error:
        return error
    finding.report_path = rel_path
    return None


def _tokenize(value):
    if not value:
        return set()
    tokens = []
    current = []
    for char in value.lower():
        if char.isalnum():
            current.append(char)
        elif current:
            tokens.append("".join(current))
            current = []
    if current:
        tokens.append("".join(current))
    return {token for token in tokens if len(token) >= 3}


def _similarity_score(candidate, query):
    score = 0
    reasons = []

    title_tokens = _tokenize(query.get("title"))
    candidate_title_tokens = _tokenize(candidate.get("title"))
    if title_tokens and candidate_title_tokens:
        overlap = len(title_tokens & candidate_title_tokens)
        if overlap:
            score += min(overlap * 12, 36)
            reasons.append(f"title overlap={overlap}")

    query_cwe = (query.get("cwe") or "").strip().lower()
    candidate_cwe = (candidate.get("cwe") or "").strip().lower()
    if query_cwe and candidate_cwe and query_cwe == candidate_cwe:
        score += 35
        reasons.append("same cwe")

    query_target = (query.get("target") or "").strip().lower()
    candidate_target = (candidate.get("target") or "").strip().lower()
    if query_target and candidate_target:
        if query_target == candidate_target:
            score += 30
            reasons.append("same target")
        elif query_target in candidate_target or candidate_target in query_target:
            score += 18
            reasons.append("target partial match")

    desc_tokens = _tokenize(query.get("description"))
    candidate_desc_tokens = _tokenize(candidate.get("description"))
    if desc_tokens and candidate_desc_tokens:
        overlap = len(desc_tokens & candidate_desc_tokens)
        if overlap:
            score += min(overlap * 5, 20)
            reasons.append(f"description overlap={overlap}")

    return score, reasons


def _related_work(finding):
    related_findings = []
    related_hypotheses = []
    query = Finding.query
    if finding.program_id:
        query = query.filter_by(program_id=finding.program_id)
    if finding.cwe:
        query = query.filter(Finding.id != finding.id, Finding.cwe == finding.cwe)
    else:
        query = query.filter(Finding.id != finding.id, Finding.target == finding.target)
    related_findings = query.order_by(Finding.updated_at.desc()).limit(5).all()

    if finding.hypothesis_id:
        hypothesis_query = Hypothesis.query.filter(Hypothesis.id != finding.hypothesis_id)
    else:
        hypothesis_query = Hypothesis.query
    if finding.program_id:
        hypothesis_query = hypothesis_query.filter_by(program_id=finding.program_id)
    if finding.cwe:
        hypothesis_query = hypothesis_query.filter(Hypothesis.cwe == finding.cwe)
    related_hypotheses = hypothesis_query.order_by(Hypothesis.updated_at.desc()).limit(5).all()

    return {
        "findings": related_findings,
        "hypotheses": related_hypotheses,
    }


def _handle_artifacts(finding):
    files = request.files.getlist("artifacts")
    for f in files:
        if f and f.filename:
            original = secure_filename(f.filename)
            if not original:
                continue
            stored = f"{uuid.uuid4().hex}{os.path.splitext(original)[1]}"
            dest = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
            f.save(dest)
            artifact = Artifact(
                program_id=finding.program_id,
                finding_id=finding.id,
                filename=stored,
                original_name=original,
                path=dest,
                media_type=f.mimetype,
            )
            db.session.add(artifact)


# ── Inspectiv report submission ───────────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/inspectiv/programs")
@login_required
def inspectiv_programs(fid):
    """Program picker data for the Submit-to-Inspectiv modal (proxied server-side
    so the API token never reaches the browser)."""
    from .. import inspectiv as inspectiv_api

    Finding.query.get_or_404(fid)
    try:
        programs, meta = inspectiv_api.list_programs(
            search=request.args.get("search", "").strip()
        )
    except inspectiv_api.InspectivError as e:
        return jsonify({"error": str(e)}), e.status_code or 502
    return jsonify({"programs": programs, "meta": meta})


@findings_bp.route("/findings/<int:fid>/inspectiv/submit", methods=["POST"])
@login_required
def inspectiv_submit(fid):
    """Submit this finding as a report to an Inspectiv program.

    Body (JSON): program_uuid, title + optional report fields; dry_run=true
    previews the exact payload without sending anything to Inspectiv.
    """
    from .. import inspectiv as inspectiv_api

    finding = Finding.query.get_or_404(fid)
    data = request.get_json(silent=True) or {}
    program_uuid = (data.get("program_uuid") or "").strip()
    title = (data.get("title") or "").strip()
    dry_run = bool(data.get("dry_run"))
    if not program_uuid or not title:
        return jsonify({"error": "A program and a title are required."}), 400
    if finding.inspectiv_submission_uuid and not dry_run:
        return jsonify(
            {
                "error": (
                    "This finding was already submitted to Inspectiv "
                    f"({finding.inspectiv_submission_uuid})."
                )
            }
        ), 409

    vuln_types = data.get("vulnerability_types")
    if isinstance(vuln_types, str):
        vuln_types = [t.strip() for t in vuln_types.split(",") if t.strip()]

    payload = {
        "program_uuid": program_uuid,
        "title": title,
        "description": data.get("description"),
        "details": data.get("details"),
        "steps_to_reproduce": data.get("steps_to_reproduce"),
        "remediation": data.get("remediation"),
        "references": data.get("references"),
        "vulnerable_location": data.get("vulnerable_location"),
        "domain": data.get("domain"),
        "vulnerability_types": vuln_types,
    }
    try:
        result = inspectiv_api.submit_report(payload, dry_run)
    except inspectiv_api.InspectivError as e:
        return jsonify({"error": str(e)}), e.status_code or 502

    if not dry_run:
        finding.inspectiv_submission_uuid = str(result.get("submission_uuid") or "")
        finding.inspectiv_submitted_at = datetime.now(timezone.utc)
        if finding.status in ("discovered", "debugging", "confirmed"):
            finding.status = "reported"
        finding.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        result["finding_status"] = finding.status
    return jsonify(result)


# ── Web UI: Ratings & Exemplar Actions ────────────────────────────────────────


@findings_bp.route("/findings/<int:fid>/ratings", methods=["POST"])
@login_required
def add_rating(fid):
    finding = Finding.query.get_or_404(fid)
    from ..models import ReportRating

    try:
        stars = int(request.form.get("stars", 5))
    except (TypeError, ValueError):
        flash("Rating must be between 1 and 5 stars.", "error")
        return redirect(url_for("findings.detail", fid=fid))
    reason = request.form.get("reason", "").strip()
    author = request.form.get("author", "operator").strip() or "operator"
    tags_raw = request.form.get("tags", "").strip()
    tags = [t.strip() for t in tags_raw.split(",") if t.strip()] if tags_raw else []

    if not reason:
        flash("Please provide a reason or suggestions for the rating.", "error")
        return redirect(url_for("findings.detail", fid=fid))

    stars = max(1, min(5, stars))
    rating = ReportRating(
        finding_id=finding.id,
        stars=stars,
        reason=reason,
        author=author,
    )
    rating.tags = tags
    db.session.add(rating)
    db.session.commit()

    flash(f"Submitted {stars}★ rating for this report.", "success")
    return redirect(url_for("findings.detail", fid=fid))


@findings_bp.route("/findings/<int:fid>/publish-exemplar", methods=["POST"])
@login_required
def publish_exemplar(fid):
    finding = Finding.query.get_or_404(fid)
    from ..services import report_intelligence

    success, err, data = report_intelligence.publish_finding_as_memory_exemplar(fid)
    if not success:
        flash(f"Failed to publish exemplar: {err}", "error")
    else:
        flash(f"Sanitized reference exemplar published to {data.get('file_path')}! It will sync with shared agent memory.", "success")

    return redirect(url_for("findings.detail", fid=fid))
