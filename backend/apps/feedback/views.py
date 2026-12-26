from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require

from . import services
from .forms import RedactForm, ReplyForm, ReportForm, TriageForm
from .models import Note, Report
from .policies import OPEN_FOR_COMMENT

_STATUS_FILTERS = [("open", "Still open"), ("all", "All"), *Report.Status.choices]


def _feedback_view(view):
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        if not services.enabled():
            raise ActionNotAllowed("Feedback is turned off.")
        return view(request, *args, **kwargs)

    return checked


@_feedback_view
@require_safe
def report_list(request):
    require(request.user, "feedback.submit")
    admin = request.user.has_role(roles.ADMIN)
    reports = services.reports_for(request.user).prefetch_related("attachments")
    kind = request.GET.get("kind", "")
    if kind in Report.Kind.values:
        reports = reports.filter(kind=kind)

    filters = {"kind": kind}
    if admin:
        status = request.GET.get("status", "open")
        if status in Report.Status.values:
            reports = reports.filter(status=status)
        elif status != "all":
            status = "open"
            reports = reports.filter(status__in=OPEN_FOR_COMMENT)
        role = request.GET.get("role", "")
        if role in roles.EXCEPT_CHAIRMAN:
            reports = reports.filter(active_role=role)
        query = request.GET.get("q", "").strip()
        if len(query) >= 2 and "\x00" not in query:
            reports = reports.filter(Q(title__icontains=query) | Q(body__icontains=query))
        mine = request.GET.get("mine") == "1"
        if mine:
            reports = reports.filter(submitted_by=request.user)
        filters.update(status=status, role=role, q=query, mine=mine)

    page = Paginator(reports, 40).get_page(request.GET.get("page"))
    querystring = request.GET.copy()
    querystring.pop("page", None)
    context = {
        "page": page,
        "querystring": querystring.urlencode(),
        "admin": admin,
        "filters": filters,
        "kinds": Report.Kind.choices,
        "statuses": _STATUS_FILTERS,
        "roles": [(code, roles.LABELS[code]) for code in roles.EXCEPT_CHAIRMAN],
    }
    return render(request, "feedback/list.html", context)


@_feedback_view
@require_http_methods(["GET", "HEAD", "POST"])
def report_create(request):
    require(request.user, "feedback.submit")
    if request.method == "POST":
        form = ReportForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                report = services.create(
                    request.user,
                    kind=data["kind"],
                    title=data["title"],
                    body=data["body"],
                    page_path=data["page"],
                    active_role=roles.current_role(request),
                    user_agent=request.META.get("HTTP_USER_AGENT", ""),
                    uploads=request.FILES.getlist("files"),
                )
            except ActionNotAllowed as exc:
                messages.error(request, exc.reason)
            else:
                if getattr(report, "already_submitted", False):
                    messages.info(request, "You already sent this.")
                else:
                    messages.success(request, "Feedback sent.")
                return redirect("feedback:detail", report.pk)
    else:
        kind = request.GET.get("kind", Report.Kind.BUG)
        if kind not in Report.Kind.values:
            kind = Report.Kind.BUG
        form = ReportForm(initial={"kind": kind, "page": services.clean_page_path(request.GET.get("page"))})
    return render(request, "feedback/form.html", {"form": form})


def _get_report(user, pk):
    report = get_object_or_404(services.reports_for(user), pk=pk)
    require(user, "feedback.view", report)
    return report


def _render_detail(request, report, reply_form=None):
    admin = request.user.has_role(roles.ADMIN)
    notes = report.notes.select_related("author")
    if not admin:
        notes = notes.filter(visibility=Note.Visibility.PUBLIC)

    if admin:
        reply_form = reply_form or TriageForm(report)
    elif can(request.user, "feedback.comment", report):
        reply_form = reply_form or ReplyForm()
    else:
        reply_form = None

    duplicate_id = report.duplicate_of_id
    duplicate_visible = duplicate_id and services.reports_for(request.user).filter(pk=duplicate_id).exists()
    context = {
        "report": report,
        "admin": admin,
        "notes": notes,
        "attachments": report.attachments.select_related("file").order_by("id"),
        "duplicate_visible": duplicate_visible,
        "can_withdraw": services.can_withdraw(request.user, report),
        "comment_open": report.status in OPEN_FOR_COMMENT,
        "reply_form": reply_form,
    }
    if admin:
        context["submitted_role"] = roles.LABELS.get(report.active_role, "")
        context["redact_form"] = RedactForm()
    return render(request, "feedback/detail.html", context)


@_feedback_view
@require_safe
def report_detail(request, pk):
    return _render_detail(request, _get_report(request.user, pk))


@_feedback_view
@require_POST
def reply(request, pk):
    report = _get_report(request.user, pk)
    if request.user.has_role(roles.ADMIN):
        form = TriageForm(report, request.POST)
    else:
        form = ReplyForm(request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            services.reply(
                request.user,
                report,
                body=data["body"],
                visibility=data.get("visibility", Note.Visibility.PUBLIC),
                status=data.get("status"),
                duplicate_of_id=data.get("duplicate_of"),
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, "Feedback updated.")
            return redirect("feedback:detail", pk)
    return _render_detail(request, report, reply_form=form)


@_feedback_view
@require_POST
def withdraw(request, pk):
    report = _get_report(request.user, pk)
    try:
        services.withdraw(request.user, report)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, "Feedback withdrawn.")
    return redirect("feedback:detail", pk)


@_feedback_view
@require_POST
def redact(request, pk):
    report = _get_report(request.user, pk)
    require(request.user, "feedback.redact", report)
    if RedactForm(request.POST).is_valid():
        services.redact(request.user, report)
        messages.success(request, "Feedback content removed.")
    else:
        messages.error(request, "Confirm redaction first.")
    return redirect("feedback:detail", pk)
