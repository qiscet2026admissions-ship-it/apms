from collections import Counter, defaultdict
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Prefetch, Window
from django.db.models.functions import RowNumber
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.academics.models import (
    Branch,
    Faculty,
    Section,
    YearDefinition,
    branch_choices,
    prime_numeral,
    section_choices,
    section_sort_key,
)
from apps.core import roles
from apps.core.navigation import safe_next
from apps.core.permissions import ActionNotAllowed, can, require
from apps.notifications.models import Notification
from apps.years.models import SemesterProject

from . import changes, paste, services, workspace
from .forms import BatchReassignmentForm, StudentAdditionForm, StudentRemovalForm, StudentTransferForm
from .models import (
    Batch,
    BatchChangeRequest,
    BatchMember,
    FormationReminderConfig,
    MentorAssignment,
    SectionOffering,
    YearCoordinator,
)
from .policies import mentor_assignment_for, semester_closed
from .workspace import to_int as _int


def _return_to(request, batch):
    """Send the mentor back to the roster they acted from."""
    target = request.POST.get("return")
    if target == "edit":
        return redirect(workspace.with_query(
            reverse("batches:edit", args=[batch.pk]), {"back": workspace.safe_back(request)}
        ))
    if target == "project":
        return redirect("projects:detail", batch.project.pk)
    return redirect(_board_target(request, batch.offering, batch))


def _form_errors(form):
    parts = [str(err) for err in form.non_field_errors()]
    parts.extend(str(err) for field in form for err in field.errors)
    return " ".join(parts) or "Check the move and try again."


def _apply_roster_controls(user, batch, enrollments):
    controls = changes.roster_controls(user, batch, enrollments)
    batch.may_set_leader = controls["may_set_leader"]
    batch.move_destinations = controls["destinations"]
    batch.move_needs_reason = controls["needs_reason"]
    batch.leader_replacements = controls["replacements"]
    return controls


# ------------------------------------------------------- mentor assignment


def _semesters():
    return SemesterProject.objects.filter(academic_year__status="ACTIVE").select_related("academic_year")


def _row_anchor(year_id, branch_id, section_id):
    return f"row-{year_id}-{branch_id or 0}-{section_id}"


PER_PAGE = 50


def _group_label(year, branch, one_year):
    code = branch.code if branch is not None else "Prime"
    return code if one_year else f"{year} · {code}"


@login_required
def mentor_assignment(request):
    semesters = list(_semesters())
    if not semesters:
        messages.info(request, "Activate an academic year before assigning Mentors.")
        return redirect("years:list")
    semester = next((s for s in semesters if s.pk == _int(request.GET.get("semester"))), None) or next(
        (s for s in semesters if s.status == "ACTIVE"), semesters[0]
    )
    require(request.user, "mentor.assign", semester)
    filters = {k: request.GET.get(k, "") for k in ("year", "branch", "section", "without", "mentor")}

    if request.method == "POST":
        anchor = ""
        try:
            action = request.POST.get("action")
            if action == "assign":
                year = get_object_or_404(YearDefinition, pk=request.POST.get("year"))
                section = get_object_or_404(Section, pk=request.POST.get("section"))
                branch = Branch.objects.filter(pk=_int(request.POST.get("branch"))).first()
                if branch is None and not prime_numeral(section.code):
                    raise ActionNotAllowed("Choose a Branch.")
                anchor = _row_anchor(year.pk, branch.pk if branch else None, section.pk)
                faculty = Faculty.objects.filter(pk=_int(request.POST.get("faculty"))).first()
                if faculty is None:
                    raise ActionNotAllowed("Choose a Mentor.")
                assignment = services.assign_mentor(request.user, semester, year, branch, section, faculty)
                messages.success(request, f"{faculty.user.full_name} assigned to {assignment.offering}.")
            elif action == "remove":
                assignment = get_object_or_404(MentorAssignment, pk=request.POST.get("assignment"), active=True)
                o = assignment.offering
                anchor = _row_anchor(o.year_id, o.branch_id, o.section_id)
                services.remove_mentor(request.user, assignment)
                messages.success(request, f"{assignment.faculty.user.full_name} removed from {o}.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        kept = {"keep": anchor} if anchor else {}  # the row just changed stays in view, even if now filtered out
        query = urlencode({"semester": semester.pk, **{k: v for k, v in filters.items() if v}, **kept})
        return redirect(f"{request.path}?{query}" + (f"#{anchor}" if anchor else ""))

    # Every Year + Branch + Section that has Active students in this semester.
    branches = Branch.objects.in_bulk()
    sections = Section.objects.in_bulk()
    offerings = {
        (o.year_id, o.branch_id, o.section_id): o
        for o in SectionOffering.objects.filter(semester=semester)
        .annotate(batch_total=Count("batches", distinct=True))
        .prefetch_related(
            Prefetch(
                "mentor_assignments",
                # n_batches: a Mentor with Batches can be replaced but not removed.
                queryset=MentorAssignment.objects.filter(active=True)
                .select_related("faculty__user")
                .annotate(n_batches=Count("batches")),
                to_attr="active_mentors",
            )
        )
    }
    faculty = list(
        Faculty.objects.filter(status="ACTIVE", user__userrole__role__code=roles.MENTOR).select_related(
            "user", "department"
        )
    )
    # Each Mentor's Sections this semester, shown in every Mentor dropdown (one query).
    load = dict(
        MentorAssignment.objects.filter(offering__semester=semester, active=True)
        .values_list("faculty")
        .annotate(n=Count("pk"))
        .order_by()
    )
    for f in faculty:
        f.load = load.get(f.pk, 0)
    busy = sorted((f for f in faculty if f.load), key=lambda f: f.user.full_name)
    if filters["mentor"] not in {str(f.pk) for f in busy}:
        filters["mentor"] = ""
    all_cohorts = services.cohorts(semester)

    def mentors_of(year, branch_id, section_id):
        offering = offerings.get((year.pk, branch_id, section_id))
        return offering.active_mentors if offering else []

    def row_name(year, branch, section):
        if branch is None:
            return f"{year} · {section.label}"
        return f"{year} · {branch.code} · Section {section.code}"

    # Years with their count of Sections still without a Mentor; the page opens on the first year with any.
    gaps = {}
    for year, branch_id, section_id, _n in all_cohorts:
        gaps.setdefault(year, 0)
        if not mentors_of(year, branch_id, section_id):
            gaps[year] += 1
    years = sorted(gaps, key=lambda y: y.year_number)
    if "year" not in request.GET:
        first = next((y for y in years if gaps[y]), years[0] if years else None)
        filters["year"] = str(first.pk) if first else "all"
    rows = []
    for year, branch_id, section_id, n in all_cohorts:
        if filters["year"] not in ("", "all") and str(year.pk) != filters["year"]:
            continue
        if filters["branch"] and str(branch_id or 0) != filters["branch"]:
            continue
        if filters["section"] and str(section_id) != filters["section"]:
            continue
        branch = branches.get(branch_id)
        offering = offerings.get((year.pk, branch_id, section_id))
        mentors = mentors_of(year, branch_id, section_id)
        anchor = _row_anchor(year.pk, branch_id, section_id)
        assigned = {a.faculty_id for a in mentors}
        hidden = filters["without"] and mentors or filters["mentor"] and int(filters["mentor"]) not in assigned
        if hidden and anchor != request.GET.get("keep"):
            continue
        rows.append(
            {
                "year": year,
                "branch": branch,
                "section": sections[section_id],
                "department": branch.department.code if branch is not None else "",
                "students": n,
                "offering": offering,
                "mentors": mentors,
                "anchor": anchor,
                "name": row_name(year, branch, sections[section_id]),
                "choices": [f for f in faculty if f.pk not in assigned],
            }
        )
    rows.sort(
        key=lambda r: (
            r["year"].year_number,
            r["branch"] is None,
            "" if r["branch"] is None else r["branch"].code,
            *section_sort_key(r["section"]),
        )
    )
    # Forms post back to the filters on screen, so the redirect keeps the same year.
    here = urlencode({"semester": semester.pk, **{k: v for k, v in filters.items() if v}})
    keep_row = request.GET.get("keep")
    number = request.GET.get("page")
    if keep_row and any(r["anchor"] == keep_row for r in rows):  # the row just changed opens on its page
        number = next(i for i, r in enumerate(rows) if r["anchor"] == keep_row) // PER_PAGE + 1
    page = Paginator(rows, PER_PAGE).get_page(number)
    one_year = len({r["year"].pk for r in rows}) <= 1
    # A student or Batch count that is the same for every listed Section is said once, above the table.
    students = {r["students"] for r in rows}
    batch_counts = {
        r["offering"].batch_total if r["offering"] and r["offering"].formation_status == "FINALISED" else None
        for r in rows
    }
    same = {
        "students": students.pop() if len(rows) > 1 and len(students) == 1 else None,
        "batches": next(iter(batch_counts)) if len(rows) > 1 and len(batch_counts) == 1 else None,
    }
    for r in page.object_list:
        r["group"] = _group_label(r["year"], r["branch"], one_year)
    return render(
        request,
        "batches/mentor_assignment.html",
        {
            "semester": semester,
            "semesters": semesters,
            "rows": page.object_list,
            "page": page,
            "querystring": here,
            "shown": len(rows),
            "same": same,
            "filters": filters,
            "years": [(y, gaps[y]) for y in years],
            "here": here,
            "branches": branch_choices(branches.values()),
            # Only the Section codes that have students this semester.
            "sections": section_choices(sections[c[2]] for c in all_cohorts),
            "mentors": busy,
            "total": len(all_cohorts),
        },
    )


@login_required
def replace_mentor(request, pk):
    assignment = get_object_or_404(
        MentorAssignment.objects.select_related("faculty__user", "offering"), pk=pk, active=True
    )
    require(request.user, "mentor.assign", assignment.offering.semester)
    from apps.reviews.models import ReviewerAssignment

    offering = assignment.offering
    co_mentors = offering.mentor_assignments.filter(active=True).values("faculty")
    reviewers = ReviewerAssignment.objects.filter(batch__mentor_assignment=assignment).values("reviewer")
    choices = list(  # never the Section's other Mentors, nor a Reviewer of these Batches
        Faculty.objects.filter(status="ACTIVE", user__userrole__role__code=roles.MENTOR)
        .exclude(pk__in=co_mentors)
        .exclude(pk__in=reviewers)
        .select_related("user", "department")
        .order_by("user__full_name")
    )
    load = dict(
        MentorAssignment.objects.filter(offering__semester=offering.semester, active=True)
        .values_list("faculty")
        .annotate(n=Count("pk"))
        .order_by()
    )
    for f in choices:
        f.load = load.get(f.pk, 0)
    # Back to the same filters and row on the Mentors page.
    keys = ("semester", "year", "branch", "section", "without", "mentor", "keep")
    kept = {k: request.GET[k] for k in keys if request.GET.get(k)}
    kept.setdefault("semester", offering.semester_id)
    back = f"{reverse('batches:mentor_assignment')}?{urlencode(kept)}" + (f"#{kept['keep']}" if "keep" in kept else "")
    if request.method == "POST":
        try:
            target = services.replace_mentor(
                request.user, assignment, get_object_or_404(Faculty, pk=request.POST.get("faculty"))
            )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        else:
            messages.success(request, f"{target.faculty.user.full_name} now mentors {offering}.")
            return redirect(back)
    moving = assignment.batches.count()
    return render(
        request,
        "batches/replace_mentor.html",
        {
            "assignment": assignment,
            "choices": choices,
            "back": back,
            "moving": moving,
            "current": [("Current Mentor", assignment.faculty.user.full_name), ("Batches", moving)],
        },
    )


# --------------------------------------------------------- batch formation


LIST_FILTERS_FROM = 9  # filters appear once a list is longer than a screen

EXPORTS = {
    "students": "Student-wise",
    "batches": "Batch-wise",
    "mentors": "Mentor-wise",
    "pending": "Pending work",
}
SUMMARY_COUNTS = (
    "sections", "finalised", "awaiting", "unassigned", "batches", "students", "mentors", "changes",
)


def _overview_links(state, year, counts):
    links = {}
    for key in SUMMARY_COUNTS:
        if not counts[key]:
            continue
        if key == "changes":
            filters = {k: state[k] for k in workspace.FILTER_KEYS}
            filters["year"] = year or filters["year"]
            back = urlencode({k: v for k, v in state.items() if v})
            links[key] = workspace.with_query(
                reverse("batches:changes"), {**filters, "back": back}, "pending-title"
            )
        else:
            links[key] = workspace.with_query(
                reverse("batches:formation"), {**state, "open": year or "0", "focus": key}, "batch-selection"
            )
    return links


def _mentor_workload(offerings):
    rows = {}
    for offering in offerings:
        if offering.tile.key == "awaiting":
            mentors, task = offering.pending_mentors, "Confirm Batches"
        elif offering.tile.key == "unassigned":
            mentors, task = offering.active_mentors, "Assign students"
        else:
            continue
        for assignment in mentors:
            user = assignment.faculty.user
            row = rows.setdefault(user.pk, {"user": user, "tasks": [], "history": []})
            row["tasks"].append({"offering": offering, "label": task, "allocate": offering.tile.key == "unassigned"})

    if rows:
        notes = Notification.objects.filter(user_id__in=rows, notification_type="batch.remind")
        if offerings[0].semester.activated_at:
            notes = notes.filter(created_at__gte=offerings[0].semester.activated_at)
        notes = notes.annotate(
            recent_for_mentor=Window(
                expression=RowNumber(), partition_by=[F("user_id")], order_by=[F("created_at").desc(), F("pk").desc()]
            )
        ).filter(recent_for_mentor__lte=5)
        for note in notes:
            rows[note.user_id]["history"].append(note)
    return sorted(rows.values(), key=lambda row: row["user"].full_name.casefold())


def _section_action(user, offering, back, *, oversees):
    """Link to the relevant section task using the existing permission rules."""
    if offering.decisions:
        return {
            "label": "Review request" if offering.decisions == 1 else "Review requests",
            "url": workspace.section_url(offering, view="requests", back=back),
            "primary": True,
        }
    if offering.tile.reason == "No mentor" and can(user, "mentor.assign", offering.semester):
        return {"label": "Assign mentor", "url": workspace.mentor_setup_url(offering), "primary": True}
    if offering.tile.key == "unassigned":
        may_allocate = offering.batch_count and can(user, "batch.allocate", offering)
        may_create = not oversees and can(user, "batch.create", offering)
        if may_allocate or may_create:
            return {
                "label": "Assign students" if may_allocate else "Form batches",
                "url": workspace.section_url(offering, view="batches", back=back, anchor="assign-students"),
                "primary": True,
            }
    if offering.mine_pending and can(user, "batch.confirm", offering):
        return {
            "label": "Confirm batches",
            "url": workspace.section_url(offering, back=back, anchor="section-formation"),
            "primary": True,
        }
    if oversees and offering.tile.key in ("awaiting", "unassigned"):
        return {"label": "Remind mentors", "remind": True, "primary": True}
    if offering.batch_count:
        return {"label": "View batches", "url": workspace.section_url(offering, view="batches", back=back)}
    return {}


def _selection(request, offerings):
    focus = request.GET.get("focus", "")
    if focus not in workspace.FOCUSES:
        focus = "pending" if request.GET.get("view") == "work" else ""
    open_year = request.GET.get("open", "0" if focus == "pending" else None)
    if open_year is None or (open_year != "0" and not any(str(o.year_id) == open_year for o in offerings)):
        first = next((o for o in offerings if o.tile.key != "finalised"), None)
        first = first or next(iter(offerings), None)
        open_year = str(first.year_id) if first else ""
    return focus, open_year


def _selection_page(request, offerings, focus, back):
    back += "&return_anchor=batch-selection"
    if focus in ("unassigned", "students"):
        students = workspace.roster_students(offerings, unassigned=focus == "unassigned")
        page = Paginator(students, PER_PAGE).get_page(request.GET.get("page"))
        rows = workspace.student_rows(offerings, page.object_list)
        for row in rows:
            row.update(actions=workspace.student_actions(request.user, row, back))
    elif focus == "batches":
        page = Paginator(workspace.batches_for(offerings), PER_PAGE).get_page(request.GET.get("page"))
        rows = [
            {"batch": batch, "offering": batch.offering, "href": workspace.section_url(
                batch.offering, view="batches", back=back, anchor=f"batch-{batch.pk}", batch=batch.pk
            )}
            for batch in page.object_list
        ]
    elif focus == "mentors":
        page = Paginator(list(workspace.mentor_rows(offerings)), PER_PAGE).get_page(request.GET.get("page"))
        rows = page.object_list
        for row in rows:
            row["href"] = workspace.section_url(row["offering"], back=back, anchor=f"mentor-{row['assignment'].pk}")
    else:
        return {}
    return {
        "selection_rows": rows, "selection_page": page, "selection_title": {
            "unassigned": "Unassigned students", "students": "Students", "mentors": "Mentors", "batches": "Batches",
        }[focus],
    }


@login_required
def formation_index(request):
    """Browse the active semester by section, with direct links to the work in each section."""
    offerings, not_started = workspace.offerings_for(request.user)
    oversees = can(request.user, "batch.remind")
    if request.method == "GET" and not oversees and not not_started and not request.GET and len(offerings) == 1:
        _, decisions = workspace.change_counts(request.user, offerings)
        return redirect(workspace.section_url(offerings[0], view="requests" if decisions else ""))

    filters = {key: request.GET.get(key, "") for key in workspace.FILTER_KEYS}
    filtered = any(v for k, v in filters.items() if k != "year") or filters["year"] not in ("", "all")
    placed = workspace.apply_filters(offerings, filters)
    focus, open_year = _selection(request, placed)
    pending_counts, decisions = workspace.change_counts(request.user, offerings)
    selected = workspace.focus_offerings(placed, focus, open_year, decisions=decisions)

    if request.method == "POST":
        try:
            action = request.POST.get("action")
            if action in ("remind", "remind_user", "remind_section"):
                target = None
                if action == "remind_user":
                    target = _int(request.POST.get("user"))
                    if target is None:
                        raise ActionNotAllowed("Choose a Mentor.")
                elif action == "remind_section":
                    section_id = _int(request.POST.get("offering"))
                    selected = [o for o in selected if section_id is not None and o.pk == section_id]
                    if not selected:
                        raise ActionNotAllowed("Choose a Section in this list.")
                n = services.remind_mentors(request.user, selected, recipient_id=target)
                messages.success(request, f"Reminded {n} Mentor{'s' if n != 1 else ''}.")
            elif action == "reminder_settings":
                require(request.user, "batch.configure_reminders")
                _save_reminder_settings(request)
                messages.success(request, "Reminder settings saved.")
            else:
                return HttpResponseBadRequest("Unknown action.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(safe_next(request) or request.get_full_path())

    forming = any(o.tile.key != "finalised" for o in offerings)
    landing_view = request.GET.get("view")
    if landing_view not in workspace.VIEWS:
        landing_view = "formation" if forming else "management"
    search_query = request.GET.get("q", "").strip()
    state = {"view": landing_view, "open": open_year, "focus": focus, **filters, "q": search_query}
    selection_query = urlencode({k: v for k, v in state.items() if v})
    return_query = selection_query
    if request.GET.get("page"):
        return_query += "&" + urlencode({"page": request.GET["page"]})

    year_rows, year_totals = workspace.year_rows(placed, pending_counts)
    for row in year_rows:
        row["links"] = _overview_links(state, str(row["year"].pk), row)
    year_totals["links"] = _overview_links(state, "", year_totals)

    for o in placed:
        o.href = workspace.section_url(o, back=return_query)
    section_page = Paginator(selected, PER_PAGE).get_page(request.GET.get("page"))
    if not search_query and focus not in ("unassigned", "students", "batches", "mentors"):
        for o in section_page:
            o.decisions = decisions[o.pk]
            o.action = _section_action(request.user, o, return_query, oversees=oversees)

    scope_filters = {key: value for key, value in filters.items() if key != "todo"}
    scope = workspace.apply_filters(offerings, scope_filters) if filters["todo"] else placed
    scope_url = {"view": landing_view, **scope_filters}
    pending = workspace.focus_offerings(scope, "pending", "0", decisions=decisions)
    status_choices = [
        {"label": "All sections", "count": len(scope), "key": "", "url": workspace.with_query(request.path, scope_url)},
        {"label": "Pending", "count": len(pending), "key": "pending",
         "url": workspace.with_query(request.path, {**scope_url, "focus": "pending", "open": "0"})},
        {"label": "Finalised", "count": sum(o.tile.key == "finalised" for o in scope), "key": "finalised",
         "url": workspace.with_query(request.path, {**scope_url, "focus": "finalised", "open": "0"})},
    ]
    active_status = focus if not filters["todo"] and (not focus or open_year == "0") else None
    scoped_heading = focus and (open_year != "0" or focus not in ("pending", "finalised"))
    workload = _mentor_workload(selected) if oversees and not search_query else []
    may_configure = can(request.user, "batch.configure_reminders")
    config = (FormationReminderConfig.objects.first() or FormationReminderConfig()) if may_configure else None
    changes_url = workspace.with_query(reverse("batches:changes"), {"back": return_query})
    show_year_totals = request.GET.get("totals") == "1"
    totals_url = workspace.with_query(
        request.path, {**scope_url, "totals": "" if show_year_totals else "1"},
        "" if show_year_totals else "batch-year-totals",
    )
    return render(request, "batches/index.html", {
        "compact_layout": True, "filters": filters, "filtered": filtered,
        "show_filters": len(offerings) >= LIST_FILTERS_FROM or filtered,
        "selection_query": selection_query, "return_query": return_query,
        "filter_query": urlencode({k: v for k, v in filters.items() if v}),
        "clear_search_query": urlencode({k: v for k, v in state.items() if v and k != "q"}),
        "clear_filters_url": workspace.with_query(
            request.path, {"view": landing_view, "focus": focus, "open": open_year if focus else ""}
        ),
        "clear_selection_url": workspace.with_query(request.path, {"view": landing_view, **filters}),
        "open_year": open_year, "focus": focus, "exports": EXPORTS,
        "may_configure_reminders": may_configure, "reminder_config": config,
        "changes_url": changes_url, "change_count": sum(decisions.values()),
        "years": list(dict.fromkeys(o.year for o in offerings)),
        "branches": branch_choices(o.branch for o in offerings),
        "has_prime": any(o.branch_id is None for o in offerings),
        "sections": section_choices(o.section for o in offerings),
        "landing_view": landing_view, "status_choices": status_choices,
        "active_status": active_status, "scoped_heading": scoped_heading,
        "year_rows": year_rows, "year_totals": year_totals,
        "show_year_totals": show_year_totals, "totals_url": totals_url,
        "search_query": search_query,
        "search_results": workspace.search_results(
            request.user, offerings, search_query, return_query + "&return_anchor=batch-search-results"
        ) if search_query else [],
        "section_page": section_page,
        "workload": workload, "not_started": not_started,
        **_selection_page(request, selected, focus, return_query),
    })


def _save_reminder_settings(request):
    days = _int(request.POST.get("frequency_days")) or 0
    hour = _int(request.POST.get("hour"))
    if days < 1 or days > 30:
        raise ActionNotAllowed("Frequency is between 1 and 30 days.")
    if hour is None or hour < 0 or hour > 23:
        raise ActionNotAllowed("Choose an hour from 0 to 23.")
    config = FormationReminderConfig.load()
    config.frequency_days = days
    config.hour = hour
    config.paused = request.POST.get("paused") == "1"
    config.save(update_fields=["frequency_days", "hour", "paused"])


def _section_view(request):
    """Batches, unless Requests is asked for. Links to the former Mentors and Students tabs open Batches."""
    view = request.POST.get("section_view") or request.GET.get("view")
    return view if view in workspace.SECTION_VIEWS else "batches"


def _board_target(request, offering, batch=None):
    """The Section page the viewer acted from; on the Batches tab, with that Batch open."""
    view = _section_view(request)
    return workspace.section_url(
        offering, view=view, back=workspace.safe_back(request),
        batch=batch.pk if batch and view == "batches" else None,
    )


def _section_roster(offering):
    roster = {
        e.student.roll_number.upper(): {"eligible": e.eligibility == "ELIGIBLE", "enrollment_id": e.pk}
        for e in offering.enrollments.select_related("student")
    }
    members = BatchMember.objects.filter(batch__offering=offering).select_related("batch", "enrollment__student")
    taken = {member.enrollment.student.roll_number.upper(): member.batch.number for member in members}
    return roster, taken, set(offering.batches.values_list("number", flat=True))


def _check_paste(request, offering, *, edited):
    paste_text = request.POST.get("paste", "")
    first = request.POST.get("first_leader") == "1"
    _, drafts = paste.parse_paste(paste_text, first_is_leader=first)
    roster, taken, used = _section_roster(offering)
    paste.number_drafts(drafts, used)
    options = []
    for index, draft in enumerate(drafts):
        posted = Counter(request.POST.getlist(f"b{index}_members"))
        choices = []
        leaders = {}
        for roll in draft.rolls:
            enrollment_id = roster.get(roll, {}).get("enrollment_id")
            value = str(enrollment_id) if enrollment_id is not None else f"roll:{roll}"
            choices.append({"roll": roll, "value": value, "checked": not edited or posted[value] > 0})
            posted[value] -= 1
            if enrollment_id is not None:
                leaders[str(enrollment_id)] = roll
        options.append((choices, leaders))
        if edited:
            draft.number = _int(request.POST.get(f"b{index}_number"))
            draft.rolls = [choice["roll"] for choice in choices if choice["checked"]]
            draft.leader = leaders.get(request.POST.get(f"b{index}_leader"))
            if draft.leader is not None:
                draft.conflict = False
    rows = paste.validate_drafts(drafts, roster, taken, used, min_size=services.MIN_SIZE)
    for row, (choices, leaders) in zip(rows, options, strict=True):
        row["members"] = choices
        row["leaders"] = leaders.items()
    return {
        "paste_text": paste_text, "paste_first": first,
        "paste_rows": rows,
        "paste_ok": bool(rows) and all(not row["errors"] for row in rows),
        "paste_empty": not rows,
    }


def _member_ids(request):
    return [int(value) for value in request.POST.getlist("members") if value.isdecimal()]


def _allocate_preview(request, offering):
    ids = _member_ids(request)
    batch = offering.batches.select_related("mentor_assignment__faculty__user").filter(
        pk=_int(request.POST.get("batch"))
    ).first()
    if batch is None:
        raise ActionNotAllowed("Choose a Batch in this Section.")
    students = services.allocation_students(request.user, batch, ids)
    return {
        "allocate_preview": {"batch": batch, "students": students, "new_size": batch.members.count() + len(students)},
    }


def _mark_removable(batches, waiting):
    """Give each member their Remove link, or the request already waiting. Marks keep a student in (see changes)."""
    changing = [batch for batch in batches if batch.may_change_members]
    marked = changes.members_with_marks(changing) if changing else set()
    for batch in changing:
        members = list(batch.members.all())
        for member in members:
            enrollment = member.enrollment
            enrollment.waiting = waiting.get(enrollment.pk)
            if member.pk in marked or enrollment.waiting:
                continue
            enrollment.remove_url = f"{batch.remove_url}&student={enrollment.pk}"
            # A Leader needs a successor and a Batch of two cannot shrink: those open the full page.
            enrollment.quick_remove = batch.leader_id != enrollment.student_id and len(members) > services.MIN_SIZE


def _add_rows(user, offering, batches, waiting):
    """Students of the Section for the Add search: those without a Batch first, then each Batch's."""
    if not any(batch.may_change_members for batch in batches):
        return []
    asked = {change.enrollment.student_id for change in waiting if change.enrollment_id}
    rows = [
        {"student": student, "waiting": student.pk in asked}
        for student in changes.students_without_batch(offering).select_related("user").order_by("roll_number")
    ]
    for batch in batches:
        closed = getattr(batch, "project", None) is not None and batch.project.is_closed
        for member in batch.members.all():
            student = member.enrollment.student
            rows.append({
                "student": student, "batch": batch, "waiting": student.pk in asked, "closed": closed,
                "leader": batch.leader_id == student.pk,
                # An Admin move decides which Batch keeps each review (BR-71), so it has its own preview.
                "move_url": f"{reverse('batches:admin_move', args=[batch.pk])}?view=batches&student={student.pk}"
                if can(user, "batch.correct", batch) else "",
            })
    return rows


def _mentor_groups(batches, mentors, confirmations, offering, summary, my_assignment, pending):
    """The list's groups: each Mentor with their Batches, the viewer's own first."""
    by_mentor = defaultdict(list)
    for batch in batches:
        by_mentor[batch.mentor_assignment_id].append(batch)
    active = {mentor.pk for mentor in mentors}
    # A Batch whose Mentor was replaced or left still needs a place.
    former = {b.mentor_assignment_id: b.mentor_assignment for b in batches if b.mentor_assignment_id not in active}
    waiting = {mentor.pk for mentor in pending}
    forming = offering.formation_status == SectionOffering.Status.OPEN
    groups = []
    for mentor in [*mentors, *former.values()]:
        confirmation = confirmations.get(mentor.pk)
        state = ""
        if confirmation and confirmation.reopen_requested:
            state = "Reopen requested"
        elif forming and confirmation and confirmation.confirmed:
            state = "Confirmed"
        elif forming and not summary.problems and mentor.pk in active:
            state = "Pending"
        groups.append({
            "assignment": mentor, "batches": by_mentor[mentor.pk], "state": state,
            "may_remind": mentor.pk in waiting,
        })
    mine = my_assignment.pk if my_assignment else None
    return sorted(groups, key=lambda group: group["assignment"].pk != mine)


def _matches(student, needle):
    return needle in student.roll_number.casefold() or needle in student.user.full_name.casefold()


def _state_action(role, batch, state, offering, back):
    """The next step on a Batch's status, for the viewer who can take it: (label, url), or None."""
    from apps.dashboard import overview
    from apps.dashboard.remind import REMINDABLE

    submission = state.extra.get("submission")
    if batch.is_mine and state.state == overview.AWAITING and submission:
        return "Review", reverse("projects:review", args=[submission])
    if not settings.APMS_TARGETED_REMINDERS or offering.semester.status != "ACTIVE":
        return None
    if role == roles.MENTOR and batch.is_mine and state.state in REMINDABLE:
        params = {"batch": batch.project.pk}
    elif role == roles.HEAD and state.state == overview.AWAITING and state.mentor is not None:
        params = {"mentor": batch.mentor_assignment.faculty_id}
    else:
        return None
    return "Remind", workspace.with_query(reverse("dashboard:remind"), {**params, "from": batch.pk, "back": back})


@login_required
def section_setup(request, year, branch, section):
    """Read-only formation board for a cohort that may still need a Mentor."""
    if request.method != "GET":
        return HttpResponseBadRequest("This Section is still being set up.")
    require(request.user, "batch.remind")
    offerings, _ = workspace.offerings_for(request.user)
    offering = next((
        o for o in offerings if o.year_id == year and (o.branch_id or 0) == branch and o.section_id == section
    ), None)
    if offering is None:
        raise Http404
    view = _section_view(request)
    back = workspace.safe_back(request)
    query = request.GET.get("student", "").strip()
    if offering.pk is not None:
        return redirect(workspace.section_url(offering, view=view, back=back, student=query))
    students = list(workspace.roster_students([offering]))
    needle = query.casefold()
    found = {student.pk for student in students if needle and _matches(student, needle)}
    return render(request, "batches/board.html", {
        "compact_layout": True, "offering": offering, "section_view": view,
        "back": back, "back_query": f"&{urlencode({'back': back})}" if back else "",
        "back_url": workspace.overview_url(back, offering.anchor),
        "summary": services.FormationSummary(offering.students, 0, []),
        "stage_label": "No mentor", "mentor_setup_url": workspace.mentor_setup_url(offering),
        "available": [{"student": student} for student in students],
        "student_query": query, "found": found, "no_match": bool(query and not found),
        "open_pane": "assign-students", "pane_chosen": bool(found), "show_unassigned": bool(found or not query),
    })


@login_required
def board(request, pk):
    offering = get_object_or_404(
        SectionOffering.objects.select_related("semester__academic_year", "year", "branch", "section"), pk=pk
    )
    require(request.user, "batch.view_section", offering)
    services.sync_enrollments(offering)
    my_assignment = mentor_assignment_for(request.user, offering)

    picked, picked_leader, picked_number = set(), None, None
    if request.method == "POST":
        action = request.POST.get("action")
        paste_preview = None
        try:
            if action == "create":
                picked = set(_member_ids(request))
                picked_leader = _int(request.POST.get("leader"))
                picked_number = _int(request.POST.get("number"))
                batch = services.create_batch(request.user, offering, picked_number or 0, sorted(picked), picked_leader)
                messages.success(request, f"Batch {batch.number} created.")
                return redirect(workspace.section_url(  # ready for the next one while students are left
                    offering, view="batches", back=workspace.safe_back(request), batch="new"
                ))
            elif action == "confirm":
                done = services.confirm_formation(request.user, offering)
                messages.success(request, "Batches finalised." if done else "Confirmed.")
            elif action in ("remind", "remind_user"):
                target = None
                if action == "remind_user":
                    target = _int(request.POST.get("user"))
                    if target is None:
                        raise ActionNotAllowed("Choose a Mentor.")
                n = services.remind_mentors(request.user, [offering], recipient_id=target)
                messages.success(request, f"Reminded {n} Mentor{'s' if n != 1 else ''}.")
            elif action == "reopen":
                done = services.request_reopen(request.user, offering)
                messages.success(request, "Batches reopened." if done else "Reopen requested.")
            elif action in ("preview_paste", "check_paste", "create_pasted"):
                require(request.user, "batch.create", offering)
                if my_assignment is None:
                    raise ActionNotAllowed("Only the Section's Mentors create Batches.")
                paste_preview = _check_paste(request, offering, edited=action != "preview_paste")
                if action != "create_pasted" or not paste_preview["paste_ok"]:
                    return _render_board(request, offering, my_assignment, extra=paste_preview)
                specs = [
                    (row["draft"].number, row["enrollment_ids"], row["leader_id"])
                    for row in paste_preview["paste_rows"]
                ]
                created = services.create_batches(request.user, offering, specs)
                messages.success(request, f"Created {len(created)} Batch{'es' if len(created) != 1 else ''}.")
            elif action == "allocate_preview":
                return _render_board(
                    request, offering, my_assignment, extra=_allocate_preview(request, offering)
                )
            elif action == "allocate":
                batch = get_object_or_404(offering.batches, pk=_int(request.POST.get("batch")))
                ids = _member_ids(request)
                services.allocate_unassigned(request.user, batch, ids)
                noun = "student" if len(ids) == 1 else "students"
                messages.success(
                    request,
                    f"Assigned {len(ids)} {noun} to Batch {batch.number}. Changes reset confirmations.",
                )
            else:
                return HttpResponseBadRequest("Unknown action.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            if action == "create":  # show the board again with the choices kept (T-11)
                return _render_board(request, offering, my_assignment, picked, picked_leader, picked_number)
            if paste_preview is not None:
                return _render_board(request, offering, my_assignment, extra=paste_preview)
        return redirect(_board_target(request, offering))
    return _render_board(request, offering, my_assignment)


def _progress_states(offering, batches):
    """{Batch pk: its milestone state}, by the dashboards' rules, while the semester is running."""
    from apps.dashboard import overview

    if semester_closed(offering):
        return {}
    return {s.batch.pk: s for s in overview.batch_states(offering.semester, batch_ids=[b.pk for b in batches])}


def _render_board(request, offering, my_assignment, picked=(), picked_leader=None, picked_number=None, extra=None):
    """The Section page; after a failed Create the ticked students, Leader and number are kept."""
    back = workspace.safe_back(request)
    view = _section_view(request)
    summary = services.summary(offering)
    mentors = list(offering.mentor_assignments.filter(active=True).select_related("faculty__user"))
    confirmations = {c.mentor_assignment_id: c for c in offering.confirmations.all()}
    requests = changes.visible_requests(request.user).filter(offering=offering)
    requests = requests.select_related(*workspace.REQUEST_RELATED)
    waiting = list(requests.filter(status=BatchChangeRequest.Status.PENDING))
    mine_pending = bool(my_assignment) and not getattr(confirmations.get(my_assignment.pk), "confirmed", False)
    may_confirm = can(request.user, "batch.confirm", offering) and my_assignment is not None
    stage_label = ""
    if offering.formation_status != SectionOffering.Status.OPEN:
        stage_label = offering.get_formation_status_display()
    elif offering.semester.status == "ACTIVE":
        if not mentors:
            stage_label = "No mentor"
        elif not summary.problems and not (mine_pending and may_confirm):
            stage_label = "Awaiting confirmation"
    context = {
        "compact_layout": True,
        "offering": offering,
        "stage_label": stage_label,
        "section_view": view,
        "back": back,
        "back_query": f"&{urlencode({'back': back})}" if back else "",
        "back_url": workspace.overview_url(back, workspace.section_anchor(offering)),
        "request_count": len(waiting),
        "decide_count": sum(can(request.user, "batch.decide_change", change) for change in waiting),
    }
    if view == "requests":
        context.update(workspace.request_grid(request, requests, waiting, f"view=requests{context['back_query']}"))
        return render(request, "batches/board.html", context)

    may_create = can(request.user, "batch.create", offering) and my_assignment is not None
    pending = []
    if (
        offering.formation_status == "OPEN" and offering.semester.status == "ACTIVE"
        and (summary.unassigned or not summary.problems) and can(request.user, "batch.remind", offering)
    ):
        pending = mentors if summary.unassigned else services.pending_mentors(offering)
    batches = _batch_panels(request, offering, my_assignment, waiting, back)
    groups = _mentor_groups(batches, mentors, confirmations, offering, summary, my_assignment, pending)
    section_roster = (
        offering.enrollments.current() if offering.semester.is_closed else services.section_students(offering)
    )
    context.update(
        summary=summary,
        section_strength=section_roster.count(),
        semester_closed=semester_closed(offering),
        has_confirmations=any(c.confirmed for c in confirmations.values()),
        # The "N not in a Batch" problem is the progress bar.
        board_problems=summary.problems[1:] if summary.unassigned else summary.problems,
        may_create=may_create,
        may_confirm=may_confirm,
        may_reopen=offering.formation_status == "FINALISED" and can(request.user, "batch.reopen", offering),
        may_allocate=can(request.user, "batch.allocate", offering),
        pending=pending,
        my_confirmation=confirmations.get(my_assignment.pk) if my_assignment else None,
        mentor_setup_url=workspace.mentor_setup_url(offering)
        if not mentors and can(request.user, "mentor.assign", offering.semester) else "",
        groups=groups,
        add_rows=_add_rows(request.user, offering, batches, waiting),
        changes_need_approval=not (request.user.has_role(roles.HEAD) or request.user.has_role(roles.ADMIN)),
        min_size=services.MIN_SIZE,
        picked_leader=picked_leader,
    )
    used = {b.number for b in batches}
    next_number = next(n for n in range(1, len(used) + 2) if n not in used)
    context.update(
        next_number=picked_number or next_number,
        number_changed=bool(picked_number and picked_number != next_number),
    )
    context.update(_open_pane(request, offering, groups, picked, may_create or (context["may_allocate"] and batches)))
    context.update(extra or {})
    return render(request, "batches/board.html", context)


def _batch_panels(request, offering, my_assignment, waiting, back):
    """The Section's Batches with what this viewer sees and can do on each."""
    batches = list(
        offering.batches.select_related("mentor_assignment__faculty__user", "leader__user", "project").prefetch_related(
            "members__enrollment__student__user"
        )
    )
    states = _progress_states(offering, batches)
    role = roles.current_role(request)
    links = {"view": "batches", "back": back}
    for b in batches:
        b.pane = f"batch-{b.pk}"
        b.is_mine = bool(my_assignment) and b.mentor_assignment_id == my_assignment.pk
        project = getattr(b, "project", None)
        if project and can(request.user, "project.view", project):
            b.project_url = reverse("projects:detail", args=[project.pk])
            b.progress_state = states.get(b.pk)
            if b.progress_state:
                b.state_action = _state_action(role, b, b.progress_state, offering, back)
        _apply_roster_controls(request.user, b, [m.enrollment for m in b.members.all()])
        b.may_edit = can(request.user, "batch.edit_own", b) and b.is_mine
        b.may_change_members = can(request.user, "batch.change_member", b) or can(
            request.user, "batch.request_member_change", b
        )
        b.may_request_reassignment = (
            b.is_mine
            and can(request.user, "batch.request_reassignment", b)
            and changes.reassignment_candidates(b).exists()
        )
        b.corrections = []
        if can(request.user, "batch.correct", b):
            b.corrections = workspace.correction_actions(b, "batches", back)
            b.move_url = workspace.with_query(reverse("batches:admin_move", args=[b.pk]), links)
        b.add_url = workspace.with_query(reverse("batches:add_student", args=[b.pk]), links)
        b.add_action = workspace.with_query(reverse("batches:quick_add", args=[b.pk]), {"back": back})
        b.remove_url = workspace.with_query(reverse("batches:remove_student", args=[b.pk]), links)
        b.edit_url = workspace.with_query(reverse("batches:edit", args=[b.pk]), links)
        b.reassign_url = workspace.with_query(reverse("batches:reassign", args=[b.pk]), links)
    _mark_removable(batches, {change.enrollment_id: change for change in waiting})
    return batches


def _open_pane(request, offering, groups, picked, may_assign):
    """Which panel is open, and what a search leaves in the list.

    The address or a returned form chooses first, then the search, then students still to place, then a Batch.
    """
    batches = [b for group in groups for b in group["batches"]]
    for serial_number, batch in enumerate(batches, start=1):
        batch.serial_number = serial_number
    taken = {m.enrollment_id for b in batches for m in b.members.all()}
    related = ("student__user", "student__branch", "student__current_year", "student__current_section")
    removed = dict(services.ineligible_removals().filter(offering=offering).values_list("enrollment_id", "cause"))
    available, not_eligible = [], []
    for enrollment in offering.enrollments.current().select_related(*related).exclude(pk__in=taken):
        cause = removed.get(enrollment.pk)
        if enrollment.eligibility == "ELIGIBLE" and cause is None:
            available.append(enrollment)
        else:
            enrollment.removal_reason = BatchChangeRequest.Cause(cause).label if cause else ""
            not_eligible.append(enrollment)
    query = request.GET.get("student", "").strip()
    needle = query.casefold()
    found = set()
    panes = []  # (panel, its students) in the list's order
    if available:
        panes.append(("assign-students", available))
    panes += [(b.pane, [m.enrollment for m in b.members.all()]) for b in batches]
    if not_eligible:
        panes.append(("not-eligible", not_eligible))
    if needle:
        found = {e.student_id for _, enrollments in panes for e in enrollments if _matches(e.student, needle)}
    shown = [pane for pane, enrollments in panes if not needle or any(e.student_id in found for e in enrollments)]
    for group in groups:
        group["shown"] = [b for b in group["batches"] if b.pane in shown]

    selected_student = _int(request.GET.get("select_student"))
    if request.method == "GET" and selected_student is not None:
        picked = {e.pk for e in available if e.student_id == selected_student}
    asked = {"new": "assign-students", "not-eligible": "not-eligible"}.get(
        request.GET.get("batch"), f"batch-{_int(request.GET.get('batch'))}"
    )
    if request.method == "POST" or selected_student is not None:
        asked = "assign-students"
    names = [pane for pane, _ in panes]
    chosen = asked if asked in names else shown[0] if needle and shown else None
    default = next((pane for pane in names if may_assign or pane != "assign-students"), names[0] if names else "")
    return {
        "available": available,
        "not_eligible": not_eligible,
        "picked": set(picked),
        "batches": batches,
        "student_query": query,
        "found": found,
        "no_match": bool(needle and not shown),
        "show_unassigned": "assign-students" in shown,
        "show_not_eligible": "not-eligible" in shown,
        "open_pane": chosen or default,
        "pane_chosen": chosen is not None,  # a phone shows the list until a panel is chosen
    }


@login_required
def batch_edit(request, pk):
    batch = get_object_or_404(Batch.objects.select_related("offering"), pk=pk)
    require(request.user, "batch.edit_own", batch)
    offering = batch.offering
    back = workspace.safe_back(request)
    view = _section_view(request)
    board_url = workspace.section_url(
        offering, view=view, back=back, batch=batch.pk if view == "batches" else None
    )
    if request.method == "POST":
        try:
            if request.POST.get("action") == "delete":
                services.delete_batch(request.user, batch)
                messages.success(request, f"Batch {batch.number} deleted.")
                return redirect(_board_target(request, offering))
            else:
                services.update_batch(
                    request.user,
                    batch,
                    _int(request.POST.get("number")) or 0,
                    _member_ids(request),
                    _int(request.POST.get("leader")),
                )
                messages.success(request, f"Batch {batch.number} saved.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            url = workspace.with_query(reverse("batches:edit", args=[batch.pk]), {"back": back})
            return redirect(url)
        return redirect(_board_target(request, offering, batch))
    members = [m.enrollment for m in batch.members.select_related("enrollment__student__user")]
    controls = _apply_roster_controls(request.user, batch, members)
    taken = set(offering.batches.exclude(pk=batch.pk).values_list("members__enrollment", flat=True))
    removed = services.ineligible_removals().filter(offering=offering).order_by().values("enrollment_id")
    available = [
        e
        for e in offering.enrollments.select_related("student__user").exclude(pk__in=removed)
        if e.pk not in taken and e.eligibility == "ELIGIBLE" and e not in members
    ]
    return render(
        request,
        "batches/edit.html",
        {
            "compact_layout": True,
            "batch": batch,
            "members": members,
            "available": available,
            "min_size": services.MIN_SIZE,
            "may_set_leader": controls["may_set_leader"],
            "destinations": controls["destinations"],
            "needs_reason": controls["needs_reason"],
            "replacements": controls["replacements"],
            "return_to": "edit",
            "current": workspace.current_settings(batch, "mentor", "leader", "students"),
            "back": back,
            "board_url": board_url,
        },
    )


@login_required
@require_POST
def batch_set_leader(request, pk):
    batch = get_object_or_404(
        Batch.objects.select_related("offering", "mentor_assignment__faculty", "project"), pk=pk
    )
    try:
        batch = services.set_leader(request.user, batch, _int(request.POST.get("leader")))
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, f"{batch.leader.user.full_name} is the Leader of Batch {batch.number}.")
    return _return_to(request, batch)


@login_required
def batch_transfer(request, pk):
    batch = get_object_or_404(
        Batch.objects.select_related("offering", "mentor_assignment__faculty", "project"), pk=pk
    )
    require(request.user, "batch.move_member", batch)
    posted = request.method == "POST"
    inline = posted and request.POST.get("return")
    form = StudentTransferForm(batch, request.POST if posted else None)
    if posted and form.is_valid():
        data = form.cleaned_data
        destination = data["destination"]
        try:
            change = changes.transfer_student(
                request.user,
                batch,
                destination,
                data["student"].pk,
                getattr(data["replacement"], "pk", None),
                data["reason"],
            )
        except ActionNotAllowed as exc:
            if inline:
                messages.error(request, exc.reason)
                return _return_to(request, batch)
            form.add_error(None, exc.reason)
        else:
            message = "Transfer requested." if change else f"Student transferred to Batch {destination.number}."
            messages.success(request, message)
            return _return_to(request, batch)
    elif inline:
        messages.error(request, _form_errors(form))
        return _return_to(request, batch)
    return render(
        request,
        "batches/change_form.html",
        {
            "batch": batch,
            "form": form,
            "title": "Transfer student",
            "current": workspace.current_settings(batch, "mentor", "leader"),
            "submit_label": "Save transfer",
            "form_hint": (
                "Transfers between your Batches are immediate. "
                "Transfers to another Mentor need their approval."
            ),
            "board_url": _board_target(request, batch.offering, batch),
        },
    )


@login_required
def batch_reassign(request, pk):
    batch = get_object_or_404(Batch.objects.select_related("offering", "mentor_assignment__faculty"), pk=pk)
    require(request.user, "batch.request_reassignment", batch)
    form = BatchReassignmentForm(batch, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            changes.request_reassignment(request.user, batch, form.cleaned_data["mentor"], form.cleaned_data["reason"])
        except ActionNotAllowed as exc:
            form.add_error(None, exc.reason)
        else:
            messages.success(request, "Reassignment requested.")
            return redirect(_board_target(request, batch.offering, batch))
    return render(
        request,
        "batches/change_form.html",
        {
            "batch": batch, "form": form, "title": "Reassign Batch", "submit_label": "Request reassignment",
            "current": workspace.current_settings(batch, "mentor"),
            "board_url": _board_target(request, batch.offering, batch),
        },
    )


def _member_change(request, batch, form, send, title, verb, noun, blocked="", **extra):
    direct = can(request.user, "batch.change_member", batch)
    done = f"Student {'removed' if verb == 'Remove' else 'added'}." if direct else f"{noun} requested."
    submit_label = f"{verb} student" if direct else f"Request {noun.lower()}"
    if request.method == "POST" and not blocked and form.is_valid():
        try:
            send(form.cleaned_data)
        except ActionNotAllowed as exc:
            form.add_error(None, exc.reason)
        else:
            messages.success(request, done)
            if request.POST.get("return") == "board":
                return redirect(_board_target(request, batch.offering, batch))
            return redirect(workspace.section_url(batch.offering, view="requests", back=workspace.safe_back(request)))
    return render(
        request,
        "batches/change_form.html",
        {
            "batch": batch, "form": form, "title": title, "submit_label": submit_label, "blocked": blocked,
            "form_hint": "" if direct else "The Head of Projects or Admin approves this before the Batch changes.",
            "current": workspace.current_settings(batch, "leader", "students"),
            "board_url": _board_target(request, batch.offering, batch),
            **extra,
        },
    )


def _member_change_batch(request, pk):
    batch = get_object_or_404(
        Batch.objects.select_related("offering__semester", "mentor_assignment__faculty__user", "project"), pk=pk
    )
    if not can(request.user, "batch.change_member", batch):
        require(request.user, "batch.request_member_change", batch)
    return batch


@login_required
def batch_remove_student(request, pk):
    batch = _member_change_batch(request, pk)
    form = StudentRemovalForm(
        batch, request.POST if request.method == "POST" else None, initial={"student": _int(request.GET.get("student"))}
    )

    def send(data):
        changes.request_removal(
            request.user,
            batch,
            data["student"].pk,
            data["cause"],
            data["reason"],
            getattr(data["replacement"], "pk", None),
        )

    blocked = ""
    if batch.members.count() <= services.MIN_SIZE:
        blocked = f"A Batch keeps at least {services.MIN_SIZE} students. Add a student first."
    elif not form.fields["student"].queryset.exists():
        blocked = "Every student in this Batch has review marks, which removing would lose."
    return _member_change(
        request, batch, form, send, "Remove a student", "Remove", "Removal", blocked
    )


@login_required
def batch_add_student(request, pk):
    batch = _member_change_batch(request, pk)
    roll = request.GET.get("roll", "").strip()
    back = workspace.safe_back(request)
    found = workspace.locate_student(request.user, batch, roll, back) if roll else None
    form = StudentAdditionForm(
        batch,
        request.POST if request.method == "POST" else None,
        initial={"student": found.get("student") if found else None},
    )

    def send(data):
        changes.request_addition(request.user, batch, data["student"].pk, data["reason"])

    blocked = "" if form.fields["student"].queryset.exists() else (
        "Every Active student of this Section already has a Batch."
    )
    return _member_change(
        request, batch, form, send, "Add a student", "Add", "Addition", blocked,
        find=True, roll=roll, found=found, back=back, section_view=_section_view(request),
    )


@login_required
@require_POST
def batch_quick_add(request, pk):
    """Add from the search on the Batch card: a student without a Batch, or one from another Batch of the Section."""
    batch = _member_change_batch(request, pk)
    student = _int(request.POST.get("student"))
    reason = request.POST.get("reason", "")
    member = batch.offering.enrollments.filter(student_id=student, membership__isnull=False).first()
    try:
        if member is None:
            change = changes.request_addition(request.user, batch, student, reason)
        else:
            change = changes.request_pull(request.user, batch, member.pk, reason)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        if change is not None and change.status == BatchChangeRequest.Status.PENDING:
            name = change.enrollment.student.user.full_name
            who = "the Head or Admin" if member is None else change.transfer_decider.full_name
            messages.success(request, f"Asked to add {name} to Batch {batch.number}. Waiting for {who}.")
        else:
            messages.success(request, f"Student added to Batch {batch.number}.")
    return redirect(_board_target(request, batch.offering, batch))


@login_required
@require_POST
def batch_find_action(request, pk):
    """The Mentor's or Head's next step for the student they found: ask for them, or send it to Admin."""
    batch = _member_change_batch(request, pk)
    back = workspace.safe_back(request)
    roll = request.POST.get("roll", "").strip()
    note = request.POST.get("reason", "")
    found = workspace.locate_student(request.user, batch, roll, back)
    try:
        if found.get("pull"):
            change = changes.request_pull(
                request.user, batch, found["pull"], note, _int(request.POST.get("replacement"))
            )
            waiting = change is not None and change.status == BatchChangeRequest.Status.PENDING
            messages.success(request, "Transfer requested." if waiting else f"Student moved to Batch {batch.number}.")
            return redirect(workspace.section_url(batch.offering, view="requests" if change else "batches", back=back))
        if found.get("report"):
            changes.ask_admin(request.user, batch, roll, found["text"], found["report"], note)
            messages.success(request, "Sent to Admin.")
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    url = workspace.with_query(
        reverse("batches:add_student", args=[batch.pk]), {"roll": roll, "view": _section_view(request), "back": back}
    )
    return redirect(f"{url}#find-student")


@login_required
@require_POST
def batch_change_decision(request, pk):
    change = get_object_or_404(BatchChangeRequest.objects.select_related("offering"), pk=pk)
    require(request.user, "batch.view_section", change.offering)
    require(request.user, "batch.decide_change", change)
    decision = request.POST.get("decision")
    if decision not in ("approve", "decline"):
        return HttpResponseBadRequest("Choose Approve or Decline.")
    try:
        change = changes.decide_change(request.user, change, approve=decision == "approve")
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, f"Change {change.get_status_display().lower()}.")
    return _after_change(request, change)


def _after_change(request, change):
    if request.POST.get("return") == "changes":
        filters = {k: request.GET.get(k, "") for k in workspace.FILTER_KEYS}
        filters["back"] = workspace.safe_back(request)
        return redirect(workspace.with_query(reverse("batches:changes"), filters))
    if request.POST.get("return") == "project":
        from apps.projects.models import Project

        project = Project.objects.filter(batch_id=change.destination_id or change.batch_id).only("pk").first()
        if project is not None:
            return redirect("projects:detail", project.pk)
    return redirect(_board_target(request, change.offering))


def _change_action(request, pk, action, done):
    change = get_object_or_404(BatchChangeRequest.objects.select_related("offering"), pk=pk)
    require(request.user, "batch.view_section", change.offering)
    try:
        action(request.user, change)
    except ActionNotAllowed as exc:
        messages.error(request, exc.reason)
    else:
        messages.success(request, done)
    return _after_change(request, change)


@login_required
@require_POST
def batch_change_withdraw(request, pk):
    return _change_action(request, pk, changes.withdraw_change, "Request withdrawn.")


@login_required
@require_POST
def batch_change_remind(request, pk):
    return _change_action(request, pk, changes.remind_deciders, "Reminder sent.")


@login_required
def change_index(request):
    """Every transfer and mentor reassignment the viewer may see, newest first."""
    require(request.user, "batch.workspace")
    requests = changes.visible_requests(request.user).filter(
        offering__semester__academic_year__status="ACTIVE"
    ).select_related(*workspace.REQUEST_RELATED)
    query = {key: request.GET.get(key, "") for key in workspace.FILTER_KEYS}
    if query["year"] not in ("", "all"):
        requests = requests.filter(offering__year_id=_int(query["year"]))
    if query["branch"] == "0":
        requests = requests.filter(offering__branch__isnull=True)
    elif query["branch"]:
        requests = requests.filter(offering__branch_id=_int(query["branch"]))
    if query["sec"]:
        requests = requests.filter(offering__section_id=_int(query["sec"]))
    if query["todo"]:
        requests = requests.filter(offering__formation_status="OPEN", offering__semester__status="ACTIVE")
    back = workspace.safe_back(request)
    query["back"] = back
    waiting = list(requests.filter(status=BatchChangeRequest.Status.PENDING))
    filters = urlencode({k: v for k, v in query.items() if v})
    return render(
        request,
        "batches/changes.html",
        {
            "compact_layout": True,
            **workspace.request_grid(request, requests, waiting, filters, show_section=True),
            "decision_query": filters,
            "back_url": workspace.overview_url(back),
        },
    )


@login_required
def export_index(request):
    """Excel or a printable page of the filtered sections this person can see."""
    report = request.GET.get("report", "")
    if report not in EXPORTS:
        return HttpResponseBadRequest("Choose a report.")
    offerings, _ = workspace.offerings_for(request.user)
    placed = workspace.apply_filters(offerings, request.GET)
    focus, open_year = _selection(request, placed)
    decisions = workspace.change_counts(request.user, placed)[1] if focus == "pending" else ()
    selected = workspace.focus_offerings(placed, focus, open_year, decisions=decisions)
    title, headers, rows = workspace.report_rows(report, selected, request.user, unassigned=focus == "unassigned")
    from apps.reports.excel import respond, safe_filename

    back = workspace.overview_url(
        urlencode({k: v for k, v in request.GET.items() if k in workspace.BACK_KEYS and v}),
        "batch-selection" if focus else "",
    )
    return respond(
        request,
        title,
        headers,
        rows,
        safe_filename(f"batches-{report}"),
        notes=(EXPORTS[report],),
        back_url=back,
        back_label="Back to Batches",
    )


@login_required
def coordinators(request):
    """Head assigns Mentors to programme years. The duty lasts until it is removed."""
    require(request.user, "coordinator.assign")
    years = list(YearDefinition.objects.order_by("year_number"))
    if request.method == "POST":
        year = get_object_or_404(YearDefinition, pk=request.POST.get("year"))
        try:
            if request.POST.get("action") == "remove":
                duty = get_object_or_404(YearCoordinator, pk=request.POST.get("duty"), year=year)
                services.remove_coordinator(request.user, duty)
                messages.success(request, f"{duty.faculty.user.full_name} removed from {year}.")
            else:
                faculty = Faculty.objects.filter(pk=_int(request.POST.get("faculty"))).first()
                if faculty is None:
                    raise ActionNotAllowed("Choose a Mentor.")
                services.assign_coordinator(request.user, faculty, year)
                messages.success(request, f"{faculty.user.full_name} coordinates {year}.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(f"{request.path}#year-{year.pk}")

    duties = (
        YearCoordinator.objects.filter(active=True)
        .select_related("faculty__user", "year")
        .order_by("faculty__user__full_name")
    )
    by_year = {}
    for duty in duties:
        by_year.setdefault(duty.year_id, []).append(duty)
    faculty = list(
        Faculty.objects.filter(status="ACTIVE", user__userrole__role__code=roles.MENTOR)
        .select_related("user")
        .order_by("user__full_name", "employee_id")
    )
    shared = Counter(f.user.full_name for f in faculty)
    for person in faculty:
        person.label = (
            f"{person.user.full_name} · {person.employee_id}"
            if shared[person.user.full_name] > 1
            else person.user.full_name
        )
    for year in years:
        held = {duty.faculty_id for duty in by_year.get(year.pk, [])}
        year.duties = by_year.get(year.pk, [])
        year.choices = [person for person in faculty if person.pk not in held]
    return render(
        request,
        "batches/coordinators.html",
        {"years": years, "assigned": sum(len(year.duties) for year in years)},
    )
