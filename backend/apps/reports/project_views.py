"""Screens and exports for the ten project reports."""

from urllib.parse import parse_qsl, urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.audit.services import record as audit_record
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require

from . import leader_reports
from .excel import workbook
from .project_catalogue import grouped_reports
from .project_services import PER_PAGE, build_report, resolve_context


def _audit_hod_export(request, ctx, fmt: str, row_count: int):
    """The audit row records the report and the scope, not the rows themselves."""
    require(request.user, "hod.export")
    detail = {
        "report": f"project.{ctx.report.slug}",
        "format": fmt,
        "academic_year": ctx.hod.academic_year.name if ctx.hod.academic_year else "",
        "semester": ctx.semester.pk if ctx.semester else None,
        "branches": [b.code for b in ctx.hod.selected_branches],
        "filters": dict(ctx.filters),
        "rows": row_count,
    }
    audit_record(request.user, "hod.export", ctx.hod.appointment, new=detail)


def _export_report(request, ctx, result, fmt):
    require(request.user, "report.download")
    if ctx.role == roles.HOD:
        _audit_hod_export(request, ctx, fmt, len(result.rows))

    title = result.report.title
    metadata = [("Period", ctx.period_label), ("Scope", ctx.scope_label)]
    if ctx.filters_label != "None":
        metadata.append(("Filters", ctx.filters_label))

    if fmt == "xlsx":
        if result.overlap_note:
            metadata.append(("Project counts", result.overlap_note))
        return workbook(
            title,
            result.headers,
            result.rows,
            result.filename_stem,
            metadata=metadata,
            right_cols=result.right_cols,
            totals_row=result.totals_row,
        )

    back_url = reverse("reports:project_report", args=[result.report.slug])
    if ctx.querystring:
        back_url = f"{back_url}?{ctx.querystring}"
    return render(
        request,
        "reports/project_print.html",
        {
            "title": title,
            "period": ctx.period_label,
            "metadata": metadata,
            "result": result,
            "back_url": back_url,
            "headers": result.print_headers or result.headers,
            "row_groups": result.print_groups or [("", result.rows)],
            "right_cols": (4,) if result.print_headers else result.right_cols,
        },
    )


def _clear_url(ctx) -> str:
    base = reverse("reports:project_report", args=[ctx.report.slug])
    if ctx.semester is None or ctx.selected_ay is None:
        return base
    pairs = [("ay", ctx.selected_ay.pk), ("semester", ctx.semester.pk)]
    if ctx.is_mentor and ctx.can_switch_mentor_scope and ctx.mentor_scope == "sections":
        pairs.append(("scope", "sections"))
    return f"{base}?{urlencode(pairs)}"


def _follow_query(querystring: str, **replace) -> str:
    drop = set(replace)
    pairs = [(key, value) for key, value in parse_qsl(querystring) if key not in drop]
    pairs.extend((key, value) for key, value in replace.items() if value != "")
    return urlencode(pairs)


def _profile_recovery(request) -> str:
    query = request.GET.copy()
    query.pop("format", None)
    base = reverse("reports:project_reports")
    encoded = query.urlencode()
    return f"{base}?{encoded}" if encoded else base


@login_required
@require_GET
def report_view(request, slug="profile"):
    if roles.current_role(request) in roles.LEADERS:
        return leader_reports.report_view(request, slug)
    try:
        ctx = resolve_context(request, slug)
    except ActionNotAllowed as exc:
        if exc.reason.startswith("This report is available only"):
            exc.recovery_url = _profile_recovery(request)
            exc.recovery_label = "Back to Project Profile"
        raise
    result = build_report(ctx)
    fmt = request.GET.get("format", "")

    if fmt in ("xlsx", "print"):
        return _export_report(request, ctx, result, fmt)

    pairs = (
        list(zip(result.rows, result.row_meta, strict=True))
        if result.row_meta
        else [(row, {}) for row in result.rows]
    )
    page = Paginator(pairs, PER_PAGE).get_page(request.GET.get("page")) if result.paginate and pairs else None
    zipped_rows = list(page.object_list) if page is not None else pairs

    selected_branch_ids = (
        {branch.pk for branch in ctx.hod.selected_branches}
        if ctx.is_viewer
        else ({ctx.filters["branch"]} if "branch" in ctx.filters else set())
    )
    return render(
        request,
        "reports/project_report.html",
        {
            "ctx": ctx,
            "result": result,
            "zipped_rows": zipped_rows,
            "may_download": can(request.user, "report.download"),
            "page": page,
            "report_groups": grouped_reports(ctx.role),
            "project_metric_labels": dict(enumerate(result.headers[6:])) if slug in ("profile", "achievements") else {},
            "selected_branch_ids": selected_branch_ids,
            "querystring": ctx.querystring,
            "clear_url": _clear_url(ctx),
            "follow_awaiting": _follow_query(ctx.querystring, rank="awaiting", trl_state="", status=""),
            "follow_default": _follow_query(ctx.querystring, trl_state="default", trl="", rank="", status=""),
            "follow_incomplete": _follow_query(ctx.querystring, status="INCOMPLETE", rank="", trl_state=""),
        },
    )
