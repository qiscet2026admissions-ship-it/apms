from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.academics.models import Branch, Faculty, Section, YearDefinition
from apps.core import roles
from apps.core.permissions import ActionNotAllowed, can, require
from apps.years.models import SemesterProject

from . import services
from .models import Batch, MentorAssignment, SectionOffering
from .policies import mentor_assignment_for, semester_closed


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------- mentor assignment


def _semesters():
    return SemesterProject.objects.filter(academic_year__status="ACTIVE").select_related("academic_year")


def _row_anchor(year_id, branch_id, section_id):
    return f"row-{year_id}-{branch_id}-{section_id}"


PER_PAGE = 50


def _group_label(year, branch, one_year):
    """A Branch group-header row; it names the Year too unless every row shown is in one Year."""
    return branch.code if one_year else f"{year} · {branch.code}"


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
    filters = {k: request.GET.get(k, "") for k in ("year", "branch", "section", "without")}

    if request.method == "POST":
        anchor = ""
        try:
            action = request.POST.get("action")
            if action == "assign":
                year = get_object_or_404(YearDefinition, pk=request.POST.get("year"))
                branch = get_object_or_404(Branch, pk=request.POST.get("branch"))
                section = get_object_or_404(Section, pk=request.POST.get("section"))
                anchor = _row_anchor(year.pk, branch.pk, section.pk)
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
    all_cohorts = services.cohorts(semester)

    def mentors_of(year, branch_id, section_id):
        offering = offerings.get((year.pk, branch_id, section_id))
        return offering.active_mentors if offering else []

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
        if filters["branch"] and str(branch_id) != filters["branch"]:
            continue
        if filters["section"] and str(section_id) != filters["section"]:
            continue
        offering = offerings.get((year.pk, branch_id, section_id))
        mentors = mentors_of(year, branch_id, section_id)
        anchor = _row_anchor(year.pk, branch_id, section_id)
        if filters["without"] and mentors and anchor != request.GET.get("keep"):
            continue
        assigned = {a.faculty_id for a in mentors}
        rows.append(
            {
                "year": year,
                "branch": branches[branch_id],
                "section": sections[section_id],
                "students": n,
                "offering": offering,
                "mentors": mentors,
                "anchor": anchor,
                "name": f"{year} · {branches[branch_id].code} · Section {sections[section_id].code}",
                "choices": [f for f in faculty if f.pk not in assigned],
            }
        )
    rows.sort(key=lambda r: (r["year"].year_number, r["branch"].code, r["section"].code))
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
            "branches": sorted(branches.values(), key=lambda b: b.code),
            # Only the Section codes that have students this semester.
            "sections": sorted({sections[c[2]] for c in all_cohorts}, key=lambda s: s.code),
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
    keys = ("semester", "year", "branch", "section", "without", "keep")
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
    return render(
        request,
        "batches/replace_mentor.html",
        {"assignment": assignment, "choices": choices, "back": back, "moving": assignment.batches.count()},
    )


# --------------------------------------------------------- batch formation


LIST_FILTERS_FROM = 9  # filters appear once a list is longer than a screen


STAGES = {  # where a Section is in forming its Batches, in order
    "no_mentor": "No Mentor",
    "placing": "Placing students",
    "waiting": "Waiting for Mentors",
    "final": "Final",
}
MINE_PENDING = "Needs your confirmation"  # "waiting", when the viewer is one of the Mentors yet to confirm


def _stage_label(o, stage, mine_pending=False):
    """One label for a Section's formation, shared by the list and the board header."""
    if stage == "final" and o.formation_status != SectionOffering.Status.OPEN:
        return o.get_formation_status_display()
    if stage == "waiting" and mine_pending:
        return MINE_PENDING
    return STAGES.get(stage, "")


def _stage(o):
    if o.formation_status != SectionOffering.Status.OPEN:
        return "final"
    if not o.mentor_count:
        return "no_mentor"
    if o.placed < o.students:
        return "placing"
    return "waiting" if o.confirmed < o.mentor_count else "final"


@login_required
def formation_index(request):
    """Sections to form Batches in, grouped by semester, each with its stage (one query for the counts)."""
    offerings = SectionOffering.objects.filter(semester__academic_year__status="ACTIVE")
    oversees = request.user.has_role(roles.ADMIN) or request.user.has_role(roles.HEAD)
    if not oversees:
        mine = MentorAssignment.objects.filter(faculty__user=request.user, active=True).values("offering")
        offerings = offerings.filter(pk__in=mine)
    offerings = list(
        offerings.select_related("semester__academic_year", "year", "branch", "section")
        .annotate(
            placed=Count(  # only students the Section still counts: eligible and Active
                "batches__members",
                filter=Q(
                    batches__members__enrollment__eligibility="ELIGIBLE",
                    batches__members__enrollment__student__status="ACTIVE",
                ),
                distinct=True,
            ),
            batch_count=Count("batches", distinct=True),
            mentor_count=Count("mentor_assignments", filter=Q(mentor_assignments__active=True), distinct=True),
            confirmed=Count("confirmations", filter=Q(confirmations__confirmed=True), distinct=True),
        )
        .order_by("semester__semester_no", "year__year_number", "branch__code", "section__code")
    )
    total = len(offerings)
    students = {}  # Active students now placed in each Section, counted before anyone opens its board
    for semester in {o.semester for o in offerings}:
        for year, branch_id, section_id, n in services.cohorts(semester):
            students[(semester.pk, year.pk, branch_id, section_id)] = n
    my_pending = set(  # Sections where the viewer is a Mentor who has not confirmed yet
        MentorAssignment.objects.filter(faculty__user=request.user, active=True)
        .exclude(confirmations__confirmed=True)
        .values_list("offering_id", flat=True)
    )
    for o in offerings:
        o.students = students.get((o.semester_id, o.year_id, o.branch_id, o.section_id), 0)
        o.stage = _stage(o) if o.semester.status != "CONFIGURATION" else ""
        o.stage_label = _stage_label(o, o.stage, o.pk in my_pending)

    show_filters = total >= LIST_FILTERS_FROM
    filters = {k: request.GET.get(k, "") for k in ("year", "branch", "sec", "todo")}
    if show_filters and "year" not in request.GET:  # open on the first year that still has Batches to form
        first = next((o.year for o in offerings if o.stage not in ("", "final")), None)
        first = first or next((o.year for o in offerings), None)  # all formed: still one year, not every Section
        filters["year"] = str(first.pk) if first else "all"
    placed = [
        o
        for o in offerings
        if filters["year"] in ("", "all", str(o.year_id))
        and filters["branch"] in ("", str(o.branch_id))
        and filters["sec"] in ("", str(o.section_id))
        and not (filters["todo"] and (o.formation_status != "OPEN" or o.semester.status != "ACTIVE"))
    ]
    waiting = [o for o in placed if o.stage == "waiting"]
    filtered = any(v for k, v in filters.items() if k != "year") or filters["year"] not in ("", "all")

    if request.method == "POST" and request.POST.get("action") == "remind":
        try:
            n = services.remind_mentors(request.user, waiting)
            messages.success(request, f"Reminded {n} Mentor{'s' if n != 1 else ''}.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
        return redirect(request.get_full_path())

    if total == 1 and not filtered and "list" not in request.GET:  # "list": the board's back link shows the list
        return redirect("batches:board", offerings[0].pk)
    query = urlencode({k: v for k, v in filters.items() if v})
    page = Paginator(placed, PER_PAGE).get_page(request.GET.get("page"))
    one_year = len({o.year_id for o in placed}) <= 1
    for o in page.object_list:
        o.group = _group_label(o.year, o.branch, one_year)
    finalised = {}  # per semester: (finalised, Sections) over every row the filters show, not just this page
    for o in placed:
        done, n = finalised.get(o.semester_id, (0, 0))
        finalised[o.semester_id] = (done + (o.formation_status != "OPEN"), n + 1)
    for o in page.object_list:
        o.semester_done, o.semester_n = finalised[o.semester_id]
    semester_groups, batches_each = _index_groups(page.object_list)
    return render(
        request,
        "batches/index.html",
        {
            "offerings": page.object_list,
            "semester_groups": semester_groups,
            "batches_each": batches_each,
            "fin_done": sum(d for d, _ in finalised.values()),
            "fin_n": sum(n for _, n in finalised.values()),
            "page": page,
            "querystring": query,
            "filters": filters,
            "filtered": filtered,
            "show_filters": show_filters,
            "waiting": len(waiting),
            "query": query,
            "may_remind": oversees and waiting and can(request.user, "batch.remind"),
            "years": list(dict.fromkeys(o.year for o in offerings)),
            "branches": sorted({o.branch for o in offerings}, key=lambda b: b.code),
            "sections": sorted({o.section for o in offerings}, key=lambda x: x.code),
            "total": total,
        },
    )


def _index_groups(offerings):
    """The Batches list by semester, then Year · Branch. Finalised Sections of a Year · Branch become one line
    of Section links and only the Sections still needing something get their own row; when most groups hold
    one Section, rows carry the full name instead. A Batch count shared by every finalised Section is stated
    once (``each``) and repeated only where it differs."""
    semesters = {}
    for o in offerings:
        semesters.setdefault(o.semester, {}).setdefault(o.group, []).append(o)
    done = [o for o in offerings if o.formation_status == "FINALISED" or o.stage == "final"]
    counts = {o.batch_count for o in done}
    each = counts.pop() if len(done) > 1 and len(counts) == 1 else None
    for o in offerings:
        o.show_count = (o.formation_status == "FINALISED" or o.stage == "final") and o.batch_count != each
    out = []
    for semester, branches in semesters.items():
        flat = sum(1 for rows in branches.values() if len(rows) == 1) * 2 > len(branches) and len(branches) > 1
        groups = []
        for label, rows in branches.items():
            links = [] if flat else [o for o in rows if o.formation_status == "FINALISED"]
            group_counts = {o.batch_count for o in links}
            same = group_counts.pop() if len(links) > 1 and len(group_counts) == 1 else None
            groups.append(
                {
                    "label": label,
                    "links": links,
                    "rows": [o for o in rows if o not in links],
                    "same_batches": same if same != each else None,
                }
            )
        first = next(iter(branches.values()))[0]
        out.append(
            {"semester": semester, "groups": groups, "flat": flat, "done": first.semester_done, "n": first.semester_n}
        )
    return out, each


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
        try:
            if action == "create":
                picked = {int(x) for x in request.POST.getlist("members") if x.isdigit()}
                picked_leader = _int(request.POST.get("leader"))
                picked_number = _int(request.POST.get("number"))
                batch = services.create_batch(request.user, offering, picked_number or 0, sorted(picked), picked_leader)
                messages.success(request, f"Batch {batch.number} created.")
            elif action == "confirm":
                done = services.confirm_formation(request.user, offering)
                messages.success(
                    request,
                    "All Mentors confirmed. These Batches are final."
                    if done
                    else "You have confirmed. Waiting for the other Mentors.",
                )
            elif action == "remind":
                n = services.remind_mentors(request.user, [offering])
                messages.success(request, f"Reminded {n} Mentor{'s' if n != 1 else ''}.")
            elif action == "reopen":
                done = services.request_reopen(request.user, offering)
                messages.success(
                    request,
                    "Batches are open for changes again."
                    if done
                    else "Your request to reopen is recorded. Waiting for the other Mentors.",
                )
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            if action == "create":  # show the board again with the choices kept (T-11)
                return _render_board(request, offering, my_assignment, picked, picked_leader, picked_number)
        return redirect("batches:board", offering.pk)
    return _render_board(request, offering, my_assignment)


def _render_board(request, offering, my_assignment, picked=(), picked_leader=None, picked_number=None):
    """The Section board; after a failed Create the ticked students, Leader and number are kept."""
    batches = list(
        offering.batches.select_related("mentor_assignment__faculty__user", "leader__user").prefetch_related(
            "members__enrollment__student__user"
        )
    )
    taken = {m.enrollment_id for b in batches for m in b.members.all()}
    available = [
        e
        for e in offering.enrollments.select_related("student__user")
        if e.pk not in taken and e.eligibility == "ELIGIBLE"
    ]
    mine = [b for b in batches if my_assignment and b.mentor_assignment_id == my_assignment.pk]
    for b in batches:  # flagged on the collapsed row, so a problem is seen without opening it
        b.has_ineligible = any(m.enrollment.eligibility != "ELIGIBLE" for m in b.members.all())
    summary = services.summary(offering)
    mentors = list(offering.mentor_assignments.filter(active=True).select_related("faculty__user"))
    confirmations = {c.mentor_assignment_id: c for c in offering.confirmations.all()}
    if offering.formation_status != SectionOffering.Status.OPEN:
        stage = "final"
    elif not mentors:
        stage = "no_mentor"
    elif summary.unassigned:
        stage = "placing"
    else:
        confirmed = sum(1 for m in mentors if confirmations.get(m.pk) and confirmations[m.pk].confirmed)
        stage = "waiting" if confirmed < len(mentors) else "final"
    mine_pending = bool(my_assignment) and not getattr(confirmations.get(my_assignment.pk), "confirmed", False)
    used = {b.number for b in batches}
    next_number = next(n for n in range(1, len(used) + 2) if n not in used)
    return render(
        request,
        "batches/board.html",
        {
            "offering": offering,
            # The same label the list shows; none before the semester starts.
            "stage_label": ""
            if offering.semester.status == "CONFIGURATION"
            else _stage_label(offering, stage, mine_pending),
            "available": available,
            "my_batches": mine,
            # One Mentor for every Batch: the header names them, so the rows need not repeat the name.
            "one_mentor": len({b.mentor_assignment_id for b in batches}) == 1,
            "other_batches": [b for b in batches if not my_assignment or b.mentor_assignment_id != my_assignment.pk],
            "mentors": [(m, confirmations.get(m.pk)) for m in mentors],
            "summary": summary,
            "semester_closed": semester_closed(offering),
            # One list, the viewer's own Batches first; the "N not in a Batch" problem is the progress bar.
            "batch_rows": [(b, True) for b in mine] + [(b, False) for b in batches if b not in mine],
            "board_problems": summary.problems[1:] if summary.unassigned else summary.problems,
            "may_create": can(request.user, "batch.create", offering) and my_assignment is not None,
            "may_confirm": can(request.user, "batch.confirm", offering) and my_assignment is not None,
            "may_reopen": offering.formation_status == "FINALISED" and can(request.user, "batch.reopen", offering),
            "pending": services.pending_mentors(offering)
            if offering.formation_status == "OPEN" and can(request.user, "batch.remind", offering)
            else [],
            "my_confirmation": confirmations.get(my_assignment.pk) if my_assignment else None,
            "next_number": picked_number or next_number,
            "number_changed": bool(picked_number and picked_number != next_number),
            "picked": set(picked),
            "picked_leader": picked_leader,
            "min_size": services.MIN_SIZE,
            "max_size": services.MAX_SIZE,
        },
    )


@login_required
def batch_edit(request, pk):
    batch = get_object_or_404(Batch.objects.select_related("offering"), pk=pk)
    require(request.user, "batch.edit_own", batch)
    offering = batch.offering
    if request.method == "POST":
        try:
            if request.POST.get("action") == "delete":
                services.delete_batch(request.user, batch)
                messages.success(request, f"Batch {batch.number} deleted.")
            else:
                services.update_batch(
                    request.user,
                    batch,
                    _int(request.POST.get("number")) or 0,
                    [int(x) for x in request.POST.getlist("members")],
                    _int(request.POST.get("leader")),
                )
                messages.success(request, f"Batch {batch.number} saved.")
        except ActionNotAllowed as exc:
            messages.error(request, exc.reason)
            return redirect("batches:edit", batch.pk)
        return redirect("batches:board", offering.pk)
    members = [m.enrollment for m in batch.members.select_related("enrollment__student__user")]
    taken = set(offering.batches.exclude(pk=batch.pk).values_list("members__enrollment", flat=True))
    available = [
        e
        for e in offering.enrollments.select_related("student__user")
        if e.pk not in taken and e.eligibility == "ELIGIBLE" and e not in members
    ]
    return render(
        request,
        "batches/edit.html",
        {
            "batch": batch,
            "members": members,
            "available": available,
            "min_size": services.MIN_SIZE,
            "max_size": services.MAX_SIZE,
        },
    )
