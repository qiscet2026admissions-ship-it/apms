"""The Chairman's first page: the semester's student projects in names and numbers (BR-346).

Every figure counts a project once. Only the branch rows count a Prime Batch in each branch it has students from.
The one phone number on the page is the Principal's.
"""

import datetime
from collections import Counter, defaultdict
from decimal import Decimal

from django.db.models import Count, F
from django.template.defaultfilters import pluralize
from django.utils import timezone

from apps.academics.models import Student, YearDefinition
from apps.accounts import leaders
from apps.achievements.models import Achievement
from apps.batches import hod_scope
from apps.batches.models import Batch
from apps.core import roles
from apps.projects.models import MilestoneProgress, Project
from apps.reviews.models import Review

from . import chairman_projects as listed
from . import college, progress, viz

LATELY = datetime.timedelta(days=30)
LATEST = 3
ADVANCED = 6  # projects shown until the Head chooses some for visitors


def context(now=None):
    now = now or timezone.now()
    semester = hod_scope.current_semester()
    ctx = {"semester": semester, "principal": leaders.holder(roles.PRINCIPAL)}
    if semester is None:
        return ctx
    projects = list(listed.of_semester(semester).annotate(year=F("batch__offering__year")))
    if not projects:
        return ctx
    # Of the whole year: a Batch of the first semester may have earned what counts in the second.
    branches = listed.branches_of(Batch.objects.filter(offering__semester__academic_year=semester.academic_year))
    earned = _earned(semester, branches)
    moved = _moved(semester, projects, now)
    years = {y.pk: y for y in YearDefinition.objects.filter(sectionoffering__semester=semester).distinct()}
    rows = _by_branch(projects, branches, earned, moved)
    return ctx | {
        "projects": len(projects),
        "counts": _counts(semester, len(projects), years, rows),
        **_making(semester, projects),
        "earned": _earned_counts(earned, projects),
        "latest": [_latest(a, semester) for a in earned[:LATEST]],
        **_to_show(semester, branches),
        "dates": _dates(semester, projects, now),
        "branches": rows,
        "years": _by_year(projects, years, earned, moved),
        "needs": _needs(projects, rows),
    }


def _active_students(**which):
    return Student.objects.filter(status=Student.Status.ACTIVE, **which)


def _counts(semester, projects, years, branches):
    """["196 projects", "978 students", "10 branches", "60 Mentors"]; students of the Years with Sections."""
    mentoring = listed.of_semester(semester).filter(batch__mentor_assignment__active=True)
    return [
        f"{n:,} {one}{pluralize(n, more)}"
        for n, one, more in (
            (projects, "project", "s"),
            (_active_students(current_year__in=years).count(), "student", "s"),
            (len(branches), "branch", "es"),
            (mentoring.values("batch__mentor_assignment__faculty").distinct().count(), "Mentor", "s"),
        )
        if n
    ]


# ------------------------------------------------------------------ what students are making


def _making(semester, projects):
    stages = Counter(listed.stage_of(p.current_trl) for p in projects)
    chosen = Counter(p.domain_id for p in projects if p.domain_id)
    fields = listed.fields_of(listed.of_semester(semester))
    fields.sort(key=lambda d: (d.code == "OTHER", -chosen[d.pk]))
    top = max(chosen.values(), default=0)
    return {
        "stages": [
            {"key": s.key, "name": s.name if stages[s] == 1 else s.plural, "n": stages[s]} for s in listed.STAGES
        ],
        "fields": [
            {"pk": d.pk, "name": d.name, "n": chosen[d.pk], "share": viz.percent(chosen[d.pk], top)} for d in fields
        ],
        "no_field": len(projects) - chosen.total(),
    }


# ------------------------------------------------------------------ achievements this year


def _earned(semester, branches):
    """The year's achievements, the latest first, each with the branches and Years it counts in: the Batch's for a
    project's, the students' for a personal one."""
    achievements = listed.earned(semester.academic_year).select_related("project__batch__offering")
    found = list(achievements.prefetch_related("students__branch"))
    for a in found:
        if a.project_id:
            a.branches = branches.get(a.project.batch_id, [])
            a.years = {a.project.batch.offering.year_id}
        else:
            a.branches = sorted({s.branch for s in a.students.all()}, key=lambda b: b.code)
            a.years = {s.current_year_id for s in a.students.all()}
    return found


def _latest(a, semester):
    """One achievement with the project that earned it, and the page it `opens` when that is one of Projects."""
    title = a.project.title if a.project_id else ""
    opens = title and a.project.batch.offering.semester_id == semester.pk
    return {
        "what": listed.earned_as(a),
        "project": title,
        "opens": a.project_id if opens else None,
        "title": a.title,
        "branches": listed.codes(a.branches),
    }


def _labelled(n, one, many):
    return n, one if n == 1 else many


def _earned_counts(earned, projects):
    kinds, sponsored = Counter(a.kind for a in earned), Project.ProjectType.INDUSTRY
    return [
        _labelled(kinds[Achievement.Kind.PATENT], "Patent", "Patents"),
        _labelled(kinds[Achievement.Kind.PAPER], "Research paper", "Research papers"),
        _labelled(kinds[Achievement.Kind.COMPETITION], "Prize", "Prizes"),
        _labelled(
            sum(p.project_type == sponsored for p in projects),
            "Industry-sponsored project",
            "Industry-sponsored projects",
        ),
    ]


def _to_show(semester, branches):
    """The Head's choice; until there is one, the most advanced projects."""
    chosen = [entry.project for entry in listed.to_show(semester)]
    return {
        "chosen": bool(chosen),
        "show": [
            {
                "pk": project.pk,
                "title": project.title or listed.UNTITLED,
                "stage": listed.stage_of(project.current_trl),
                "branches": listed.codes(branches.get(project.batch_id, [])),
            }
            for project in chosen or listed.in_order(listed.of_semester(semester).exclude(title=""))[:ADVANCED]
        ],
    }


# ------------------------------------------------------------------ milestones and dates


def _approved(semester):
    return MilestoneProgress.objects.filter(
        project__batch__offering__semester=semester,
        definition__active=True,
        status=MilestoneProgress.Status.APPROVED,
    ).order_by()


def _moved(semester, projects, now):
    """Projects that moved forward lately: a milestone approved in the last 30 days, or the project completed."""
    moved = set(_approved(semester).filter(approved_at__gt=now - LATELY).values_list("project", flat=True))
    return moved | {p.pk for p in projects if p.is_completed}


def _dates(semester, projects, now):
    """The semester's milestones by date, with how many projects have each, and between them the dates still to
    come: marks, and the final submission when it has a day of its own."""
    milestones = progress.milestone_dates(semester)
    done = dict(_approved(semester).values_list("definition").annotate(Count("pk")))
    rows = [
        (
            due,
            {"name": m.name, "n": done.get(m.pk, 0), "share": viz.percent(done.get(m.pk, 0), len(projects))},
        )
        for m, due in milestones
    ]
    reviews = semester.reviews.exclude(status__in=(Review.Status.CONFIGURATION, Review.Status.COMPLETED))
    others = [(review.evaluation_deadline, f"{review} marks deadline") for review in reviews]
    final = semester.final_submission_deadline
    if final and timezone.localdate(final) not in [timezone.localdate(due) for _, due in milestones[-1:]]:
        others.append((final, "Final submission"))
    rows += [(due, {"name": name, "n": None, "share": None}) for due, name in others if due and due > now]
    rows.sort(key=lambda row: row[0])

    return [{"when": f"{timezone.localtime(due):%d %b}".lstrip("0"), "due": due <= now, **row} for due, row in rows]


# ------------------------------------------------------------------ by branch, by year, and what is missing


def _by_branch(projects, branches, earned, moved):
    """One row for each branch with a project; the branch where the largest share moved forward comes first."""
    counts = defaultdict(Counter)
    for project in projects:
        for branch in branches.get(project.batch_id, []):
            counts[branch].update(_tally(project, moved))
    won = Counter(branch for a in earned for branch in a.branches)
    rows = [_row(branch, branch.name, n, won[branch]) | {"code": branch.code} for branch, n in counts.items()]
    return sorted(rows, key=lambda row: (-Decimal(row["moved"]) / row["n"], row["code"]))


def _by_year(projects, years, earned, moved):
    counts = defaultdict(Counter)
    for project in projects:
        counts[project.year].update(_tally(project, moved))
    won = Counter(year for a in earned for year in a.years)
    return [
        _row(year, str(year), counts[year.pk], won[year.pk])
        for year in sorted(years.values(), key=lambda y: y.year_number)
        if year.pk in counts
    ]


def _tally(project, moved):
    built = listed.stage_of(project.current_trl).key != "idea"
    return {"n": 1, "titled": int(bool(project.title)), "built": int(built), "moved": int(project.pk in moved)}


def _row(of, name, n, earned):
    figures = {key: n[key] for key in ("n", "titled", "built", "moved")}
    return {"pk": of.pk, "name": name, "earned": earned, "share": viz.percent(n["moved"], n["n"]), **figures}


def _needs(projects, branches):
    """[(number, label, link)]; a label with zero is left out."""
    never = _active_students(user__last_login=None).count()
    untitled = sum(not p.title for p in projects)
    vacant = college.vacant_branches().filter(pk__in=[row["pk"] for row in branches]).count()
    lines = [
        (*_labelled(never, "Student never signed in", "Students never signed in"), ""),
        (
            *_labelled(untitled, "Project without a title", "Projects without a title"),
            listed.CHAIRMANS.listed_url(f"stage={listed.UNNAMED}"),
        ),
        (*_labelled(vacant, "Branch without an HoD", "Branches without an HoD"), ""),
    ]
    return [line for line in lines if line[0]]
