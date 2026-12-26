from types import SimpleNamespace

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.template.defaultfilters import pluralize
from django.views.decorators.http import require_GET, require_POST

from apps.academics.models import Faculty, branch_choices
from apps.audit.services import record
from apps.batches import workspace
from apps.batches.models import Batch, SectionOffering
from apps.core import roles
from apps.core.navigation import safe_next
from apps.core.permissions import can, require
from apps.notifications import reminders

from . import admin_home, chairman, overview, people, principal, services, stuck

TEMPLATES = {
    roles.ADMIN: "dashboard/admin.html",
    roles.HEAD: "dashboard/head.html",
    roles.HOD: "dashboard/hod.html",
    roles.PRINCIPAL: "dashboard/principal.html",
    roles.CHAIRMAN: "dashboard/chairman.html",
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
    elif role == roles.ADMIN:
        context = admin_home.context(request.user)
    elif role == roles.HOD:
        from .hod_views import home_context

        context = home_context(request)
    elif role == roles.PRINCIPAL:
        context = principal.context(request)
    elif role == roles.CHAIRMAN:
        context = chairman.context()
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


@login_required
@require_GET
def find_person(request):
    """What "Find a person" on the Admin dashboard shows: a fragment, fetched as Admin types."""
    require(request.user, "user.reset_password")
    query = request.GET.get("q", "").strip()
    rows, total = people.find(query, services.active_semester())
    return render(request, "dashboard/_people_found.html", {"rows": rows, "total": total, "query": query})


STATE_TITLES = {
    "overdue": "Overdue student submissions",
    "awaiting": "Awaiting Mentor",
    "blocked": "Blocked",
    "changes": "Changes requested",
    "due_soon": "Due soon",
    "on_track": "On track",
    "closed": "Completed and closed",
    "all": "All Batches",
    "late_marks": "Mentor evaluations past their deadline",
    "unformed": "Sections awaiting Batch formation",
    "leader": "Batches that cannot send a project title",
    "title": "Project titles waiting for a Mentor",
}
BATCHES_PER_PAGE = 50


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _in_place(offerings, year, branch):
    """Section offerings of one Year and branch; branch 0 is the Prime Sections."""
    if year is not None:
        offerings = offerings.filter(year=year)
    if branch is not None:
        offerings = offerings.filter(branch=branch) if branch else offerings.filter(branch__isnull=True)
    return offerings


PLACE = ("offering__year", "offering__branch", "offering__section", "mentor_assignment__faculty__user")


def _found(state, semester, offerings, mentor):
    """What the list shows, as a list or an ordered queryset: the records its count is made from."""
    if state == "unformed":
        wanted = set(offerings.values_list("pk", flat=True))
        return [offering for offering in overview.awaiting_formation(semester) if offering.pk in wanted]
    batches = Batch.objects.filter(offering__in=offerings)
    if mentor is not None:
        batches = batches.filter(mentor_assignment__active=True, mentor_assignment__faculty=mentor)
    if state == "late_marks":
        return overview.overdue_evaluations(semester, batch_ids=batches.values("pk"))
    if state == "leader":
        order = ("offering__year__year_number", "offering__branch__code", "offering__section__code", "number")
        found = stuck.leader_blocked(semester).filter(pk__in=batches.values("pk"))
        return found.select_related(*PLACE, "project", "leader__user").order_by("-other_in", *order)
    if state == "title":
        found = stuck.titles_waiting(semester).filter(project__batch__in=batches.values("pk"))
        return found.select_related("project__batch", *(f"project__batch__{path}" for path in PLACE))
    states = overview.batch_states(semester, batch_ids=batches.values("pk"))
    return [s for s in states if state in ("all", s.state)]


def _rows(state, records):
    """One page of `_found` as rows with a `batch`."""
    if state == "title":
        return [
            overview.BatchState(p.project.batch, overview.AWAITING, "Project title to review", p.submitted_at)
            for p in records
        ]
    if state != "leader":
        return records
    in_already = {}
    for member in (
        stuck.members_in()
        .filter(batch__in=[batch.pk for batch in records])
        .select_related("enrollment__student__user")
        .order_by("-enrollment__student__user__last_login")
    ):
        in_already.setdefault(member.batch_id, member.enrollment.student)
    return [
        SimpleNamespace(batch=batch, why=stuck.why_leader(batch), other=in_already.get(batch.pk)) for batch in records
    ]


@login_required
def head_batches(request):
    """The Batches behind one dashboard count, with Section, current Mentor and reason (plan phase 3).

    The rows are the same records the count was made from, so the count always equals the rows.
    Unknown or stale filters fall back to every Batch rather than an error.
    """
    if roles.current_role(request) not in (roles.HEAD, roles.ADMIN):
        raise Http404
    semester = services.active_semester()
    state = request.GET.get("state", "all")
    if state not in STATE_TITLES:
        state = "all"
    year, branch, mentor = (_int(request.GET.get(key)) for key in ("year", "branch", "mentor"))
    ctx = {"semester": semester, "state": state, "title": STATE_TITLES[state]}
    if semester is not None:
        offerings = SectionOffering.objects.filter(semester=semester)
        page = Paginator(
            _found(state, semester, _in_place(offerings, year, branch), mentor), BATCHES_PER_PAGE
        ).get_page(request.GET.get("page"))
        query = request.GET.copy()
        query.pop("page", None)
        formed = list(offerings.filter(batches__isnull=False).distinct().select_related("year", "branch"))
        shown = _rows(state, list(page.object_list))
        ctx.update(
            count=page.paginator.count,
            page=page,
            querystring=query.urlencode(),
            rows=shown if state not in ("late_marks", "unformed") else [],
            late=shown if state == "late_marks" else [],
            unformed=shown if state == "unformed" else [],
            year=year,
            branch=branch,
            mentor=mentor,
            years=sorted({o.year for o in formed}, key=lambda y: y.year_number),
            branches=branch_choices(o.branch for o in formed),
            has_prime=any(o.branch_id is None for o in formed),
            mentor_filter=Faculty.objects.select_related("user").filter(pk=mentor).first() if mentor else None,
        )
    return render(request, "dashboard/head_batches.html", ctx)


def _batch_page(request):
    """(link, label) of the Batch whose Remind button opened the page, if any."""
    batch = Batch.objects.select_related("offering__semester").filter(pk=_int(request.GET.get("from"))).first()
    if batch is None or not can(request.user, "batch.view_section", batch.offering):
        return None
    url = workspace.section_url(batch.offering, view="batches", back=workspace.safe_back(request), batch=batch.pk)
    return url, f"Batch {batch.number}"


@login_required
def remind(request):
    """Preview, then send targeted reminders: Head → Mentors, Mentor → own Batches (plan phase 4)."""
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
    back, back_label = _batch_page(request) or (back, "Dashboard")
    ctx = {
        "role": role, "picked": picked, "back": back, "back_label": back_label,
        "plan": reminding.mark_duplicates(plan),
    }
    if request.method == "POST":
        sent, skipped, gone = reminding.send(plan, data.getlist("task"), kind)
        ctx.update(done=True, sent=sent, skipped=skipped, gone=gone)
    ctx["recipients"] = len({p.recipient.pk for p in ctx["plan"] if not p.duplicate})
    ctx["sendable"] = sum(1 for p in ctx["plan"] if not p.duplicate)
    return render(request, "dashboard/remind.html", ctx)


@login_required
@require_POST
def remind_mentors(request):
    """Admin reminds every Mentor, or one, of all the decisions that wait for them."""
    from . import remind as reminding

    if not settings.APMS_TARGETED_REMINDERS or roles.current_role(request) != roles.ADMIN:
        raise Http404
    semester = services.active_semester()
    told = {}
    if semester is not None:
        bundles = reminding.waiting_on_mentors(
            overview.batch_states(semester), stuck.titles_waiting(semester), _int(request.POST.get("mentor"))
        )
        told = reminders.deliver_bundles(
            bundles, "reminder.mentor", "Reminder: Batches are waiting for your decision", "/#my-batches"
        )
    if told:
        n = len(told)
        record(request.user, "mentor.remind", semester, new={"mentors": n})
        messages.success(request, f"{n} Mentor{pluralize(n)} reminded.")
    else:
        messages.info(
            request,
            "Nobody was reminded: each Mentor was told in the last 24 hours, never signed in, or has nothing waiting.",
        )
    return redirect(safe_next(request) or "dashboard:home")
