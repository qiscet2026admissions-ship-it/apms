from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.core import roles

from . import services

TEMPLATES = {
    roles.ADMIN: "dashboard/admin.html",
    roles.HEAD: "dashboard/head.html",
    roles.HOD: "dashboard/hod.html",
    roles.MENTOR: "dashboard/mentor.html",
    roles.REVIEWER: "dashboard/faculty.html",
    roles.STUDENT: "dashboard/student.html",
}


@login_required
def home(request):
    role = roles.current_role(request)
    builder = services.BUILDERS.get(role)
    if role == roles.HEAD:
        context = builder(request.user, request.GET.get("section"), request.GET)
    elif role == roles.HOD:
        from .hod_views import home_context

        context = home_context(request)
    elif role == roles.MENTOR and settings.APMS_MENTOR_DASHBOARD_V2:
        context = builder(request.user, request.session)
    elif role == roles.MENTOR:  # the previous landing page, kept during rollout
        context = services.faculty(request.user, roles.MENTOR)
    else:
        context = builder(request.user) if builder else {}
    if role in (roles.MENTOR, roles.REVIEWER):
        context["compact_layout"] = True
    template = TEMPLATES.get(role, "dashboard/home.html")
    if role == roles.MENTOR and not settings.APMS_MENTOR_DASHBOARD_V2:
        template = "dashboard/faculty.html"
    context["reminders_on"] = settings.APMS_TARGETED_REMINDERS
    return render(request, template, context)


STATE_TITLES = {
    "overdue": "Overdue student submissions",
    "awaiting": "Awaiting Mentor",
    "blocked": "Blocked",
    "changes": "Changes requested",
    "due_soon": "Due soon",
    "on_track": "On track",
    "closed": "Completed and closed",
    "all": "All Batches",
}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@login_required
def head_batches(request):
    """The Batches behind one overview count, with Section, current Mentor and reason (plan phase 3).

    The rows are the same BatchState records the count was made from, so the count always equals the rows.
    Unknown or stale filters fall back to every Batch rather than an error.
    """
    from django.http import Http404

    from . import overview

    if roles.current_role(request) != roles.HEAD:
        raise Http404
    semester = services.active_semester()
    state = request.GET.get("state", "all")
    if state not in STATE_TITLES and state not in ("late_marks", "unformed"):
        state = "all"
    mentor = _int(request.GET.get("mentor"))
    ctx = {"semester": semester, "state": state, "mentor_filter": None, "rows": [], "late": [], "unformed": []}
    if semester is not None:
        if state == "late_marks":
            ctx["late"] = [
                row
                for row in overview.overdue_evaluations(semester)
                if mentor is None or row[0].mentor_assignment.faculty_id == mentor
            ]
        elif state == "unformed":
            ctx["unformed"] = overview.awaiting_formation(semester)
        else:
            states = overview.batch_states(semester)
            ctx["rows"] = [
                s
                for s in states
                if (state == "all" or s.state == state)
                and (mentor is None or (s.mentor is not None and s.batch.mentor_assignment.faculty_id == mentor))
            ]
        if mentor is not None:
            from apps.academics.models import Faculty

            ctx["mentor_filter"] = Faculty.objects.select_related("user").filter(pk=mentor).first()
    ctx["title"] = (
        "Mentor evaluations past their deadline"
        if state == "late_marks"
        else "Sections awaiting Batch formation"
        if state == "unformed"
        else STATE_TITLES[state]
    )
    ctx["count"] = len(ctx["rows"]) + len(ctx["late"]) + len(ctx["unformed"])
    return render(request, "dashboard/head_batches.html", ctx)


@login_required
def remind(request):
    """Preview, then send targeted reminders: Head → Mentors, Mentor → own Batches (plan phase 4)."""
    from django.http import Http404

    from . import remind as reminding

    role = roles.current_role(request)
    if not settings.APMS_TARGETED_REMINDERS or role not in (roles.HEAD, roles.MENTOR):
        raise Http404
    if request.method not in ("GET", "POST"):
        raise Http404
    semester = services.active_semester()
    data = request.POST if request.method == "POST" else request.GET
    if role == roles.HEAD:
        picked = [pk for pk in (_int(v) for v in data.getlist("mentor")) if pk is not None]
        plan = reminding.head_plan(semester, picked) if semester else []
        kind, back = "reminder.mentor", "/?view=mentors#progress"
    else:
        picked = [pk for pk in (_int(v) for v in data.getlist("batch")) if pk is not None]
        plan = reminding.mentor_plan(request.user, semester, picked) if semester else []
        kind, back = "reminder.batch", "/#my-batches"
    ctx = {"role": role, "picked": picked, "back": back, "plan": reminding.mark_duplicates(plan)}
    if request.method == "POST":
        sent, skipped, gone = reminding.send(plan, data.getlist("task"), kind)
        ctx.update(done=True, sent=sent, skipped=skipped, gone=gone)
    ctx["recipients"] = len({p.recipient.pk for p in ctx["plan"] if not p.duplicate})
    ctx["sendable"] = sum(1 for p in ctx["plan"] if not p.duplicate)
    return render(request, "dashboard/remind.html", ctx)
