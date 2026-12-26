from dataclasses import replace

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.academics.models import branch_choices, section_choices
from apps.batches.models import Batch, BatchMember
from apps.core import roles
from apps.core.permissions import can, require
from apps.projects.finder import sees_everything
from apps.reports.excel import workbook
from apps.years.access import visible_semesters
from apps.years.models import SemesterProject

from . import services

PAGE_SIZE = 50


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _filtered(rows, request, kind):
    """Filters narrow the list but never change the overall semester rank (BR-247)."""
    f = request.GET
    q = f.get("q", "").strip().lower()
    out = []
    for r in rows:
        o = r.batch.offering
        if f.get("year") and str(o.year_id) != f["year"]:
            continue
        if f.get("branch") and str(o.branch_id) != f["branch"]:
            continue
        if f.get("section") and str(o.section_id) != f["section"]:
            continue
        if q:
            hay = f"batch {r.batch.number} {r.batch.project.title}"
            if kind == "student":
                hay += f" {r.student.roll_number} {r.student.user.full_name}"
            if q not in hay.lower():
                continue
        out.append(r)
    return out


@login_required
def index(request):
    require(request.user, "ranking.view")
    with_batches = Q(academic_year__status="ARCHIVED", offerings__batches__isnull=False)
    available = SemesterProject.objects.filter(with_batches | Q(academic_year__status="ACTIVE"))
    semesters = list(
        visible_semesters(request.user, available)
        .distinct()
        .select_related("academic_year")
        .order_by("-academic_year__start_year", "semester_no")
    )
    if not semesters:
        return redirect("dashboard:home")
    semester = next((s for s in semesters if s.pk == _int(request.GET.get("semester"))), None) or next(
        (s for s in semesters if s.status == "ACTIVE" and s.academic_year.status == "ACTIVE"), semesters[0]
    )
    kind = "batch" if request.GET.get("kind") == "batch" else "student"
    stage = request.GET.get("stage", "final")
    if stage != "final" and _int(stage) is None:
        stage = "final"
    ranking = services.compute(semester, stage)
    if semester.is_closed and not (sees_everything(request.user) or request.user.has_role(roles.PRINCIPAL)):
        own = Batch.objects.filter(offering__semester=semester, mentor_assignment__faculty__user=request.user)
        own_ids = set(own.values_list("pk", flat=True))
        students = [row for row in ranking.students if row.batch.pk in own_ids]
        batches = [row for row in ranking.batches if row.batch.pk in own_ids]
        ranking = replace(
            ranking,
            students=students,
            batches=batches,
            included_students=len(students),
            included_batches=len(batches),
            total_students=BatchMember.objects.filter(batch__in=own).count(),
            total_batches=len(own_ids),
        )
    rows = ranking.batches if kind == "batch" else ranking.students
    shown = _filtered(rows, request, kind)

    if request.GET.get("export") in ("xlsx", "print"):
        require(request.user, "ranking.export")
        return _export(request, semester, ranking, shown, kind, stage)

    pages = Paginator(shown, PAGE_SIZE)
    number = _int(request.GET.get("page"))
    mine = None
    if kind == "student":
        mine = next((i for i, r in enumerate(shown) if r.student.user_id == request.user.pk), None)
    if number is None and mine is not None:  # a student starts on the page with their own row
        number = mine // PAGE_SIZE + 1
    page = pages.get_page(number)
    offerings = {r.batch.offering for r in rows}
    shown_batches = {r.batch.pk: r.batch for r in page}  # one check per Batch, not per student row
    openable = {pk for pk, b in shown_batches.items() if can(request.user, "project.view", b.project)}
    paging = request.GET.copy()
    paging.pop("page", None)
    # Set-up problems are instructions for those who can fix them; everyone else gets a neutral note.
    may_configure = can(request.user, "ranking.formula")  # Head and Admin
    unranked = (
        kind == "student"
        and request.user.has_role(roles.STUDENT)
        and not any(r.student.user_id == request.user.pk for r in ranking.students)
    )
    # The per-row "Year · Branch · Section" line is left out when every row on the page is in one Section; the
    # card header names that Section once when other pages hold other Sections.
    page_offerings = {r.batch.offering_id for r in page}
    shown_offerings = {r.batch.offering_id for r in shown}
    config = getattr(semester, "ranking", None)
    # Display only: stored and frozen values keep their precision; the table shows the configured places.
    review_places = config.review_decimals if config else 2
    score_places = review_places if stage != "final" else (config.final_decimals if config else 2)
    return render(
        request,
        "rankings/index.html",
        {
            "semester": semester,
            "semester_is_current": semester.status == "ACTIVE" and semester.academic_year.status == "ACTIVE",
            "review_places": review_places,
            "score_places": score_places,
            "semesters": semesters,
            "kind": kind,
            "stage": stage,
            "ranking": ranking,
            "problems": ranking.problems if may_configure else [],
            "not_available": bool(ranking.problems) and not rows and not may_configure,
            "unranked": unranked and not (ranking.problems and not rows),
            "rows": shown,
            "page": page,
            "my_row": shown[mine] if mine is not None else None,
            "my_page": mine // PAGE_SIZE + 1 if mine is not None else None,
            "one_section": len(page_offerings) <= 1,
            "page_section": page[0].batch.offering if len(page_offerings) == 1 and len(shown_offerings) > 1 else None,
            # Review columns only for reviews with released results in this ranking (no empty Review 4 column).
            "score_reviews": [rv for rv in ranking.reviews if any(rv.number in r.review_scores for r in rows)],
            "openable": openable,
            # Milestones appear once they differ between rows; a column of "8 / 8" says nothing.
            "show_milestones": len({r.milestones for r in rows if not r.challenged}) > 1,
            "filters": request.GET,
            "years": sorted({o.year for o in offerings}, key=lambda y: y.year_number),
            "branches": branch_choices(o.branch for o in offerings),
            "sections": section_choices(o.section for o in offerings),
            "formula": services.formula_text(semester)
            if can(request.user, "ranking.formula") and hasattr(semester, "ranking")
            else "",
            "may_export": can(request.user, "ranking.export"),
            "querystring": request.GET.urlencode(),
            "paging": paging.urlencode(),
        },
    )


def _table(ranking, rows, kind):
    """Headers and rows for Excel and print, in the order shown on screen."""
    numbers = [r.number for r in ranking.reviews]
    reviews = [f"Review {n}" for n in numbers]
    if kind == "student":
        headers = [
            "Rank",
            "Roll Number",
            "Student",
            "Section",
            "Batch",
            "Mentor",
            *reviews,
            "TRL",
            "Milestones",
            "Score",
        ]
        body = [
            [
                r.rank,
                r.student.roll_number,
                r.student.user.full_name,
                str(r.batch.offering),
                r.batch.number,
                r.batch.mentor_assignment.faculty.user.full_name,
                *[r.review_scores.get(n) for n in numbers],
                r.trl,
                r.milestones,
                r.score,
            ]
            for r in rows
        ]
    else:
        headers = ["Rank", "Section", "Batch", "Problem", "Mentor", "Students", *reviews, "TRL", "Milestones", "Score"]
        body = [
            [
                r.rank,
                str(r.batch.offering),
                r.batch.number,
                r.batch.project.title,
                r.batch.mentor_assignment.faculty.user.full_name,
                r.members,
                *[r.review_scores.get(n) for n in numbers],
                r.trl,
                r.milestones,
                r.score,
            ]
            for r in rows
        ]
    return headers, body


def _export(request, semester, ranking, rows, kind, stage):
    """Excel (?export=xlsx) or a printable page (?export=print) of the filtered list (BR-248, BR-305)."""
    headers, body = _table(ranking, rows, kind)
    label = "Final" if stage == "final" else f"Review {stage}"
    who = "Student" if kind == "student" else "Batch"
    title = f"{who} ranking · {label} · {semester.academic_year.name} {semester.label}"
    if request.GET.get("export") == "xlsx":
        name = f"ranking-{semester.academic_year.name}-sem{semester.semester_no}-{kind}-{label.lower()}"
        return workbook("Ranking", headers, body, name)
    if stage == "final" and not semester.is_closed:
        title += " (provisional)"
    paging = request.GET.copy()
    paging.pop("export", None)
    back = f"{reverse('rankings:index')}?{paging.urlencode()}"
    return render(
        request,
        "reports/print.html",
        {"title": title, "headers": headers, "rows": body, "back_url": back, "back_label": "Back to Rankings"},
    )
